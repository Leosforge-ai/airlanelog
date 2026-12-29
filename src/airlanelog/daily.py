"""Daily operation (R5): one command to prepare a day for approval, one to publish it.

``prepare`` runs a day (or several, in order) to AWAITING_APPROVAL with the standard inputs and writes a morning summary (JSON and Markdown) under
``<data dir>/daily/<day>/``. It never approves anything and never retries a failed day with other settings. ``publish`` approves the named prepared days with
one human reference and then runs, in this order and stopping at the first failure: window, site data, site check, purge, site build, production deploy,
public check of airlanelog.leosforge.xyz (rolled back if it fails) and the optional check that the pages.dev addresses still ask for a sign-in (a warning only). Every step can be run again.

Orca wakes the coordinator each morning; nothing here schedules itself. Approval is by a human: ``[auto_approval]`` in seeds/daily.toml is off, and
``auto_approval_check`` only says whether a day would qualify.
"""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from importlib.resources import files
from pathlib import Path

from . import codeversion, pipeline, releases, routewindow
from .db import connect as connect_db
from .db import peak_rss_mb
from .errors import SafeError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_NO_ARCHIVE = 3  # the next-day adsb.lol archive is not there yet
EXIT_QA_FAILED = 4  # a day failed a blocking gate: the summary names it
EXIT_NOTHING_TO_DO = 5  # every day that can be prepared is already published


def settings() -> dict:
    data = tomllib.loads(files("airlanelog").joinpath("seeds", "daily.toml").read_text())
    if data["auto_approval"]["enabled"]:
        raise SafeError("auto_approval is switched on in seeds/daily.toml. Nothing approves a day automatically yet: switch it off, or have the owner review the change that implements it.")
    return data


# --- which days --------------------------------------------------------------------------------------------------------------------------------


def archive_available(day: date, fetch=releases.fetch_json) -> bool:
    """Whether adsb.lol has published the archive of ``day`` (any of the release names). Asks GitHub for the release record only, downloads nothing."""
    try:
        releases.resolve_release(day, fetch)
    except SafeError as error:
        if "no adsb.lol release found" in str(error):
            return False
        raise
    return True


def is_published(root: Path, day: date) -> bool:
    return bool(routewindow._releases(Path(root), day.isoformat()))


def newest_published(root: Path) -> date | None:
    return routewindow.newest_published_day(Path(root))


def plan_days(root: Path, *, day: date | None, through: date | None, start: date | None, today: date, available: Callable[[date], bool], lookback: int = 14) -> tuple[list[date], dict | None]:
    """The days to prepare, oldest first, and a refusal (``{"status": ...}``) when there is nothing to do or an archive is not there yet.

    ``--day D``: that day. ``--through D``: every day without a published run from ``--from`` (default: the day after the newest published day) to D.
    Neither: the newest day after the newest published day whose next-day archive exists.
    """
    root = Path(root)
    if day is not None:
        return [day], None
    if through is not None:
        first = start or ((newest_published(root) or through - timedelta(days=1)) + timedelta(days=1))
        if first > through:
            return [], {"status": "NOTHING_TO_DO", "text": f"every day up to {through} is published or not after the newest published day ({first - timedelta(days=1)})"}
        return [first + timedelta(days=i) for i in range((through - first).days + 1)], None
    pending = None
    newest = newest_published(root)
    for back in range(1, lookback + 1):
        candidate = today - timedelta(days=back)
        # Only days after the newest published day: an older day that was never approved is not picked again every morning, it is a gap the site names.
        if is_published(root, candidate) or (newest is not None and candidate <= newest):
            break
        if available(candidate + timedelta(days=1)):
            return [candidate], None
        pending = candidate  # ends up the oldest day that is due
    if pending is None:
        return [], {"status": "NOTHING_TO_DO", "text": "every recent day that can be prepared is already published"}
    return [], {"status": "ARCHIVE_NOT_AVAILABLE", "day": pending.isoformat(), "text": f"the adsb.lol archive of {pending + timedelta(days=1)} (needed to prepare {pending}) is not published yet"}


# --- summary -----------------------------------------------------------------------------------------------------------------------------------

_TOTALS = """SELECT count(*) AS legs,
    coalesce(sum(wtw_no_rf_kg) FILTER (WHERE fuel_track_coverage = 'FULL_LEG'), 0) / 1000.0 AS tonnes_full,
    coalesce(sum(wtw_no_rf_kg) FILTER (WHERE fuel_track_coverage <> 'FULL_LEG'), 0) / 1000.0 AS tonnes_partial,
    count(*) FILTER (WHERE NOT comparable) AS not_comparable,
    count(*) FILTER (WHERE fuel_track_coverage <> 'FULL_LEG') AS partial_legs
  FROM {src}"""


def _totals(db, src: str, params=()) -> dict:
    legs, full, partial, notc, part = db.execute(_TOTALS.format(src=src), list(params)).fetchone()
    return {"legs": int(legs), "tonnes_full": round(float(full), 1), "tonnes_partial": round(float(partial), 1), "not_comparable": int(notc), "partial_legs": int(part),
            "not_comparable_pct": round(100.0 * notc / legs, 1) if legs else None}


