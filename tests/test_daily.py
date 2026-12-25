# ruff: noqa: F811
"""R5: daily operation on real fixture days (the pipeline runs for real); only the network and the cloud are replaced."""

import json
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from test_pipeline import (  # noqa: F401  (archives is a fixture)
    AIRPORTS,
    DAY,
    DESNZ,
    _priors_file,
    _verified_with_priors,
    archives,
)
from windowfixture import AIRLINES_DAT, AIRPORTS_CSV, D0, build_root

from airlanelog import codeversion, daily, pipeline, routewindow, sitedata
from airlanelog.errors import SafeError

NEXT = DAY + timedelta(days=1)


def prep(tmp_path, archives, *, available=lambda d: True, priors=True, **kw):
    kw.setdefault("day", DAY)
    return daily.prepare(
        tmp_path / "lake", today=DAY + timedelta(days=3), available=available, airports=AIRPORTS, desnz=DESNZ, local_parts=archives, shards=1,
        load_priors=_priors_file(tmp_path) if priors else None, **kw,
    )


def release_dir(root, day: date, run="r"):
    d = Path(root) / "gold" / "_releases" / f"dep_date={day.isoformat()}"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"release-{run}.json").write_text(json.dumps({"run_id": run, "supersedes_run_id": None}))


# --- prepare: the archive ----------------------------------------------------------------------------------------------------------------------


