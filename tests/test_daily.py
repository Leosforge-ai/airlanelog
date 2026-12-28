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
    assert summary["peak_rss_mb"] > 0 and "Peak memory of the run so far:" in text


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


def _fake_steps(calls, *, check=None, public=None, access=None, fail=None):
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
        deploy=lambda: (calls.append("deploy"), {"hosts": ["h.airlanelog.pages.dev"], "deployment": "abc12345", "branch": "main"})[1],
        public_check=lambda dep: (calls.append("public_check"), public or {"ok": True, "problems": [], "data": {"start": "2026-12-18", "end": "2026-12-23", "updated_at": "2026-12-25T08:28:22+00:00"}})[1],
        access_check=lambda dep: (calls.append("access_check"), access or [])[1], rollback=lambda dep: (calls.append(f"rollback {dep['deployment']}"), "rolled back")[1],
        keep_good=lambda production=None: calls.append("keep_good"),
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
    assert calls == [f"approve {DAY} TICKET-9", "window", "site_data", "site_check", "purge", "build", "deploy", "public_check", "keep_good", "access_check"]
    assert result["deployed"] is True and result["end"] == DAY.isoformat() and result["steps"][0]["step"] == f"approve {DAY}"
    log = [json.loads(line) for line in (prepared / "daily" / "publish_log.jsonl").read_text().splitlines()]
    assert [e["status"] for e in log if e["step"] == "purge"] == ["start", "ok"]
    assert all(e["peak_rss_mb"] > 0 for e in log), "every publish log line carries the peak memory so far"


@pytest.mark.parametrize("failing", ["window", "site_data", "purge", "build"])
def test_publish_stops_at_the_first_failing_step_and_says_which(prepared, failing):
    calls: list = []
    steps = _fake_steps(calls, fail=failing)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match=rf"stopped at step '{failing}': {failing} broke. Finished before it: approve") as error:
        daily.publish(prepared, [DAY], "T", steps)
    order = ["approve", "window", "site_data", "site_check", "purge", "build", "deploy"]
    assert calls == order[: order.index(failing) + 1], "nothing after the failing step ran"
    assert error.value.step == failing


def test_a_site_check_with_problems_stops_before_the_purge_and_the_deploy(prepared):
    calls: list = []
    steps = _fake_steps(calls, check=["identifier key /callsign"])
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match="site_check.*1 problems"):
        daily.publish(prepared, [DAY], "T", steps)
    assert calls == ["approve", "window", "site_data", "site_check"]


def test_a_failed_public_check_rolls_the_deployment_back_and_names_the_problems(prepared):
    calls: list = []
    steps = _fake_steps(calls, public={"ok": False, "problems": ["/data/index.json: HTTP 404, expected 200", "/: sets a cookie"], "data": None})
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match=r"stopped at step 'public_check': the public site failed its check \(/data/index.json: HTTP 404.*sets a cookie\); rolled back") as error:
        daily.publish(prepared, [DAY], "T", steps)
    assert calls[-2:] == ["public_check", "rollback abc12345"] and "keep_good" not in calls and "access_check" not in calls and error.value.step == "public_check"


def test_a_private_address_that_is_no_longer_behind_access_is_a_warning_not_a_rollback(prepared):
    calls: list = []
    steps = _fake_steps(calls, access=["airlanelog.pages.dev/ no longer asks for a sign-in (HTTP 200); it was meant to stay behind Cloudflare Access"])
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    result = daily.publish(prepared, [DAY], "T", steps)
    assert result["deployed"] is True and result["access_warnings"] and "rollback" not in " ".join(calls) and calls[-2:] == ["keep_good", "access_check"]
    assert "no longer asks for a sign-in" in result["steps"][-1]["warning"]
    log = [json.loads(line) for line in (prepared / "daily" / "publish_log.jsonl").read_text().splitlines()]
    assert [e["status"] for e in log if e["step"] == "access_check"][-1] == "warning"
    assert result["data"]["end"] == "2026-12-23" and result["data"]["updated_at"], "the report says which data date went live"