def published_figures(root: Path, day: str) -> dict | None:
    """The same totals for a published day, from its leg mart (the verified Gold file of its current run)."""
    root = Path(root)
    try:
        release = routewindow.current_run(root, day)
        mart = routewindow._verify_release(root, release)[routewindow.LEG_MART]
    except (SafeError, KeyError, OSError):
        return None
    with connect_db(spill=Path(root) / "spill") as db:
        db.execute("CREATE TEMP TABLE m AS SELECT * FROM read_parquet(?)", [str(mart)])
        return {"day": day, **_totals(db, "m")}


def _previous_regions(root: Path, day: str) -> dict[str, bool] | None:
    try:
        release = routewindow.current_run(Path(root), day)
        summary = json.loads((Path(root) / release["static"]["dir"] / "summary.json").read_text())
        return {r["region"]: bool(r["open"]) for r in summary["regions"]}
    except (SafeError, KeyError, OSError, ValueError):
        return None


def _workspace_figures(root: Path, day: date, run_id: str) -> dict:
    """What the prepared run would publish, from its workspace: only reads, and only after QA has passed."""
    path = Path(root) / "work" / day.isoformat() / "workspace.duckdb"
    if not path.is_file():
        raise SafeError(f"the workspace of {day} is gone, so the summary cannot read the run (run prepare again after restoring it)")
    out: dict = {}
    with connect_db(path, read_only=True, spill=Path(root) / "spill") as db:
        # What v_publishable and mart_leg_route_current select once the run is approved, without the approval itself (the checks are the same; the test
        # of tests/test_daily.py compares this count and the tonnes with the published mart).
        db.execute(
            """CREATE TEMP TABLE m AS
               SELECT c.leg_key, c.wtw_no_rf_kg, c.intensity_g_per_pkm AS intensity_g_per_pkm_modelled, NOT list_contains(c.fill_kinds, 'NOT_COMPARABLE') AS comparable,
                      IF(c.origin_source = 'OBSERVED_SNAP' AND c.dest_source = 'OBSERVED_SNAP', 'FULL_LEG', 'OBSERVED_SEGMENT_ONLY') AS fuel_track_coverage
               FROM silver_star.v_candidate c
               JOIN (SELECT calc_run_id FROM control.qa_binding JOIN control.run_digest USING (calc_run_id, digest)) bound USING (calc_run_id)
               JOIN (SELECT calc_run_id FROM silver_star.fact_pipeline_qa GROUP BY calc_run_id HAVING count(*) = 14 AND bool_and(passed OR severity = 'WARNING')) checked USING (calc_run_id)
               WHERE c.calc_run_id = ? AND c.eligible AND c.is_primary AND c.fuel_scenario = 'mid' AND c.withheld_reason IS NULL AND c.is_disaggregation_verified IS TRUE
                 AND EXISTS (SELECT 1 FROM control.leg_region lr JOIN silver_star.fact_region_gate g ON g.calc_run_id = lr.calc_run_id AND g.region = lr.region AND g.passed
                             WHERE lr.calc_run_id = c.calc_run_id AND lr.leg_key = c.leg_key)
                 AND c.disclosure_found AND c.disclosure_sk = coalesce(c.approved_disclosure_sk, 0) AND c.is_default_rule""",
            [run_id],
        )
        out.update(_totals(db, "m"))
        out["regions"] = [
            {"region": r, "legs": int(n), "unknown_airport_pct": None if p is None else round(float(p), 1), "open": None if o is None else bool(o)}
            for r, n, p, o in db.execute(
                "SELECT region, legs, gate2_pct_with_inferred, region_open FROM control.gate2_by_region WHERE calc_run_id = ? ORDER BY region = 'GLOBAL', region", [run_id]
            ).fetchall()
        ]
        medians = db.execute(
            """SELECT lr.region, median(m.intensity_g_per_pkm_modelled), count(*) FROM m JOIN control.leg_region lr ON lr.calc_run_id = ? AND lr.leg_key = m.leg_key
               WHERE m.comparable AND m.fuel_track_coverage = 'FULL_LEG' AND m.intensity_g_per_pkm_modelled IS NOT NULL GROUP BY 1 ORDER BY 1""", [run_id]).fetchall()
        out["median_g_per_pkm"] = {r: {"median": round(float(v), 1), "legs": int(n)} for r, v, n in medians}
        w = db.execute("SELECT legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? AND region IS NULL", [run_id]).fetchone()
        out["withheld"] = {"eligible_legs": int(w[0]) if w else 0, "withheld_legs": int(w[1]) if w else 0}
        out["gates"] = [
            {"id": int(g), "name": n, "severity": sev, "measured": None if v is None else round(float(v), 4), "passed": bool(ok)}
            for g, n, sev, v, ok in db.execute("SELECT gate_id, check_name, severity, measured_value, passed FROM silver_star.fact_pipeline_qa WHERE calc_run_id = ? ORDER BY 1", [run_id]).fetchall()
        ]
    return out


