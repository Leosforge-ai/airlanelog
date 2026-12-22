"""Apply the checkout's DuckDB schema and evaluate a staged calculation once."""

from pathlib import Path
from uuid import UUID

import duckdb

SQL = Path(__file__).resolve().parents[2] / "sql"


class BlockingQAError(RuntimeError):
    """The results are committed, but this run cannot be approved."""


def apply_schema(db: duckdb.DuckDBPyConnection) -> None:
    for name in ("01_schema.sql", "02_views.sql"):
        db.execute((SQL / name).read_text())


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
        db.execute((SQL / "03_gates.sql").read_text(), params)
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
        db.commit()
    except Exception:
        db.rollback()
        raise
    if blocked:
        raise BlockingQAError(", ".join(blocked))
