"""Every DuckDB connection of the project is capped (memory, threads, spill) and opened through airlanelog.db.connect."""

import re
from pathlib import Path

import duckdb

from airlanelog import db as capped

SRC = Path(capped.__file__).parent


def _setting(con, name):
    return con.execute("SELECT value FROM duckdb_settings() WHERE name = ?", [name]).fetchone()[0]


def test_connections_get_the_limits(tmp_path):
    for con in (capped.connect(spill=tmp_path / "spill"), capped.connect(tmp_path / "a.duckdb", spill=tmp_path / "spill")):
        with con:
            assert _setting(con, "threads") == "3"
            assert _setting(con, "temp_directory") == str(tmp_path / "spill")
            assert _setting(con, "max_temp_directory_size") in ("20.0 GB", "18.6 GiB", "20GB")
            assert float(_setting(con, "memory_limit").split()[0]) in (3.7, 4.0)  # DuckDB prints 4GB as 3.7 GiB


def test_read_only_connection_is_capped_too(tmp_path):
    capped.connect(tmp_path / "a.duckdb").close()
    with capped.connect(tmp_path / "a.duckdb", read_only=True) as con:
        assert _setting(con, "threads") == "3"


def test_no_module_opens_an_uncapped_connection():
    offenders = [f"{p.name}:{n}" for p in SRC.rglob("*.py") if p.name != "db.py" for n, line in enumerate(p.read_text().splitlines(), 1) if re.search(r"\bduckdb\.connect\(", line)]
    assert not offenders, f"use airlanelog.db.connect instead of duckdb.connect: {offenders}"


def test_peak_rss_is_a_positive_number():
    assert capped.peak_rss_mb() > 0
    assert duckdb  # the helper wraps the same library