def _failed_gates(root: Path, day: date, run_id: str) -> list[dict]:
    path = Path(root) / "work" / day.isoformat() / "workspace.duckdb"
    if not path.is_file():
        return []
    with connect_db(path, read_only=True, spill=Path(root) / "spill") as db:
        rows = db.execute(
            "SELECT gate_id, check_name, severity, measured_value FROM silver_star.fact_pipeline_qa WHERE calc_run_id = ? AND NOT passed ORDER BY 1", [run_id]).fetchall()
    return [{"id": int(g), "name": n, "severity": sev, "measured": None if v is None else round(float(v), 4)} for g, n, sev, v in rows]


def _pct_vs(value: float, base: float | None) -> float | None:
    return None if not base else round(100.0 * (value - base) / base, 1)


def auto_approval_check(summary: dict, cfg: dict) -> dict:
    """Whether a prepared day WOULD qualify for automatic approval under ``[auto_approval]``. It decides nothing; see the module text."""
    a, reasons = cfg["auto_approval"], []
    if summary.get("status") != "AWAITING_APPROVAL":
        return {"would_qualify": False, "reasons": [f"the run is {summary.get('status')}"]}
    blocked = [g["name"] for g in summary.get("gates", []) if not g["passed"] and g["severity"] == "BLOCKING"]
    warn = [g["name"] for g in summary.get("gates", []) if not g["passed"] and g["severity"] != "BLOCKING" and g["name"] not in a["allowed_warning_gates"]]
    if a["require_all_gates_pass"] and (blocked or warn):
        reasons.append("gates failed: " + ", ".join(blocked + warn))
    if len(summary.get("warnings", [])) > a["max_run_warnings"]:
        reasons.append(f"{len(summary['warnings'])} warnings of the run")
    cmp7 = summary.get("comparison", {}).get("median_7d")
    if not cmp7 or cmp7["days"] < a["min_history_days"]:
        reasons.append("not enough published days for a 7-day median")
    else:
        for key in ("legs", "tonnes_full"):
            diff = _pct_vs(summary["figures"][key], cmp7[key])
            if diff is None or abs(diff) > a["total_band_pct"]:
                reasons.append(f"{key} {diff}% from the 7-day median (band {a['total_band_pct']}%)")
    return {"would_qualify": not reasons, "reasons": reasons}


