"""The data of the public site, built from a synthetic published release (the same files and schema as a real one)."""

import hashlib
import json
from pathlib import Path

import duckdb
import pytest

from airlanelog import sitedata
from airlanelog.errors import SafeError

ROOT = Path(__file__).resolve().parent.parent
RUN = "11111111-2222-3333-4444-555555555555"
DAY = "2026-12-18"
KINDS = ["INFERRED_AIRPORT", "PARTIAL_TRACK", "MODELLED_LOAD"]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pq(root, mart, select):
    path = root / f"gold/{mart}/dep_date={DAY}/run-{RUN}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db:
        db.execute(f"COPY ({select}) TO '{path}' (FORMAT parquet)")
    return path


def agg_row(**extra):
    base = {f"pct_fill_{k.lower()}": 0.0 for k in KINDS}
    return {"legs": 2, "legs_observed_segment_only": 1, "wtw_full_leg_kg": 1000.0, "wtw_full_leg_low_kg": 900.0, "wtw_full_leg_high_kg": 1100.0,
            "wtw_observed_segment_only_kg": 300.0, **base, **extra}


def build_release(tmp_path):
    """A synthetic published release with the files and schema of a real one."""
    root = tmp_path / "lake"
    legs = """SELECT * FROM (VALUES
        ('a'::VARCHAR, 101::BIGINT, TIMESTAMPTZ '2026-12-18 07:15:00+00', 1::BIGINT, 2::BIGINT, 'FULL_LEG', ['PARTIAL_TRACK']::VARCHAR[], 'B', 12.5, 900.5, 1100.5, 1000.25::DECIMAL(25,8), 'EXACT', 'ROUTE', NULL::VARCHAR, 55.5, 540.0),
        ('b', 102, TIMESTAMPTZ '2026-12-18 07:45:00+00', 1, 3, 'OBSERVED_SEGMENT_ONLY', ['INFERRED_AIRPORT','MODELLED_LOAD'], 'C', 20.0, 400.0, 600.0, 500.0, 'SYNONYM', 'CLASS_DISTANCE_DEFAULT', 'OBSERVED_SEGMENT_ONLY', NULL, NULL)
      ) t(leg_key, aircraft_sk, dep_ts_utc, origin_airport_sk, dest_airport_sk, fuel_track_coverage, fill_kinds, fuel_quality_grade, fuel_rel_uncertainty_pct,
          wtw_low_kg, wtw_high_kg, wtw_no_rf_kg, fuel_model_class, load_grain, intensity_null_reason, intensity_g_per_pkm_modelled, intensity_g_per_tkm_modelled)"""
    files = {
        "mart_leg_emissions_current": pq(root, "mart_leg_emissions_current", f"SELECT leg_key, aircraft_sk, dep_ts_utc, fuel_track_coverage, fill_kinds, fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg, wtw_no_rf_kg FROM ({legs})"),
        "mart_leg_flags_current": pq(root, "mart_leg_flags_current", f"SELECT leg_key, fuel_model_class, load_grain, intensity_null_reason, intensity_g_per_pkm_modelled, intensity_g_per_tkm_modelled FROM ({legs})"),
        "mart_emissions_by_route_day": pq(
            root, "mart_emissions_by_route_day",
            """SELECT * FROM (VALUES ('EDDF','EGLL',3,1,1500.0,500.0,1400.0,1600.0), ('EGLL','EDDF',2,0,800.0,0.0,700.0,900.0)) t(origin_icao, dest_icao, legs, legs_observed_segment_only,
               wtw_full_leg_kg, wtw_observed_segment_only_kg, wtw_full_leg_low_kg, wtw_full_leg_high_kg)""",
        ),
    }
    static = root / "static" / f"dt={DAY}" / f"run-{RUN}"
    static.mkdir(parents=True)
    disclosure = {"kinds": [{"code": k, "title": k, "text": k, "legs": 1, "pct": 50.0} for k in KINDS], "general": [], "intensity_rules": [], "uncertainty": {"text": [], "grades": []}, "factor_verification": None, "sources": [], "source_notes": [], "legs": 2, "version": "t"}
    rows = [{"icao_airline_code": "DLH", **agg_row()}]
    summary = {
        "day": DAY, "run_id": RUN, "totals": {"legs": 2, "legs_observed_segment_only": 1, "wtw_full_leg_kg": 1000.0, "wtw_observed_segment_only_kg": 300.0},
        "regions": [
            {"region": "EU", "legs": 100, "pct_observed": 20.0, "pct_with_inferred": 10.0, "threshold_pct": 15.0, "gate_basis": "OBSERVED_PLUS_INFERRED", "open": True, "pct_without_neither": 11.0},
            {"region": "AS", "legs": 200, "pct_observed": 80.0, "pct_with_inferred": 60.0, "threshold_pct": 15.0, "gate_basis": "OBSERVED_PLUS_INFERRED", "open": False, "pct_without_neither": 62.0},
        ],
        "disclosure": disclosure, "attribution": [], "factors": [{"factor_standard": "ISO14083_CORSIA", "factor_version": "t", "is_factor_verified": True}], "units": "kg CO2e", "load_note": "x", "routes_listed": 1, "routes_total": 2, "totals_note": "x",
    }
    for name, value in {
        "summary.json": summary,
        "operators.json": {"day": DAY, "disclosure": disclosure, "rows": rows},
        "types.json": {"day": DAY, "disclosure": disclosure, "rows": [{"doc8643_typecode": "A320", "body_class": "NARROWBODY", **agg_row()}]},
        "routes.json": {"day": DAY, "disclosure": disclosure, "limit": 500, "total": 2, "rows": [{"origin_icao": "EDDF", "dest_icao": "EGLL", **agg_row()}]},
    }.items():
        (static / name).write_text(json.dumps(value))
    audit = root / "audit" / RUN / "audit_bundle.json"
    audit.parent.mkdir(parents=True)
    audit.write_text("{}")
    record = {
        "run_id": RUN, "day": DAY, "audit_bundle_sha256": sha(audit), "run_digest": "d" * 64, "approval_ref": "x", "supersedes_run_id": None, "code_override": [],
        "static": {"bytes": 1, "dir": f"static/dt={DAY}/run-{RUN}"},
        "files": [{"path": str(p.relative_to(root)), "sha256": sha(p), "rows": 2, "bytes": 1, "disclosure": ""} for p in files.values()],
    }
    path = root / "gold/_releases" / f"dep_date={DAY}" / f"release-{RUN}.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record))
    return root


