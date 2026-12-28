"""Routes over several days (R3): the window of published days, its cells and the display rule.

``airlanelog route-window --end D --days N`` reads the leg mart ``mart_leg_route_current`` of N consecutive published days, each day taken from exactly one
approved run, and writes ``gold/mart_route_window/end=D/window=N/`` with the cells that meet the display rule and a manifest that names every run used,
the method of those runs and how many cells the rule suppressed. It never reads Bronze, Silver or any identifier, and it refuses a window whose runs were built
with different methods: fuel calibration or load rules of different versions are not averaged together.
"""

from __future__ import annotations

import hashlib
import json
import re
import tomllib
from datetime import date, timedelta
from importlib.resources import files
from pathlib import Path

from . import disclosure, seedmethod
from .db import connect as connect_db
from .errors import SafeError
from .releasefiles import FORBIDDEN_KEY
from .releasefiles import sha256_file as _sha256
from .releasefiles import verify_release as _verify_release

MART = "mart_route_window"
LEG_MART = "mart_leg_route_current"
LEVELS = ("ROUTE", "ROUTE_TYPE", "ROUTE_OPERATOR")


def rules() -> dict:
    data = tomllib.loads(files("airlanelog").joinpath("seeds", "route_window.toml").read_text())
    if min(data["min_flights"], data["min_days"], data["min_aircraft"]) < 1 or not data["method_seeds"]:
        raise ValueError("invalid route window rules")
    return data


def _releases(root: Path, day: str) -> list[dict]:
    base = root / "gold" / "_releases" / f"dep_date={day}"
    return [json.loads(p.read_text()) for p in sorted(base.glob("release-*.json"))] if base.is_dir() else []


def current_run(root: Path, day: str) -> dict:
    """The one current run of a day: the release record no other record supersedes. None, or more than one, is an error."""
    records = _releases(root, day)
    if not records:
        raise SafeError(f"{day} has no approved published run")
    superseded = {r["supersedes_run_id"] for r in records if r.get("supersedes_run_id")}
    current = [r for r in records if r["run_id"] not in superseded]
    if len(current) != 1:
        raise SafeError(f"{day} has {len(current)} current runs ({', '.join(sorted(r['run_id'][:8] for r in current))}): a day must come from exactly one")
    return current[0]


def method(root: Path, release: dict) -> dict:
    """What decides how a run's figures were made: the digests of the method seeds, the load priors and route table, and the code version."""
    r = rules()
    bundle = json.loads((root / "audit" / release["run_id"] / "audit_bundle.json").read_text())
    digests = bundle["inputs"]["seed_digests"]
    missing = [s for s in r["method_seeds"] if s not in digests]
    if missing:
        raise SafeError(f"the audit bundle of run {release['run_id'][:8]} does not list the seeds {', '.join(missing)}")
    return {
        # what the seeds meant, not their bytes: a changed explanation text or comment is not a change of method (airlanelog.seedmethod)
        "seeds": seedmethod.method_digests_of(bundle["inputs"], list(r["method_seeds"])),
        "inputs": {k: bundle["inputs"].get(k) for k in r["method_inputs"]},
        "code": bundle["code"]["airlanelog"],
    }


def _differences(a: dict, b: dict) -> list[str]:
    out = [f"seed {s}" for s in a["seeds"] if a["seeds"][s] != b["seeds"].get(s)]
    out += [f"input {k}" for k in a["inputs"] if a["inputs"][k] != b["inputs"].get(k)]
    return out + (["code version"] if a["code"] != b["code"] else [])


def window_days(end: date, days: int) -> list[str]:
    if days < 1:
        raise SafeError("a window needs at least one day")
    return [(end - timedelta(days=i)).isoformat() for i in range(days - 1, -1, -1)]


def missing_reason(root: Path, day: str) -> str:
    """Why a day has no published run, in words, from what the data directory holds (never from a guess about the archive)."""
    state_file = root / "work" / day / "state.json"
    if not state_file.is_file():
        return "not processed (no run yet, or the adsb.lol archive was not available)"
    try:
        state = json.loads(state_file.read_text())
    except (OSError, ValueError):
        return "its run record could not be read"
    status = state.get("status")
    if status == "QA_FAILED":
        return "its run failed a blocking quality check and was not published: " + str((state.get("steps", {}).get("qa") or {}).get("blocked") or "see the run summary")
    if status == "AWAITING_APPROVAL":
        return "its run passed the checks but has not been approved yet"
    return f"its run is unfinished (status {status or 'unknown'})"