def test_a_stale_header_warning_of_the_public_check_never_rolls_back_and_the_build_is_kept(prepared):
    calls: list = []
    warn = ["/favicon.svg: served from the edge cache with old headers (header referrer-policy differs from site/public/_headers); a fresh request gets the right ones, so only the cache is behind"]
    steps = _fake_steps(calls, public={"ok": True, "problems": [], "warnings": warn, "data": {"start": "2026-12-19", "end": "2026-12-25", "updated_at": "x"}})
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    result = daily.publish(prepared, [DAY], "T", steps)
    assert result["deployed"] is True and result["check_warnings"] == warn and result["kept_build_updated"] is True
    assert "rollback" not in " ".join(calls) and calls[-3:] == ["public_check", "keep_good", "access_check"]
    public = next(x for x in result["steps"] if x["step"] == "public_check")
    assert "edge cache" in public["warning"]
    log = [json.loads(line) for line in (prepared / "daily" / "publish_log.jsonl").read_text().splitlines()]
    assert [e["status"] for e in log if e["step"] == "public_check"][-2:] == ["warning", "ok"] or any(e["step"] == "public_check" and e["status"] == "warning" for e in log)


def test_a_failure_to_keep_the_build_is_loud_but_does_not_undo_a_deploy_that_passed(prepared):
    calls: list = []
    steps = _fake_steps(calls)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))

    def broken(production=None):
        raise SafeError("no space left")

    steps.keep_good = broken
    result = daily.publish(prepared, [DAY], "T", steps)
    assert result["deployed"] is True and result["kept_build_updated"] is False and "rollback" not in " ".join(calls) and calls[-1] == "access_check"
    kept = next(x for x in result["steps"] if x["step"] == "keep_good")
    assert kept["status"] == "failed" and "the kept build was NOT updated (no space left)" in kept["warning"]
    log = [json.loads(line) for line in (prepared / "daily" / "publish_log.jsonl").read_text().splitlines()]
    assert any(e["step"] == "keep_good" and e["status"] == "failed" for e in log)


def test_a_real_failure_of_the_public_check_still_rolls_back_and_keeps_nothing(prepared):
    calls: list = []
    steps = _fake_steps(calls, public={"ok": False, "problems": ["/favicon.svg: header referrer-policy differs from site/public/_headers"], "warnings": [], "data": None})
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    with pytest.raises(SafeError, match="public_check"):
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
                        deploy=lambda: {"hosts": ["h"], "deployment": "d", "branch": "main"},
                        public_check=lambda d: {"ok": True, "problems": [], "data": None}, access_check=lambda d: [], rollback=lambda d: "")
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


class Wrangler:
    """A stand-in for wrangler and Cloudflare that answers like the real ones (seen in review): the deployment list is a table, newest first, delete without a
    terminal answers "no" by itself and exits 0, and a real deletion prints "Successfully deleted deployment <id>". The failed deployment is the newest on main,
    ``cafe0001`` is the production it replaced and ``0ddba115`` one before. A deploy adds a new deployment on top. Every command is recorded."""

    def __init__(self, rows=None, delete_says=None, still_listed=False, list_code=0, deploy_code=0, deploy_hash="0a1b2c3d", racing=None):
        self.commands, self.still_listed, self.list_code, self.deploy_code, self.deploy_hash, self.racing = [], still_listed, list_code, deploy_code, deploy_hash, racing
        self.rows = rows if rows is not None else [("deadbeef", "Production", "main"), ("cafe0001", "Production", "main"), ("0ddba115", "Production", "main")]
        self.delete_says = delete_says

    def table(self):
        lines = ["┌──┬──┐", "│ Id │ Environment │ Branch │ Source │ Deployment │ Status │ Build │"]
        for h, env, branch in self.rows:
            lines.append(f"│ {h}-1111-4222-8333-444455556666 │ {env} │ {branch} │ abc1234 │ https://{h}.airlanelog.pages.dev │ just now │ https://dash.example/{h} │")
        return "\n".join(lines)

    def __call__(self, cmd, check, cwd, capture_output, text, timeout, env=None):
        self.commands.append(cmd)
        kind = cmd[4] if cmd[3] == "pages" and cmd[4] == "deploy" else cmd[5]
        if kind == "deploy":
            if self.deploy_code == 0:
                self.rows.insert(0, (self.deploy_hash, "Production", "main"))
                if self.racing:
                    self.rows.insert(0, (self.racing, "Production", "main"))
            out = f"✨ Deployment complete! Take a peek over at https://{self.deploy_hash}.airlanelog.pages.dev"
            return subprocess.CompletedProcess(cmd, self.deploy_code, out, "")
        if kind == "list":
            return subprocess.CompletedProcess(cmd, self.list_code, self.table() if self.list_code == 0 else "boom", "")
        target = cmd[-2] if cmd[-1] == "--force" else cmd[-1]
        said = self.delete_says if self.delete_says is not None else (f"Deleting deployment {target}...\nSuccessfully deleted deployment {target}" if "--force" in cmd else "Using fallback value in non-interactive context: no")
        if "--force" in cmd and not self.still_listed:
            self.rows = [r for r in self.rows if r[0] != target]
        return subprocess.CompletedProcess(cmd, 0, said, "")

    def kinds(self):
        return [c[4] if c[4] == "deploy" else c[5] for c in self.commands]


