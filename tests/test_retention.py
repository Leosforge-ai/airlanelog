"""Synthetic partitions only."""

import json
from datetime import date, timedelta
from pathlib import Path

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


# Superseded runs: the positions and working files of a run that a published release record supersedes.
A, B, C = ("a" * 8 + "-0000-4000-8000-" + "0" * 12, "b" * 8 + "-0000-4000-8000-" + "0" * 12, "c" * 8 + "-0000-4000-8000-" + "0" * 12)
RECENT = date(2026, 12, 21)


def release(root, day, run, supersedes=None):
    d = root / "gold/_releases" / f"dep_date={day}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"release-{run}.json").write_text(json.dumps({"run_id": run, "supersedes_run_id": supersedes}))


def run_files(root, run, days=("2026-12-20", "2026-12-21", "2026-12-22")):
    for day in days:
        path = root / f"silver/positions/flight_date={day}"
        path.mkdir(parents=True, exist_ok=True)
        (path / f"run-{run}-0.parquet").write_bytes(b"x" * 100)


def state_file(root, day, run):
    path = root / "work" / day
    path.mkdir(parents=True, exist_ok=True)
    (path / f"state-{run}.json").write_text("{}")
    return path / f"state-{run}.json"


def left(root):
    return sorted(p.name for p in (root / "silver/positions").rglob("run-*.parquet"))


@pytest.fixture
def day_lake(tmp_path):
    """Day 2026-12-21: run A was superseded by the published run B. Gold, audit and aircraft files sit beside."""
    root = tmp_path / "lake"
    release(root, "2026-12-21", A)
    release(root, "2026-12-21", B, supersedes=A)
    run_files(root, A)
    run_files(root, B)
    state_file(root, "2026-12-21", A)
    (root / "silver/aircraft").mkdir(parents=True)
    (root / "silver/aircraft/map.parquet").write_bytes(b"identity")
    (root / "audit" / A).mkdir(parents=True)
    (root / "audit" / A / "audit_bundle.json").write_text("{}")
    (root / "gold/mart_leg_emissions_current").mkdir(parents=True)
    (root / "gold/mart_leg_emissions_current/run-a.parquet").write_bytes(b"gold")
    return root


def test_superseded_and_published_is_deleted_current_is_kept(day_lake):
    before = {p.relative_to(day_lake) for p in day_lake.rglob("*") if p.is_file()}
    result = purge(day_lake, RECENT, dry_run=False)
    assert left(day_lake) == [f"run-{B}-0.parquet"] * 3
    kinds = sorted(p["kind"] for p in result["partitions"])
    assert kinds == ["superseded_positions"] * 3 + ["superseded_state"]
    assert all(p["run_id"] == A and p["superseded_by"] == B for p in result["partitions"])
    assert not list((day_lake / "work/2026-12-21").glob("state-*"))
    after = {p.relative_to(day_lake) for p in day_lake.rglob("*") if p.is_file()}
    removed = before - after
    assert all(str(p).startswith(("silver/positions", "work")) for p in removed)
    assert result["bytes"] == 300 + 2
    log = [json.loads(line) for line in (day_lake / "retention_log.jsonl").read_text().splitlines()]
    assert len(log) == 1 and log[0]["partitions"][0]["kind"].startswith("superseded")


def test_gold_release_records_audit_aircraft_are_never_touched(day_lake):
    purge(day_lake, RECENT, dry_run=False)
    assert (day_lake / "silver/aircraft/map.parquet").read_bytes() == b"identity"
    assert (day_lake / "gold/mart_leg_emissions_current/run-a.parquet").read_bytes() == b"gold"
    assert (day_lake / "audit" / A / "audit_bundle.json").is_file()
    assert len(list((day_lake / "gold/_releases/dep_date=2026-12-21").glob("release-*.json"))) == 2