def test_prepare_runs_the_day_to_awaiting_approval_and_writes_the_summary(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    result = prep(tmp_path, archives)
    assert result["code"] == daily.EXIT_OK and [d["status"] for d in result["days"]] == ["AWAITING_APPROVAL"]
    lake = tmp_path / "lake"
    assert not (lake / "gold").exists(), "preparing publishes nothing"
    summary = json.loads((lake / "daily" / DAY.isoformat() / "summary.json").read_text())
    assert summary["status"] == "AWAITING_APPROVAL" and summary["figures"]["legs"] == 2 and summary["would_publish"] is True
    assert summary["figures"]["tonnes_full"] > 0 and summary["figures"]["withheld"] == {"eligible_legs": 2, "withheld_legs": 0}
    assert {r["region"] for r in summary["figures"]["regions"]} >= {"GLOBAL"} and summary["comparison"] == {"previous": None, "median_7d": None}
    assert "No earlier published day to compare with." in summary["flags"]
    assert summary["auto_approval"]["enabled"] is False and summary["auto_approval"]["would_qualify"] is False
    text = (lake / "daily" / DAY.isoformat() / "summary.md").read_text()
    assert "| Flights that would publish | 2 |" in text and "| Region | Flights | Unknown airports | Open |" in text
    assert f"airlanelog daily publish --day {DAY}" in text and "Automatic approval is off" in text


def test_prepare_without_the_next_day_archive_says_so_with_its_own_exit_code_and_runs_nothing(tmp_path, archives):
    ran = []
    result = prep(tmp_path, archives, available=lambda d: d != NEXT, run=lambda *a, **k: ran.append(a))
    assert result["code"] == daily.EXIT_NO_ARCHIVE == 3 and ran == []
    assert result["days"][0]["status"] == "ARCHIVE_NOT_AVAILABLE" and str(NEXT) in result["days"][0]["text"]
    assert not (tmp_path / "lake" / "work").exists() and not (tmp_path / "lake" / "daily").exists()


def test_the_default_day_is_the_newest_day_after_the_newest_published_one_whose_next_day_archive_exists(tmp_path):
    root = tmp_path / "lake"
    today = date(2026, 12, 26)
    release_dir(root, date(2026, 12, 23))
    plan = lambda **kw: daily.plan_days(root, day=None, through=None, start=None, today=today, **kw)
    assert plan(available=lambda d: d <= date(2026, 12, 25)) == ([date(2026, 12, 24)], None), "the 25th would need the archive of the 26th, which is not there"
    assert plan(available=lambda d: d <= date(2026, 12, 26)) == ([date(2026, 12, 25)], None), "the newest day whose next-day archive exists"
    days, refusal = plan(available=lambda d: d <= date(2026, 12, 24))
    assert days == [] and refusal["status"] == "ARCHIVE_NOT_AVAILABLE" and refusal["day"] == "2026-12-24" and "archive of 2026-12-25" in refusal["text"]
    # a gap before the newest published day (the 22nd was never approved) is not picked again
    assert plan(available=lambda d: True)[0] == [date(2026, 12, 25)]
    release_dir(root, date(2026, 12, 25))
    days, refusal = plan(available=lambda d: True)
    assert days == [] and refusal["status"] == "NOTHING_TO_DO"
    assert daily.prepare(root, today=today, available=lambda d: False)["code"] == daily.EXIT_NOTHING_TO_DO == 5


def test_the_backlog_is_prepared_in_order_and_stops_where_an_archive_is_missing(tmp_path):
    root = tmp_path / "lake"
    release_dir(root, date(2026, 12, 23))
    seen = []

    def fake_run(day, root_, **kw):
        seen.append(day)
        return {"status": "QA_FAILED", "run_id": f"{day}-run", "steps": {"qa": {"blocked": "x"}}, "warnings": []}

    # the archive of the 27th is missing: the 26th cannot be prepared, the 24th and 25th can
    result = daily.prepare(root, through=date(2026, 12, 26), today=date(2026, 12, 28), available=lambda d: d <= date(2026, 12, 26), run=fake_run,
                           airports=AIRPORTS, desnz=DESNZ)
    assert seen == [date(2026, 12, 24), date(2026, 12, 25)] and result["code"] == daily.EXIT_QA_FAILED, "a failed day is reported before a missing archive"
    assert [d["status"] for d in result["days"]] == ["QA_FAILED", "QA_FAILED", "ARCHIVE_NOT_AVAILABLE"]
    assert daily.plan_days(root, day=None, through=date(2026, 12, 23), start=None, today=date(2026, 12, 28), available=lambda d: True)[1]["status"] == "NOTHING_TO_DO"


# --- prepare: QA failure and rerun --------------------------------------------------------------------------------------------------------------


def test_a_failed_qa_is_named_in_the_summary_and_is_not_retried(tmp_path, archives, monkeypatch):
    result = prep(tmp_path, archives, priors=False)  # no load priors: gate 3 stops the day
    assert result["code"] == daily.EXIT_QA_FAILED
    lake = tmp_path / "lake"
    summary = json.loads((lake / "daily" / DAY.isoformat() / "summary.json").read_text())
    assert summary["status"] == "QA_FAILED" and summary["would_publish"] is False
    assert [g["name"] for g in summary["failed_gates"] if g["severity"] == "BLOCKING"] == ["MASS_BALANCE_ALLOC"]
    assert "gate 3 MASS_BALANCE_ALLOC" in summary["flags"][0] and "nothing was retried" in summary["flags"][0] and summary["cause"]
    assert [w["code"] for w in summary["warnings"]] == ["NO_LOAD_PRIORS"]
    md = (lake / "daily" / DAY.isoformat() / "summary.md").read_text()
    assert "Quality check failed" in md and "| 3 MASS_BALANCE_ALLOC | BLOCKING |" in md
    # a second prepare, now even with priors on the command line, does not run anything again: the run is what it was
    builds = []
    monkeypatch.setattr(pipeline.legs, "build", lambda *a, **k: builds.append(1))
    again = prep(tmp_path, archives)
    assert builds == [] and again["days"][0]["run_id"] == result["days"][0]["run_id"] and again["code"] == daily.EXIT_QA_FAILED


def test_preparing_a_day_again_after_it_is_prepared_changes_nothing(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    first = prep(tmp_path, archives)
    builds = []
    monkeypatch.setattr(pipeline.legs, "build", lambda *a, **k: builds.append(1))
    second = prep(tmp_path, archives)
    assert builds == [] and second["days"][0]["run_id"] == first["days"][0]["run_id"] and second["days"][0]["status"] == "AWAITING_APPROVAL"


# --- the summary: comparison and words -----------------------------------------------------------------------------------------------------------


def test_the_summary_compares_with_the_previous_day_and_the_7_day_median_and_flags_what_is_unusual(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    root = tmp_path / "lake"
    for i in range(1, 8):  # seven published days before DAY
        release_dir(root, DAY - timedelta(days=i), f"r{i}")
    figures = {"legs": 100, "tonnes_full": 4000.0, "tonnes_partial": 10.0, "not_comparable": 10, "partial_legs": 3, "not_comparable_pct": 10.0}
    monkeypatch.setattr(daily, "published_figures", lambda r, d: {"day": d, **figures})
    monkeypatch.setattr(daily, "_previous_regions", lambda r, d: {"EU": False, "NA": True})
    result = prep(tmp_path, archives)
    summary = json.loads((root / "daily" / DAY.isoformat() / "summary.json").read_text())
    assert result["days"][0]["status"] == "AWAITING_APPROVAL"
    assert summary["comparison"]["previous"]["legs"] == 100 and summary["comparison"]["median_7d"] == {"days": 7, "legs": 100, "tonnes_full": 4000.0, "not_comparable_pct": 10.0}
    flags = " ".join(summary["flags"])
    assert "flights that would publish are 2 against a 7-day median of 100" in flags and "(-98.0%" in flags
    assert "tonnes CO2e of fully observed flights" in flags
    assert "Region EU is now open, it was closed" in flags
    assert summary["auto_approval"]["would_qualify"] is False and any("legs -98.0% from the 7-day median" in r for r in summary["auto_approval"]["reasons"])


def test_auto_approval_is_off_and_a_switched_on_seed_refuses_every_command(tmp_path, monkeypatch):
    cfg = daily.settings()
    assert cfg["auto_approval"]["enabled"] is False
    summary = {"status": "AWAITING_APPROVAL", "gates": [{"name": "UNKNOWN_SENTINEL_SHARE", "severity": "WARNING", "passed": False}], "warnings": [],
               "figures": {"legs": 100, "tonnes_full": 4000.0}, "comparison": {"median_7d": {"days": 7, "legs": 100.0, "tonnes_full": 4000.0}}}
    assert daily.auto_approval_check(summary, cfg) == {"would_qualify": True, "reasons": []}
    assert not daily.auto_approval_check({**summary, "gates": [{"name": "OPENAP_CONVERGENCE", "severity": "WARNING", "passed": False}]}, cfg)["would_qualify"]
    assert not daily.auto_approval_check({**summary, "figures": {"legs": 70, "tonnes_full": 4000.0}}, cfg)["would_qualify"]
    real = daily.tomllib.loads
    monkeypatch.setattr(daily.tomllib, "loads", lambda text: {**real(text), "auto_approval": {**real(text)["auto_approval"], "enabled": True}})
    with pytest.raises(SafeError, match="auto_approval is switched on"):
        daily.settings()
    with pytest.raises(SafeError, match="auto_approval is switched on"):
        daily.prepare(tmp_path, day=DAY, available=lambda d: True)
    with pytest.raises(SafeError, match="auto_approval is switched on"):
        daily.publish(tmp_path, [DAY], "REF", _fake_steps([]))


# --- publish -----------------------------------------------------------------------------------------------------------------------------------


def _fake_steps(calls, *, check=None, preview_walled=True, production_walled=True, final_wall=True, fail=None):
    def rec(name, value=None):
        def fn(*a):
            calls.append(name)
            if fail == name:
                raise SafeError(f"{name} broke")
            return value
        return fn

    return daily.Steps(
        approve=lambda root, d, ref: calls.append(f"approve {d} {ref}"), window=rec("window"), site_data=rec("site_data"),
        site_check=lambda root, end: (calls.append("site_check"), check or [])[1], purge=rec("purge", {"skipped": []}), build=rec("build"),
        deploy_preview=lambda: (calls.append("deploy_preview"), {"walled": preview_walled, "hosts": ["p.airlanelog.pages.dev"], "deployment": "pre12345", "branch": "wall-check"})[1],
        deploy_production=lambda: (calls.append("deploy_production"), {"walled": production_walled, "hosts": ["h.airlanelog.pages.dev"], "deployment": "abc12345"})[1],
        wall_check=lambda hosts: (calls.append(f"wall_check {','.join(hosts)}"), final_wall)[1], rollback=lambda dep: (calls.append(f"rollback {dep['deployment']}"), "rolled back")[1],
        keep_good=lambda: calls.append("keep_good"),
    )


@pytest.fixture
def prepared(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    prep(tmp_path, archives)
    # the published day exists once approved: stand-in for the day's release so that newest_published finds it after the fake approval
    return tmp_path / "lake"


def _approve_for(root):
    def approve(r, d, ref, calls):
        calls.append(f"approve {d} {ref}")
        release_dir(r, d, "approved")
    return approve


def test_publish_runs_the_steps_in_order_with_one_reference_for_all_days(prepared):
    calls: list = []
    steps = _fake_steps(calls)
    steps.approve = lambda r, d, ref: (calls.append(f"approve {d} {ref}"), release_dir(r, d, "approved"))
    result = daily.publish(prepared, [DAY], "TICKET-9", steps)
    assert calls == [f"approve {DAY} TICKET-9", "window", "site_data", "site_check", "purge", "build", "deploy_preview", "deploy_production", "wall_check h.airlanelog.pages.dev", "keep_good"]
    assert result["deployed"] is True and result["end"] == DAY.isoformat() and result["steps"][0]["step"] == f"approve {DAY}"
    log = [json.loads(line) for line in (prepared / "daily" / "publish_log.jsonl").read_text().splitlines()]
    assert [e["status"] for e in log if e["step"] == "purge"] == ["start", "ok"]


@pytest.mark.parametrize("failing", ["window", "site_data", "purge", "build"])
def test_publish_stops_at_the_first_failing_step_and_says_which(prepared, failing):
    calls: list = []
    steps = _fake_steps(calls, fail=failing)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match=rf"stopped at step '{failing}': {failing} broke. Finished before it: approve") as error:
        daily.publish(prepared, [DAY], "T", steps)
    order = ["approve", "window", "site_data", "site_check", "purge", "build", "deploy_preview"]
    assert calls == order[: order.index(failing) + 1], "nothing after the failing step ran"
    assert error.value.step == failing


def test_a_site_check_with_problems_stops_before_the_purge_and_the_deploy(prepared):
    calls: list = []
    steps = _fake_steps(calls, check=["identifier key /callsign"])
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match="site_check.*1 problems"):
        daily.publish(prepared, [DAY], "T", steps)
    assert calls == ["approve", "window", "site_data", "site_check"]


def test_a_preview_that_is_not_behind_the_wall_never_reaches_production(prepared):
    calls: list = []
    steps = _fake_steps(calls, preview_walled=False)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match="preview deployment; production was not touched; rolled back"):
        daily.publish(prepared, [DAY], "T", steps)
    # the preview that is not walled is rolled back (deleted) at once, production is never deployed (review)
    assert "deploy_production" not in calls and calls[-1] == "rollback pre12345" and "keep_good" not in calls


@pytest.mark.parametrize("which", ["production", "final"])
def test_a_failed_wall_check_rolls_the_deployment_back(prepared, which):
    calls: list = []
    steps = _fake_steps(calls, production_walled=which != "production", final_wall=which != "final")
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match="wall check failed.*rolled back"):
        daily.publish(prepared, [DAY], "T", steps)
    assert calls[-1] == "rollback abc12345" and "keep_good" not in calls


