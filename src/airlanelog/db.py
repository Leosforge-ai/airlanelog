"""The one place a DuckDB connection is opened: every connection gets the same memory, thread and spill limits.

A connection opened with a bare ``connect_db()`` takes the whole machine (80% of the RAM by default). Use ``connect`` instead; a test fails when a module
under ``src/airlanelog`` calls ``duckdb.connect`` itself.
"""

from __future__ import annotations

import resource
from pathlib import Path

import duckdb

MEMORY_LIMIT = "4GB"
THREADS = 3
MAX_TEMP_DIRECTORY_SIZE = "20GB"
DEFAULT_SPILL = Path("data") / "spill"


def limits(spill: Path | str | None = None) -> dict:
    return {"threads": THREADS, "memory_limit": MEMORY_LIMIT, "temp_directory": str(spill if spill is not None else DEFAULT_SPILL), "max_temp_directory_size": MAX_TEMP_DIRECTORY_SIZE}


def connect(path: Path | str | None = None, *, read_only: bool = False, spill: Path | str | None = None):
    """An in-memory database (no path) or the file at ``path``, with the capped settings. Spill files go to ``spill`` (default ``data/spill``)."""
    return duckdb.connect(":memory:" if path is None else str(path), read_only=read_only, config=limits(spill))


def peak_rss_mb() -> float:
    """The highest resident memory of this process so far, in MB (Linux reports ru_maxrss in KiB)."""
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