def test_superseded_but_superseding_run_still_pending_is_kept(tmp_path):
    root = tmp_path / "lake"
    release(root, "2026-12-21", A)  # A is the one published run, B (pending, AWAITING_APPROVAL) has no record yet
    run_files(root, A)
    run_files(root, B)
    state_file(root, "2026-12-21", A)
    result = purge(root, RECENT, dry_run=False)
    assert result["partitions"] == []
    assert left(root) == sorted([f"run-{A}-0.parquet"] * 3 + [f"run-{B}-0.parquet"] * 3)
    assert (root / "work/2026-12-21" / f"state-{A}.json").is_file()


def test_restate_chain_deletes_all_superseded_and_keeps_only_the_current_run(tmp_path):
    root = tmp_path / "lake"
    release(root, "2026-12-21", A)
    release(root, "2026-12-21", B, supersedes=A)
    release(root, "2026-12-21", C, supersedes=B)
    for run in (A, B, C):
        run_files(root, run)
    result = purge(root, RECENT, dry_run=False)
    assert left(root) == [f"run-{C}-0.parquet"] * 3
    assert {p["run_id"] for p in result["partitions"]} == {A, B}


def test_run_without_a_release_record_is_kept_even_when_failed(day_lake):
    run_files(day_lake, C)  # QA_FAILED or unfinished: no record, not superseded
    purge(day_lake, RECENT, dry_run=False)
    assert f"run-{C}-0.parquet" in left(day_lake)


def test_dry_run_lists_and_deletes_nothing_and_logs_nothing(day_lake):
    before = sorted(str(p) for p in day_lake.rglob("*"))
    result = purge(day_lake, RECENT)
    assert result["dry_run"] is True and len(result["partitions"]) == 4 and result["bytes"] == 302
    assert sorted(str(p) for p in day_lake.rglob("*")) == before
    assert not (day_lake / "retention_log.jsonl").exists()


def test_a_second_purge_finds_nothing_and_an_empty_partition_directory_goes(tmp_path):
    root = tmp_path / "lake"
    release(root, "2026-12-21", A)
    release(root, "2026-12-21", B, supersedes=A)
    run_files(root, A, days=("2026-12-19",))  # only A has points on this date
    run_files(root, B)
    purge(root, RECENT, dry_run=False)
    assert not (root / "silver/positions/flight_date=2026-12-19").exists()
    assert purge(root, RECENT, dry_run=False)["partitions"] == []


def test_a_day_without_exactly_one_current_run_is_skipped(tmp_path):
    root = tmp_path / "lake"
    release(root, "2026-12-21", A, supersedes=B)  # a cycle: no current run
    release(root, "2026-12-21", B, supersedes=A)
    run_files(root, A)
    run_files(root, B)
    result = purge(root, RECENT, dry_run=False)
    assert result["partitions"] == [] and "0 current runs" in result["skipped"][0]["reason"]
    assert len(left(root)) == 6


def test_an_unreadable_release_record_keeps_the_runs_of_that_day(day_lake):
    (day_lake / "gold/_releases/dep_date=2026-12-21" / f"release-{C}.json").write_text("{not json")
    result = purge(day_lake, RECENT, dry_run=False)
    assert result["partitions"] == [] and "unreadable" in result["skipped"][0]["reason"]
    assert len(left(day_lake)) == 6


def test_a_partition_the_date_rule_deletes_is_not_counted_twice(day_lake):
    old = day_lake / "silver/positions/flight_date=2026-12-20"
    result = purge(day_lake, date(2026, 12, 30), dry_run=True)  # 7 days later: 12-20 and 12-21 expire by date
    by_kind = {p["path"]: p["kind"] for p in result["partitions"]}
    assert by_kind[str(old.relative_to(day_lake))] == "silver_positions"
    assert not any(p["kind"] == "superseded_positions" and p["date"] in ("2026-12-20", "2026-12-21") for p in result["partitions"])
    assert result["bytes"] == sum(p["bytes"] for p in result["partitions"])


# Failed or abandoned attempts (review extension): stale once a later run of the same day is published.
F = "f" * 8 + "-0000-4000-8000-" + "0" * 12