def test_publish_without_deploy_stops_after_the_purge(prepared):
    calls: list = []
    steps = _fake_steps(calls)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    assert daily.publish(prepared, [DAY], "T", steps, deploy=False)["deployed"] is False
    assert calls == ["approve", "window", "site_data", "site_check", "purge"]


def test_publish_refuses_before_approving_anything(tmp_path, prepared, monkeypatch):
    calls: list = []
    steps = _fake_steps(calls)
    steps.approve = lambda r, d, ref: calls.append("approve")
    with pytest.raises(SafeError, match="needs --approval-ref"):
        daily.publish(prepared, [DAY], " ", steps)
    with pytest.raises(SafeError, match="was not prepared"):
        daily.publish(prepared, [DAY, DAY + timedelta(days=5)], "T", steps)
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "b" * 40, "dirty": False})
    with pytest.raises(SafeError, match="refusing to approve: .*the run was built at aaaaaaaaaaaa and the checkout is at bbbbbbbbbbbb"):
        daily.publish(prepared, [DAY], "T", steps)
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "a" * 40, "dirty": True})
    with pytest.raises(SafeError, match="the current checkout is dirty"):
        daily.publish(prepared, [DAY], "T", steps)
    assert calls == [], "no day was approved"
    state_file = prepared / "work" / DAY.isoformat() / "state.json"
    state = json.loads(state_file.read_text())
    state["status"] = "QA_FAILED"
    state["steps"]["qa"]["blocked"] = "gate 3"
    state_file.write_text(json.dumps(state))
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "a" * 40, "dirty": False})
    with pytest.raises(SafeError, match="failed its quality check and cannot be approved"):
        daily.publish(prepared, [DAY], "T", steps)