def summarise(root: Path, day: date, result: dict, *, cfg: dict | None = None) -> dict:
    """The morning summary of one prepared day: plain facts, the comparison with earlier published days, and anything unusual in words."""
    root, cfg = Path(root), cfg or settings()
    s = cfg["summary"]
    summary: dict = {
        "day": day.isoformat(), "run_id": result.get("run_id"), "status": result.get("status"), "code_commit": (result.get("code") or {}).get("commit"),
        "code_dirty": (result.get("code") or {}).get("dirty"), "warnings": [{"code": w["code"], "text": w["text"]} for w in result.get("warnings") or []], "flags": [],
        "prepared_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if result.get("status") == "QA_FAILED":
        failed = _failed_gates(root, day, result["run_id"])
        blocking = [g for g in failed if g["severity"] == "BLOCKING"]
        summary["failed_gates"] = failed
        summary["cause"] = (result.get("steps", {}).get("qa") or {}).get("blocked") or "a blocking gate failed"
        summary["flags"].append("Quality check FAILED, nothing is published and nothing was retried: " + ("; ".join(f"gate {g['id']} {g['name']} measured {g['measured']}" for g in blocking) or summary["cause"]) + f". Cause: {summary['cause']}")
        summary["would_publish"] = False
        return summary
    if result.get("status") not in ("AWAITING_APPROVAL", "PUBLISHED"):
        summary["flags"].append(f"The run ended with status {result.get('status')}.")
        return summary
    figs = _workspace_figures(root, day, result["run_id"])
    summary["gates"] = figs.pop("gates")
    summary["figures"] = figs
    published = sorted(p.name.removeprefix("dep_date=") for p in (root / "gold" / "_releases").glob("dep_date=*") if any(p.glob("release-*.json")))
    earlier = [d for d in published if d < day.isoformat()]
    history = [f for f in (published_figures(root, d) for d in earlier[-7:]) if f]
    summary["comparison"] = {"previous": history[-1] if history else None, "median_7d": None}
    if history:
        summary["comparison"]["median_7d"] = {
            "days": len(history), "legs": statistics.median(h["legs"] for h in history), "tonnes_full": round(statistics.median(h["tonnes_full"] for h in history), 1),
            "not_comparable_pct": round(statistics.median(h["not_comparable_pct"] for h in history if h["not_comparable_pct"] is not None), 1),
        }
        base = summary["comparison"]["median_7d"]
        for key, label in (("legs", "flights that would publish"), ("tonnes_full", "tonnes CO2e of fully observed flights")):
            diff = _pct_vs(figs[key], base[key])
            if diff is not None and abs(diff) > s["total_band_pct"]:
                summary["flags"].append(f"Unusual: {label} are {figs[key]:,} against a 7-day median of {base[key]:,} ({diff:+.1f}%, band ±{s['total_band_pct']:.0f}%).")
        prev = history[-1]
        if prev["not_comparable_pct"] is not None and figs["not_comparable_pct"] is not None and abs(figs["not_comparable_pct"] - prev["not_comparable_pct"]) > s["not_comparable_jump_points"]:
            summary["flags"].append(f"Unusual: not comparable flights are {figs['not_comparable_pct']}% against {prev['not_comparable_pct']}% the day before.")
        before = _previous_regions(root, prev["day"])
        now = {r["region"]: r["open"] for r in figs["regions"] if r["region"] != "GLOBAL"}
        for region, was in sorted((before or {}).items()):
            if region in now and now[region] is not None and now[region] != was:
                summary["flags"].append(f"Region {region} is now {'open' if now[region] else 'closed'}, it was {'open' if was else 'closed'} on {prev['day']}.")
    else:
        summary["flags"].append("No earlier published day to compare with.")
    limit = 15.0
    for r in figs["regions"]:
        if r["open"] and r["unknown_airport_pct"] is not None and limit - r["unknown_airport_pct"] <= s["near_limit_points"]:
            summary["flags"].append(f"Region {r['region']} is open with {r['unknown_airport_pct']}% unknown airports, close to the {limit:.0f}% limit.")
    w = figs["withheld"]
    if w["eligible_legs"] and 100.0 * w["withheld_legs"] / w["eligible_legs"] > s["withheld_note_pct"]:
        summary["flags"].append(f"{w['withheld_legs']} of {w['eligible_legs']:,} eligible legs were withheld for an intensity over the plausibility limit ({100.0 * w['withheld_legs'] / w['eligible_legs']:.3f}%).")
    for warning in summary["warnings"]:
        summary["flags"].append(f"Run warning {warning['code']}: {warning['text']}")
    summary["would_publish"] = True
    summary["auto_approval"] = auto_approval_check({**summary}, cfg) | {"enabled": False}
    return summary


def markdown(summary: dict) -> str:
    """The summary as a short plain Markdown table, for the coordinator to read each morning."""
    d = summary
    lines = [f"# Morning summary, {d['day']}", "", f"Status: **{d['status']}**. Run `{(d.get('run_id') or '-')[:8]}`, code {str(d.get('code_commit') or '-')[:12]}{' (dirty)' if d.get('code_dirty') else ''}.", ""]
    if d["status"] == "QA_FAILED":
        lines += ["**Quality check failed. Nothing was published or retried.**", ""]
        lines += ["| Gate | Severity | Measured |", "|---|---|---|"] + [f"| {g['id']} {g['name']} | {g['severity']} | {g['measured']} |" for g in d.get("failed_gates", [])]
        lines += ["", f"Cause: {d.get('cause')}"]
    elif "figures" in d:
        f, c = d["figures"], d["comparison"]
        prev, med = c["previous"], c["median_7d"]
        lines += ["| | This day | Previous published day | 7-day median |", "|---|---|---|---|"]
        lines += [f"| Flights that would publish | {f['legs']:,} | {prev['legs']:,} | {med['legs']:,.0f} |" if prev else f"| Flights that would publish | {f['legs']:,} | - | - |"]
        lines += [f"| Tonnes CO2e, fully observed | {f['tonnes_full']:,} | {prev['tonnes_full']:,} | {med['tonnes_full']:,} |" if prev else f"| Tonnes CO2e, fully observed | {f['tonnes_full']:,} | - | - |"]
        lines += [f"| Tonnes CO2e, seen in part | {f['tonnes_partial']:,} | {prev['tonnes_partial']:,} | - |" if prev else f"| Tonnes CO2e, seen in part | {f['tonnes_partial']:,} | - | - |"]
        lines += [f"| Not comparable flights | {f['not_comparable']:,} ({f['not_comparable_pct']}%) | {prev['not_comparable']:,} ({prev['not_comparable_pct']}%) | {med['not_comparable_pct']}% |" if prev else f"| Not comparable flights | {f['not_comparable']:,} ({f['not_comparable_pct']}%) | - | - |"]
        lines += [f"| Withheld legs | {f['withheld']['withheld_legs']} of {f['withheld']['eligible_legs']:,} | | |", "", "| Region | Flights | Unknown airports | Open | Median g CO2e per passenger-km (comparable, fully observed) |", "|---|---|---|---|---|"]
        for r in f["regions"]:
            m = f["median_g_per_pkm"].get(r["region"])
            lines.append(f"| {r['region']} | {r['legs']:,} | {r['unknown_airport_pct']}% | {'open' if r['open'] else ('closed' if r['open'] is False else '')} | {m['median'] if m else '-'} |")
        failed = [g for g in d.get("gates", []) if not g["passed"]]
        lines += ["", "Gates not passed (all of them warnings): " + (", ".join(f"{g['id']} {g['name']} ({g['measured']})" for g in failed) or "none")]
    lines += ["", "Flags:"] + ([f"- {x}" for x in d["flags"]] or ["- Nothing unusual."])
    if d.get("peak_rss_mb") is not None:
        lines += ["", f"Peak memory of the run so far: {d['peak_rss_mb']:,.0f} MB."]
    if "auto_approval" in d:
        a = d["auto_approval"]
        lines += ["", f"Automatic approval is off. Would it qualify? {'yes' if a['would_qualify'] else 'no: ' + '; '.join(a['reasons'])}"]
    if d.get("status") == "AWAITING_APPROVAL":
        lines += ["", f"To publish: `airlanelog daily publish --day {d['day']} --approval-ref REF`"]
    return "\n".join(lines) + "\n"


def write_summary(root: Path, summary: dict) -> Path:
    out = Path(root) / "daily" / summary["day"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n")
    (out / "summary.md").write_text(markdown(summary))
    return out


# --- prepare -----------------------------------------------------------------------------------------------------------------------------------


def prepare(
    root: Path,
    *,
    day: date | None = None,
    through: date | None = None,
    start: date | None = None,
    today: date | None = None,
    run: Callable[..., dict] = pipeline.run_day,
    available: Callable[[date], bool] | None = None,
    **run_kwargs,
) -> dict:
    """Run the planned days to AWAITING_APPROVAL, in order, and write one summary each. Stops at the first day whose archive is missing.

    The result has ``code``: 0 all prepared, 3 an archive is not there yet, 4 a day failed QA (the later days are still prepared: they do not depend on it; 4 wins
    over 3 when both happen, the list of days says which), 5 nothing to do.
    Nothing is approved and nothing is retried with other settings: a run that already ended QA_FAILED returns the same result.
    """
    root = Path(root)
    cfg = settings()
    available = available or archive_available
    today = today or datetime.now(UTC).date()
    days, refusal = plan_days(root, day=day, through=through, start=start, today=today, available=available)
    if refusal:
        return {"code": EXIT_NO_ARCHIVE if refusal["status"] == "ARCHIVE_NOT_AVAILABLE" else EXIT_NOTHING_TO_DO, **refusal, "days": []}
    out: list[dict] = []
    code = EXIT_OK
    for d in days:
        if is_published(root, d):
            out.append({"day": d.isoformat(), "status": "ALREADY_PUBLISHED"})
            continue
        if not available(d + timedelta(days=1)):
            out.append({"day": d.isoformat(), "status": "ARCHIVE_NOT_AVAILABLE", "text": f"the adsb.lol archive of {d + timedelta(days=1)} is not published yet"})
            code = code or EXIT_NO_ARCHIVE
            break
        result = run(d, root, **run_kwargs)
        summary = summarise(root, d, result, cfg=cfg)
        summary["peak_rss_mb"] = peak_rss_mb()  # the highest memory of this process so far (it covers the earlier days of the same call)
        folder = write_summary(root, summary)
        out.append({"day": d.isoformat(), "status": summary["status"], "run_id": summary.get("run_id"), "summary": str(folder / "summary.md"), "flags": summary["flags"]})
        if summary["status"] == "QA_FAILED":
            code = EXIT_QA_FAILED
    return {"code": code, "days": out}


# --- publish -----------------------------------------------------------------------------------------------------------------------------------


@dataclass
class Steps:
    """The actions of ``publish``, injectable so that the order and the stop-on-failure can be tested without the network. The defaults do the real thing."""

    approve: Callable[[Path, date, str], dict]
    window: Callable[[Path, date], dict]
    site_data: Callable[[Path, date], dict]
    site_check: Callable[[Path, date], list[str]]
    purge: Callable[[Path], dict]
    build: Callable[[Path], None]
    deploy: Callable[[], dict]
    public_check: Callable[[dict], dict]
    access_check: Callable[[dict], list[str]]
    rollback: Callable[[dict], str]
    # Called once the public check passed: keeps that build as the one a later rollback redeploys.
    keep_good: Callable[[dict], None] = lambda production=None: None
    order: list[str] = field(default_factory=lambda: list(STEP_ORDER))


STEP_ORDER = ["approve", "window", "site_data", "site_check", "purge", "build", "deploy", "public_check", "access_check"]


def _log(root: Path, entry: dict) -> None:
    path = Path(root) / "daily" / "publish_log.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps({"at": datetime.now(UTC).isoformat(timespec="seconds"), "peak_rss_mb": peak_rss_mb(), **entry}, sort_keys=True) + "\n")


def preflight(root: Path, days: list[date]) -> None:
    """Refuse before anything is approved: every day was prepared and waits for approval (or is published), and the checkout is the one that built it."""
    current = codeversion.git_state()
    for d in days:
        state_file = Path(root) / "work" / d.isoformat() / "state.json"
        if not state_file.is_file():
            raise SafeError(f"{d} was not prepared: run `airlanelog daily prepare --day {d}` first")
        state = json.loads(state_file.read_text())
        if state.get("status") == "QA_FAILED":
            raise SafeError(f"{d} failed its quality check and cannot be approved: {(state.get('steps', {}).get('qa') or {}).get('blocked')}")
        if state.get("status") not in ("AWAITING_APPROVAL", "PUBLISHED"):
            raise SafeError(f"{d} is {state.get('status') or 'unfinished'}, not waiting for approval: run `airlanelog daily prepare --day {d}` to finish it")
        if state.get("status") == "AWAITING_APPROVAL":
            codeversion.check_approval(state.get("code") or {}, current)  # never allow a mismatch here


def publish(root: Path, days: list[date], approval_ref: str, steps: Steps, *, deploy: bool = True) -> dict:
    """Approve the named days with one reference, then run the remaining steps in order. Stops at the first failing step and says which; safe to run again."""
    root = Path(root)
    cfg = settings()  # refuses when auto approval is switched on
    del cfg
    if not approval_ref or not approval_ref.strip():
        raise SafeError("publishing needs --approval-ref")
    if not days:
        raise SafeError("name at least one day with --day")
    days = sorted(set(days))
    preflight(root, days)
    done: list[dict] = []

    def step(name: str, fn, *args):
        _log(root, {"step": name, "status": "start", "days": [d.isoformat() for d in days]})
        try:
            value = fn(*args)
        except Exception as error:
            text = str(error) if isinstance(error, SafeError) else f"{type(error).__name__}: details withheld"
            _log(root, {"step": name, "status": "failed", "text": text})
            raise PublishStopped(name, text, done) from error
        done.append({"step": name, "status": "ok"})
        _log(root, {"step": name, "status": "ok"})
        return value

    for d in days:
        step(f"approve {d}", steps.approve, root, d, approval_ref)
    end = newest_published(root)
    if end is None:
        raise PublishStopped("approve", "no day is published after approval", done)
    step("window", steps.window, root, end)
    step("site_data", steps.site_data, root, end)
    problems = step("site_check", steps.site_check, root, end)
    if problems:
        text = f"the site check found {len(problems)} problems: " + "; ".join(problems[:3])
        _log(root, {"step": "site_check", "status": "failed", "text": text})
        raise PublishStopped("site_check", text, done)
    purged = step("purge", steps.purge, root)
    if purged.get("skipped"):
        done[-1]["warning"] = f"the purge skipped {len(purged['skipped'])} items: {purged['skipped'][:2]}"
    if not deploy:
        return {"end": end.isoformat(), "steps": done, "deployed": False}
    step("build", steps.build, root)
    production = step("deploy", steps.deploy)
    result = step("public_check", steps.public_check, production)
    if not result.get("ok"):
        what = steps.rollback(production)
        text = f"the public site failed its check ({'; '.join(result.get('problems', [])[:4])}); {what}"
        _log(root, {"step": "public_check", "status": "rolled_back", "text": text})
        raise PublishStopped("public_check", text, done)
    done[-1]["data"] = result.get("data")
    if result.get("notes"):
        done[-1]["notes"] = result["notes"]
    if result.get("warnings"):
        # a difference that is only the edge cache serving old headers on an unchanged file is a warning: it never rolls back (the site is right, the cache will clear)
        done[-1]["warning"] = "; ".join(result["warnings"][:4])
        _log(root, {"step": "public_check", "status": "warning", "text": done[-1]["warning"]})
    # The deploy passed: this build is now the one a rollback goes back to. Not a step that can stop the publish (the site is live and right), but a failure is loud.
    kept = True
    try:
        steps.keep_good(production)
    except Exception as error:  # noqa: BLE001 - a failure to keep the build must not undo a deploy that passed
        kept = False
        text = str(error) if isinstance(error, SafeError) else f"{type(error).__name__}: {str(error)[:120]}"
        done.append({"step": "keep_good", "status": "failed", "warning": f"the kept build was NOT updated ({text}): the next rollback would go to an older build or none"})
        _log(root, {"step": "keep_good", "status": "failed", "text": text})
    else:
        done.append({"step": "keep_good", "status": "ok"})
        _log(root, {"step": "keep_good", "status": "ok"})
    warnings = step("access_check", steps.access_check, production)
    if warnings:
        done[-1]["warning"] = "; ".join(warnings[:3])
        _log(root, {"step": "access_check", "status": "warning", "text": done[-1]["warning"]})
    return {"end": end.isoformat(), "steps": done, "deployed": True, "deployment": production.get("deployment"), "data": result.get("data"), "access_warnings": warnings, "check_warnings": result.get("warnings", []), "kept_build_updated": kept}


class PublishStopped(SafeError):
    """A publish step failed. ``step`` says which, ``done`` lists the steps that had finished; running the command again continues safely."""

    def __init__(self, step: str, text: str, done: list[dict]):
        super().__init__(f"stopped at step '{step}': {text}. Finished before it: {', '.join(d['step'] for d in done) or 'nothing'}. Run the same command again once it is fixed.")
        self.step, self.done = step, done


# --- the real steps ----------------------------------------------------------------------------------------------------------------------------


def real_steps(*, root: Path, repo: Path, airports: Path, desnz: Path, airlines: Path, routes: Path | None, load_priors: Path, site_out: Path | None = None, **_ignored) -> Steps:
    """The steps against the real data directory, the project's own site targets and scripts/site_deploy.sh. Needs a checkout with site/node_modules and a wrangler login."""
    from . import publiccheck, retention, sitecheck, sitedata

    repo = Path(repo)
    out = Path(site_out) if site_out else repo / "site" / "public" / "data"
    length = routewindow.rules()["window_days"]

    def approve(r: Path, d: date, ref: str) -> dict:
        return pipeline.run_day(d, r, airports=airports, desnz=desnz, routes=routes, load_priors=load_priors, approval_ref=ref)

    def window(r: Path, end: date) -> dict:
        return routewindow.build(r, end, length, allow_missing=True, replace_changed=True)

    def site_data(r: Path, end: date) -> dict:
        return sitedata.export_site_data(r, out, airports, airlines, end.isoformat(), length)

    def site_check(r: Path, end: date) -> list[str]:
        return sitecheck.check(r, out)

    def run_text(cmd: list[str], env: dict | None = None) -> tuple[int, str]:
        proc = subprocess.run(cmd, check=False, cwd=repo, capture_output=True, text=True, timeout=1800, env=env)
        return proc.returncode, proc.stdout + proc.stderr

    def build(r: Path) -> None:
        import os

        code, text = run_text(["make", "-o", "site-data", "site-build", f"SITE_DATA_DIR={r}", "VITE_ALLOW_PLACEHOLDER_OPERATOR="], env={**os.environ})
        if code:
            raise SafeError("the site build failed: " + text.strip().splitlines()[-1][:200])

    def deploy() -> dict:
        # wrangler itself, not scripts/site_deploy.sh: the script runs check-public under `set -e`, so a failing check would end this step with an error and
        # publish would stop before its public_check step, the one that rolls back. Here the checks are the next steps, and a failure there rolls back (review).
        before = [r["hash"] for r in listing() or [] if r["branch"] == "main"]  # the production this deploy replaces, for the report and for the rollback guard
        code, text = run_text(["npx", "--yes", "wrangler@4", "pages", "deploy", "site/dist", "--project-name", "airlanelog", "--branch", "main"])
        deployed = re.search(r"https://([a-f0-9]{8})\.airlanelog\.pages\.dev", text)
        if code or "Deployment complete" not in text:
            raise SafeError("the deployment did not complete: " + (text.strip().splitlines() or ["no output"])[-1][:200])
        return {"deployment": deployed.group(1) if deployed else None, "branch": "main", "previous": before[0] if before else None,
                "hosts": [f"{deployed.group(1)}.airlanelog.pages.dev"] if deployed else []}

    def public_check(deployment: dict) -> dict:
        return publiccheck.check_public(repo / "site" / "dist", headers_file=repo / "site" / "public" / "_headers")

    def access_check(deployment: dict) -> list[str]:
        return publiccheck.check_access([*publiccheck.ACCESS_HOSTS, *deployment.get("hosts", [])])

    # The kept build lives with the data (not in a checkout, so any checkout or worktree finds the same one): <data dir>/deploy/last-good/ and last-good.json.
    kept_dir, kept_file = Path(root) / "deploy" / "last-good", Path(root) / "deploy" / "last-good.json"

    def kept_hash() -> str | None:
        try:
            return str(json.loads(kept_file.read_text())["deployment"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def keep_good(production: dict | None = None) -> None:
        """The build that just passed the public check becomes the one a rollback redeploys, with the hash of its deployment (so that a rollback can never
        delete it and can tell whether it is older than the live one). Replaces whatever was there, a directory, a link or a file."""
        import shutil

        if not production or not production.get("deployment"):
            raise SafeError("the deployment id is unknown, so the build cannot be kept with it")
        source = repo / "site" / "dist"
        if not (source / "index.html").is_file():
            raise SafeError("site/dist has no index.html to keep")
        kept_dir.parent.mkdir(parents=True, exist_ok=True)
        kept_file.unlink(missing_ok=True)  # until the new copy is in place the old marker must not vouch for a directory that is being replaced
        tmp = kept_dir.with_name("last-good.tmp")
        if tmp.is_symlink() or tmp.is_file():
            tmp.unlink()
        else:
            shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(source, tmp)
        if kept_dir.is_symlink() or kept_dir.is_file():
            kept_dir.unlink()
        elif kept_dir.exists():
            shutil.rmtree(kept_dir)  # a failure here is an error, not a half-deleted build that still looks valid
        tmp.rename(kept_dir)
        marker = kept_file.with_name("last-good.json.tmp")
        marker.write_text(json.dumps({"deployment": str(production["deployment"]), "kept_at": datetime.now(UTC).isoformat(timespec="seconds"), "previous": production.get("previous")}, sort_keys=True) + "\n")
        marker.replace(kept_file)

    def listing() -> list[dict] | None:
        """The deployments of the project, newest first as wrangler prints them: id, environment, branch and the 8-character hash of the address. None when it cannot be read."""
        code, text = run_text(["npx", "--yes", "wrangler@4", "pages", "deployment", "list", "--project-name", "airlanelog"])
        if code:
            return None
        rows = []
        for line in text.splitlines():
            cols = [c.strip() for c in line.split("│")][1:-1]
            m = re.fullmatch(r"https://([a-f0-9]{8})\.airlanelog\.pages\.dev", cols[4]) if len(cols) >= 5 else None
            if m and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f-]{27}", cols[0]):
                rows.append({"id": cols[0], "env": cols[1], "branch": cols[2], "hash": m[1]})
        return rows or None

    def delete(failed: str) -> tuple[bool, str]:
        """Delete one deployment with --force (without it wrangler asks for confirmation, answers "no" by itself without a terminal and exits 0). Success is
        Cloudflare's own message naming this deployment, and the deployment no longer being in the list: the exit code alone proves nothing."""
        code, text = run_text(["npx", "--yes", "wrangler@4", "pages", "deployment", "delete", "--project-name", "airlanelog", failed, "--force"])
        if code != 0 or f"Successfully deleted deployment {failed}" not in text:
            return False, f"deleting the failed deployment {failed} failed ({text.strip().splitlines()[-1][:160] if text.strip() else 'no output'})"
        after = listing()
        if after is None or any(r["hash"] == failed for r in after):
            return False, f"Cloudflare reported deployment {failed} deleted, but the list does not confirm it"
        return True, f"the failed deployment {failed} was deleted"

    def rollback(deployment: dict) -> str:
        """A deployment failed the public check. Wrangler has no rollback command, Cloudflare refuses to delete the live production deployment, and
        ``--force`` (needed because wrangler's confirmation prompt answers "no" by itself without a terminal) switches that refusal off, so these checks stand
        in for it. Nothing is redeployed or deleted unless all of them hold, and anything unclear means nothing is:
        - the failed deployment is in the deployment list on main, with the production deployment it replaced listed below it;
        - the kept build (kept with the data, with its deployment hash) is that previous production deployment or a newer one: a kept build that is OLDER
          than the production it would replace is never redeployed (it would bring back an older site, for example without a feature released since);
          the message then names the previous deployment to roll back to in the dashboard;
        - the failed deployment is not the kept build's deployment;
        - after the kept build is deployed again, the list shows it as the newest on main with the failed one older, and only then the failed one is deleted."""
        failed, branch = deployment.get("deployment"), "main"
        if not failed:
            return "no deployment id to roll back; check the Pages dashboard now"
        kept = kept_hash()
        if failed == kept:
            return f"{failed} is the deployment of the kept good build and was not touched: check the Pages dashboard now"
        if not (kept_dir / "index.html").is_file():
            return f"no kept build to go back to: roll back deployment {failed} in the Cloudflare Pages dashboard NOW"
        rows = listing()
        order = [r["hash"] for r in rows or [] if r["branch"] == branch]
        if failed not in order or order.index(failed) != 0 or len(order) < 2:
            return (
                f"the deployment list does not show {failed} as the newest on main with an earlier production deployment under it (a newer deployment may be live), so nothing was "
                "redeployed or deleted: check the Cloudflare Pages dashboard NOW"
            )
        previous = order[order.index(failed) + 1]
        if kept is None or kept not in order or order.index(kept) > order.index(previous):
            return (
                f"the kept build ({kept or 'unknown'}) is older than the production deployment this one replaced ({previous}), or cannot be placed in the list: it was NOT "
                f"redeployed and nothing was deleted. Roll back to {previous}, the deployment listed under it, in the Cloudflare Pages dashboard (Deployments, {previous}, Rollback to this deployment) NOW, "
                "after looking that it is a good one"
            )
        code, text = run_text(["npx", "--yes", "wrangler@4", "pages", "deploy", str(kept_dir), "--project-name", "airlanelog", "--branch", branch])
        back = re.search(r"https://([a-f0-9]{8})\.airlanelog\.pages\.dev", text)
        if code or not back:
            return f"redeploying the last good build to {branch} failed: roll back in the Cloudflare Pages dashboard NOW"
        note = f"the last good build ({kept}) is active again on {branch} as {back[1]}"
        rows = listing()
        on_branch = [r for r in rows or [] if r["branch"] == branch]
        if not on_branch or on_branch[0]["hash"] != back[1] or back[1] == failed or failed not in [r["hash"] for r in on_branch[1:]]:
            return f"{note}; the deployment list does not show it as the newest on {branch} with {failed} older, so {failed} was not deleted: delete it in the dashboard"
        return f"{note}; {delete(failed)[1]}"

    return Steps(
        approve=approve, window=window, site_data=site_data, site_check=site_check, purge=lambda r: retention.purge(r, dry_run=False),
        build=build, deploy=deploy, public_check=public_check, access_check=access_check, rollback=rollback,
        keep_good=keep_good,
    )