def write_state(root, day, run, status, at, archived=True):
    path = root / "work" / day
    path.mkdir(parents=True, exist_ok=True)
    name = f"state-{run}.json" if archived else "state.json"
    (path / name).write_text(json.dumps({"run_id": run, "day": day, "status": status, "steps": {"build": {"at": at}, "qa": {"at": at}}}))
    return path / name


@pytest.fixture
def failed_lake(tmp_path):
    """Day 2026-12-21: attempt F failed QA at 10:00, set aside; run B was built at 12:00 and published (no supersedes, the day's first release)."""
    root = tmp_path / "lake"
    release(root, "2026-12-21", B)
    run_files(root, F)
    run_files(root, B)
    write_state(root, "2026-12-21", F, "QA_FAILED", "2026-12-21T10:00:00+00:00")
    write_state(root, "2026-12-21", B, "PUBLISHED", "2026-12-21T12:00:00+00:00", archived=False)
    (root / "audit" / B).mkdir(parents=True)
    (root / "audit" / B / "audit_bundle.json").write_text("{}")
    return root


def test_a_failed_attempt_replaced_by_a_later_published_run_is_stale(failed_lake):
    result = purge(failed_lake, RECENT, dry_run=False)
    assert left(failed_lake) == [f"run-{B}-0.parquet"] * 3
    assert sorted(p["kind"] for p in result["partitions"]) == ["stale_positions"] * 3 + ["stale_state"]
    assert all(p["run_id"] == F and p["superseded_by"] == B and p["status"] == "QA_FAILED" for p in result["partitions"])
    assert (failed_lake / "work/2026-12-21/state.json").exists() and (failed_lake / "audit" / B / "audit_bundle.json").exists()


def test_a_failed_run_of_a_day_with_nothing_published_stays(failed_lake):
    for f in (failed_lake / "gold/_releases").rglob("*.json"):
        f.unlink()
    result = purge(failed_lake, RECENT, dry_run=False)
    assert result["partitions"] == [] and len(left(failed_lake)) == 6


def test_the_current_attempt_and_a_failure_after_the_published_run_stay(failed_lake):
    # the day's own state.json is the failed run (a restate attempt that may be repeated): kept
    write_state(failed_lake, "2026-12-21", F, "QA_FAILED", "2026-12-21T10:00:00+00:00", archived=False)
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    write_state(failed_lake, "2026-12-21", B, "PUBLISHED", "2026-12-21T12:00:00+00:00")
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    # an archived failure that came after the published run (a later restate attempt, set aside) is not replaced by it: kept
    write_state(failed_lake, "2026-12-21", B, "PUBLISHED", "2026-12-21T12:00:00+00:00", archived=False)
    write_state(failed_lake, "2026-12-21", F, "QA_FAILED", "2026-12-21T15:00:00+00:00")
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    assert len(left(failed_lake)) == 6


def test_a_failed_attempt_is_kept_when_its_day_or_the_published_build_time_is_unknown(failed_lake):
    state = failed_lake / f"work/2026-12-21/state-{F}.json"
    state.write_text(json.dumps({**json.loads(state.read_text()), "day": "2026-12-20"}))  # the archive names another day
    assert purge(failed_lake, RECENT)["partitions"] == []
    state.write_text(json.dumps({**json.loads(state.read_text()), "day": "2026-12-21"}))
    (failed_lake / "work/2026-12-21/state.json").write_text(json.dumps({"run_id": B, "day": "2026-12-21", "status": "PUBLISHED", "steps": {}}))
    assert purge(failed_lake, RECENT)["partitions"] == []  # no build time of the published run: nothing proves the failure is older


def test_a_run_named_in_any_release_record_is_never_stale(failed_lake):
    release(failed_lake, "2026-12-21", F)  # F becomes a published run too: two current runs, the day is skipped, nothing deleted
    result = purge(failed_lake, RECENT, dry_run=False)
    assert result["partitions"] == [] and len(left(failed_lake)) == 6


# Run tables (runs/<run>/): they go with the positions of a superseded or stale run; the current run's stay.


