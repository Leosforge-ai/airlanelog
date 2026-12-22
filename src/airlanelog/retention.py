"""Retention purge by partition date. Primary control for the owner's rules.

Bronze: 30 days. Silver positions: hard delete at 90 days, whether or not a Gold
snapshot covers them. Silver identity mapping: kept for as long as Gold exists, so it is
never touched here (a blocklist request deletes a mapping through its own process).
Gold: no fixed end, never touched. Dates are UTC partition dates and a partition is
eligible when its date is strictly before today minus the retention days.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

BRONZE_DAYS = 30
SILVER_POSITION_DAYS = 90
_PART = re.compile(r"^(?:dt|flight_date)=(\d{4}-\d{2}-\d{2})$")


@dataclass(frozen=True)
class RetentionConfig:
    bronze_days: int = BRONZE_DAYS
    silver_position_days: int = SILVER_POSITION_DAYS

    def __post_init__(self):
        # A longer period would break the privacy statement of at most 90 days.
        if not 0 < self.silver_position_days <= SILVER_POSITION_DAYS:
            raise ValueError("Silver position retention must be between 1 and 90 days")
        if not 0 < self.bronze_days <= BRONZE_DAYS:
            raise ValueError("Bronze retention must be between 1 and 30 days")


def _eligible(root: Path, pattern: str, cutoff: date):
    """Yield (date, dir) for real partition directories strictly before the cutoff."""
    base = root.resolve()
    for path in sorted(root.glob(pattern)):
        m = _PART.match(path.name)
        if not m or path.is_symlink() or not path.is_dir():
            continue
        if base not in path.resolve().parents:
            continue
        d = date.fromisoformat(m[1])
        if d < cutoff:
            yield d, path


def purge(
    root: Path,
    today: date | None = None,
    *,
    config: RetentionConfig | None = None,
    dry_run: bool = True,
) -> dict:
    """Delete expired partitions under ``root``. Dry run is the default and deletes nothing.

    Safe to rerun: a second call finds nothing left. Only directories named like
    ``dt=YYYY-MM-DD`` or ``flight_date=YYYY-MM-DD`` below the known layout are considered.
    """
    config = config or RetentionConfig()
    root = Path(root)
    today = today or datetime.now(UTC).date()
    plan = {
        "bronze": list(_eligible(root, "bronze/*", today - timedelta(days=config.bronze_days))),
        "silver_positions": list(
            _eligible(root, "silver/positions/*", today - timedelta(days=config.silver_position_days))
        ),
    }
    deleted, freed = [], 0
    for kind, items in plan.items():
        for d, path in items:
            size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
            deleted.append({"kind": kind, "date": d.isoformat(), "path": str(path.relative_to(root)), "bytes": size})
            freed += size
            if not dry_run:
                shutil.rmtree(path)
    result = {
        "today": today.isoformat(),
        "dry_run": dry_run,
        "bronze_days": config.bronze_days,
        "silver_position_days": config.silver_position_days,
        "partitions": deleted,
        "bytes": freed,
        "retained": ["silver/aircraft (while Gold exists)", "gold (no fixed end)"],
    }
    if not dry_run and deleted:
        with (root / "retention_log.jsonl").open("a") as log:
            log.write(json.dumps(result, sort_keys=True) + "\n")
    return result


def purge_workspace_positions(db, today: date | None = None, config: RetentionConfig | None = None) -> int:
    """Delete expired cleaned positions held in a day workspace database. Returns rows deleted."""
    config = config or RetentionConfig()
    today = today or datetime.now(UTC).date()
    cutoff = today - timedelta(days=config.silver_position_days)
    (n,) = db.execute(
        "SELECT count(*) FROM silver_stg.track_points_clean WHERE flight_date < ?", [cutoff]
    ).fetchone()
    if n:
        db.execute("DELETE FROM silver_stg.track_points_clean WHERE flight_date < ?", [cutoff])
        db.execute("CHECKPOINT")
    return n