def newest_published_day(root: Path) -> date | None:
    """The newest day that has a release record, or None."""
    base = root / "gold" / "_releases"
    days = sorted(p.name.removeprefix("dep_date=") for p in base.glob("dep_date=*") if any(p.glob("release-*.json"))) if base.is_dir() else []
    return date.fromisoformat(days[-1]) if days else None


def gather(root: Path, end: date, days: int, allow_missing: bool = False) -> tuple[list[dict], list[Path], list[dict]]:
    """One verified run and one leg mart file per published day of the window, and the days left out with the reason, or a clear refusal.

    With ``allow_missing`` a day without a published run is left out (a day that is not approved never blocks the others), and so is a day built with
    another method than the newest day of the window (a window never averages two methods). Without it every day has to be there.
    """
    chosen, paths, missing = [], [], []
    for day in window_days(end, days):
        if allow_missing and not _releases(root, day):
            missing.append({"day": day, "reason": missing_reason(root, day)})
            continue
        release = current_run(root, day)
        verified = _verify_release(root, release)
        if LEG_MART not in verified:
            raise SafeError(f"{day} (run {release['run_id'][:8]}) was published without {LEG_MART}: restate the day with the current code")
        chosen.append({"day": day, "run_id": release["run_id"], "method": method(root, release), "release": release})
        paths.append(verified[LEG_MART])
    if allow_missing:
        if not chosen:
            raise SafeError(f"no day from {window_days(end, days)[0]} to {end} has a published run")
        newest = chosen[-1]["method"]
        kept = [(c, p) for c, p in zip(chosen, paths, strict=True) if not _differences(newest, c["method"])]
        for c, p in zip(chosen, paths, strict=True):
            if (c, p) not in kept:
                missing.append({"day": c["day"], "reason": "published, but built with an earlier method than the newest day (" + ", ".join(_differences(newest, c["method"])) + "): restate it to include it"})
        chosen, paths = [c for c, _ in kept], [p for _, p in kept]
        missing.sort(key=lambda m: m["day"])
    first = chosen[0]
    for other in chosen[1:]:
        diff = _differences(first["method"], other["method"])
        if diff:
            raise SafeError(
                f"the runs of {first['day']} ({first['run_id'][:8]}) and {other['day']} ({other['run_id'][:8]}) were built with different methods "
                f"({', '.join(diff)}): a window never averages them together, restate the days with one method"
            )
    return chosen, paths, missing