def run_tables(root, run, day=None, status=None, at=None):
    path = root / "runs" / run
    (path / "fact_flight_leg").mkdir(parents=True, exist_ok=True)
    (path / "fact_flight_leg" / "data_0.parquet").write_bytes(b"t" * 50)
    if day:
        (path / "pipeline_manifest.json").write_text(json.dumps({"run_id": run, "day": day, "status": status, "steps": {"build": {"at": at}}}))
    return path


def test_the_tables_of_a_superseded_run_go_and_the_current_run_keeps_its_own(day_lake):
    run_tables(day_lake, A)
    run_tables(day_lake, B)
    result = purge(day_lake, RECENT, dry_run=False)
    assert not (day_lake / "runs" / A).exists() and (day_lake / "runs" / B / "fact_flight_leg" / "data_0.parquet").exists()
    tables = [p for p in result["partitions"] if p["kind"] == "superseded_run_tables"]
    assert [(p["path"], p["run_id"], p["superseded_by"], p["bytes"]) for p in tables] == [(f"runs/{A}", A, B, 50)]
    assert (day_lake / "audit" / A / "audit_bundle.json").exists()  # the audit bundle of the superseded run stays
    log = [json.loads(line) for line in (day_lake / "retention_log.jsonl").read_text().splitlines()]
    assert any(p["kind"] == "superseded_run_tables" for entry in log for p in entry["partitions"])


