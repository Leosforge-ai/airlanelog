"""A small data dir that looks like four published days with a route window built over them, for the tests of the site export and the fixtures of the site."""

import hashlib
import json
import os
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

import polars as pl

from airlanelog import disclosure, routewindow

D0 = date(2026, 12, 18)
DAYS = 4
SEEDS = {name: hashlib.sha256(name.encode()).hexdigest() for name in routewindow.rules()["method_seeds"]}
LEG = {
    "leg_key": pl.String, "aircraft_sk": pl.Int64, "calc_run_id": pl.String, "dep_date": pl.Date, "origin_icao": pl.String, "dest_icao": pl.String, "route_key": pl.String,
    "doc8643_typecode": pl.String, "body_class": pl.String, "operator_icao": pl.String, "origin_source": pl.String, "dest_source": pl.String, "fuel_track_coverage": pl.String,
    "fill_kinds": pl.List(pl.String), "fuel_quality_grade": pl.String, "comparable": pl.Boolean, "load_basis": pl.String, "intensity_null_reason": pl.String,
    "wtw_no_rf_kg": pl.Float64, "wtw_low_kg": pl.Float64, "wtw_high_kg": pl.Float64, "fuel_rel_uncertainty_pct": pl.Float64,
    "intensity_g_per_pkm_modelled": pl.Float64, "intensity_g_per_tkm_modelled": pl.Float64,
}
FLAGS = {"leg_key": pl.String, "load_grain": pl.String, "seat_basis": pl.String, "ocean_gap_share_pct": pl.Float64}
AIRPORTS_CSV = (
    "id,ident,type,name,latitude_deg,longitude_deg,elevation_ft,continent,iso_country,iso_region,municipality,scheduled_service,icao_code,iata_code\n"
    "1,EDDF,large_airport,Frankfurt Airport,50.026,8.558,364,EU,DE,DE-HE,Frankfurt,yes,EDDF,FRA\n"
    "2,EGLL,large_airport,London Heathrow Airport,51.471,-0.460,83,EU,GB,GB-ENG,London,yes,EGLL,LHR\n"
    "3,KJFK,large_airport,John F Kennedy International Airport,40.639,-73.779,13,NA,US,US-NY,New York,yes,KJFK,JFK\n"
    "4,LFPG,large_airport,Charles de Gaulle Airport,49.009,2.554,392,EU,FR,FR-IDF,Paris,yes,LFPG,CDG\n"
    "5,EHAM,large_airport,Amsterdam Airport Schiphol,52.309,4.764,-11,EU,NL,NL-NH,Amsterdam,yes,EHAM,AMS\n"
)
AIRLINES_DAT = '1,"Deutsche Lufthansa AG",\\N,"LH","DLH","LUFTHANSA","Germany","Y"\n2,"British Airways",\\N,"BA","BAW","SPEEDBIRD","United Kingdom","Y"\n'


def leg(day, run, origin, dest, typ, operator, aircraft, wtw=10000.0, pkm=100.0, comparable=True, coverage="FULL_LEG", kinds=("MODELLED_LOAD",), gap=None, grain="ROUTE"):
    key = str(uuid4())
    row = {"leg_key": key, "aircraft_sk": aircraft, "calc_run_id": run, "dep_date": day, "origin_icao": origin, "dest_icao": dest, "route_key": "-".join(sorted((origin, dest))),
           "doc8643_typecode": typ, "body_class": "NARROWBODY", "operator_icao": operator, "origin_source": "OBSERVED_SNAP", "dest_source": "OBSERVED_SNAP",
           "fuel_track_coverage": coverage, "fill_kinds": list(kinds), "fuel_quality_grade": "B", "comparable": comparable, "load_basis": "PRIOR", "intensity_null_reason": None,
           "wtw_no_rf_kg": wtw, "wtw_low_kg": wtw * 0.9, "wtw_high_kg": wtw * 1.05, "fuel_rel_uncertainty_pct": 11.0, "intensity_g_per_pkm_modelled": pkm, "intensity_g_per_tkm_modelled": 1000.0}
    return row, {"leg_key": key, "load_grain": grain, "seat_basis": "BTS_T100:CARRIER_TYPE", "ocean_gap_share_pct": gap}


def day_legs(day, run, i):
    """The legs of one day: EDDF-EGLL both ways (A320 comparable, A20N not comparable, two airlines), EGLL-KJFK with ocean gaps, and a route with too few flights."""
    out = []
    for n in range(4):
        out.append(leg(day, run, "EDDF", "EGLL", "A320", "DLH", 1 + n % 3, wtw=9000.0, pkm=100.0))
        out.append(leg(day, run, "EDDF", "EGLL", "A320", "BAW", 4 + n % 3, wtw=9000.0, pkm=100.0))
        out.append(leg(day, run, "EDDF", "EGLL", "A20N", "DLH", 7 + n % 2, wtw=6000.0, pkm=60.0, comparable=False, kinds=("NOT_COMPARABLE", "FUEL_CALIBRATED")))
        out.append(leg(day, run, "EGLL", "EDDF", "A320", "BAW", 4 + n % 3, wtw=9500.0, pkm=125.0))
    for n in range(4):
        out.append(leg(day, run, "EGLL", "KJFK", "B77W", "BAW", 20 + n % 3, wtw=170000.0, pkm=120.0, kinds=("OCEAN_GAP", "FUEL_CALIBRATED", "MODELLED_LOAD"), gap=50.0 + 5 * n + i))
    if i == 0:  # a route that flies once a day on one day only: far under the display rule
        out.append(leg(day, run, "LFPG", "EHAM", "A320", "DLH", 1, wtw=5000.0, pkm=90.0))
    return out


