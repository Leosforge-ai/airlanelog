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
Superseded runs (owner rule: stale data is deleted once no longer needed). Every run writes its own cleaned positions to
``silver/positions/flight_date=D/run-<run>-<i>.parquet`` (three dates per run) and a restated day keeps the old attempt's
``work/<day>/state-<run>.json``. Once a release record that supersedes a run exists, that run is no longer a current run
of its day and nothing reads its positions: a rebuild re-reads the archive named in the audit bundle (Bronze or a fresh
download), never the old run's files. The rule deletes exactly those files, by run id, whatever their date. It keeps the
files of every current run, of a run without a release record (pending AWAITING_APPROVAL, QA_FAILED or unfinished), and
of a superseded run whose superseding run has no release record yet. It skips a day whose release records do not show
exactly one current run, and a day with an unreadable record. The run's own tables (``runs/<run>/``, the Parquet copies of its
legs and fuel facts and its pipeline manifest) go with it: an audit bundle records everything needed to check a published run. The same holds for a failed or abandoned attempt (QA_FAILED,
or set aside before approval) whose archived state names a day with a published run built after it: that attempt is stale
(``stale_runs``). A failed run of a day with nothing published, or the day's current ``state.json``, stays until the date rule. Gold, release records, audit bundles, the tables of current, pending and unfinished runs, ``silver/aircraft`` and
reference data are never touched.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb

from .db import connect as connect_db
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
_RUN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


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
    with connect_db() as db:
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
    with connect_db(path) as db:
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
            with connect_db(db_file, read_only=True) as db:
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


def superseded_runs(root: Path, skipped: list) -> dict[str, dict]:
    """Superseded run id -> {"by": superseding run id, "day": dep date}, from the release records only.

    A day counts only when every record is readable with valid run ids and exactly one of its records is current (no other
    record supersedes it). Anything else is reported under ``skipped`` and the runs of that day are kept.
    """
    out: dict[str, dict] = {}
    base = root / "gold" / "_releases"
    for day_dir in sorted(base.glob("dep_date=*")) if base.is_dir() else []:
        if day_dir.is_symlink() or not day_dir.is_dir():
            continue
        records = []
        try:
            for f in sorted(day_dir.glob("release-*.json")):
                r = json.loads(f.read_text())
                if not _RUN.match(str(r["run_id"])) or not (r.get("supersedes_run_id") is None or _RUN.match(str(r["supersedes_run_id"]))):
                    raise ValueError("run id")
                records.append(r)
        except (OSError, ValueError, KeyError, TypeError):
            skipped.append({"path": str(day_dir.relative_to(root)), "reason": "release record unreadable, runs of this day kept"})
            continue
        replaced = {r["supersedes_run_id"]: r["run_id"] for r in records if r.get("supersedes_run_id")}
        current = [r["run_id"] for r in records if r["run_id"] not in replaced]
        if records and len(current) != 1:
            skipped.append({"path": str(day_dir.relative_to(root)), "reason": f"{len(current)} current runs, runs of this day kept"})
            continue
        for old, new in replaced.items():
            out[old] = {"by": new, "day": day_dir.name.removeprefix("dep_date=")}
    return out


def _times(state: dict) -> list[str]:
    return sorted(str(v["at"]) for v in (state.get("steps") or {}).values() if isinstance(v, dict) and v.get("at"))


def stale_runs(root: Path, skipped: list) -> dict[str, dict]:
    """Abandoned or failed run id -> {"by": the published run that replaced it, "day": dep date}.

    A run is stale when all of this holds: its archived state ``work/<day>/state-<run>.json`` or its ``runs/<run>/pipeline_manifest.json``
    names that day; it is in no release record (neither published nor superseded) and is no day's current ``state.json``; the day has exactly one current published
    run; and that published run was built after the last step of the stale run. Anything missing or unreadable keeps the run (it is
    reported under ``skipped`` only when a record or state cannot be read), and a failed run of a day with nothing published stays
    until the date rule.
    """
    base = root / "gold" / "_releases"
    named: set[str] = set()
    current: dict[str, str] = {}
    for day_dir in sorted(base.glob("dep_date=*")) if base.is_dir() else []:
        try:
            records = [json.loads(f.read_text()) for f in sorted(day_dir.glob("release-*.json"))]
            named |= {str(r["run_id"]) for r in records} | {str(r["supersedes_run_id"]) for r in records if r.get("supersedes_run_id")}
        except (OSError, ValueError, KeyError, TypeError):
            return {}  # superseded_runs reports the unreadable day; without every record no run can be called stale
        replaced = {r.get("supersedes_run_id") for r in records}
        now = [str(r["run_id"]) for r in records if r["run_id"] not in replaced]
        if len(now) == 1:
            current[day_dir.name.removeprefix("dep_date=")] = now[0]
    # Every record of a run's day and steps: archived day states (work/<day>/state-<run>.json) and the pipeline manifests the runs
    # wrote (runs/<run>/pipeline_manifest.json, the same fields). A record counts only when its file name, its run id and its day agree.
    records: dict[str, dict] = {}
    live: set[str] = set()
    work, runs = root / "work", root / "runs"
    for day_dir in sorted(work.glob("*")) if work.is_dir() else []:
        if not _DAY.match(day_dir.name) or day_dir.is_symlink():
            continue
        try:
            states = {p: json.loads(p.read_text()) for p in day_dir.glob("state*.json") if not p.is_symlink()}
        except (OSError, ValueError):
            skipped.append({"path": str(day_dir.relative_to(root)), "reason": "state file unreadable, failed runs of this day kept"})
            return {}
        for path, state in states.items():
            if path.name == "state.json":
                if state.get("run_id"):
                    live.add(str(state["run_id"]))
                    records.setdefault(str(state["run_id"]), {**state, "day": state.get("day", day_dir.name)})
                continue
            m = re.match(rf"^state-({_RUN.pattern[1:-1]})\.json$", path.name)
            if m and state.get("run_id") == m[1] and state.get("day") == day_dir.name:
                records.setdefault(m[1], state)
    for path in sorted(runs.glob("*/pipeline_manifest.json")) if runs.is_dir() else []:
        if path.is_symlink() or path.parent.is_symlink() or not _RUN.match(path.parent.name):
            continue
        try:
            manifest = json.loads(path.read_text())
        except (OSError, ValueError):
            skipped.append({"path": str(path.relative_to(root)), "reason": "pipeline manifest unreadable, its run kept"})
            continue
        if manifest.get("run_id") == path.parent.name and manifest.get("day"):
            records.setdefault(path.parent.name, manifest)
    out: dict[str, dict] = {}
    for run, state in records.items():
        day = state.get("day")
        if run in named or run in live or day not in current or not _RUN.match(run):
            continue
        published = records.get(current[day])
        steps = _times(state)
        if not published or not _times(published) or not steps:
            continue  # the build time of the published run, or the steps of this run, are unknown: keep
        if steps[-1] < min(_times(published)):
            out[run] = {"by": current[day], "day": day, "status": state.get("status")}
    return out