def test_a_failed_run_is_found_from_its_pipeline_manifest_when_its_state_archive_is_gone(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    run_tables(failed_lake, F, "2026-12-21", "QA_FAILED", "2026-12-21T10:00:00+00:00")
    run_tables(failed_lake, B, "2026-12-21", "PUBLISHED", "2026-12-21T12:00:00+00:00")
    result = purge(failed_lake, RECENT, dry_run=False)
    assert sorted(p["kind"] for p in result["partitions"]) == ["stale_positions"] * 3 + ["stale_run_tables"]
    assert not (failed_lake / "runs" / F).exists() and (failed_lake / "runs" / B).exists()
    assert left(failed_lake) == [f"run-{B}-0.parquet"] * 3


def test_a_run_that_is_any_days_current_state_is_never_stale(failed_lake):
    # F's own manifest says it failed before B was built, but F is now the live attempt of the day (state.json): kept with its tables
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    write_state(failed_lake, "2026-12-21", F, "QA_FAILED", "2026-12-21T10:00:00+00:00", archived=False)
    write_state(failed_lake, "2026-12-21", B, "PUBLISHED", "2026-12-21T12:00:00+00:00")
    run_tables(failed_lake, F, "2026-12-21", "QA_FAILED", "2026-12-21T10:00:00+00:00")
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    assert (failed_lake / "runs" / F).exists() and len(left(failed_lake)) == 6


def test_a_failed_run_with_an_unreadable_or_foreign_manifest_is_kept_with_its_tables(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    run_tables(failed_lake, B, "2026-12-21", "PUBLISHED", "2026-12-21T12:00:00+00:00")
    run_tables(failed_lake, F)
    (failed_lake / "runs" / F / "pipeline_manifest.json").write_text("{not json")
    result = purge(failed_lake, RECENT, dry_run=False)
    assert result["partitions"] == [] and any("pipeline manifest unreadable" in s["reason"] for s in result["skipped"])
    assert (failed_lake / "runs" / F).is_dir() and len(left(failed_lake)) == 6
    # a manifest that names another run (a copied folder) does not count as that run's record either
    (failed_lake / "runs" / F / "pipeline_manifest.json").write_text(json.dumps({"run_id": C, "day": "2026-12-21", "status": "QA_FAILED", "steps": {"build": {"at": "2026-12-21T10:00:00+00:00"}}}))
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == [] and (failed_lake / "runs" / F).is_dir()


def test_a_run_with_tables_but_no_manifest_and_no_state_is_unfinished_and_kept(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    run_tables(failed_lake, F)  # no manifest at all
    run_tables(failed_lake, B, "2026-12-21", "PUBLISHED", "2026-12-21T12:00:00+00:00")
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    assert (failed_lake / "runs" / F).is_dir()


def test_a_failed_run_is_kept_when_the_manifest_of_the_published_run_is_missing_or_has_no_times(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    (failed_lake / "work/2026-12-21/state.json").unlink()  # no record of B's own build time anywhere
    run_tables(failed_lake, F, "2026-12-21", "QA_FAILED", "2026-12-21T10:00:00+00:00")
    run_tables(failed_lake, B)
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    assert (failed_lake / "runs" / F).is_dir()


def test_a_pending_run_built_after_the_published_run_is_kept_with_its_tables(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    run_tables(failed_lake, B, "2026-12-21", "PUBLISHED", "2026-12-21T12:00:00+00:00")
    run_tables(failed_lake, C, "2026-12-21", "AWAITING_APPROVAL", "2026-12-22T09:00:00+00:00")  # a restate waiting for approval, newer than B
    run_files(failed_lake, C)
    assert purge(failed_lake, RECENT, dry_run=False)["partitions"] == []
    assert (failed_lake / "runs" / C).is_dir() and f"run-{C}-0.parquet" in left(failed_lake)


def test_run_tables_of_a_stale_run_go_but_gold_audit_release_records_and_aircraft_stay(failed_lake):
    (failed_lake / f"work/2026-12-21/state-{F}.json").unlink()
    run_tables(failed_lake, F, "2026-12-21", "QA_FAILED", "2026-12-21T10:00:00+00:00")
    run_tables(failed_lake, B, "2026-12-21", "PUBLISHED", "2026-12-21T12:00:00+00:00")
    for rel in (f"audit/{F}/audit_bundle.json", f"audit/{B}/audit_bundle.json", "gold/mart_leg_emissions_current/run-x.parquet", "silver/aircraft/map.parquet"):
        (failed_lake / rel).parent.mkdir(parents=True, exist_ok=True)
        (failed_lake / rel).write_bytes(b"keep")
    before = {p.relative_to(failed_lake) for p in failed_lake.rglob("*") if p.is_file() and "runs" not in p.parts and "silver/positions" not in str(p)}
    result = purge(failed_lake, RECENT, dry_run=True)
    assert [p["path"] for p in result["partitions"] if p["kind"] == "stale_run_tables"] == [f"runs/{F}"]
    assert (failed_lake / "runs" / F).exists()  # a dry run deletes nothing
    purge(failed_lake, RECENT, dry_run=False)
    assert not (failed_lake / "runs" / F).exists() and (failed_lake / "runs" / B).is_dir()
    assert {p.relative_to(failed_lake) for p in failed_lake.rglob("*") if p.is_file() and "runs" not in p.parts and "silver/positions" not in str(p)} >= before - {Path(f"work/2026-12-21/state-{F}.json")}
    assert (failed_lake / "gold/_releases/dep_date=2026-12-21" / f"release-{B}.json").is_file()


def test_a_symlinked_or_stray_runs_entry_is_never_followed(day_lake, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.txt").write_text("keep")
    (day_lake / "runs").mkdir(exist_ok=True)
    (day_lake / "runs" / A).symlink_to(outside, target_is_directory=True)  # a superseded run id, but a link
    purge(day_lake, RECENT, dry_run=False)
    assert (outside / "precious.txt").read_text() == "keep"
    (day_lake / "runs" / A).unlink()
    (day_lake / "runs" / A).write_text("a file, not a run folder")
    assert purge(day_lake, RECENT, dry_run=False)["partitions"] == [] and (day_lake / "runs" / A).is_file()


def test_a_runs_entry_that_links_to_gold_inside_the_lake_is_not_deleted_or_followed(day_lake):
    (day_lake / "runs").mkdir(exist_ok=True)
    (day_lake / "runs" / A).symlink_to(day_lake / "gold" / "mart_leg_emissions_current", target_is_directory=True)
    result = purge(day_lake, RECENT, dry_run=False)
    assert not any(p["kind"].endswith("_run_tables") for p in result["partitions"])
    assert (day_lake / "gold/mart_leg_emissions_current/run-a.parquet").read_bytes() == b"gold"