def test_publish_is_safe_to_run_again_with_the_real_approval_and_window(tmp_path, archives, monkeypatch):
    """A real approval of the prepared day and a real window, the rest recorded. Run twice, then after a failure in the middle."""
    _verified_with_priors(monkeypatch)
    prep(tmp_path, archives)
    root = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    calls: list = []

    def approve(r, d, ref):
        calls.append("approve")
        return pipeline.run_day(d, r, airports=AIRPORTS, desnz=DESNZ, local_parts=archives, shards=1, load_priors=priors, approval_ref=ref)

    def window(r, end):
        calls.append("window")
        return routewindow.build(r, end, allow_missing=True, replace_changed=True)

    boom = {"on": True}

    def site_data(r, end):
        calls.append("site_data")
        if boom["on"]:
            raise SafeError("disk full")

    steps = daily.Steps(approve=approve, window=window, site_data=site_data, site_check=lambda r, e: [], purge=lambda r: {"skipped": []}, build=lambda r: None,
                        deploy_preview=lambda: {"walled": True, "hosts": []}, deploy_production=lambda: {"walled": True, "hosts": ["h"], "deployment": "d"},
                        wall_check=lambda h: True, rollback=lambda d: "")
    with pytest.raises(SafeError, match="stopped at step 'site_data': disk full"):
        daily.publish(root, [DAY], "TICKET-1", steps)
    release = json.loads(next((root / "gold/_releases/dep_date=2026-12-18").iterdir()).read_text())
    assert release["approval_ref"] == "TICKET-1" and calls == ["approve", "window", "site_data"]
    window_manifest = json.loads((root / "gold" / routewindow.MART / "end=2026-12-18" / "window=7" / "manifest.json").read_text())
    assert window_manifest["start"] == "2026-12-18" and [m["day"] for m in window_manifest["missing_days"]] == [(DAY - timedelta(days=i)).isoformat() for i in range(6, 0, -1)]
    boom["on"] = False
    calls.clear()
    result = daily.publish(root, [DAY], "TICKET-1", steps)
    assert result["deployed"] is True and calls == ["approve", "window", "site_data"]
    assert len(list((root / "gold/_releases/dep_date=2026-12-18").iterdir())) == 1, "the second run added no second release"
    assert daily.prepare(root, day=DAY, available=lambda d: True)["days"] == [{"day": "2026-12-18", "status": "ALREADY_PUBLISHED"}]


