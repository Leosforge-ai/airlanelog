"""Layered passenger-load and cargo priors: resolving them for a run and building them from open reference files.

Precedence per measure (first match wins, grains are never stacked): reviewed type prior (layer 0), BTS T-100
carrier x route x type (1), route from Eurostat avia_par or Japan MLIT (3), BTS carrier x type (4), country from
Statistics Canada (5), type over all carriers (6), body class x distance band default (6), DESNZ haul average (7).
Every resolved prior keeps its grain, source and reference period, and a default is labelled as one.
"""

from __future__ import annotations

import hashlib
import tomllib
from importlib.resources import files
from uuid import UUID

import duckdb

from .db import connect as connect_db
from .errors import SafeError
from .qa import SQL

DISTANCE_BANDS = ("0-500", "500-1500", "1500-3500", "3500+")
LAYER = {
    "REVIEWED_TYPE": 0,
    "CARRIER_ROUTE_TYPE": 1,
    "ROUTE": 3,
    "CARRIER_TYPE": 4,
    "COUNTRY": 5,
    "TYPE_ALL_CARRIERS": 6,
    "CLASS_DISTANCE_DEFAULT": 6,
    "DESNZ_HAUL": 7,
}
DEFAULT_GRAINS = ("CLASS_DISTANCE_DEFAULT", "DESNZ_HAUL")