@pytest.fixture
def rollback_env(tmp_path, monkeypatch):
    """The steps against the stand-in. The kept build lives with the data (tmp_path/lake/deploy), not in the checkout."""
    repo = tmp_path / "repo"
    (repo / "site" / "dist").mkdir(parents=True)
    (repo / "site" / "dist" / "index.html").write_text("new")

    def make(wrangler, keep="cafe0001"):
        monkeypatch.setattr(daily.subprocess, "run", wrangler)
        steps = daily.real_steps(root=tmp_path / "lake", repo=repo, airports=tmp_path, desnz=tmp_path, airlines=tmp_path, routes=None, load_priors=tmp_path)
        if keep:
            steps.keep_good({"deployment": keep})
        return steps, tmp_path / "lake" / "deploy"

    return make


FAILED = {"deployment": "deadbeef", "branch": "main"}


def test_the_kept_build_is_stored_with_the_data_with_its_deployment_and_replaces_anything_that_was_there(rollback_env, tmp_path):
    steps, deploy = rollback_env(Wrangler(), keep="cafe0001")
    assert (deploy / "last-good" / "index.html").read_text() == "new"
    marker = json.loads((deploy / "last-good.json").read_text())
    assert marker["deployment"] == "cafe0001" and marker["kept_at"].startswith("20") and set(marker) == {"deployment", "kept_at", "previous"}
    (tmp_path / "repo" / "site" / "dist" / "index.html").write_text("newer")
    steps.keep_good({"deployment": "0a1b2c3d", "previous": "cafe0001"})
    assert (deploy / "last-good" / "index.html").read_text() == "newer" and json.loads((deploy / "last-good.json").read_text())["deployment"] == "0a1b2c3d"
    # a link where the directory should be (a checkout that borrowed the folder), or a plain file: replaced, never an error
    import shutil
    shutil.rmtree(deploy / "last-good")
    (tmp_path / "elsewhere").mkdir()
    (deploy / "last-good").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    steps.keep_good({"deployment": "0b1b2b3b"})
    assert (deploy / "last-good").is_dir() and not (deploy / "last-good").is_symlink() and (deploy / "last-good" / "index.html").read_text() == "newer" and not list((tmp_path / "elsewhere").iterdir())
    shutil.rmtree(deploy / "last-good")
    (deploy / "last-good").write_text("a file")
    steps.keep_good({"deployment": "0c1c2c3c"})
    assert (deploy / "last-good" / "index.html").is_file() and not (deploy / "last-good.tmp").exists()
    with pytest.raises(SafeError, match="deployment id is unknown"):
        steps.keep_good({"deployment": None})
    with pytest.raises(SafeError, match="has no index.html"):
        (tmp_path / "repo" / "site" / "dist" / "index.html").unlink()
        steps.keep_good({"deployment": "0d1d2d3d"})


def test_the_real_rollback_goes_back_to_the_kept_build_when_it_is_the_production_it_replaced_checks_the_list_then_deletes_with_force(rollback_env):
    wrangler = Wrangler()
    steps, deploy = rollback_env(wrangler, keep="cafe0001")
    text = steps.rollback(FAILED)
    assert wrangler.kinds() == ["list", "deploy", "list", "delete", "list"]
    assert wrangler.commands[1][4:] == ["deploy", str(deploy / "last-good"), "--project-name", "airlanelog", "--branch", "main"]
    assert wrangler.commands[3][-2:] == ["deadbeef", "--force"]
    assert text == "the last good build (cafe0001) is active again on main as 0a1b2c3d; the failed deployment deadbeef was deleted"