# --- the window over a missing day, and the dates the site shows ---------------------------------------------------------------------------------


def test_a_window_leaves_out_a_day_that_was_never_approved_and_says_why(tmp_path):
    root = build_root(tmp_path, restated_day=None)  # D0 .. D0+3 published
    end = D0 + timedelta(days=5)
    with pytest.raises(SafeError, match="has no approved published run"):
        routewindow.build(root, end, 6)  # the old behaviour stays the default: a gap refuses
    state = lambda d, status, **extra: (root / "work" / d.isoformat()).mkdir(parents=True, exist_ok=True) or (root / "work" / d.isoformat() / "state.json").write_text(json.dumps({"status": status, **extra}))
    state(D0 + timedelta(days=4), "AWAITING_APPROVAL")
    state(D0 + timedelta(days=5), "QA_FAILED", steps={"qa": {"blocked": "gate 3 MASS_BALANCE_ALLOC"}})
    manifest = routewindow.build(root, end, 6, allow_missing=True)
    assert manifest["start"] == D0.isoformat() and [u["day"] for u in manifest["runs"]] == [(D0 + timedelta(days=i)).isoformat() for i in range(4)]
    reasons = {m["day"]: m["reason"] for m in manifest["missing_days"]}
    assert reasons == {(D0 + timedelta(days=4)).isoformat(): "its run passed the checks but has not been approved yet",
                       (D0 + timedelta(days=5)).isoformat(): "its run failed a blocking quality check and was not published: gate 3 MASS_BALANCE_ALLOC"}
    # a day before the first published one: no run at all
    manifest7 = routewindow.build(root, D0 + timedelta(days=3), 7, allow_missing=True)
    assert [m["reason"] for m in manifest7["missing_days"]] == ["not processed (no run yet, or the adsb.lol archive was not available)"] * 3


