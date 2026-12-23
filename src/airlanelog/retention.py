"""Retention purge by partition date. Primary control for the owner's rules.

Bronze: a working input, deleted once the runs that read it are verified, and never older than its configured period (default 7 days, hard limit 30). Silver positions: never older than
their configured period (default 7 days, hard limit 90), whether or not a Gold snapshot covers them.
Legs, fuel, emissions, the Silver ID-link table and Gold are not positions and are kept. Silver identity mapping: kept for as long as Gold exists, so it is never
touched here (a blocklist request deletes a mapping through its own process). Gold: no fixed end,
never touched.

A partition named for a UTC date holds points from 00:00 on that date. At a purge on UTC day T
that point is already ``(T - d)`` days old, so a partition is deleted as soon as ``d <= T - N``.
What remains then is younger than N days at the moment the purge finishes. Run the purge at
least once a day: between two runs a point can pass N days by up to the run interval.

Day workspaces (``work/<day>/workspace.duckdb``) hold Silver legs and aircraft versions. The
pipeline drops their cleaned positions right after the Parquet copy and rewrites the file, and
the purge deletes a whole workspace file once its departure day is as old as the Silver position period, and rewrites any
younger one that still holds an expired position.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from .errors import SafeError

# Hard upper limits the configuration may never exceed (owner rules).
BRONZE_DAYS = 30
SILVER_POSITION_DAYS = 90
# Defaults. The filtered Bronze copy of a day is a working input only (owner decision 2026-12-23): the adsb.lol archive is
# the raw record and the day manifest its fingerprint. Bronze of day X is read by the runs of X-1, X and X+1, so it is
# deleted as soon as all three are verified (pipeline.release_bronze), and this period is the backstop for runs that
# never finish. Bronze can be shortened by configuration alone. Silver positions are a working input,
# not an archive: the stitch needs D-1, D and D+1, a run happens after D+1 is complete (about two
# days after D), and the rest is margin for a failed or late run to be repeated before its
# inputs vanish. Seven days gives five days of margin.
BRONZE_DEFAULT_DAYS = 7
SILVER_POSITION_DEFAULT_DAYS = 7
_PART = re.compile(r"^(?:dt|flight_date)=(\d{4}-\d{2}-\d{2})$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class RetentionConfig:
    bronze_days: int = BRONZE_DEFAULT_DAYS
    silver_position_days: int = SILVER_POSITION_DEFAULT_DAYS

    def __post_init__(self):
        # A longer period would break the privacy statement of at most 90 days.
        if not 0 < self.silver_position_days <= SILVER_POSITION_DAYS:
            raise SafeError("Silver position retention must be between 1 and 90 days")
        if not 0 < self.bronze_days <= BRONZE_DAYS:
            raise SafeError("Bronze retention must be between 1 and 30 days")


def _partitions(root: Path, pattern: str, cutoff: date, skipped: list):
    """Yield (date, dir) for real partition directories dated on or before the cutoff.

    A name that looks like a partition but is not a valid date is skipped and reported.
    """
    base = root.resolve()
    for path in sorted(root.glob(pattern)):
        m = _PART.match(path.name)
        if not m or path.is_symlink() or not path.is_dir():
            continue
        if base not in path.resolve().parents:
            continue
        try:
            d = date.fromisoformat(m[1])
        except ValueError:
            skipped.append({"path": str(path.relative_to(root)), "reason": "invalid date in partition name"})
            continue
        if d <= cutoff:
            yield d, path


def _size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def compact_database(path: Path) -> None:
    """Rewrite a DuckDB file so deleted rows leave no bytes behind, then replace the original.

    A DELETE only marks blocks free. Copying every table, view and macro into a new file and
    swapping the files is what removes the old contents from disk.
    """
    path = Path(path)
    new = path.with_name(path.name + ".compact")
    for f in (new, new.with_name(new.name + ".wal")):
        f.unlink(missing_ok=True)
    with duckdb.connect() as db:
        db.execute("ATTACH ? AS old (READ_ONLY)", [str(path)])
        db.execute("ATTACH ? AS new", [str(new)])
        db.execute("COPY FROM DATABASE old TO new")
        tables = db.execute("SELECT schema_name, table_name FROM duckdb_tables() WHERE database_name='old'").fetchall()
        for schema, table in tables:
            a = db.execute(f'SELECT count(*) FROM old."{schema}"."{table}"').fetchone()[0]
            b = db.execute(f'SELECT count(*) FROM new."{schema}"."{table}"').fetchone()[0]
            if a != b:
                raise RuntimeError("compaction lost rows")
        db.execute("DETACH new")
        db.execute("DETACH old")
    # The old file was closed cleanly, so its WAL holds nothing. Remove it first so it can never be
    # replayed onto the new file, then swap in one atomic step: a crash leaves the old file or the
    # new one, never neither.
    path.with_name(path.name + ".wal").unlink(missing_ok=True)
    new.replace(path)


def drop_workspace_positions(path: Path, cutoff: date | None = None) -> int:
    """Delete cleaned positions from a workspace and rewrite the file. Returns rows removed.

    ``cutoff`` None removes every position. Otherwise rows with ``flight_date <= cutoff`` go.
    """
    path = Path(path)
    with duckdb.connect(str(path)) as db:
        where = "TRUE" if cutoff is None else "flight_date <= ?"
        params = [] if cutoff is None else [cutoff]
        (n,) = db.execute(f"SELECT count(*) FROM silver_stg.track_points_clean WHERE {where}", params).fetchone()
        if n:
            db.execute(f"DELETE FROM silver_stg.track_points_clean WHERE {where}", params)
            db.execute("CHECKPOINT")
    if n:
        compact_database(path)
    return n


def _purge_workspaces(root: Path, today: date, config: RetentionConfig, dry_run: bool, skipped: list):
    out = []
    cutoff = today - timedelta(days=config.silver_position_days)
    for work in sorted((root / "work").glob("*")) if (root / "work").is_dir() else []:
        db_file = work / "workspace.duckdb"
        if work.is_symlink() or not work.is_dir() or not db_file.is_file() or db_file.is_symlink():
            continue
        if not _DAY.match(work.name):
            continue
        try:
            day = date.fromisoformat(work.name)
        except ValueError:
            skipped.append({"path": str(work.relative_to(root)), "reason": "invalid date in workspace name"})
            continue
        files = [f for f in work.glob("workspace.duckdb*") if f.is_file()]
        size = sum(f.stat().st_size for f in files)
        if day <= cutoff:
            out.append({"kind": "workspace_file", "date": day.isoformat(), "path": str(db_file.relative_to(root)), "bytes": size})
            if not dry_run:
                for f in files:
                    f.unlink()
            continue
        try:
            with duckdb.connect(str(db_file), read_only=True) as db:
                (n,) = db.execute("SELECT count(*) FROM silver_stg.track_points_clean WHERE flight_date <= ?", [cutoff]).fetchone()
        except duckdb.Error:
            skipped.append({"path": str(db_file.relative_to(root)), "reason": "workspace unreadable or in use"})
            continue
        if n:
            out.append({"kind": "workspace_positions", "date": day.isoformat(), "path": str(db_file.relative_to(root)), "rows": n, "bytes": 0})
            if not dry_run:
                try:
                    drop_workspace_positions(db_file, cutoff)
                except duckdb.Error:
                    skipped.append({"path": str(db_file.relative_to(root)), "reason": "workspace in use"})
    return out


def purge(
    root: Path,
    today: date | None = None,
    *,
    config: RetentionConfig | None = None,
    dry_run: bool = True,
) -> dict:
    """Delete expired data under ``root``. Dry run is the default and deletes nothing.

    Safe to rerun: a second call finds nothing left. Only directories named like
    ``dt=YYYY-MM-DD`` or ``flight_date=YYYY-MM-DD`` below the known layout and the day
    workspaces are considered. Names that cannot be handled are listed under ``skipped``
    and the rest of the purge still runs.
    """
    config = config or RetentionConfig()
    root = Path(root)
    today = today or datetime.now(UTC).date()
    skipped: list = []
    plan = {
        "bronze": list(_partitions(root, "bronze/*", today - timedelta(days=config.bronze_days), skipped)),
        "silver_positions": list(
            _partitions(root, "silver/positions/*", today - timedelta(days=config.silver_position_days), skipped)
        ),
    }
    deleted, freed = [], 0
    for kind, items in plan.items():
        for d, path in items:
            size = _size(path)
            deleted.append({"kind": kind, "date": d.isoformat(), "path": str(path.relative_to(root)), "bytes": size})
            freed += size
            if not dry_run:
                shutil.rmtree(path)
    deleted += _purge_workspaces(root, today, config, dry_run, skipped)
    freed += sum(p["bytes"] for p in deleted if p["kind"].startswith("workspace"))
    result = {
        "today": today.isoformat(),
        "dry_run": dry_run,
        "bronze_days": config.bronze_days,
        "silver_position_days": config.silver_position_days,
        "partitions": deleted,
        "skipped": skipped,
        "bytes": freed,
        "retained": ["silver/aircraft (while Gold exists)", "gold (no fixed end)"],
    }
    if not dry_run and (deleted or skipped):
        with (root / "retention_log.jsonl").open("a") as log:
            log.write(json.dumps(result, sort_keys=True) + "\n")
    return result