def test_a_kept_build_that_is_older_than_the_production_it_would_replace_is_never_redeployed(rollback_env):
    wrangler = Wrangler()
    steps, _ = rollback_env(wrangler, keep="0ddba115")  # two releases old, as on 25 December: it predates the contact form
    text = steps.rollback(FAILED)
    assert wrangler.kinds() == ["list"], "only the list was read: no redeploy, no delete"
    assert "is older than the production deployment this one replaced (cafe0001)" in text and "was NOT redeployed and nothing was deleted" in text
    assert "Rollback to this deployment" in text and "cafe0001" in text.split("Roll back to")[1]


@pytest.mark.parametrize("case", ["no marker", "marker names a deployment that is not listed", "the list fails", "the list is garbage", "the failed one is the oldest", "the failed one is not listed", "the failed one is on another branch"])
def test_nothing_is_redeployed_or_deleted_when_the_kept_build_or_the_list_cannot_be_placed(rollback_env, case):
    wrangler = Wrangler()
    keep = "cafe0001"
    if case == "marker names a deployment that is not listed":
        keep = "11111111"
    elif case == "the list fails":
        wrangler.list_code = 1
    elif case == "the list is garbage":
        wrangler.table = lambda: "no table here\n│ x │ y │"
    elif case == "the failed one is the oldest":
        wrangler.rows = [("cafe0001", "Production", "main"), ("deadbeef", "Production", "main")]
    elif case == "the failed one is not listed":
        wrangler.rows = [("cafe0001", "Production", "main"), ("0ddba115", "Production", "main")]
    elif case == "the failed one is on another branch":
        wrangler.rows = [("cafe0001", "Production", "main"), ("deadbeef", "Preview", "wall-check"), ("0ddba115", "Production", "main")]
    steps, deploy = rollback_env(wrangler, keep=keep)
    if case == "no marker":
        (deploy / "last-good.json").unlink()
    text = steps.rollback(FAILED)
    assert "deploy" not in wrangler.kinds() and "delete" not in wrangler.kinds(), (case, wrangler.kinds(), text)
    assert "NOW" in text, text


def test_a_newer_deployment_on_top_of_the_failed_one_means_nothing_is_redeployed(rollback_env):
    """Review: with rows newer, failed, kept the older kept build would have been put over the newer live deployment."""
    wrangler = Wrangler(rows=[("99999999", "Production", "main"), ("deadbeef", "Production", "main"), ("cafe0001", "Production", "main")])
    steps, _ = rollback_env(wrangler, keep="cafe0001")
    text = steps.rollback(FAILED)
    assert wrangler.kinds() == ["list"] and "as the newest on main" in text and "a newer deployment may be live" in text and "NOW" in text


def test_a_half_replaced_kept_build_never_looks_valid(rollback_env, tmp_path, monkeypatch):
    """Review: the marker is removed first, so a copy or replacement that fails leaves no marker that vouches for a broken directory."""
    steps, deploy = rollback_env(Wrangler(), keep="cafe0001")
    assert (deploy / "last-good.json").is_file()
    import shutil

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", boom)
    with pytest.raises(OSError, match="disk full"):
        steps.keep_good({"deployment": "0a1b2c3d"})
    assert not (deploy / "last-good.json").exists(), "the old marker no longer vouches for anything"
    wrangler = Wrangler()
    monkeypatch.setattr(daily.subprocess, "run", wrangler)
    assert "kept build" in steps.rollback(FAILED) or "NOW" in steps.rollback(FAILED)
    assert "deploy" not in wrangler.kinds() and "delete" not in wrangler.kinds()


def test_without_a_kept_build_nothing_is_touched_because_the_failed_one_may_be_live(rollback_env):
    wrangler = Wrangler()
    steps, _ = rollback_env(wrangler, keep=None)
    assert "roll back deployment deadbeef in the Cloudflare Pages dashboard NOW" in steps.rollback(FAILED) and wrangler.commands == []


def test_the_kept_builds_own_deployment_is_never_touched(rollback_env):
    wrangler = Wrangler()
    steps, _ = rollback_env(wrangler, keep="deadbeef")
    assert "kept good build and was not touched" in steps.rollback(FAILED) and wrangler.commands == []