def test_a_day_built_with_another_method_is_left_out_not_averaged_in(tmp_path):
    root = build_root(tmp_path, restated_day=None)
    other = json.loads((root / "audit" / f"{2:08d}-0000-4000-8000-000000000000" / "audit_bundle.json").read_text())
    other["inputs"]["seed_digests"]["fuel_models.toml"] = "f" * 64
    bundle = root / "audit" / f"{2:08d}-0000-4000-8000-000000000000" / "audit_bundle.json"
    bundle.write_text(json.dumps(other))
    record = next((root / "gold/_releases" / f"dep_date={(D0 + timedelta(days=2)).isoformat()}").iterdir())
    data = json.loads(record.read_text())
    import hashlib
    data["audit_bundle_sha256"] = hashlib.sha256(bundle.read_bytes()).hexdigest()
    record.write_text(json.dumps(data))
    with pytest.raises(SafeError, match="different methods"):
        routewindow.build(root, D0 + timedelta(days=3), 4)
    manifest = routewindow.build(root, D0 + timedelta(days=3), 4, allow_missing=True)
    assert [u["day"] for u in manifest["runs"]] == [(D0 + timedelta(days=i)).isoformat() for i in (0, 1, 3)]
    assert manifest["missing_days"][0]["day"] == (D0 + timedelta(days=2)).isoformat() and "earlier method" in manifest["missing_days"][0]["reason"] and "seed fuel_models.toml" in manifest["missing_days"][0]["reason"]


def test_a_late_approval_replaces_the_window_and_keeps_the_old_one(tmp_path):
    root = build_root(tmp_path, restated_day=None)
    end = D0 + timedelta(days=3)
    first = routewindow.build(root, end, 7, allow_missing=True)
    again = routewindow.build(root, end, 7, allow_missing=True, replace_changed=True)
    assert again == first and not (root / "gold" / routewindow.MART / "_replaced").exists()
    # D0 - 1 is approved late: same end, same length, a different set of days
    import windowfixture
    block = json.loads((root / "static" / f"dt={D0.isoformat()}" / f"run-{0:08d}-0000-4000-8000-000000000000" / "summary.json").read_text())["disclosure"]
    late = D0 - timedelta(days=1)
    windowfixture.publish_run(root, late, "99999999-0000-4000-8000-000000000000", None, windowfixture.day_legs(late, "99999999-0000-4000-8000-000000000000", 0), block)
    with pytest.raises(SafeError, match="exists with a different window"):
        routewindow.build(root, end, 7, allow_missing=True)
    new = routewindow.build(root, end, 7, allow_missing=True, replace_changed=True)
    assert new["start"] == late.isoformat() and new["file_sha256"] != first["file_sha256"]
    kept = list((root / "gold" / routewindow.MART / "_replaced").glob("end=*/window=7-*"))
    assert len(kept) == 1 and (kept[0] / "mart_route_window.parquet").is_file() and kept[0].name.endswith(first["file_sha256"][:8])
    assert sitedata.find_window(root, None, None).parent.name == "window=7"


def test_the_site_data_states_the_date_range_when_it_was_updated_and_the_missing_days(tmp_path):
    root = build_root(tmp_path, restated_day=None)
    (root / "work" / (D0 + timedelta(days=4)).isoformat()).mkdir(parents=True)
    (root / "work" / (D0 + timedelta(days=4)).isoformat() / "state.json").write_text(json.dumps({"status": "AWAITING_APPROVAL"}))
    routewindow.build(root, D0 + timedelta(days=5), 7, allow_missing=True)
    out = tmp_path / "out"
    index = sitedata.export_site_data(root, out, tmp_path / "airports.csv", tmp_path / "airlines.dat", None, 7) if (tmp_path / "airports.csv").write_text(AIRPORTS_CSV) and (tmp_path / "airlines.dat").write_text(AIRLINES_DAT) else None
    meta = json.loads((out / "meta.json").read_text())["window"]
    assert meta["start"] == "2026-12-18" and meta["end"] == "2026-12-23" and meta["days"] == 7
    assert meta["included_days"] == ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"] and meta["updated_at"] == "2026-12-23T08:30:00+00:00"
    assert {m["day"]: m["reason"] for m in meta["missing_days"]}["2026-12-22"] == "its run passed the checks but has not been approved yet"
    assert index["window"] == {"start": "2026-12-18", "end": "2026-12-23", "days": 7, "updated_at": "2026-12-23T08:30:00+00:00"}