def load_params() -> dict:
    raw = files("airlanelog").joinpath("seeds", "load_sources.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    data["ref"] = {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}
    return data


def cell_rule(override: dict | None = None) -> dict:
    """The thresholds that make a sampled load cell too thin or implausible (seeds/load_sources.toml, [cell_rule])."""
    rule = {**load_params()["cell_rule"], **(override or {})}
    if not (rule["thin_departures"] >= 1 and 0 < rule["implausible_pax_lf"] < 1 and rule["low_lf_min_departures"] >= rule["thin_departures"]):
        raise ValueError("invalid load cell rule")
    return rule


def resolve(db: duckdb.DuckDBPyConnection, run_id, rule: dict | None = None) -> int:
    """Write one ``fact_leg_load_prior`` row per eligible leg of the run. Returns the number of rows.

    ``rule`` replaces the seed's cell rule and exists only for the measurements behind the thresholds (docs/METHODOLOGY.md).
    """
    run = UUID(str(run_id))
    r = cell_rule(rule)
    sql = (
        (SQL / "06_load_priors.sql").read_text()
        .replace("__DESNZ_BOUNDARY_KM__", repr(float(load_params()["desnz_boundary_km"])))
        .replace("__THIN_DEPARTURES__", repr(float(r["thin_departures"])))
        .replace("__IMPLAUSIBLE_PAX_LF__", repr(float(r["implausible_pax_lf"])))
        .replace("__LOW_LF_MIN_DEPARTURES__", repr(float(r["low_lf_min_departures"])))
    )
    for statement in db.extract_statements(sql):
        db.execute(statement, {k: {"run": run}[k] for k in statement.named_parameters})
    db.execute(
        "DROP TABLE IF EXISTS lp_leg; DROP TABLE IF EXISTS lp_prior; DROP TABLE IF EXISTS lp_cand; DROP TABLE IF EXISTS lp_best;"
        " DROP TABLE IF EXISTS lp_skipped; DROP TABLE IF EXISTS lp_seat_class"
    )
    return db.execute("SELECT count(*) FROM silver_star.fact_leg_load_prior WHERE calc_run_id = ?", [run]).fetchone()[0]


# --- building priors from the open reference files -------------------------------------------------------------

LB_TO_KG = 0.45359237
MILES_TO_KM = 1.609344
SOURCE_BTS = "BTS_T100_SEGMENT"
LICENCE_BTS = "US government work (public domain)"


def sha256_file(path) -> str:
    from pathlib import Path

    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def verify_files(directory, entries) -> str:
    """Check each (name, sha256) of a seed entry against the file. Returns one digest for the whole set."""
    from pathlib import Path

    digests = []
    for entry in entries:
        path = Path(directory) / entry["name"]
        if not path.is_file():
            raise FileNotFoundError(f"load reference file not found: {path.name}")
        if sha256_file(path) != entry["sha256"]:
            raise ValueError(f"{path.name} does not match the pinned SHA-256")
        digests.append(entry["sha256"])
    return hashlib.sha256("".join(digests).encode()).hexdigest()


def bts_crosswalk() -> dict[str, str]:
    """BTS AIRCRAFT_TYPE code to Doc 8643 designator, from the reviewed seed. Targets must be allowlisted types."""
    from .reference import load_types

    data = tomllib.loads(files("airlanelog").joinpath("seeds", "bts_aircraft_types.toml").read_text())
    allowed = set(load_types()[0])
    out: dict[str, str] = {}
    for row in data["map"]:
        if row["doc8643"] not in allowed:
            raise ValueError(f"crosswalk target {row['doc8643']} is not an allowlisted type")
        if row["bts_code"] in out:
            raise ValueError(f"duplicate BTS code {row['bts_code']}")
        out[row["bts_code"]] = row["doc8643"]
    return out


# A BTS code with at least this many departures in the window, and a size that looks like an airliner or a freighter
# (30 or more seats per departure, or 4,000 lb or more payload per freighter departure), must be mapped or listed as
# deliberately unmapped in the seed. Otherwise its traffic would silently be missing from the priors.
GAP_MIN_DEPARTURES = 1000.0
GAP_MIN_SEATS = 30.0
GAP_MIN_FREIGHTER_PAYLOAD_LB = 4000.0


def bts_unmapped() -> dict[str, str]:
    """BTS codes the seed lists as deliberately unmapped, with the reason."""
    data = tomllib.loads(files("airlanelog").joinpath("seeds", "bts_aircraft_types.toml").read_text())
    out = {r["bts_code"]: r["reason"] for r in data.get("unmapped", [])}
    if not all(out.values()):
        raise ValueError("an unmapped BTS code needs a reason")
    if out.keys() & bts_crosswalk().keys():
        raise ValueError("a BTS code is both mapped and listed as unmapped")
    return out


def crosswalk_gaps(db: duckdb.DuckDBPyConnection) -> list[tuple[str, float, float]]:
    """Large airliner-like or freighter-like codes in t100_raw that are neither mapped nor listed as unmapped.

    Returns (bts_code, departures, seats per departure) sorted by departures, largest first.
    """
    known = list(bts_crosswalk().keys() | bts_unmapped().keys())
    return db.execute(
        """SELECT AIRCRAFT_TYPE, sum(DEPARTURES_PERFORMED) AS deps,
                  sum(SEATS) FILTER (WHERE AIRCRAFT_CONFIG = 1) / nullif(sum(DEPARTURES_PERFORMED) FILTER (WHERE AIRCRAFT_CONFIG = 1), 0)
           FROM t100_raw WHERE AIRCRAFT_TYPE <> ALL(?)
           GROUP BY AIRCRAFT_TYPE
           HAVING sum(DEPARTURES_PERFORMED) >= ?
              AND (coalesce(sum(SEATS) FILTER (WHERE AIRCRAFT_CONFIG = 1) / nullif(sum(DEPARTURES_PERFORMED) FILTER (WHERE AIRCRAFT_CONFIG = 1), 0), 0) >= ?
                   OR coalesce(sum(PAYLOAD) FILTER (WHERE AIRCRAFT_CONFIG = 2) / nullif(sum(DEPARTURES_PERFORMED) FILTER (WHERE AIRCRAFT_CONFIG = 2), 0), 0) >= ?)
           ORDER BY deps DESC""",
        [known, GAP_MIN_DEPARTURES, GAP_MIN_SEATS, GAP_MIN_FREIGHTER_PAYLOAD_LB],
    ).fetchall()


def iata_to_icao_carrier(airlines_dat: bytes) -> dict[str, str]:
    """IATA code to ICAO designator from OpenFlights, only where exactly one allowlisted active operator carries the IATA code."""
    import csv
    import io

    from .reference.airlines import load_allowlist

    allowed = set(load_allowlist()[0])
    seen: dict[str, set[str]] = {}
    for row in csv.reader(io.StringIO(airlines_dat.decode("utf-8"))):
        if len(row) == 8 and row[7].strip() == "Y" and len(row[3].strip()) == 2 and row[4].strip() in allowed:
            seen.setdefault(row[3].strip(), set()).add(row[4].strip())
    return {iata: next(iter(icao)) for iata, icao in seen.items() if len(icao) == 1}


def build_t100(
    db: duckdb.DuckDBPyConnection,
    csv_paths,
    window: tuple[str, str],
    carriers: dict[str, str],
    min_departures: float,
    source_sha256: str,
    first_sk: int = 1,
    min_pax_lf: float = 0.05,
) -> dict:
    """Insert T-100 priors for the window (YYYY-MM to YYYY-MM, both directions and all months pooled).

    Returns counts per grain and measure, the unmapped departures and the share of departures with a mapped type.
    """
    crosswalk = bts_crosswalk()
    from .reference import body_class as body_class_mod

    bodies = body_class_mod.load_body_classes()[0]
    start, end = window
    db.execute("CREATE OR REPLACE TEMP TABLE t100_xw_type(bts_code VARCHAR, doc8643 VARCHAR, body_class VARCHAR)")
    db.executemany("INSERT INTO t100_xw_type VALUES (?, ?, ?)", [(k, v, bodies[v]) for k, v in crosswalk.items()])
    db.execute("CREATE OR REPLACE TEMP TABLE t100_xw_carrier(iata VARCHAR, icao VARCHAR)")
    db.executemany("INSERT INTO t100_xw_carrier VALUES (?, ?)", list(carriers.items()))
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE t100_raw AS
        SELECT * FROM read_csv({[str(p) for p in csv_paths]!r}, header = true,
            types = {{'AIRCRAFT_TYPE': 'VARCHAR', 'UNIQUE_CARRIER': 'VARCHAR', 'CARRIER': 'VARCHAR', 'ORIGIN': 'VARCHAR', 'DEST': 'VARCHAR'}})
        WHERE printf('%04d-%02d', YEAR, MONTH) BETWEEN ? AND ? AND DEPARTURES_PERFORMED > 0""",
        [start, end],
    )
    gaps = crosswalk_gaps(db)
    if gaps:
        raise SafeError(
            "BTS aircraft codes with traffic have no crosswalk row (map them or list them as unmapped with a reason): "
            + ", ".join(f"{c} ({d:,.0f} departures, {s or 0:.0f} seats)" for c, d, s in gaps)
        )
    db.execute(
        """CREATE OR REPLACE TEMP TABLE t100 AS
        SELECT c.icao AS operator_icao, least(o.icao_code, d.icao_code) AS apt_lo, greatest(o.icao_code, d.icao_code) AS apt_hi,
               x.doc8643, x.body_class, r.AIRCRAFT_CONFIG AS cfg, r.DEPARTURES_PERFORMED AS deps, r.SEATS AS seats,
               r.PASSENGERS AS pax, (r.FREIGHT + r.MAIL) * ? AS cargo_kg, r.DISTANCE * ? AS km, r.YEAR AS yr, r.MONTH AS mo
        FROM t100_raw r
        JOIN t100_xw_type x ON x.bts_code = r.AIRCRAFT_TYPE
        LEFT JOIN t100_xw_carrier c ON c.iata = r.CARRIER
        LEFT JOIN silver_star.dim_airport o ON o.iata_code = r.ORIGIN AND o.icao_code IS NOT NULL
        LEFT JOIN silver_star.dim_airport d ON d.iata_code = r.DEST AND d.icao_code IS NOT NULL
        WHERE r.AIRCRAFT_CONFIG IN (1, 2)""",
        [LB_TO_KG, MILES_TO_KM],
    )
    year, month = int(end[:4]), int(end[5:7])
    ref_start = f"{start}-01"
    ref_end = f"{end}-{(date_last_day(year, month)):02d}"
    sql_band = "CASE WHEN km < 500 THEN '0-500' WHEN km < 1500 THEN '500-1500' WHEN km < 3500 THEN '1500-3500' ELSE '3500+' END"
    # Measures per grain: (grain, key columns, extra WHERE). Passenger rows come from configuration 1, freight from 2.
    specs = [
        ("CARRIER_ROUTE_TYPE", "operator_icao, apt_lo AS airport_a, apt_hi AS airport_b, doc8643 AS doc8643_typecode",
         "operator_icao IS NOT NULL AND apt_lo IS NOT NULL AND apt_hi IS NOT NULL", "operator_icao, apt_lo, apt_hi, doc8643"),
        ("CARRIER_TYPE", "operator_icao, doc8643 AS doc8643_typecode", "operator_icao IS NOT NULL", "operator_icao, doc8643"),
        ("TYPE_ALL_CARRIERS", "doc8643 AS doc8643_typecode", "TRUE", "doc8643"),
        ("CLASS_DISTANCE_DEFAULT", f"body_class, {sql_band} AS distance_band", "km IS NOT NULL", f"body_class, {sql_band}"),
    ]
    counts: dict[str, int] = {}
    sk = first_sk
    db.execute("CREATE OR REPLACE TEMP TABLE t100_priors AS SELECT * FROM silver_star.dim_allocation_load_prior_v2 WHERE FALSE")
    for grain, keys, where, group in specs:
        for measure, cfg, expr, also in (
            ("PAX_LF", 1, "sum(pax) / nullif(sum(seats), 0)", f"sum(seats) > 0 AND sum(pax) >= sum(seats) * {float(min_pax_lf)} AND sum(pax) <= sum(seats) * 1.0"),
            ("SEATS", 1, "sum(seats) / sum(deps)", "sum(seats) > 0"),
            ("BELLY_KG", 1, "sum(cargo_kg) / sum(deps)", "TRUE"),
            ("FREIGHTER_KG", 2, "sum(cargo_kg) / sum(deps)", "sum(cargo_kg) > 0"),
        ):
            if grain == "TYPE_ALL_CARRIERS" and measure in ("PAX_LF", "BELLY_KG"):
                continue  # only seats and freighter payload are published per type over all carriers
            n = db.execute(
                f"""INSERT INTO t100_priors BY NAME
                SELECT row_number() OVER (ORDER BY {group}) + {sk - 1} AS prior_sk, '{measure}' AS measure, '{grain}' AS grain,
                       {keys}, {expr} AS value, sum(deps) AS n_departures, '{SOURCE_BTS}' AS source_code,
                       '{LICENCE_BTS}' AS licence, DATE '{ref_start}' AS ref_period_start, DATE '{ref_end}' AS ref_period_end,
                       '{source_sha256}' AS source_sha256
                FROM t100 WHERE cfg = {cfg} AND {where} GROUP BY {group}
                HAVING sum(deps) >= {float(min_departures)} AND {also}
                RETURNING 1"""
            ).fetchall()
            counts[f"{grain}/{measure}"] = len(n)
            sk += len(n)
    db.execute("INSERT INTO silver_star.dim_allocation_load_prior_v2 SELECT * FROM t100_priors")
    mapped, total = db.execute(
        """SELECT sum(DEPARTURES_PERFORMED) FILTER (WHERE AIRCRAFT_TYPE IN (SELECT bts_code FROM t100_xw_type)),
                  sum(DEPARTURES_PERFORMED) FROM t100_raw WHERE AIRCRAFT_CONFIG IN (1, 2)"""
    ).fetchone()
    return {"cells": counts, "departures_with_mapped_type": mapped, "departures_total": total}


def date_last_day(year: int, month: int) -> int:
    import calendar

    return calendar.monthrange(year, month)[1]


def build_eurostat(db, directory, filenames, window: tuple[str, str], min_departures: float, source_sha256: str, first_sk: int) -> int:
    """Route load factor from Eurostat avia_par: passengers on board over seats, pooled over months and both directions.

    Each table lists the routes of one reporting country, so a route between two reporting countries appears twice.
    The ratio of the pooled sums is unaffected, the departure count is the larger of the two.
    """
    import json
    from pathlib import Path

    pooled: dict[tuple[str, str], dict] = {}
    for name in filenames:
        data = json.loads((Path(directory) / name).read_text())
        ids, sizes = data["id"], data["size"]
        cat = {k: list(v["category"]["index"]) for k, v in data["dimension"].items()}
        months = [t for t in cat["time"] if window[0] <= t <= window[1]]
        strides = {}
        acc = 1
        for dim, size in zip(reversed(ids), reversed(sizes), strict=True):
            strides[dim] = acc
            acc *= size
        index = {dim: {c: i for i, c in enumerate(cat[dim])} for dim in ids}
        measures = {("PAS", "PAS_BRD"): "pax", ("SEAT", "ST_PAS"): "seats", ("FLIGHT", "CAF_PAS"): "flights"}
        this: dict[tuple[str, str], dict] = {}
        for pair_id, p in index["airp_pr"].items():
            parts = pair_id.split("_")
            if len(parts) != 4 or len(parts[1]) != 4 or len(parts[3]) != 4:
                continue
            key = tuple(sorted((parts[1], parts[3])))
            for (unit, meas), field in measures.items():
                if unit not in index["unit"] or meas not in index["tra_meas"]:
                    continue
                for month in months:
                    flat = (
                        index["freq"]["M"] * strides["freq"] + index["unit"][unit] * strides["unit"]
                        + index["tra_meas"][meas] * strides["tra_meas"] + p * strides["airp_pr"] + index["time"][month] * strides["time"]
                    )
                    v = data["value"].get(str(flat))
                    if v is not None:
                        this.setdefault(key, {"pax": 0.0, "seats": 0.0, "flights": 0.0})[field] += float(v)
        for key, v in this.items():
            slot = pooled.setdefault(key, {"pax": 0.0, "seats": 0.0, "flights": 0.0})
            slot["pax"] += v["pax"]
            slot["seats"] += v["seats"]
            slot["flights"] = max(slot["flights"], v["flights"])
    rows, sk = [], first_sk
    start, end = f"{window[0]}-01", f"{window[1]}-{date_last_day(int(window[1][:4]), int(window[1][5:7])):02d}"
    for (a, b), v in sorted(pooled.items()):
        if v["seats"] > 0 and v["flights"] >= min_departures and 0 < v["pax"] <= v["seats"]:
            rows.append((sk, "PAX_LF", "ROUTE", None, a, b, None, None, None, None, v["pax"] / v["seats"], v["flights"],
                         "EUROSTAT_AVIA_PAR", "CC BY 4.0", start, end, source_sha256))
            sk += 1
    db.executemany("INSERT INTO silver_star.dim_allocation_load_prior_v2 VALUES (" + ",".join("?" * 17) + ")", rows)
    return len(rows)


def build_statcan(db, zip_path, window: tuple[str, str], source_sha256: str, sk: int) -> int:
    """Canada national passenger load factor: passenger-km over available seat-km pooled over the window."""
    import tempfile
    import zipfile
    from pathlib import Path

    with zipfile.ZipFile(zip_path) as z, tempfile.TemporaryDirectory() as tmp:
        csv_path = Path(tmp) / "statcan.csv"
        csv_path.write_bytes(z.read("23100079.csv"))
        db.execute("CREATE OR REPLACE TEMP TABLE statcan AS SELECT * FROM read_csv(?, header = true, all_varchar = true)", [str(csv_path)])
    pkm, ask = db.execute(
        """SELECT sum(VALUE::DOUBLE) FILTER (WHERE "Operational and financial statistics" = 'Passenger-kilometres'),
                  sum(VALUE::DOUBLE) FILTER (WHERE "Operational and financial statistics" = 'Available seat-kilometres')
           FROM statcan WHERE REF_DATE BETWEEN ? AND ? AND GEO = 'Canada' AND VALUE <> ''""",
        [window[0], window[1]],
    ).fetchone()
    if not pkm or not ask or not 0 < pkm / ask <= 1:
        raise ValueError("Statistics Canada table has no usable passenger-km and seat-km in the window")
    start, end = f"{window[0]}-01", f"{window[1]}-{date_last_day(int(window[1][:4]), int(window[1][5:7])):02d}"
    db.execute(
        "INSERT INTO silver_star.dim_allocation_load_prior_v2 VALUES (?, 'PAX_LF', 'COUNTRY', NULL, NULL, NULL, NULL, 'CA', NULL, NULL, ?, 0,"
        " 'STATCAN_23100079', 'Statistics Canada Open Licence', ?, ?, ?)",
        [sk, pkm / ask, start, end, source_sha256],
    )
    return 1


DESNZ_TABLE_36 = {"DOMESTIC": 0.749, "SHORT": 0.833, "LONG": 0.813}


def build_desnz(db, source_sha256: str, sk: int) -> int:
    """Last resort passenger load factors by haul, UK DESNZ 2026 methodology Table 36 (page 96, CAA 2023 data)."""
    rows = [
        (sk + i, "PAX_LF", "DESNZ_HAUL", None, None, None, None, None, None, band, value, 0, "DESNZ_2026_TABLE_36", "OGL-UK-3.0",
         "2023-01-01", "2023-12-31", source_sha256)
        for i, (band, value) in enumerate(DESNZ_TABLE_36.items())
    ]
    db.executemany("INSERT INTO silver_star.dim_allocation_load_prior_v2 VALUES (" + ",".join("?" * 17) + ")", rows)
    return len(rows)


def build_all(db, directory, airlines_dat: bytes) -> dict:
    """Build every layer from the pinned reference files in ``directory`` into ``dim_allocation_load_prior_v2``.

    ``db`` needs the airports loaded (silver_star.dim_airport). Raises if a file does not match its pinned digest.
    """
    import tempfile
    import zipfile
    from pathlib import Path

    seed = tomllib.loads(files("airlanelog").joinpath("seeds", "load_sources.toml").read_text())
    directory = Path(directory)
    minimum = float(seed["min_departures"])
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2")
    report = {}
    t = seed["sources"]["bts_t100"]
    digest = verify_files(directory, t["files"])
    with tempfile.TemporaryDirectory() as tmp:
        csvs = []
        for f in t["files"]:
            out = Path(tmp) / f["name"].replace(".zip", ".csv")
            with zipfile.ZipFile(directory / f["name"]) as z:
                out.write_bytes(z.read("T_T100_SEGMENT_ALL_CARRIER.csv"))
            csvs.append(out)
        report["bts_t100"] = build_t100(db, csvs, tuple(t["window"]), iata_to_icao_carrier(airlines_dat), minimum, digest, min_pax_lf=float(seed["min_pax_lf"]))
    (sk,) = db.execute("SELECT coalesce(max(prior_sk), 0) + 1 FROM silver_star.dim_allocation_load_prior_v2").fetchone()
    e = seed["sources"]["eurostat"]
    digest = verify_files(directory / "eurostat", e["files"])
    report["eurostat_routes"] = build_eurostat(db, directory / "eurostat", [f["name"] for f in e["files"]], tuple(e["window"]), minimum, digest, sk)
    (sk,) = db.execute("SELECT coalesce(max(prior_sk), 0) + 1 FROM silver_star.dim_allocation_load_prior_v2").fetchone()
    c = seed["sources"]["statcan"]
    digest = verify_files(directory, c["files"])
    report["statcan"] = build_statcan(db, directory / c["files"][0]["name"], tuple(c["window"]), digest, sk)
    (sk,) = db.execute("SELECT coalesce(max(prior_sk), 0) + 1 FROM silver_star.dim_allocation_load_prior_v2").fetchone()
    d = seed["sources"]["desnz_table_36"]
    digest = verify_files(directory, d["files"])
    report["desnz"] = build_desnz(db, digest, sk)
    return report


def build_file(reference_dir, airports, airlines_dat, out) -> dict:
    """Build every layer into one ZSTD Parquet file of priors, with a manifest beside it. Deterministic from the pinned files."""
    import json
    from pathlib import Path

    from .qa import apply_schema
    from .reference import load

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with connect_db() as db:
        apply_schema(db)
        load.load_airports(db, Path(airports))
        report = build_all(db, reference_dir, Path(airlines_dat).read_bytes())
        db.execute("COPY (SELECT * FROM silver_star.dim_allocation_load_prior_v2 ORDER BY prior_sk) TO ? (FORMAT parquet, COMPRESSION zstd)", [str(out)])
        layers = db.execute(
            "SELECT measure, grain, count(*), sum(n_departures) FROM silver_star.dim_allocation_load_prior_v2 GROUP BY ALL ORDER BY ALL"
        ).fetchall()
    manifest = {
        "priors_sha256": sha256_file(out),
        "sources_seed": load_params()["ref"],
        "report": report,
        "rows_by_measure_and_grain": [list(r) for r in layers],
    }
    out.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True, default=str) + "\n")
    return manifest


def load_parquet(db: duckdb.DuckDBPyConnection, path) -> int:
    """Install a priors file built by ``build_file`` for a run workspace. Returns the row count."""
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2")
    db.execute("INSERT INTO silver_star.dim_allocation_load_prior_v2 SELECT * FROM read_parquet(?)", [str(path)])
    return db.execute("SELECT count(*) FROM silver_star.dim_allocation_load_prior_v2").fetchone()[0]


def measure_errors(db: duckdb.DuckDBPyConnection, min_departures: float = 20.0, min_pax_lf: float = 0.05) -> dict:
    """How wrong each layer is against the finest cells, on the T-100 data itself (needs the ``t100`` temp table of build_t100).

    A cell is carrier x route x type with both directions and all months of the window pooled. The other layers predict it
    with the cell left out. The month-to-month spread inside a cell (a proxy for flight-to-flight variation, which T-100 does
    not publish) is measured as the error of the pooled cell against its single months. Errors are absolute load-factor
    points and cargo kilograms per departure. The statistics are percentiles of the absolute error, cells counting equally.
    """
    db.execute(
        f"""CREATE OR REPLACE TEMP TABLE m_cells AS
        SELECT operator_icao, apt_lo, apt_hi, doc8643, any_value(body_class) AS body_class, sum(deps) deps, sum(seats) seats,
               sum(pax) pax, sum(cargo_kg) cargo, avg(km) km
        FROM t100 WHERE cfg = 1 AND operator_icao IS NOT NULL AND apt_lo IS NOT NULL AND apt_hi IS NOT NULL
        GROUP BY operator_icao, apt_lo, apt_hi, doc8643
        HAVING sum(deps) >= {min_departures} AND sum(seats) > 0 AND sum(pax) >= sum(seats) * {min_pax_lf} AND sum(pax) <= sum(seats)"""
    )
    out: dict = {}

    def pct(sql, key, scale=1.0):
        q = db.execute(
            f"SELECT count(*), quantile_cont(e, 0.5), quantile_cont(e, 0.68), quantile_cont(e, 0.9) FROM ({sql}) WHERE e IS NOT NULL"
        ).fetchone()
        out[key] = {"n": q[0], "p50": round(q[1] * scale, 3), "p68": round(q[2] * scale, 3), "p90": round(q[3] * scale, 3)}

    band = "CASE WHEN km < 500 THEN '0-500' WHEN km < 1500 THEN '500-1500' WHEN km < 3500 THEN '1500-3500' ELSE '3500+' END"
    loo = "abs(c.pax / c.seats - (g.pax - c.pax) / nullif(g.seats - c.seats, 0))"
    pct(
        f"""SELECT {loo} AS e FROM m_cells c JOIN
            (SELECT operator_icao, doc8643, sum(pax) pax, sum(seats) seats FROM m_cells GROUP BY 1, 2) g USING (operator_icao, doc8643)""",
        "pax_lf_points_CARRIER_TYPE_leave_cell_out", 100,
    )
    pct(
        f"""SELECT {loo} AS e FROM m_cells c JOIN
            (SELECT apt_lo, apt_hi, sum(pax) pax, sum(seats) seats FROM m_cells GROUP BY 1, 2) g USING (apt_lo, apt_hi)""",
        "pax_lf_points_ROUTE_other_carriers", 100,
    )
    pct(
        f"""SELECT {loo} AS e FROM (SELECT *, {band} AS band FROM m_cells) c JOIN
            (SELECT body_class, {band} AS band, sum(pax) pax, sum(seats) seats FROM m_cells GROUP BY 1, 2) g USING (body_class, band)""",
        "pax_lf_points_CLASS_DISTANCE_DEFAULT_leave_cell_out", 100,
    )
    for name, value in DESNZ_TABLE_36.items():
        cond = {"DOMESTIC": None, "SHORT": "km < 3700", "LONG": "km >= 3700"}[name]
        if cond:
            pct(f"SELECT abs(pax / seats - {value}) AS e FROM m_cells WHERE {cond}", f"pax_lf_points_DESNZ_{name}_against_cells", 100)
    pct(
        """SELECT abs(m.pax / m.seats - c.pax / c.seats) AS e
           FROM (SELECT operator_icao, apt_lo, apt_hi, doc8643, yr, mo, sum(seats) seats, sum(pax) pax, sum(deps) deps FROM t100
                 WHERE cfg = 1 GROUP BY ALL HAVING sum(deps) >= 4 AND sum(seats) > 0) m
           JOIN m_cells c USING (operator_icao, apt_lo, apt_hi, doc8643)""",
        "pax_lf_points_CARRIER_ROUTE_TYPE_month_to_month", 100,
    )
    # Cargo per departure, kilograms. Median cell value for scale.
    out["belly_kg_per_departure_cell_median"] = round(db.execute("SELECT quantile_cont(cargo / deps, 0.5) FROM m_cells").fetchone()[0], 1)
    cargo_loo = "abs(c.cargo / c.deps - (g.cargo - c.cargo) / nullif(g.deps - c.deps, 0))"
    pct(
        f"""SELECT {cargo_loo} AS e FROM m_cells c JOIN
            (SELECT operator_icao, doc8643, sum(cargo) cargo, sum(deps) deps FROM m_cells GROUP BY 1, 2) g USING (operator_icao, doc8643)""",
        "belly_kg_CARRIER_TYPE_leave_cell_out",
    )
    pct(
        f"""SELECT {cargo_loo} AS e FROM (SELECT *, {band} AS band FROM m_cells) c JOIN
            (SELECT body_class, {band} AS band, sum(cargo) cargo, sum(deps) deps FROM m_cells GROUP BY 1, 2) g USING (body_class, band)""",
        "belly_kg_CLASS_DISTANCE_DEFAULT_leave_cell_out",
    )
    pct(
        """SELECT abs(m.cargo / m.deps - c.cargo / c.deps) AS e
           FROM (SELECT operator_icao, apt_lo, apt_hi, doc8643, yr, mo, sum(cargo_kg) cargo, sum(deps) deps FROM t100
                 WHERE cfg = 1 GROUP BY ALL HAVING sum(deps) >= 4) m
           JOIN m_cells c USING (operator_icao, apt_lo, apt_hi, doc8643)""",
        "belly_kg_CARRIER_ROUTE_TYPE_month_to_month",
    )
    # Seats per departure, relative error in percent: the type average over the other carriers against one carrier's own figure
    # (US carriers only: T-100 has no other cabin data), and the class and distance average against one cell.
    seat_loo = "abs(c.seats / c.deps / ((g.seats - c.seats) / nullif(g.deps - c.deps, 0)) - 1)"
    pct(
        f"""SELECT {seat_loo} AS e FROM (SELECT operator_icao, doc8643, sum(deps) deps, sum(seats) seats FROM m_cells GROUP BY 1, 2) c JOIN
            (SELECT doc8643, sum(deps) deps, sum(seats) seats FROM m_cells GROUP BY 1) g USING (doc8643)""",
        "seats_pct_TYPE_ALL_CARRIERS_leave_carrier_out", 100,
    )
    pct(
        f"""SELECT {seat_loo} AS e FROM (SELECT *, {band} AS band FROM m_cells) c JOIN
            (SELECT body_class, {band} AS band, sum(deps) deps, sum(seats) seats FROM m_cells GROUP BY 1, 2) g USING (body_class, band)""",
        "seats_pct_CLASS_DISTANCE_DEFAULT_leave_cell_out", 100,
    )
    # A US type average used for a foreign operator: carriers that fly no domestic US route (both ends US) against the average of
    # the carriers that do. T-100 carries no operator country, so this split by behaviour is the closest measurement available.
    pct(
        """WITH carrier AS (
               SELECT t.operator_icao, bool_or(o.country_iso2 = 'US' AND d.country_iso2 = 'US') AS has_domestic_us
               FROM t100 t LEFT JOIN silver_star.dim_airport o ON o.icao_code = t.apt_lo LEFT JOIN silver_star.dim_airport d ON d.icao_code = t.apt_hi
               WHERE t.cfg = 1 AND t.operator_icao IS NOT NULL GROUP BY 1),
            cells AS (SELECT operator_icao, doc8643, sum(deps) deps, sum(seats) seats FROM m_cells GROUP BY 1, 2)
            SELECT abs(f.seats / f.deps / (u.seats / u.deps) - 1) AS e
            FROM cells f JOIN carrier cf ON cf.operator_icao = f.operator_icao AND NOT coalesce(cf.has_domestic_us, FALSE)
            JOIN (SELECT c.doc8643, sum(c.deps) deps, sum(c.seats) seats FROM cells c JOIN carrier k USING (operator_icao)
                  WHERE k.has_domestic_us GROUP BY 1) u USING (doc8643)""",
        "seats_pct_TYPE_ALL_CARRIERS_foreign_operator_against_us_average", 100,
    )
    return out


def measure_seat_bias(db: duckdb.DuckDBPyConnection) -> dict:
    """OpenAP's certified maximum against reported seats per departure, by type, departure weighted (needs ``t100``)."""
    rows = db.execute(
        """SELECT t.doc8643, sum(seats) / sum(deps) AS reported, sum(deps), any_value(ty.seat_prior) AS openap
           FROM t100 t JOIN silver_star.dim_aircraft_type ty ON ty.doc8643_typecode = t.doc8643
           WHERE cfg = 1 AND seats > 0 AND ty.seat_prior IS NOT NULL GROUP BY 1 HAVING sum(deps) >= 100"""
    ).fetchall()
    if not rows:
        return {"types": 0}
    import numpy as np

    rel = np.array([(o - r) / r * 100 for _, r, _, o in rows])
    weight = np.array([d for _, _, d, _ in rows])
    return {
        "types": len(rows),
        "seat_prior_over_reported_median_pct": round(float(np.median(rel)), 2),
        "seat_prior_over_reported_weighted_mean_pct": round(float(np.average(rel, weights=weight)), 2),
        "abs_p68_pct": round(float(np.percentile(np.abs(rel), 68)), 2),
        "abs_p90_pct": round(float(np.percentile(np.abs(rel), 90)), 2),
    }
