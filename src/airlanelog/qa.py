"""Apply the installed package's DuckDB schema and evaluate a staged calculation once."""

import hashlib
import tomllib
from importlib.resources import files
from pathlib import Path
from uuid import UUID

import duckdb

SQL = files("airlanelog").joinpath("sql")


class BlockingQAError(RuntimeError):
    """The results are committed, but this run cannot be approved."""


def apply_schema(db: duckdb.DuckDBPyConnection) -> None:
    db.execute((SQL / "01_schema.sql").read_text())
    load_regions(db)
    from . import disclosure, uncertainty

    views = (SQL / "02_views.sql").read_text()
    from .emissions import intensity_rules

    rules = intensity_rules()
    views = (
        views.replace("__FILL_KINDS__", disclosure.fill_kinds_sql()).replace("__PCT_FILL_p__", disclosure.pct_columns("p")).replace("__BAND_COLUMNS__", uncertainty.band_columns())
        .replace("__LIMIT_TKM__", repr(float(rules["limit_g_per_tkm"]))).replace("__LIMIT_PKM__", repr(float(rules["limit_g_per_pkm"])))
    )
    db.execute(views)


def load_regions(db: duckdb.DuckDBPyConnection) -> dict:
    """Install the tracked region seed. A changed seed replaces the policy for new runs."""
    raw = files("airlanelog").joinpath("seeds", "regions.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    db.execute("DELETE FROM silver_star.dim_region")
    db.executemany(
        "INSERT INTO silver_star.dim_region VALUES (?, ?)",
        [(r["continent"], r["region"]) for r in data["regions"]],
    )
    db.execute("DELETE FROM silver_star.dim_region_pair")
    db.executemany(
        "INSERT INTO silver_star.dim_region_pair VALUES (?, ?, ?)",
        [row for p in data.get("pairs", []) for row in ((p["continents"][0], p["continents"][1], p["region"]), (p["continents"][1], p["continents"][0], p["region"]))],
    )
    db.execute("DELETE FROM control.region_policy")
    db.execute(
        "INSERT INTO control.region_policy (threshold_pct, gate_basis, version, include_neither)"
        " VALUES (?, ?, ?, ?)",
        [data["threshold_pct"], data["gate_basis"], data["version"], data["neither_counts_toward_gate"]],
    )
    return {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}


def load_manifest(db: duckdb.DuckDBPyConnection, path: Path) -> None:
    """Import one published M1 manifest, preserving variable first-match counters."""
    db.execute(
        """INSERT INTO bronze.ingestion_manifest BY NAME
           SELECT * FROM read_json(?, format='unstructured', hive_partitioning=false, columns={
               run_id: 'UUID', day: 'DATE', release_tag: 'VARCHAR',
               file_sha256: 'VARCHAR', byte_size: 'UBIGINT', pre_bronze_filter_ver: 'VARCHAR',
               code_version: 'VARCHAR', source_name: 'VARCHAR', license_id: 'VARCHAR',
               fetched_at_utc: 'TIMESTAMPTZ', kept_aircraft: 'UBIGINT', kept_points: 'UBIGINT',
               seeds: 'JSON', coverage_hours_present: 'UTINYINT',
               raw_stream_records_total: 'UBIGINT', bronze_written_records: 'UBIGINT',
               dropped: 'MAP(VARCHAR, UBIGINT)', tag_requested: 'VARCHAR', fallback: 'VARCHAR',
               repository: 'VARCHAR', assets: 'JSON', archive_quality: 'JSON'
           })""",
        [str(path)],
    )


def gates_sql() -> str:
    """The gate query with the intensity band and limits from seeds/intensity.toml filled in."""
    from .emissions import intensity_rules

    rules = intensity_rules()
    lo, hi = rules["band_g_per_tkm"]
    return (
        (SQL / "03_gates.sql").read_text()
        .replace("__BAND_LO__", repr(float(lo)))
        .replace("__BAND_HI__", repr(float(hi)))
        .replace("__LIMIT_TKM__", repr(float(rules["limit_g_per_tkm"])))
        .replace("__LIMIT_PKM__", repr(float(rules["limit_g_per_pkm"])))
        .replace("__MAX_WITHHELD_MILLI_PCT__", str(round(float(rules["max_withheld_share_pct"]) * 1000)))
        .replace("__MAX_WITHHELD_PCT__", repr(float(rules["max_withheld_share_pct"])))
        .replace("__MIN_WITHHELD_REGION__", str(int(rules["min_withheld_legs_region"])))
    )


def run_qa(db: duckdb.DuckDBPyConnection, run_id: UUID | str) -> None:
    """Own the transaction. Only staged runs can receive a new set of results."""
    params = {"run_id": UUID(str(run_id))}
    db.begin()
    try:
        row = db.execute(
            "SELECT run_status FROM silver_star.dim_run_manifest WHERE run_id = $run_id",
            params,
        ).fetchone()
        if row != ("STAGED",):
            raise ValueError("QA requires a staged run")
        db.execute(
            "INSERT INTO silver_star.fact_pipeline_qa "
            + gates_sql(),
            params,
        )
        db.execute(
            """INSERT INTO silver_star.fact_region_gate
               SELECT calc_run_id, region, legs, unknown_observed, unknown_with_inferred,
                      pct_observed, pct_with_inferred, unknown_without_neither, pct_without_neither,
                      neither_inferred_legs, include_neither, threshold_pct, gate_basis, passed
               FROM control.region_gate_calc WHERE calc_run_id = $run_id""",
            params,
        )
        results = db.execute(
            """SELECT gate_id, check_name, severity, passed
               FROM silver_star.fact_pipeline_qa
               WHERE calc_run_id = $run_id ORDER BY gate_id""",
            params,
        ).fetchall()
        if [r[0] for r in results] != list(range(1, 15)):
            raise RuntimeError("incomplete QA gate set")
        blocked = [
            name for _, name, level, ok in results if level == "BLOCKING" and not ok
        ]
        db.execute(
            """UPDATE silver_star.dim_run_manifest SET run_status = $status
               WHERE run_id = $run_id AND run_status = 'STAGED'""",
            {**params, "status": "QA_FAILED" if blocked else "QA_PASSED"},
        )
        if not blocked:
            db.execute(
                "INSERT INTO control.qa_binding SELECT * FROM control.run_digest WHERE calc_run_id=$run_id",
                params,
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    if blocked:
        raise BlockingQAError(", ".join(blocked))


def fuel_qa(db, run_id):
    """Measure only pre-emissions gates. Never authorize publication."""
    gates = gates_sql().strip().removesuffix(";")
    db.execute(
        f"INSERT INTO control.fuel_qa SELECT * FROM ({gates}) WHERE gate_id IN (1,2,7,9,14)",
        {"run_id": run_id},
    )
    rows = db.execute(
        "SELECT gate_id,severity,measured_value,passed FROM control.fuel_qa WHERE calc_run_id=? ORDER BY gate_id",
        [run_id],
    ).fetchall()
    if [r[0] for r in rows] != [1, 2, 7, 9, 14]:
        raise RuntimeError("incomplete fuel QA")
    if any(not passed and severity == "BLOCKING" for _, severity, _, passed in rows):
        db.execute(
            """UPDATE silver_star.dim_run_manifest SET run_status='QA_FAILED'
            WHERE run_id=? AND run_status='STAGED'""",
            [run_id],
        )
        raise BlockingQAError(str(rows))
    return rows
