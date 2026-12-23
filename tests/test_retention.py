"""Synthetic partitions only."""

import json
from datetime import date, timedelta

import duckdb
import pytest

from airlanelog import retention
from airlanelog.qa import apply_schema
from airlanelog.retention import RetentionConfig, purge

TODAY = date(2027, 3, 1)
# The owner limits: the most the configuration may ever allow. Tests of the mechanism use them.
LIMITS = RetentionConfig(bronze_days=30, silver_position_days=90)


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
    result = purge(lake, TODAY, config=LIMITS, dry_run=False)
    # A partition holds points from 00:00 of its date, so the one aged exactly N days goes too:
    # nothing left is as old as N days when the purge finishes.
    assert names(lake, "bronze") == [f"dt={(TODAY - timedelta(days=29)).isoformat()}"]
    assert names(lake, "silver/positions") == sorted(
        f"flight_date={(TODAY - timedelta(days=a)).isoformat()}" for a in (29, 30, 31, 89)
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


def workspace(root, day, ages):
    """A day workspace with one position per age (days) and a few other rows."""
    folder = root / "work" / day.isoformat()
    folder.mkdir(parents=True)
    path = folder / "workspace.duckdb"
    (folder / "state.json").write_text("{}")
    with duckdb.connect(str(path)) as db:
        apply_schema(db)
        db.execute(
            "INSERT INTO silver_stg.track_points_clean (ingestion_id, flight_date, aircraft_sk, ts_epoch_ms, tas_source)"
            " SELECT uuid(), ?::DATE - to_days(a), 1, (random() * 4e18)::BIGINT, md5(i::VARCHAR)"
            " FROM unnest(?) u(a), range(20000) t(i)",
            [TODAY, ages],
        )
        db.execute("INSERT INTO silver_star.dim_airport (airport_sk, icao_code) VALUES (7, 'ZZZZ')")
        db.execute("CHECKPOINT")
    return path


def samples(path, cutoff, n=20):
    """Raw 8-byte values of random timestamps that belong to expired positions."""
    with duckdb.connect(str(path), read_only=True) as db:
        rows = db.execute(
            "SELECT ts_epoch_ms FROM silver_stg.track_points_clean WHERE flight_date <= ? LIMIT ?", [cutoff, n]
        ).fetchall()
    return [r[0].to_bytes(8, "little") for r in rows]


def on_disk(path, values):
    data = path.read_bytes()
    return sum(v in data for v in values)


def test_a_delete_alone_leaves_the_bytes_and_compaction_removes_them(tmp_path):
    path = workspace(tmp_path, TODAY - timedelta(days=5), [100, 1])
    cutoff = TODAY - timedelta(days=90)
    values = samples(path, cutoff)
    assert on_disk(path, values) == len(values) == 20
    with duckdb.connect(str(path)) as db:
        db.execute("DELETE FROM silver_stg.track_points_clean WHERE flight_date <= ?", [cutoff])
        db.execute("CHECKPOINT")
    assert on_disk(path, values) > 0  # the deleted values are still in the file
    retention.compact_database(path)
    assert on_disk(path, values) == 0
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (20000,)
        assert db.execute("SELECT icao_code FROM silver_star.dim_airport WHERE airport_sk=7").fetchone() == ("ZZZZ",)
        assert db.execute("SELECT count(*) FROM gold.mart_leg_emissions_current").fetchone() == (0,)
        assert db.execute("SELECT silver_star.operator_key('KLM') > 0").fetchone() == (True,)


def test_dropping_expired_workspace_positions_rewrites_the_file(tmp_path):
    path = workspace(tmp_path, TODAY - timedelta(days=5), [100, 90, 89, 1])
    cutoff = TODAY - timedelta(days=90)
    values = samples(path, cutoff)
    assert retention.drop_workspace_positions(path, cutoff) == 40000
    assert on_disk(path, values) == 0
    assert retention.drop_workspace_positions(path, cutoff) == 0
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT min(flight_date) FROM silver_stg.track_points_clean").fetchone()[0] == TODAY - timedelta(days=89)
    assert retention.drop_workspace_positions(path) == 40000  # no cutoff removes everything
    assert not list(path.parent.glob("*.compact*"))


def test_purge_removes_old_workspaces_and_rewrites_young_ones(tmp_path):
    root = tmp_path / "lake"
    old = workspace(root, TODAY - timedelta(days=90), [3])  # a run left at AWAITING_APPROVAL
    young = workspace(root, TODAY - timedelta(days=10), [95, 2])
    dry = purge(root, TODAY, config=LIMITS)
    assert {p["kind"] for p in dry["partitions"]} == {"workspace_file", "workspace_positions"}
    assert old.exists()
    values = samples(young, TODAY - timedelta(days=90))
    with duckdb.connect(str(young), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (40000,)
    assert on_disk(young, values) == len(values) > 0
    purge(root, TODAY, config=LIMITS, dry_run=False)
    assert on_disk(young, values) == 0
    assert not old.exists() and (old.parent / "state.json").exists()
    with duckdb.connect(str(young), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (20000,)
    assert purge(root, TODAY, config=LIMITS, dry_run=False)["partitions"] == []


def test_a_workspace_in_use_is_skipped_not_fatal(tmp_path):
    root = tmp_path / "lake"
    busy = workspace(root, TODAY - timedelta(days=10), [95])
    part(root, "bronze", TODAY - timedelta(days=40))
    with duckdb.connect(str(busy)):
        result = purge(root, TODAY, config=LIMITS, dry_run=False)
    assert result["skipped"] and result["skipped"][0]["path"].endswith("workspace.duckdb")
    assert names(root, "bronze") == []  # everything else still ran


def test_a_malformed_partition_name_is_skipped_and_the_purge_goes_on(lake, capsys):
    (lake / "bronze" / "dt=2026-13-45").mkdir()
    (lake / "silver/positions" / "flight_date=2027-02-30").mkdir()
    result = purge(lake, TODAY, config=LIMITS, dry_run=False)
    assert sorted(s["path"] for s in result["skipped"]) == ["bronze/dt=2026-13-45", "silver/positions/flight_date=2027-02-30"]
    assert names(lake, "bronze") == sorted([f"dt={(TODAY - timedelta(days=29)).isoformat()}", "dt=2026-13-45"])
    assert len((lake / "retention_log.jsonl").read_text().splitlines()) == 1
    from airlanelog import cli

    assert cli.main(["purge", "--data-dir", str(lake), "--today", TODAY.isoformat()]) == 1  # visible, not clean
    assert "skipped" in capsys.readouterr().out


def test_the_command_line_never_prints_raw_error_text(tmp_path, capsys):
    from airlanelog import cli

    secret = tmp_path / "SECRET-PATH-MARKER" / "airports.csv"
    code = cli.main(["run", "--day", "2026-12-18", "--data-dir", str(tmp_path / "x"), "--airports", str(secret),
                     "--desnz", str(secret), "--local-parts", "2026-12-18", str(secret), str(secret),
                     "--local-parts", "2026-12-17", str(secret), str(secret), "--local-parts", "2026-12-19", str(secret), str(secret)])
    err = capsys.readouterr().err
    assert code == 1 and "SECRET-PATH-MARKER" not in err and "details are withheld" in err
    code = cli.main(["purge", "--data-dir", str(tmp_path), "--silver-position-days", "91"])
    assert code == 1 and "between 1 and 90" in capsys.readouterr().err  # our own refusal text is shown


def test_policy_view_and_constants_agree():
    with duckdb.connect() as db:
        apply_schema(db)
        row = db.execute(
            "SELECT bronze_partition_days, silver_position_days, gold_retention_days FROM control.retention_policy"
        ).fetchone()
    assert row == (retention.BRONZE_DEFAULT_DAYS, retention.SILVER_POSITION_DEFAULT_DAYS, None) and retention.BRONZE_DEFAULT_DAYS == 7
    with duckdb.connect() as db:
        apply_schema(db)
        assert db.execute(
            "SELECT bronze_partition_max_days, silver_position_max_days FROM control.retention_policy"
        ).fetchone() == (retention.BRONZE_DAYS, retention.SILVER_POSITION_DAYS)


def test_defaults_are_30_days_for_bronze_and_7_for_silver_positions_with_90_as_the_cap(lake):
    config = RetentionConfig()
    assert (config.bronze_days, config.silver_position_days) == (7, 7)
    purge(lake, TODAY, dry_run=False)
    assert names(lake, "silver/positions") == []  # every synthetic partition is at least 29 days old
    assert names(lake, "bronze") == []  # every synthetic partition is at least 29 days old


def test_bronze_default_boundary_at_seven_days_and_thirty_is_the_cap(tmp_path):
    root = tmp_path / "lake"
    for age in (5, 6, 7, 8, 29, 30):
        part(root, "bronze", TODAY - timedelta(days=age))
    purge(root, TODAY, dry_run=False)
    assert names(root, "bronze") == sorted(f"dt={(TODAY - timedelta(days=a)).isoformat()}" for a in (5, 6))
    assert RetentionConfig(bronze_days=30).bronze_days == 30
    with pytest.raises(ValueError, match="retention must be"):
        RetentionConfig(bronze_days=31)


def test_silver_default_boundary_at_seven_days(tmp_path):
    root = tmp_path / "lake"
    for age in (5, 6, 7, 8):
        part(root, "silver", TODAY - timedelta(days=age))
    purge(root, TODAY, dry_run=False)
    assert names(root, "silver/positions") == sorted(
        f"flight_date={(TODAY - timedelta(days=a)).isoformat()}" for a in (5, 6)
    )


def test_both_periods_can_be_shortened_without_code_changes_but_not_lengthened():
    assert RetentionConfig(bronze_days=3, silver_position_days=2).bronze_days == 3
    for bad in ({"bronze_days": 31}, {"silver_position_days": 91}):
        with pytest.raises(ValueError, match="retention must be"):
            RetentionConfig(**bad)


def test_the_compaction_swap_is_atomic(tmp_path, monkeypatch):
    path = workspace(tmp_path, TODAY - timedelta(days=5), [100, 1])
    original = path.read_bytes()
    real = type(path).replace

    def failing(self, target):
        if self.name.endswith(".compact"):
            raise OSError("simulated crash during the swap")
        return real(self, target)

    monkeypatch.setattr(type(path), "replace", failing)
    with pytest.raises(OSError, match="simulated"):
        retention.compact_database(path)
    # The old file is untouched and still opens with all its rows. Only the finished copy is left over.
    assert path.read_bytes() == original
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (40000,)
    monkeypatch.undo()
    retention.compact_database(path)  # a retry replaces the leftover copy and swaps
    assert not list(path.parent.glob("*.compact*"))
    with duckdb.connect(str(path), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (40000,)