@pytest.fixture
def release(tmp_path):
    return build_release(tmp_path)


def test_the_export_writes_every_file_of_the_day_and_an_index(release, tmp_path):
    out = tmp_path / "site-data"
    index = sitedata.export_site_data(release, out)
    assert [d["day"] for d in index["days"]] == [DAY] and index["days"][0]["legs"] == 2
    assert json.loads((out / "index.json").read_text()) == index
    assert sorted(p.name for p in (out / "days" / DAY).iterdir()) == sorted(
        ["summary.json", "routes.json", "operators.json", "types.json", "legs.json", "airports.json", "coverage.json", "analysis.json"]
    )


def test_legs_carry_rounded_figures_but_no_identifier_airport_or_time_of_day(release, tmp_path):
    out = tmp_path / "site-data"
    sitedata.export_site_data(release, out)
    legs = json.loads((out / "days" / DAY / "legs.json").read_text())
    assert legs["n"] == 2 and set(legs["columns"]) == set(sitedata.LEG_COLUMNS) and "hour" not in legs["columns"] and "by_hour" not in legs
    # two significant digits: 1000.2 kg cannot be matched exactly to an airport or route with a single flight
    assert legs["columns"]["wtw_kg"] == [500.0, 1000.0]
    # the hour of departure only summed over all flights, with the exact figures
    analysis = json.loads((out / "days" / DAY / "analysis.json").read_text())
    hours = {h["hour"]: h for h in analysis["by_hour"] if h["legs"]}
    assert list(hours) == [7] and hours[7]["legs"] == 2 and len(analysis["by_hour"]) == 24
    assert hours[7]["full_leg_kg"] == 1000.2  # the exact Gold figure of the fully observed leg
    text = (out / "days" / DAY / "legs.json").read_text()
    for forbidden in ("leg_key", "aircraft", "airport", "07:15", "07:45", "2026-12-18T"):
        assert forbidden not in text
    # the flags are a bit mask over the order of the disclosure kinds
    kinds = legs["dictionaries"]["kinds"]
    decoded = [[k for i, k in enumerate(kinds) if mask >> i & 1] for mask in legs["columns"]["kinds"]]
    assert sorted(map(sorted, decoded)) == [["INFERRED_AIRPORT", "MODELLED_LOAD"], ["PARTIAL_TRACK"]]
    assert legs["columns"]["g_per_pkm"] == [None, 55.5] and legs["dictionaries"]["null_reason"] == ["OBSERVED_SEGMENT_ONLY"]


def test_airports_add_up_the_route_day_mart_with_full_and_partial_legs_apart(release, tmp_path):
    out = tmp_path / "site-data"
    airports = tmp_path / "airports.csv"
    airports.write_text("id,ident,type,name,latitude_deg,longitude_deg,elevation_ft,continent,iso_country,iso_region,municipality,scheduled_service,icao_code\n"
                        "1,EDDF,large_airport,Frankfurt Main,50,8,364,EU,DE,DE-HE,Frankfurt,yes,EDDF\n")
    sitedata.export_site_data(release, out, airports)
    rows = {r["icao"]: r for r in json.loads((out / "days" / DAY / "airports.json").read_text())["rows"]}
    assert rows["EDDF"]["dep_legs"] == 3 and rows["EDDF"]["dep_full_leg_kg"] == 1500.0 and rows["EDDF"]["arr_legs"] == 2 and rows["EDDF"]["arr_full_leg_kg"] == 800.0
    assert rows["EDDF"]["name"] == "Frankfurt Main" and rows["EDDF"]["continent"] == "EU" and rows["EGLL"]["name"] is None