@pytest.mark.parametrize("case", ["another deployment is newest after the redeploy", "the redeploy is the failed one"])
def test_nothing_is_deleted_when_the_newest_check_after_the_redeploy_fails(rollback_env, case):
    wrangler = Wrangler(racing="99999999") if case.startswith("another") else Wrangler(deploy_hash="deadbeef")
    steps, _ = rollback_env(wrangler)
    text = steps.rollback(FAILED)
    assert "delete" not in wrangler.kinds() and "was not deleted" in text, text


def test_a_misreported_deletion_is_impossible(rollback_env):
    # wrangler's silent "no": exit 0, no success message
    steps, _ = rollback_env(Wrangler(delete_says="Using fallback value in non-interactive context: no"))
    text = steps.rollback(FAILED)
    assert "deleting the failed deployment deadbeef failed" in text and "was deleted" not in text
    # a success message about another deployment
    steps, _ = rollback_env(Wrangler(delete_says="Successfully deleted deployment cafe0001"))
    assert "was deleted" not in steps.rollback(FAILED)
    # Cloudflare says it is deleted but the list still shows it
    steps, _ = rollback_env(Wrangler(still_listed=True))
    text = steps.rollback(FAILED)
    assert "the list does not confirm it" in text and "was deleted" not in text
    # a failed redeploy deletes nothing and says so
    wrangler = Wrangler(deploy_code=1)
    steps, _ = rollback_env(wrangler)
    assert "redeploying the last good build to main failed" in steps.rollback(FAILED) and wrangler.kinds() == ["list", "deploy"]


def test_publish_hands_the_production_deployment_to_keep_good(prepared):
    seen: list = []
    calls: list = []
    steps = _fake_steps(calls)
    steps.approve = lambda r, d, ref: (calls.append("approve"), release_dir(r, d, "approved"))
    steps.keep_good = lambda production=None: seen.append(production)
    daily.publish(prepared, [DAY], "T", steps)
    assert seen == [{"hosts": ["h.airlanelog.pages.dev"], "deployment": "abc12345", "branch": "main"}]

def test_the_real_deploy_step_does_not_run_the_public_check_itself_so_a_failed_check_can_roll_back(tmp_path, monkeypatch):
    """Review: scripts/site_deploy.sh runs check-public under set -e; called from the deploy step, a failing check made the deploy step fail, publish stopped
    there and the rollback of the public_check step never ran. The deploy step calls wrangler itself and leaves the checks to the next steps."""
    commands: list = []

    def fake_run(cmd, check, cwd, capture_output, text, timeout, env=None):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "✨ Deployment complete! Take a peek over at https://0a1b2c3d.airlanelog.pages.dev", "")

    monkeypatch.setattr(daily.subprocess, "run", fake_run)
    steps = daily.real_steps(root=tmp_path / "lake", repo=tmp_path, airports=tmp_path, desnz=tmp_path, airlines=tmp_path, routes=None, load_priors=tmp_path)
    assert steps.deploy() == {"deployment": "0a1b2c3d", "branch": "main", "previous": None, "hosts": ["0a1b2c3d.airlanelog.pages.dev"]}
    assert commands[-1] == ["npx", "--yes", "wrangler@4", "pages", "deploy", "site/dist", "--project-name", "airlanelog", "--branch", "main"]
    assert not any("site_deploy.sh" in " ".join(c) or "check-public" in " ".join(c) for c in commands)


def test_publish_on_the_command_line_prints_the_warnings_and_a_failed_keep(tmp_path, capsys, monkeypatch):
    from airlanelog import cli

    monkeypatch.setattr(daily, "real_steps", lambda **kw: object())
    monkeypatch.setattr(daily, "publish", lambda *a, **k: {"deployed": True, "kept_build_updated": False, "check_warnings": ["/favicon.svg: served from the edge cache with old headers"],
                                                         "steps": [{"step": "keep_good", "status": "failed", "warning": "the kept build was NOT updated (no space left)"}, {"step": "access_check", "status": "ok"}]})
    assert cli.main(["daily", "publish", "--data-dir", str(tmp_path), "--day", "2026-12-25", "--approval-ref", "T"]) == 0
    err = capsys.readouterr().err
    assert "WARNING public check: /favicon.svg: served from the edge cache" in err and "WARNING keep_good: the kept build was NOT updated (no space left)" in err