def _cells_sql(paths: list[Path]) -> str:
    kinds = ", ".join(f"100.0 * count(*) FILTER (WHERE list_contains(fill_kinds, '{c}')) / count(*) AS pct_fill_{c.lower()}" for c in disclosure.CODES)
    comp = "comparable AND fuel_track_coverage = 'FULL_LEG'"
    levels = {
        "ROUTE": ("origin_icao, dest_icao, route_key, NULL::VARCHAR AS doc8643_typecode, NULL::VARCHAR AS operator_icao", "origin_icao, dest_icao, route_key"),
        "ROUTE_TYPE": ("origin_icao, dest_icao, route_key, doc8643_typecode, NULL::VARCHAR AS operator_icao", "origin_icao, dest_icao, route_key, doc8643_typecode"),
        "ROUTE_OPERATOR": ("origin_icao, dest_icao, route_key, NULL::VARCHAR AS doc8643_typecode, operator_icao", "origin_icao, dest_icao, route_key, operator_icao"),
    }
    parts = []
    for level, (cols, group) in levels.items():
        extra = " AND doc8643_typecode IS NOT NULL" if level == "ROUTE_TYPE" else " AND operator_icao IS NOT NULL" if level == "ROUTE_OPERATOR" else ""
        parts.append(
            f"""SELECT '{level}' AS level, {cols},
       count(*) AS flights, count(DISTINCT dep_date) AS days, count(DISTINCT aircraft_sk) AS aircraft,
       count(*) FILTER (WHERE {comp}) AS flights_compared, count(DISTINCT dep_date) FILTER (WHERE {comp}) AS days_compared,
       count(DISTINCT aircraft_sk) FILTER (WHERE {comp}) AS aircraft_compared,
       sum(wtw_no_rf_kg)::DOUBLE AS wtw_total_kg,
       100.0 * count(*) FILTER (WHERE fuel_track_coverage <> 'FULL_LEG') / count(*) AS pct_partial_legs,
       100.0 * count(*) FILTER (WHERE NOT comparable) / count(*) AS pct_not_comparable,
       median(wtw_no_rf_kg) FILTER (WHERE {comp})::DOUBLE AS wtw_median_kg,
       quantile_cont(wtw_no_rf_kg, 0.25) FILTER (WHERE {comp})::DOUBLE AS wtw_p25_kg,
       quantile_cont(wtw_no_rf_kg, 0.75) FILTER (WHERE {comp})::DOUBLE AS wtw_p75_kg,
       median(intensity_g_per_pkm_modelled) FILTER (WHERE {comp})::DOUBLE AS g_per_pkm_median,
       quantile_cont(intensity_g_per_pkm_modelled, 0.25) FILTER (WHERE {comp})::DOUBLE AS g_per_pkm_p25,
       quantile_cont(intensity_g_per_pkm_modelled, 0.75) FILTER (WHERE {comp})::DOUBLE AS g_per_pkm_p75,
       median(intensity_g_per_tkm_modelled) FILTER (WHERE {comp})::DOUBLE AS g_per_tkm_median,
       quantile_cont(intensity_g_per_tkm_modelled, 0.25) FILTER (WHERE {comp})::DOUBLE AS g_per_tkm_p25,
       quantile_cont(intensity_g_per_tkm_modelled, 0.75) FILTER (WHERE {comp})::DOUBLE AS g_per_tkm_p75,
       median(fuel_rel_uncertainty_pct) FILTER (WHERE {comp})::DOUBLE AS method_band_pct,
       {kinds}
FROM legs WHERE origin_icao IS NOT NULL AND dest_icao IS NOT NULL{extra} GROUP BY {group}"""
        )
    return "\nUNION ALL\n".join(parts)


def compute(paths: list[Path]) -> tuple[list[dict], list[str], dict]:
    """All cells of the window, the column names, and the counts the rule suppressed. The suppressed cells are not returned."""
    r = rules()
    db = connect_db()
    db.execute("CREATE TEMP TABLE legs AS SELECT * FROM read_parquet(?)", [[str(p) for p in paths]])
    cur = db.execute(_cells_sql(paths))
    names = [d[0] for d in cur.description]
    cells = [dict(zip(names, row, strict=True)) for row in cur.fetchall()]
    shown, suppressed = [], {lv: {"cells": 0, "flights": 0, "too_few_flights": 0, "too_few_days": 0, "too_few_aircraft": 0, "complementary": 0} for lv in LEVELS}
    complementary = _complementary(db, cells, r)
    for cell in cells:
        why = [k for k, ok in (("too_few_flights", cell["flights"] >= r["min_flights"]), ("too_few_days", cell["days"] >= r["min_days"]),
                               ("too_few_aircraft", cell["aircraft"] >= r["min_aircraft"])) if not ok]
        if not why and _key(cell) in complementary:
            why = ["complementary"]
        if why:
            s = suppressed[cell["level"]]
            s["cells"] += 1
            s["flights"] += cell["flights"]
            for k in why:
                s[k] += 1
            continue
        comparable = cell["flights_compared"] >= r["min_flights"] and cell["days_compared"] >= r["min_days"] and cell["aircraft_compared"] >= r["min_aircraft"]
        cell["comparison_shown"] = comparable
        if not comparable:  # inside the totals, outside the comparison columns
            for k in names:
                if k.startswith(("wtw_median", "wtw_p", "g_per_", "method_band")):
                    cell[k] = None
        shown.append(cell)
    return shown, [*names, "comparison_shown"], suppressed


def _key(cell: dict) -> tuple:
    return (cell["level"], cell["origin_icao"], cell["dest_icao"], cell["doc8643_typecode"], cell["operator_icao"])


def _meets(flights: int, days: int, aircraft: int, r: dict) -> bool:
    return flights >= r["min_flights"] and days >= r["min_days"] and aircraft >= r["min_aircraft"]