def test_coverage_says_how_many_legs_must_get_an_airport_to_open_a_region(release, tmp_path):
    out = tmp_path / "site-data"
    sitedata.export_site_data(release, out)
    rows = {r["region"]: r for r in json.loads((out / "days" / DAY / "coverage.json").read_text())["regions"]}
    assert rows["EU"]["open"] and rows["EU"]["legs_to_resolve_to_open"] == 0 and rows["EU"]["inferred_by_route_table_legs"] == 10
    # 200 legs, 60% unknown with inferred airports, limit 15%: 45% of 200 legs, 90 legs, have to be resolved
    assert rows["AS"]["legs_to_resolve_to_open"] == 90 and rows["AS"]["unknown_with_inferred_legs"] == 120


def test_analysis_sums_the_published_rows(release, tmp_path):
    out = tmp_path / "site-data"
    sitedata.export_site_data(release, out)
    a = json.loads((out / "days" / DAY / "analysis.json").read_text())
    assert a["totals"]["full_leg_kg"] == 1000.0 and a["totals"]["full_leg_low_kg"] == 900.0 and a["totals"]["partial_kg"] == 300.0
    assert [b["body_class"] for b in a["by_body_class"]] == ["NARROWBODY"] and a["by_body_class"][0]["partial_kg"] == 300.0


def test_a_changed_gold_file_or_audit_bundle_or_foreign_static_files_stop_the_export(release, tmp_path):
    gold = next(release.glob("gold/mart_leg_flags_current/*/*.parquet"))
    original = gold.read_bytes()
    gold.write_bytes(original + b"x")
    with pytest.raises(SafeError, match="does not match its release record"):
        sitedata.export_site_data(release, tmp_path / "a")
    gold.write_bytes(original)
    (release / "audit" / RUN / "audit_bundle.json").write_text("{ }")
    with pytest.raises(SafeError, match="audit bundle"):
        sitedata.export_site_data(release, tmp_path / "b")
    (release / "audit" / RUN / "audit_bundle.json").write_text("{}")
    summary = next(release.glob("static/*/*/summary.json"))
    data = json.loads(summary.read_text())
    summary.write_text(json.dumps({**data, "run_id": "other"}))
    with pytest.raises(SafeError, match="another run"):
        sitedata.export_site_data(release, tmp_path / "c")


def test_a_field_that_looks_like_an_identifier_is_refused_at_any_depth(release, tmp_path):
    routes = next(release.glob("static/*/*/routes.json"))
    data = json.loads(routes.read_text())
    data["rows"][0]["callsign"] = "DLH123"
    routes.write_text(json.dumps(data))
    with pytest.raises(SafeError, match="identifier-like"):
        sitedata.export_site_data(release, tmp_path / "d")
    assert sitedata.forbidden_keys({"a": [{"icao24": 1}], "ok": {"aircraft_sk": 2, "leg_key": 3, "registration": 4}}) == ["/a[0]/icao24", "/ok/aircraft_sk", "/ok/leg_key", "/ok/registration"]
    assert sitedata.forbidden_keys({"origin_icao": "EDDF", "icao_airline_code": "DLH", "legs": 3}) == []


def test_nothing_published_means_nothing_to_export(tmp_path):
    with pytest.raises(SafeError, match="no published day"):
        sitedata.export_site_data(tmp_path, tmp_path / "out")


def test_the_fixture_of_the_site_tests_is_what_the_exporter_writes(release, tmp_path):
    """site/tests/fixtures/published is the export of this synthetic release, so the site tests read files of the real schema."""
    out = tmp_path / "site-data"
    sitedata.export_site_data(release, out)
    fixture = ROOT / "site/tests/fixtures/published"
    produced = sorted(p.relative_to(out) for p in out.rglob("*.json"))
    assert produced == sorted(p.relative_to(fixture) for p in fixture.rglob("*.json"))
    for rel in produced:
        assert json.loads((out / rel).read_text()) == json.loads((fixture / rel).read_text()), f"{rel} differs: regenerate with tests/make_site_fixture.py"


def test_a_day_with_an_unverified_factor_set_is_refused(release, tmp_path):
    summary = next(release.glob("static/*/*/summary.json"))
    data = json.loads(summary.read_text())
    for factors in ([], [{"factor_standard": "ISO14083_CORSIA", "factor_version": "t", "is_factor_verified": False}]):
        summary.write_text(json.dumps({**data, "factors": factors}))
        with pytest.raises(SafeError, match="not verified"):
            sitedata.export_site_data(release, tmp_path / "out")