def _purge_superseded(root: Path, dry_run: bool, skipped: list, covered: set[Path]) -> list:
    """Delete the positions and working files of superseded runs, and of failed or abandoned runs a later published run replaced.

    ``covered`` are partitions the date rule deletes anyway.
    """
    superseded = {run: {**v, "rule": "superseded"} for run, v in superseded_runs(root, skipped).items()}
    superseded |= {run: {**v, "rule": "stale"} for run, v in stale_runs(root, skipped).items() if run not in superseded}
    out = []
    if not superseded:
        return out
    base = root.resolve()
    run_pattern = _RUN.pattern[1:-1]
    files = []
    for path in sorted((root / "silver" / "positions").glob("*/run-*.parquet")):
        m = re.match(rf"^run-({run_pattern})-\d+\.parquet$", path.name)
        part = _PART.match(path.parent.name)
        if not m or not part or path.is_symlink() or path.parent.is_symlink() or not path.is_file() or m[1] not in superseded:
            continue
        if base not in path.resolve().parents or path.parent in covered:
            continue
        files.append((m[1], f"{superseded[m[1]]['rule']}_positions", part[1], path))
    for path in sorted((root / "work").glob("*/state-*.json")) if (root / "work").is_dir() else []:
        m = re.match(rf"^state-({run_pattern})\.json$", path.name)
        if not m or m[1] not in superseded or path.is_symlink() or not path.is_file() or not _DAY.match(path.parent.name):
            continue
        if base not in path.resolve().parents:
            continue
        files.append((m[1], f"{superseded[m[1]]['rule']}_state", path.parent.name, path))
    for path in sorted(runs_dir.glob("*")) if (runs_dir := root / "runs").is_dir() else []:
        if path.name not in superseded or path.is_symlink() or not path.is_dir() or base not in path.resolve().parents:
            continue
        files.append((path.name, f"{superseded[path.name]['rule']}_run_tables", superseded[path.name]["day"], path))
    for run, kind, day, path in files:
        out.append(
            {
                "kind": kind, "date": day, "path": str(path.relative_to(root)),
                "bytes": sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else path.stat().st_size,
                "run_id": run, "superseded_by": superseded[run]["by"],
                **({"status": superseded[run].get("status")} if superseded[run]["rule"] == "stale" else {}),
            }
        )
        if not dry_run:
            if kind.endswith("_run_tables"):
                shutil.rmtree(path)
                continue
            path.unlink()
            if kind.endswith("_positions") and not any(path.parent.iterdir()):
                path.parent.rmdir()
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
    superseded = _purge_superseded(root, dry_run, skipped, {path for items in plan.values() for _, path in items})
    deleted += superseded
    freed += sum(p["bytes"] for p in superseded)
    result = {
        "today": today.isoformat(),
        "dry_run": dry_run,
        "bronze_days": config.bronze_days,
        "silver_position_days": config.silver_position_days,
        "partitions": deleted,
        "skipped": skipped,
        "bytes": freed,
        "retained": [
            "silver/aircraft (while Gold exists)", "gold (no fixed end)", "release records and audit bundles",
            "positions of current, pending and unfinished runs",
        ],
    }
    if not dry_run and (deleted or skipped):
        with (root / "retention_log.jsonl").open("a") as log:
            log.write(json.dumps(result, sort_keys=True) + "\n")
    return result