def _complementary(db, cells: list[dict], r: dict) -> set[tuple]:
    """Cells that must be suppressed as well so that a suppressed cell cannot be computed back from the shown route minus its shown siblings.

    Within a shown route, the flights and the CO2e of the suppressed type (or operator) cells together equal the route minus the shown cells. That
    remainder must itself meet the display rule (flights, days and distinct aircraft of the remainder's legs); while it does not, the smallest shown
    sibling is suppressed too. A route whose sub-cells are all suppressed shows only its own total, which meets the rule.
    """
    out: set[tuple] = set()
    routes = {(c["origin_icao"], c["dest_icao"]) for c in cells if c["level"] == "ROUTE" and _meets(c["flights"], c["days"], c["aircraft"], r)}
    for level, col in (("ROUTE_TYPE", "doc8643_typecode"), ("ROUTE_OPERATOR", "operator_icao")):
        by_route: dict[tuple, list[dict]] = {}
        for c in cells:
            if c["level"] == level and (c["origin_icao"], c["dest_icao"]) in routes:
                by_route.setdefault((c["origin_icao"], c["dest_icao"]), []).append(c)
        for (origin, dest), subs in by_route.items():
            hidden = [c for c in subs if not _meets(c["flights"], c["days"], c["aircraft"], r)]
            visible = sorted((c for c in subs if c not in hidden), key=lambda c: (c["flights"], str(c[col])))
            # legs of the route that sit in no sub-cell of this level (no type or no operator) are part of the remainder as well
            def remainder(group, origin=origin, dest=dest, col=col):
                keys = [c[col] for c in group]
                return db.execute(
                    f"""SELECT count(*), count(DISTINCT dep_date), count(DISTINCT aircraft_sk) FROM legs
                        WHERE origin_icao = ? AND dest_icao = ? AND ({col} IS NULL OR list_contains(?, {col}))""",
                    [origin, dest, keys],
                ).fetchone()
            group = list(hidden)
            if not group and remainder([])[0] == 0:
                continue
            while visible and not _meets(*remainder(group), r):
                extra = visible.pop(0)
                group.append(extra)
                out.add(_key(extra))
    return out


def verify_window(parquet: Path, manifest: dict) -> list[str]:
    """What must be true of the mart the site reads: no suppressed cell, no identifier, one run per day, the counts of the manifest."""
    r = rules()
    problems = []
    db = connect_db()
    cols = [d[0] for d in db.execute("SELECT * FROM read_parquet(?) LIMIT 0", [str(parquet)]).description]
    problems += [f"identifier column {c}" for c in cols if FORBIDDEN_KEY.search(c) or re.search(r"icao24|regist|callsign|tail|hex", c, re.IGNORECASE)]
    for col, limit in (("flights", r["min_flights"]), ("days", r["min_days"]), ("aircraft", r["min_aircraft"])):
        (n,) = db.execute(f"SELECT count(*) FROM read_parquet(?) WHERE {col} IS NULL OR {col} < ?", [str(parquet), limit]).fetchone()
        if n:
            problems.append(f"{n} cells with fewer than {limit} {col} reached the output")
    (rows,) = db.execute("SELECT count(*) FROM read_parquet(?)", [str(parquet)]).fetchone()
    if rows != manifest["cells_shown"]:
        problems.append(f"{rows} cells in the file, {manifest['cells_shown']} in the manifest")
    days = [u["day"] for u in manifest["runs"]]
    if len(days) != len(set(days)) or len({u["run_id"] for u in manifest["runs"]}) != len(days):
        problems.append("a day appears with more than one run")
    (bad,) = db.execute(
        "SELECT count(*) FROM read_parquet(?) WHERE comparison_shown AND (flights_compared < ? OR days_compared < ? OR aircraft_compared < ?)",
        [str(parquet), r["min_flights"], r["min_days"], r["min_aircraft"]],
    ).fetchone()
    if bad:
        problems.append(f"{bad} cells show comparison columns without enough comparable flights")
    (leak,) = db.execute(
        "SELECT count(*) FROM read_parquet(?) WHERE NOT coalesce(comparison_shown, FALSE) AND (wtw_median_kg IS NOT NULL OR g_per_pkm_median IS NOT NULL OR g_per_tkm_median IS NOT NULL)", [str(parquet)]
    ).fetchone()
    if leak:
        problems.append(f"{leak} cells carry comparison columns they are not entitled to")
    return problems


