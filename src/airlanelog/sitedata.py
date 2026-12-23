"""Static data for the public site, built only from the published release of a day: its static JSON and its Gold Parquet.

Never Silver, never positions, never identifiers. The site reads ``site/public/data/`` and nothing else. Per-leg data
leaves out the aircraft key, the leg key, the airports and any time of day: what remains is the figures, rounded to two
significant digits, and the flags of the leg. Exact figures to 0.1 kg were unique for 98% of the legs and matched the
airports and routes with a single flight, which with the hour of departure named a scheduled flight; the hour is therefore
only published summed over all flights (analysis.json), and the per-leg figures are rounded. Every file is checked against the release record
first, and a file with a field that looks like an identifier stops the export.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from pathlib import Path

import duckdb

from .errors import SafeError

SCHEMA = 1
# Field names that must never reach the site, checked on every key of every JSON file written.
FORBIDDEN_KEY = re.compile(r"icao24|regist|callsign|flight$|^tail|^hex$|ownop|^desc$|aircraft_sk|leg_key|airport_sk|operator_sk|_sk$", re.IGNORECASE)
GRADES = ("A", "B", "C", "D")
COVERAGE = ("FULL_LEG", "OBSERVED_SEGMENT_ONLY")
STATIC_FILES = ("summary.json", "routes.json", "operators.json", "types.json")
LEG_COLUMNS = (
    "wtw_kg", "low_kg", "high_kg", "grade", "coverage", "kinds", "load_layer", "fuel_class",
    "g_per_pkm", "g_per_tkm", "null_reason", "fuel_unc_pct",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def forbidden_keys(value, path="") -> list[str]:
    """Every key in a JSON value that looks like an identifier, with its path."""
    found = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if FORBIDDEN_KEY.search(str(key)):
                found.append(f"{path}/{key}")
            found.extend(forbidden_keys(inner, f"{path}/{key}"))
    elif isinstance(value, list):
        for i, inner in enumerate(value[:50]):  # rows have the same keys, the first are enough
            found.extend(forbidden_keys(inner, f"{path}[{i}]"))
    return found


def _write(path: Path, value) -> int:
    bad = forbidden_keys(value)
    if bad:
        raise SafeError(f"the site data would carry identifier-like fields: {', '.join(bad[:5])}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    return len(text.encode())


def current_releases(root: Path) -> dict[str, dict]:
    """The newest release record of every published day (readers find the current run by the newest record)."""
    out = {}
    base = root / "gold" / "_releases"
    for day_dir in sorted(base.glob("dep_date=*")) if base.exists() else []:
        records = sorted(day_dir.glob("release-*.json"), key=lambda p: p.stat().st_mtime)
        if records:
            out[day_dir.name.removeprefix("dep_date=")] = json.loads(records[-1].read_text())
    return out


def _verify_release(root: Path, release: dict) -> dict[str, Path]:
    """Check the audit bundle and every Gold file against the release record. Returns {mart: parquet path}."""
    run = release["run_id"]
    bundle = root / "audit" / run / "audit_bundle.json"
    if not bundle.is_file() or _sha256(bundle) != release["audit_bundle_sha256"]:
        raise SafeError(f"the audit bundle of run {run[:8]} does not match its release record")
    paths = {}
    for entry in release["files"]:
        path = root / entry["path"]
        if not path.is_file() or _sha256(path) != entry["sha256"]:
            raise SafeError(f"{entry['path']} does not match its release record")
        paths[path.parts[-3]] = path
    return paths


def _legs(parquet: dict[str, Path], kinds: list[str]) -> dict:
    """Per-leg figures and flags without any identifier, airport or exact time."""
    db = duckdb.connect()
    em, fl = str(parquet["mart_leg_emissions_current"]), str(parquet["mart_leg_flags_current"])
    rows = db.execute(
        """SELECT extract(hour FROM e.dep_ts_utc AT TIME ZONE 'UTC')::INTEGER, e.wtw_no_rf_kg::DOUBLE, e.wtw_low_kg::DOUBLE, e.wtw_high_kg::DOUBLE,
                  e.fuel_quality_grade, e.fuel_track_coverage, e.fill_kinds, f.load_grain, f.fuel_model_class,
                  f.intensity_g_per_pkm_modelled::DOUBLE, f.intensity_g_per_tkm_modelled::DOUBLE, f.intensity_null_reason, e.fuel_rel_uncertainty_pct::DOUBLE
           FROM read_parquet(?) e JOIN read_parquet(?) f USING (leg_key)
           ORDER BY 1, 2, 3, 4, 5""",
        [em, fl],
    ).fetchall()
    layers = sorted({r[7] for r in rows if r[7]})
    classes = sorted({r[8] for r in rows if r[8]})
    reasons = sorted({r[11] for r in rows if r[11]})
    bit = {k: 1 << i for i, k in enumerate(kinds)}

    def r(value, digits):
        return None if value is None or (isinstance(value, float) and math.isnan(value)) else round(float(value), digits)

    def sig2(value):
        """Two significant digits, so that a leg cannot be matched exactly to an airport or route with one flight."""
        if value is None or (isinstance(value, float) and math.isnan(value)) or value == 0:
            return r(value, 1)
        return round(float(value), 1 - math.floor(math.log10(abs(float(value)))))

    cols = {name: [] for name in LEG_COLUMNS}
    for _hour, wtw, low, high, grade, cov, fill, layer, fclass, pkm, tkm, reason, unc in rows:
        cols["wtw_kg"].append(sig2(wtw))
        cols["low_kg"].append(sig2(low))
        cols["high_kg"].append(sig2(high))
        cols["grade"].append(GRADES.index(grade))
        cols["coverage"].append(COVERAGE.index(cov))
        cols["kinds"].append(sum(bit[k] for k in fill or []))
        cols["load_layer"].append(layers.index(layer) if layer else None)
        cols["fuel_class"].append(classes.index(fclass) if fclass else None)
        cols["g_per_pkm"].append(r(pkm, 1))
        cols["g_per_tkm"].append(r(tkm, 0))
        cols["null_reason"].append(reasons.index(reason) if reason else None)
        cols["fuel_unc_pct"].append(r(unc, 1))
    by_hour = [{"hour": h, "legs": 0, "full_leg_kg": 0.0} for h in range(24)]
    for hour, wtw, *_rest in rows:
        by_hour[hour]["legs"] += 1
        if _rest[3] == "FULL_LEG":
            by_hour[hour]["full_leg_kg"] += wtw or 0.0
    for h in by_hour:
        h["full_leg_kg"] = round(h["full_leg_kg"], 1)
    return {
        "n": len(rows),
        "by_hour": by_hour,
        "dictionaries": {"grade": list(GRADES), "coverage": list(COVERAGE), "kinds": kinds, "load_layer": layers, "fuel_class": classes, "null_reason": reasons},
        "columns": cols,
    }


def _airports(parquet: dict[str, Path], airports_csv: Path | None) -> list[dict]:
    """Airports from the route-day mart: legs and full-leg emissions leaving and arriving, never mixing partial legs in."""
    db = duckdb.connect()
    path = str(parquet["mart_emissions_by_route_day"])
    out = {}
    for side, other in (("origin", "dep"), ("dest", "arr")):
        for icao, legs, partial, full, low, high in db.execute(
            f"""SELECT {side}_icao, sum(legs), sum(legs_observed_segment_only), sum(wtw_full_leg_kg)::DOUBLE,
                       sum(wtw_full_leg_low_kg)::DOUBLE, sum(wtw_full_leg_high_kg)::DOUBLE FROM read_parquet(?)
                WHERE {side}_icao IS NOT NULL GROUP BY 1""",
            [path],
        ).fetchall():
            a = out.setdefault(icao, {"icao": icao})
            a[f"{other}_legs"] = int(legs)
            a[f"{other}_partial_legs"] = int(partial)
            a[f"{other}_full_leg_kg"] = round(full or 0.0, 1)
            a[f"{other}_full_leg_low_kg"] = round(low or 0.0, 1)
            a[f"{other}_full_leg_high_kg"] = round(high or 0.0, 1)
    names = airport_names(airports_csv, set(out))
    rows = []
    for icao, a in out.items():
        info = names.get(icao, {})
        rows.append({**{k: 0 for k in ("dep_legs", "dep_partial_legs", "arr_legs", "arr_partial_legs")}, **a,
                     "name": info.get("name"), "country": info.get("country"), "continent": info.get("continent")})
    return sorted(rows, key=lambda r: (-(r.get("dep_full_leg_kg", 0.0) + r.get("arr_full_leg_kg", 0.0)), r["icao"]))


def airport_names(airports_csv: Path | None, wanted: set[str]) -> dict[str, dict]:
    """Name, country and continent of the airports used, from the OurAirports snapshot (public domain)."""
    if not airports_csv or not Path(airports_csv).is_file():
        return {}
    out = {}
    with open(airports_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            code = row.get("icao_code") or row.get("ident")
            if code in wanted and code not in out:
                out[code] = {"name": row["name"], "country": row["iso_country"], "continent": row["continent"]}
    return out


def coverage(summary: dict) -> dict:
    """Per region: how far from open, and how many legs would have to get a known airport to open it. Arithmetic on the gate rows."""
    rows = []
    for r in summary["regions"]:
        legs, limit = r["legs"], r["threshold_pct"]
        observed = round(legs * r["pct_observed"] / 100)
        with_inferred = round(legs * r["pct_with_inferred"] / 100)
        need = max(0, math.ceil(legs * (r["pct_with_inferred"] - limit) / 100 - 1e-9))
        rows.append(
            {
                "region": r["region"], "legs": legs, "open": r["open"], "limit_pct": limit, "basis": r["gate_basis"],
                "unknown_observed_legs": observed, "unknown_with_inferred_legs": with_inferred,
                "pct_observed": r["pct_observed"], "pct_with_inferred": r["pct_with_inferred"],
                "inferred_by_route_table_legs": observed - with_inferred,
                "legs_to_resolve_to_open": need,
            }
        )
    return {"regions": rows, "basis": "A region is open when at most the limit share of its legs lacks an airport, counting the airports taken from the route table as known."}


def analysis(files: dict, legs: dict, by_hour: list[dict]) -> dict:
    """Totals and splits for the analysis page, summed from the published rows so that the page does no arithmetic of its own."""
    ops = files["operators.json"]["rows"]
    types = files["types.json"]["rows"]
    tot = files["summary.json"]["totals"]
    by_body: dict[str, dict] = {}
    for r in types:
        b = by_body.setdefault(r["body_class"] or "UNKNOWN", {"body_class": r["body_class"] or "UNKNOWN", "legs": 0, "full_leg_kg": 0.0, "low_kg": 0.0, "high_kg": 0.0, "partial_legs": 0, "partial_kg": 0.0})
        b["legs"] += r["legs"]
        b["partial_legs"] += r["legs_observed_segment_only"]
        b["full_leg_kg"] += r["wtw_full_leg_kg"] or 0.0
        b["low_kg"] += r["wtw_full_leg_low_kg"] or 0.0
        b["high_kg"] += r["wtw_full_leg_high_kg"] or 0.0
        b["partial_kg"] += r["wtw_observed_segment_only_kg"] or 0.0
    for b in by_body.values():
        for k in ("full_leg_kg", "low_kg", "high_kg", "partial_kg"):
            b[k] = round(b[k], 1)
    return {
        "totals": {
            "legs": tot["legs"],
            "partial_legs": tot["legs_observed_segment_only"],
            "full_leg_kg": round(tot["wtw_full_leg_kg"], 1),
            "full_leg_low_kg": round(sum(r["wtw_full_leg_low_kg"] or 0.0 for r in ops), 1),
            "full_leg_high_kg": round(sum(r["wtw_full_leg_high_kg"] or 0.0 for r in ops), 1),
            "partial_kg": round(tot["wtw_observed_segment_only_kg"], 1),
            "operators": len(ops),
            "types": len(types),
            "routes": files["routes.json"]["total"],
        },
        "by_body_class": sorted(by_body.values(), key=lambda b: -b["full_leg_kg"]),
        "by_hour": by_hour,
        "legs_in_distribution_files": legs["n"],
    }


def export_site_data(root: Path, out: Path, airports_csv: Path | None = None) -> dict:
    """Write the site data of every published day under ``out`` and return the index."""
    root, out = Path(root), Path(out)
    releases = current_releases(root)
    if not releases:
        raise SafeError("no published day found: nothing to put on the site")
    days = []
    for day, release in sorted(releases.items()):
        parquet = _verify_release(root, release)
        static_dir = root / release["static"]["dir"]
        files = {name: json.loads((static_dir / name).read_text()) for name in STATIC_FILES}
        if files["summary.json"]["run_id"] != release["run_id"]:
            raise SafeError(f"the static files of {day} belong to another run than the release record")
        summary = files["summary.json"]
        # Gold publishes only a verified primary factor; the site refuses anything else as a second line of defence.
        if not summary.get("factors") or not all(f.get("is_factor_verified") is True for f in summary["factors"]):
            raise SafeError(f"the factor set of {day} is not verified: nothing of it goes on the site")
        kinds = [k["code"] for k in summary["disclosure"]["kinds"]]
        route_airports = _airports(parquet, airports_csv)
        base = out / "days" / day
        sizes = {name: _write(base / name, value) for name, value in files.items()}
        legs = _legs(parquet, kinds)
        by_hour = legs.pop("by_hour")  # summed over all flights only, never per leg
        sizes["legs.json"] = _write(base / "legs.json", legs)
        sizes["analysis.json"] = _write(base / "analysis.json", analysis(files, legs, by_hour))
        sizes["airports.json"] = _write(base / "airports.json", {"day": day, "rows": route_airports})
        sizes["coverage.json"] = _write(base / "coverage.json", coverage(summary))
        days.append(
            {
                "day": day,
                "run_id": release["run_id"],
                "audit_bundle_sha256": release["audit_bundle_sha256"],
                "run_digest": release["run_digest"],
                "legs": summary["totals"]["legs"],
                "bytes": sizes,
            }
        )
    index = {"schema": SCHEMA, "days": days}
    _write(out / "index.json", index)
    return index