def test_the_summary_matches_what_the_approved_day_publishes(tmp_path, archives, monkeypatch):
    """The summary reads the prepared run before approval; after approval the published leg mart must give the same legs, tonnes and comparable counts."""
    _verified_with_priors(monkeypatch)
    prep(tmp_path, archives)
    root = tmp_path / "lake"
    figures = json.loads((root / "daily" / DAY.isoformat() / "summary.json").read_text())["figures"]
    pipeline.run_day(DAY, root, airports=AIRPORTS, desnz=DESNZ, local_parts=archives, shards=1, load_priors=_priors_file(tmp_path), approval_ref="T")
    published = daily.published_figures(root, DAY.isoformat())
    for key in ("legs", "tonnes_full", "tonnes_partial", "not_comparable", "partial_legs"):
        assert published[key] == figures[key], key


def test_the_command_line_exits_with_the_distinct_codes(tmp_path, capsys, monkeypatch):
    from airlanelog import cli

    monkeypatch.setattr(daily, "archive_available", lambda d: False)
    code = cli.main(["daily", "prepare", "--day", "2026-12-18", "--data-dir", str(tmp_path / "lake")])
    err = capsys.readouterr()
    assert code == 3 and json.loads(err.out)["days"][0]["status"] == "ARCHIVE_NOT_AVAILABLE" and not (tmp_path / "lake" / "work").exists()
    assert cli.main(["daily", "prepare", "--through", "2026-12-18", "--data-dir", str(tmp_path / "empty")]) in (3, 5)
    capsys.readouterr()
    assert cli.main(["daily", "publish", "--day", "2026-12-18", "--approval-ref", "T", "--data-dir", str(tmp_path / "lake"), "--no-deploy"]) == 1
    assert "was not prepared" in capsys.readouterr().err


def test_the_real_rollback_redeploys_the_last_good_build_before_deleting_the_failed_deployment(tmp_path, monkeypatch):
    """Cloudflare will not delete the live production deployment, wrangler has no rollback command, and its delete asks for confirmation and answers
    "no" by itself without a terminal while exiting 0 (seen in review). The real rollback makes the kept build active again, checks the list, deletes the
    failed deployment with --force only then, and reads success from Cloudflare's message."""
    repo = tmp_path / "repo"
    (repo / "site" / "dist").mkdir(parents=True)
    (repo / "site" / "dist" / "index.html").write_text("new")
    commands: list = []
    newest = {"id": "0a1b2c3d"}
    answer = {"delete": "Successfully deleted deployment deadbeef"}

    def fake_run(cmd, check, cwd, capture_output, text, timeout, env=None):
        commands.append(cmd)
        if cmd[4] == "deploy":
            out = "✨ Deployment complete! Take a peek over at https://0a1b2c3d.airlanelog.pages.dev"
        elif cmd[5] == "list":
            out = f"│ {newest['id']}-0000 │ Production  │ main   │ abc │\n│ deadbeef-0000 │ Production  │ main   │ abc │"
        else:
            out = answer["delete"]
        return subprocess.CompletedProcess(cmd, 0, out, "")

    monkeypatch.setattr(daily.subprocess, "run", fake_run)
    steps = daily.real_steps(root=tmp_path / "lake", repo=repo, airports=tmp_path, desnz=tmp_path, airlines=tmp_path, routes=None, load_priors=tmp_path)
    # no kept build: nothing is deleted (the failed one may be the live one), the message says to act by hand
    assert "roll back deployment deadbeef in the Cloudflare Pages dashboard NOW" in steps.rollback({"deployment": "deadbeef", "branch": "main"}) and commands == []
    steps.keep_good()
    assert (repo / "site" / "dist-last-good" / "index.html").read_text() == "new"
    text = steps.rollback({"deployment": "deadbeef", "branch": "main"})
    assert commands[0][4:] == ["deploy", str(repo / "site" / "dist-last-good"), "--project-name", "airlanelog", "--branch", "main"]
    assert commands[1][4:6] == ["deployment", "list"] and commands[2][4:6] == ["deployment", "delete"] and commands[2][-2:] == ["deadbeef", "--force"]
    assert text == "the last good build is active again on main as 0a1b2c3d; the failed deployment deadbeef was deleted"
    # wrangler's silent "no": exit 0 without the success message is a failure
    commands.clear()
    answer["delete"] = 'Using fallback value in non-interactive context: no'
    assert "deleting the failed deployment deadbeef failed" in steps.rollback({"deployment": "deadbeef", "branch": "main"})
    # the redeployed build is not the newest on the branch: no --force deletion at all
    commands.clear()
    newest["id"] = "99999999"
    text = steps.rollback({"deployment": "deadbeef", "branch": "main"})
    assert "was not deleted" in text and not any("delete" in c for c in commands)