def build(root: Path, end: date, days: int | None = None, *, allow_missing: bool = False, replace_changed: bool = False) -> dict:
    """Write the window mart and its manifest under gold/mart_route_window. An existing window is verified, never replaced.

    ``days`` defaults to the length in the seed (``window_days``). ``allow_missing`` leaves out the days without a published run and lists them with the reason.
    ``replace_changed``: when the same window (same end, same length) already exists but a late approval has changed which days it holds, the old one is moved to
    ``_replaced/`` (kept, not deleted) and the new one is written; without it a window that would differ is refused.
    """
    days = days or rules()["window_days"]
    chosen, paths, missing = gather(root, end, days, allow_missing)
    shown, names, suppressed = compute(paths)
    out = root / "gold" / MART / f"end={end.isoformat()}" / f"window={days}"
    r = rules()
    manifest = {
        "version": r["version"],
        "end": end.isoformat(),
        "start": chosen[0]["day"],
        "days": days,
        "missing_days": missing,
        "rules": {k: r[k] for k in ("min_flights", "min_days", "min_aircraft")},
        "runs": [
            {"day": c["day"], "run_id": c["run_id"], "approval_ref": c["release"]["approval_ref"], "leg_mart_sha256": _sha256(p),
             "audit_bundle_sha256": c["release"]["audit_bundle_sha256"]}
            for c, p in zip(chosen, paths, strict=True)
        ],
        "method": chosen[0]["method"],
        "method_sha256": hashlib.sha256(json.dumps(chosen[0]["method"], sort_keys=True).encode()).hexdigest(),
        "cells_shown": len(shown),
        "cells_shown_by_level": {lv: sum(1 for c in shown if c["level"] == lv) for lv in LEVELS},
        "cells_suppressed": suppressed,
        "disclosure": disclosure_note(),
    }
    if replace_changed and (out / "manifest.json").is_file():
        have = json.loads((out / "manifest.json").read_text())
        # the days changed (a late approval), or the way the method is written changed (the same days, now compared by the method digests of seedmethod.py)
        if [(u["day"], u["run_id"]) for u in have["runs"]] != [(u["day"], u["run_id"]) for u in manifest["runs"]] or have.get("method_sha256") != manifest["method_sha256"]:
            moved = root / "gold" / MART / "_replaced" / f"end={end.isoformat()}" / f"window={days}-{have['file_sha256'][:8]}"
            moved.parent.mkdir(parents=True, exist_ok=True)
            out.rename(moved)
    return _write(out, shown, names, manifest)


def disclosure_note() -> list[str]:
    r = rules()
    return [
        f"A cell is shown only with at least {r['min_flights']} flights on at least {r['min_days']} days by at least {r['min_aircraft']} different aircraft; smaller cells are suppressed and counted.",
        "The totals use every flight of a cell. Medians and spreads use the flights that are comparable and fully observed, and only when those alone meet the same thresholds.",
        "Each day comes from exactly one approved run, and all runs of the window were built with the same method (the digests of the method seeds, load priors and route table are in the manifest).",
        "Per-passenger and per-tonne figures are modelled from loads that are priors, never measurements; see the fill kind shares of each cell.",
    ]


def _write(out: Path, shown: list[dict], names: list[str], manifest: dict) -> dict:
    import polars as pl

    target = out / "mart_route_window.parquet"
    path = out / "manifest.json"
    if target.exists():
        have = json.loads(path.read_text())
        same = {k: v for k, v in have.items() if k not in ("file", "file_sha256")} == json.loads(json.dumps(manifest))
        if not same or _sha256(target) != have["file_sha256"]:
            raise SafeError(f"{out} exists with a different window: published files are never changed")
        return have
    frame = pl.DataFrame({n: [c.get(n) for c in shown] for n in names}, infer_schema_length=None) if shown else pl.DataFrame({n: [] for n in names})
    frame = frame.sort(["level", "route_key", "origin_icao", "dest_icao", "doc8643_typecode", "operator_icao"], nulls_last=True)
    out.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    frame.write_parquet(tmp, compression="zstd")
    problems = verify_window(tmp, manifest)
    if problems:
        tmp.unlink()
        raise SafeError("the window mart failed its check: " + "; ".join(problems))
    tmp.rename(target)
    manifest = {**manifest, "file": target.name, "file_sha256": _sha256(target)}
    path.write_text(json.dumps(manifest, sort_keys=True, indent=1) + "\n")
    return manifest