def build_root(tmp: Path, restated_day: int | None = 1) -> Path:
    """Four days D0..D0+3, one run each; with ``restated_day`` that day has an older run too, whose release record has the newer file time."""
    root = tmp / "lake"
    block = {
        "kinds": [{"code": c, "title": c.title(), "text": f"Text of {c}.", "legs": 3, "pct": 1.0} for c in disclosure.CODES], "general": ["General rule."], "intensity_rules": ["Rule."],
        "uncertainty": {"text": ["Uncertainty."], "grades": []}, "factor_verification": None, "fuel_models": {"types": []}, "load_cell_rule": {}, "ocean_gap": {"legs": 4}, "withheld": {"legs_withheld": 0},
        "sources": [{"day": "2026-12-18", "release_tag": "v1", "fallback": None}], "source_notes": [], "legs": 10,
    }
    for i in range(DAYS):
        day = D0 + timedelta(days=i)
        runs = [(f"{i:08d}-0000-4000-8000-000000000000", None)]
        if i == restated_day:
            runs = [(f"{i:08d}-0000-4000-8000-0000000000aa", None), (f"{i:08d}-0000-4000-8000-0000000000bb", f"{i:08d}-0000-4000-8000-0000000000aa")]
        for n, (run, supersedes) in enumerate(runs):
            rows = day_legs(day, run, i)
            if i == restated_day and n == 0:  # the superseded run's figures differ, so that using it by mistake would show
                rows = [({**a, "wtw_no_rf_kg": a["wtw_no_rf_kg"] * 2, "intensity_g_per_pkm_modelled": a["intensity_g_per_pkm_modelled"] * 3}, b) for a, b in rows]
            record = publish_run(root, day, run, supersedes, rows, block)
            if i == restated_day and n == 0:
                os.utime(record, (record.stat().st_atime + 1000, record.stat().st_mtime + 1000))  # the older run's record is the newest file
    return root


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish_run(root, day, run, supersedes, rows, block):
    d = day.isoformat()
    files = []
    for mart, schema, col in (("mart_leg_route_current", LEG, 0), ("mart_leg_flags_current", FLAGS, 1)):
        path = root / "gold" / mart / f"dep_date={d}" / f"run-{run}.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame([r[col] for r in rows], schema=schema).write_parquet(path)
        files.append({"path": str(path.relative_to(root)), "rows": len(rows), "bytes": path.stat().st_size, "sha256": sha(path)})
    static = root / "static" / f"dt={d}" / f"run-{run}"
    static.mkdir(parents=True, exist_ok=True)
    summary = {
        "day": d, "run_id": run, "totals": {"legs": len(rows), "legs_observed_segment_only": 0, "wtw_full_leg_kg": 1.0e6, "wtw_observed_segment_only_kg": 0.0},
        "regions": [{"region": "EU", "legs": 100, "pct_observed": 12.0, "pct_with_inferred": 10.0, "threshold_pct": 15.0, "gate_basis": "OBSERVED_PLUS_INFERRED", "open": True, "pct_without_neither": 11.0},
                    {"region": "AS", "legs": 200, "pct_observed": 80.0, "pct_with_inferred": 60.0, "threshold_pct": 15.0, "gate_basis": "OBSERVED_PLUS_INFERRED", "open": False, "pct_without_neither": 62.0}],
        "disclosure": block, "attribution": [{"id": "ADSBLOL", "licence": "ODbL-1.0", "text": "adsb.lol."}], "factors": [{"factor_standard": "ISO14083_CORSIA", "factor_version": "t", "is_factor_verified": True}],
    }
    (static / "summary.json").write_text(json.dumps(summary))
    bundle = root / "audit" / run / "audit_bundle.json"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text(json.dumps({"inputs": {"seed_digests": SEEDS, "load_priors_sha256": "a" * 64, "route_table_sha256": "b" * 64}, "code": {"airlanelog": "0.2.0"}}))
    manifest = root / "runs" / run / "pipeline_manifest.json"  # the publish time the site shows as "updated": the morning after the day
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"run_id": run, "day": d, "status": "PUBLISHED", "steps": {"publish": {"at": f"{(day + timedelta(days=2)).isoformat()}T08:30:00+00:00", "status": "done"}}}))
    record = root / "gold" / "_releases" / f"dep_date={d}" / f"release-{run}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"day": d, "run_id": run, "approval_ref": "r", "audit_bundle_sha256": sha(bundle), "files": files, "supersedes_run_id": supersedes,
                                  "static": {"dir": str(static.relative_to(root)), "bytes": 1}}))
    return record


def build_window(root: Path, days: int = DAYS):
    return routewindow.build(root, D0 + timedelta(days=days - 1), days)


def build_gap_window(root: Path):
    """The window of daily operation: six calendar days to D0+5, the first four published, the fifth waiting for approval, the sixth failed its quality check."""
    for i, state in ((4, {"status": "AWAITING_APPROVAL"}), (5, {"status": "QA_FAILED", "steps": {"qa": {"blocked": "gate 3 MASS_BALANCE_ALLOC"}}})):
        path = root / "work" / (D0 + timedelta(days=i)).isoformat() / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state))
    return routewindow.build(root, D0 + timedelta(days=5), 6, allow_missing=True)
