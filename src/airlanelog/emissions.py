"""M5 emissions and allocation. Deterministic SQL only; no figure is computed here."""

from uuid import UUID

import duckdb

from . import fuel, loadpriors
from .qa import SQL
from .reference.factor_set import STANDARD_ID_DESNZ
from .reference.glec import GLEC_STANDARD_ID


def intensity_rules() -> dict:
    """The tracked rules for when a leg gets an intensity and the plausibility limits that guard export (seeds/intensity.toml)."""
    import tomllib
    from importlib.resources import files

    raw = files("airlanelog").joinpath("seeds", "intensity.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    lo, hi = data["band_g_per_tkm"]
    if not (0 < data["min_distance_km"] and data["max_track_to_gcd_ratio"] > 1 and 0 < lo < hi < data["limit_g_per_tkm"] and data["limit_g_per_pkm"] > 0 and 0 < data["max_withheld_share_pct"] < 100
            and isinstance(data["min_withheld_legs_region"], int) and data["min_withheld_legs_region"] >= 1):
        raise ValueError("invalid intensity rules")
    return data


def calculate(
    db: duckdb.DuckDBPyConnection,
    run_id: UUID | str,
    primary_factor_sk: int,
    desnz_factor_sk: int,
    comparator_sks: tuple[int, ...] = (),
) -> dict:
    """Write allocation and DESNZ comparison rows for one staged run.

    The primary factor drives the normative rows. DESNZ and any comparator get
    separate non-normative rows, so one leg never sums across factor sets.
    """
    run = UUID(str(run_id))
    row = db.execute(
        "SELECT run_status FROM silver_star.dim_run_manifest WHERE run_id=?", [run]
    ).fetchone()
    if row != ("STAGED",):
        raise ValueError("emissions require a staged run")
    if db.execute(
        "SELECT EXISTS (FROM silver_star.fact_leg_emissions_allocation WHERE calc_run_id=?)",
        [run],
    ).fetchone()[0]:
        raise ValueError("run already has emissions, create a new run")
    known = {
        k: db.execute(
            "SELECT count(*) FROM silver_star.dim_factor_set WHERE factor_sk=? AND basis='FUEL'",
            [k],
        ).fetchone()[0]
        for k in (primary_factor_sk, desnz_factor_sk)
    }
    if not all(known.values()):
        raise ValueError("primary and DESNZ factors must be FUEL rows in dim_factor_set")
    if (
        db.execute(
            "SELECT count(*) FROM silver_star.dim_allocation_rule WHERE rule_code IN "
            "('IATA_EQUAL_MASS','ICAO_PLUS_50KG_SEAT','FREIGHTER_100')"
        ).fetchone()[0]
        != 3
    ):
        raise ValueError("allocation rules are not loaded")
    factors = sorted({primary_factor_sk, desnz_factor_sk, *comparator_sks})
    # Fail closed: a factor without both CO2e parts would silently produce no rows.
    incomplete = db.execute(
        """SELECT factor_sk FROM silver_star.dim_factor_set
           WHERE list_contains(?, factor_sk) AND basis = 'FUEL'
             AND (ttw_co2e_kg_per_unit IS NULL OR wtt_co2e_kg_per_unit IS NULL)""",
        [factors],
    ).fetchall()
    if incomplete:
        raise ValueError(
            f"factor rows {[k for (k,) in incomplete]} lack ttw_co2e or wtt_co2e, "
            "so they cannot produce emissions; add the reviewed CO2e values first"
        )
    # Record the GLEC source digest of any GLEC row used (the PDF hash in source_doc_id).
    glec = db.execute(
        """SELECT DISTINCT regexp_extract(source_doc_id, '@sha256:([0-9a-f]{64})', 1)
           FROM silver_star.dim_factor_set
           WHERE list_contains(?, factor_sk) AND standard_id = ?""",
        [factors, GLEC_STANDARD_ID],
    ).fetchall()
    if len(glec) > 1:
        raise ValueError("factors cite more than one GLEC source digest")
    params = {
        "run": run,
        "primary": primary_factor_sk,
        "desnz": desnz_factor_sk,
        "factors": factors,
        "desnz_standard": STANDARD_ID_DESNZ,
    }
    db.begin()
    try:
        db.execute(
            "UPDATE silver_star.dim_run_manifest SET primary_factor_sk=?, glec_source_sha256=?"
            " WHERE run_id=?",
            [primary_factor_sk, glec[0][0] if glec else None, run],
        )
        loadpriors.resolve(db, run)
        rules = intensity_rules()
        sql = (
            (SQL / "05_emissions.sql").read_text()
            .replace("__MIN_INTENSITY_KM__", repr(float(rules["min_distance_km"])))
            .replace("__MAX_TRACK_RATIO__", repr(float(rules["max_track_to_gcd_ratio"])))
            .replace("__DEFAULT_LOAD_FRACTION__", repr(float(fuel.DEFAULT_LOAD_FRACTION)))
        )
        for statement in db.extract_statements(sql):
            db.execute(statement, {k: params[k] for k in statement.named_parameters})
        db.execute("DROP TABLE IF EXISTS em_base; DROP TABLE IF EXISTS em_dist; DROP TABLE IF EXISTS em_fallback")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return db.execute(
        """SELECT count(*), count(*) FILTER (WHERE is_normative),
                  count(*) FILTER (WHERE load_basis='MISSING')
           FROM silver_star.fact_leg_emissions_allocation WHERE calc_run_id=?""",
        [run],
    ).fetchone()
