"""Synthetic partitions only."""

import json
from datetime import date, timedelta

import duckdb
import pytest

from airlanelog import retention
from airlanelog.qa import apply_schema
from airlanelog.retention import RetentionConfig, purge

TODAY = date(2027, 3, 1)


def part(root, kind, d, name="part-0.parquet"):
    sub = "bronze/dt" if kind == "bronze" else "silver/positions/flight_date"
    path = root / f"{sub}={d.isoformat()}"
    path.mkdir(parents=True, exist_ok=True)
    (path / name).write_bytes(b"x" * 10)
    return path


@pytest.fixture
def lake(tmp_path):
    root = tmp_path / "lake"
    for age in (29, 30, 31, 89, 90, 91, 200):
        d = TODAY - timedelta(days=age)
        part(root, "bronze", d)
        part(root, "silver", d)
    (root / "silver/aircraft").mkdir(parents=True)
    (root / "silver/aircraft/map.parquet").write_bytes(b"identity")
    gold = root / "gold/mart_leg_emissions_current/dep_date=2026-01-01"
    gold.mkdir(parents=True)
    (gold / "run-1.parquet").write_bytes(b"gold")
    return root


def names(root, sub):
    return sorted(p.name for p in (root / sub).iterdir())


def test_dry_run_is_the_default_and_deletes_nothing(lake):
    before = sorted(str(p) for p in lake.rglob("*"))
    result = purge(lake, TODAY)
    assert result["dry_run"] is True and len(result["partitions"]) > 0
    assert sorted(str(p) for p in lake.rglob("*")) == before
    assert not (lake / "retention_log.jsonl").exists()


def test_bronze_30_and_silver_positions_90_days_by_partition_date(lake):
    result = purge(lake, TODAY, dry_run=False)
    # Strictly before today minus the period: the boundary day itself is kept.
    assert names(lake, "bronze") == sorted(
        f"dt={(TODAY - timedelta(days=a)).isoformat()}" for a in (29, 30)
    )
    assert names(lake, "silver/positions") == sorted(
        f"flight_date={(TODAY - timedelta(days=a)).isoformat()}" for a in (29, 30, 31, 89, 90)
    )
    assert {p["kind"] for p in result["partitions"]} == {"bronze", "silver_positions"}
    assert result["bytes"] == 10 * len(result["partitions"])


def test_identity_mapping_and_gold_are_never_touched(lake):
    purge(lake, TODAY + timedelta(days=5000), dry_run=False)
    assert (lake / "silver/aircraft/map.parquet").read_bytes() == b"identity"
    assert (lake / "gold/mart_leg_emissions_current/dep_date=2026-01-01/run-1.parquet").exists()
    assert names(lake, "bronze") == [] and names(lake, "silver/positions") == []


def test_rerun_is_a_noop_and_the_log_records_each_deletion(lake):
    first = purge(lake, TODAY, dry_run=False)
    second = purge(lake, TODAY, dry_run=False)
    assert first["partitions"] and second["partitions"] == [] and second["bytes"] == 0
    lines = (lake / "retention_log.jsonl").read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["partitions"] == first["partitions"]


def test_missing_directories_are_fine(tmp_path):
    assert purge(tmp_path / "empty", TODAY, dry_run=False)["partitions"] == []


@pytest.mark.parametrize("kwargs", [{"silver_position_days": 91}, {"bronze_days": 31}, {"silver_position_days": 0}, {"bronze_days": -1}])
def test_a_longer_period_than_the_owner_rules_is_refused(kwargs):
    with pytest.raises(ValueError, match="retention must be"):
        RetentionConfig(**kwargs)


def test_shorter_periods_are_allowed(lake):
    purge(lake, TODAY, config=RetentionConfig(bronze_days=10, silver_position_days=40), dry_run=False)
    assert names(lake, "silver/positions") == sorted(
        f"flight_date={(TODAY - timedelta(days=a)).isoformat()}" for a in (29, 30, 31)
    )


def test_odd_directories_and_symlinks_are_left_alone(lake, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    old = (TODAY - timedelta(days=500)).isoformat()
    (lake / "bronze" / f"dt={old}-copy").mkdir()
    (lake / "bronze" / "notes").mkdir()
    (lake / "bronze" / f"dt={(TODAY - timedelta(days=400)).isoformat()}").symlink_to(outside, target_is_directory=True)
    purge(lake, TODAY, dry_run=False)
    assert (outside / "keep.txt").read_text() == "keep"
    assert (lake / "bronze" / f"dt={old}-copy").exists() and (lake / "bronze" / "notes").exists()


def test_workspace_positions_older_than_90_days_are_deleted():
    with duckdb.connect() as db:
        apply_schema(db)
        db.execute(
            "INSERT INTO silver_stg.track_points_clean (ingestion_id, flight_date, aircraft_sk, ts_epoch_ms)"
            " VALUES (uuid(), ?, 1, 1), (uuid(), ?, 1, 2), (uuid(), ?, 1, 3)",
            [TODAY - timedelta(days=91), TODAY - timedelta(days=90), TODAY - timedelta(days=1)],
        )
        assert retention.purge_workspace_positions(db, TODAY) == 1
        assert retention.purge_workspace_positions(db, TODAY) == 0
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (2,)


def test_policy_view_and_constants_agree():
    with duckdb.connect() as db:
        apply_schema(db)
        row = db.execute(
            "SELECT bronze_partition_days, silver_position_days, gold_retention_days FROM control.retention_policy"
        ).fetchone()
    assert row == (retention.BRONZE_DAYS, retention.SILVER_POSITION_DAYS, None)
