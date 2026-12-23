"""The one-command purge entry of the Makefile, on synthetic partitions."""

import json
import subprocess
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TODAY = date(2026, 12, 25)


def make(*args):
    return subprocess.run(["make", "--no-print-directory", *args], cwd=ROOT, capture_output=True, text=True, timeout=120, check=False)


def result(out):
    """The JSON the purge prints, after the command line make echoes and before anything make adds."""
    return json.JSONDecoder().raw_decode(out[out.index("{"):])[0]


def lake(tmp_path):
    for sub, age in (("bronze/dt", 10), ("bronze/dt", 2), ("silver/positions/flight_date", 10), ("silver/positions/flight_date", 2)):
        part = tmp_path / f"{sub}={(TODAY - timedelta(days=age)).isoformat()}"
        part.mkdir(parents=True)
        (part / "part-0.parquet").write_bytes(b"x" * 10)
    return tmp_path


def test_the_make_targets_run_the_purge_with_the_data_directory_and_the_date():
    out = make("-n", "purge-execute", "DATA_DIR=/somewhere", "PURGE_TODAY=2026-12-25").stdout
    assert "airlanelog purge --data-dir /somewhere --today 2026-12-25 --execute" in out
    assert "--execute" not in make("-n", "purge", "DATA_DIR=/somewhere").stdout


def test_make_purge_is_a_dry_run_and_make_purge_execute_deletes_what_expired(tmp_path):
    root = lake(tmp_path)
    dry = make("purge", f"DATA_DIR={root}", f"PURGE_TODAY={TODAY}")
    assert dry.returncode == 0, dry.stderr
    plan = result(dry.stdout)
    assert plan["dry_run"] is True and sorted(p["path"] for p in plan["partitions"]) == ["bronze/dt=2026-12-15", "silver/positions/flight_date=2026-12-15"]
    assert (root / "bronze/dt=2026-12-15").exists()
    done = make("purge-execute", f"DATA_DIR={root}", f"PURGE_TODAY={TODAY}")
    assert done.returncode == 0, done.stderr
    assert not (root / "bronze/dt=2026-12-15").exists() and not (root / "silver/positions/flight_date=2026-12-15").exists()
    assert (root / "bronze/dt=2026-12-23").exists() and (root / "silver/positions/flight_date=2026-12-23").exists()
    assert (root / "retention_log.jsonl").exists()
    again = make("purge-execute", f"DATA_DIR={root}", f"PURGE_TODAY={TODAY}")  # safe to repeat
    assert again.returncode == 0 and result(again.stdout)["partitions"] == []
