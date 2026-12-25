"""The data of the public site (R4a): the route comparison, built from the route window and the releases it names."""

import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest
import windowfixture
from windowfixture import AIRLINES_DAT, AIRPORTS_CSV, D0, build_root, build_window

from airlanelog import disclosure, routewindow, sitedata
from airlanelog.errors import SafeError

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def lake(tmp_path):
    root = build_root(tmp_path)
    build_window(root)
    (tmp_path / "airports.csv").write_text(AIRPORTS_CSV)
    (tmp_path / "airlines.dat").write_text(AIRLINES_DAT)
    return root


def export(lake, tmp_path, name="out", **kw):
    out = tmp_path / name
    index = sitedata.export_site_data(lake, out, tmp_path / "airports.csv", tmp_path / "airlines.dat", **kw)
    return out, index


def load(out, rel):
    return json.loads((out / rel).read_text())


def test_the_export_writes_the_window_as_routes_types_operators_days_and_a_method_block(lake, tmp_path):
    out, index = export(lake, tmp_path)
    assert index["window"] == {"start": "2026-12-18", "end": "2026-12-21", "days": 4, "updated_at": "2026-12-23T08:30:00+00:00"} and [d["day"] for d in index["days"]] == ["2026-12-18", "2026-12-19", "2026-12-20", "2026-12-21"]
    names = sorted(str(p.relative_to(out)) for p in out.rglob("*.json"))
    assert {"index.json", "meta.json", "search.json", "types/index.json", "operators/index.json", "routes/EDDF-EGLL.json", "routes/EGLL-KJFK.json", "types/A320.json", "operators/DLH.json", "days/2026-12-18.json"} <= set(names)
    assert not [n for n in names if "leg" in n or "hour" in n or "analysis" in n]  # no single flight, no hour of the day
    assert index["bytes"] == sum(p.stat().st_size for p in out.rglob("*.json") if p != out / "index.json")


def test_a_route_file_has_both_directions_each_with_types_operators_spread_and_fill_shares(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    route = load(out, "routes/EDDF-EGLL.json")
    assert route["route_key"] == "EDDF-EGLL" and route["band"] == "short" and 600 < route["distance_km"] < 700
    assert set(route["airports"]) == {"EDDF", "EGLL"} and route["airports"]["EDDF"]["iata"] == "FRA" and route["airports"]["EGLL"]["city"] == "London"
    east, west = route["directions"]
    assert (east["origin"], east["dest"]) == ("EDDF", "EGLL") and (west["origin"], west["dest"]) == ("EGLL", "EDDF")
    cell = east["route"]
    assert cell["flights"] == 4 * 3 * 4 and cell["days"] == 4 and cell["compared"] and cell["g_per_pkm"]["median"] == 100.0
    assert cell["g_per_pkm"]["p25"] <= cell["g_per_pkm"]["median"] <= cell["g_per_pkm"]["p75"] and cell["method_band_pct"] == 11.0
    assert cell["fills"]["MODELLED_LOAD"] > 0 and cell["load_layers"] == {"ROUTE": 100.0}
    types = {t["type"]: t for t in east["types"]}
    assert types["A320"]["group"] == "same" and types["A320"]["vs_route_pct"] == 0.0 and types["A320"]["name"] == "Airbus A320"
    assert {o["operator"]: o["name"] for o in east["operators"]} == {"DLH": "Deutsche Lufthansa AG", "BAW": "British Airways"}


def test_a_type_that_is_not_comparable_is_listed_with_its_reason_and_never_grouped(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    east = load(out, "routes/EDDF-EGLL.json")["directions"][0]
    neo = next(t for t in east["types"] if t["type"] == "A20N")
    assert neo["compared"] is False and neo["group"] is None and neo["vs_route_pct"] is None and neo["g_per_pkm"]["median"] is None
    assert "Runs on the A320 model" in neo["not_compared_reason"] and neo["total_co2e_kg"] > 0 and neo["flights"] == 16  # inside the totals
    assert east["route"]["pct_not_comparable"] == pytest.approx(100 * 16 / 48, abs=0.1)
    index = {r["code"]: r for r in load(out, "types/index.json")["rows"]}
    assert index["A20N"]["not_ranked_reason"] and index["A20N"]["bands"] == {} and index["A320"]["not_ranked_reason"] is None and "short" in index["A320"]["bands"]
    short = index["A320"]["bands"]["short"]
    assert short["median"] == 100.0 and short["p25"] <= short["median"] <= short["p75"] and short["flights"] >= 10 and short["method_band_pct"] == 11.0
    assert load(out, "types/A20N.json")["not_ranked_reason"]


def test_the_groups_use_the_threshold_of_the_seed(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    west = load(out, "routes/EDDF-EGLL.json")["directions"][1]  # one airline, one type: 125 g per passenger, the route median
    assert west["types"][0]["group"] == "same"
    assert sitedata._group(None, 100.0, 15.0) == (None, None) and sitedata._group(90.0, None, 15.0) == (None, None)
    assert routewindow.rules()["group_threshold_pct"] == 15.0
    assert load(out, "meta.json")["window"]["group_threshold_pct"] == 15.0


def test_a_type_14_15_and_16_percent_from_the_route_median_in_both_directions(lake, tmp_path):
    t = float(routewindow.rules()["group_threshold_pct"])
    assert t == 15.0
    # below the median: 14% and exactly 15% are the same group (the rule is "more than"), 16% is clearly lower
    assert sitedata._group(86.0, 100.0, t) == ("same", -14.0)
    assert sitedata._group(85.0, 100.0, t) == ("same", -15.0)  # 85 / 100 - 1 is -0.15000000000000002 in floating point
    assert sitedata._group(84.0, 100.0, t) == ("lower", -16.0)
    # above the median
    assert sitedata._group(114.0, 100.0, t) == ("same", 14.0)
    assert sitedata._group(115.0, 100.0, t) == ("same", 15.0)
    assert sitedata._group(116.0, 100.0, t) == ("higher", 16.0)
    # other reference values, both sides, so the boundary does not depend on one float
    for ref in (61.0, 97.3, 122.0, 678.0, 0.37):
        assert sitedata._group(ref * 0.85, ref, t)[0] == "same" and sitedata._group(ref * 1.15, ref, t)[0] == "same"
        assert sitedata._group(ref * 0.849, ref, t)[0] == "lower" and sitedata._group(ref * 1.151, ref, t)[0] == "higher"


def test_a_transatlantic_route_shows_the_ocean_gap_share(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    route = load(out, "routes/EGLL-KJFK.json")
    assert route["band"] == "long" and route["directions"][0]["route"]["ocean_gap_share_pct"]["median"] > 50
    assert route["directions"][0]["route"]["fills"]["OCEAN_GAP"] == 100.0
    assert "ocean_gap_share_pct" not in load(out, "routes/EDDF-EGLL.json")["directions"][0]["route"]


def test_a_cell_under_the_display_rule_is_nowhere_in_the_data(lake, tmp_path):
    out, index = export(lake, tmp_path)
    assert not (out / "routes" / "EHAM-LFPG.json").exists()
    everything = "\n".join(p.read_text() for p in out.rglob("*.json"))
    assert "EHAM" not in everything and "LFPG" not in everything and "Schiphol" not in everything  # not in the index, not in a day, not in a search
    assert sum(r["flights"] for r in load(out, "search.json")["routes"] if r["key"] == "EDDF-EGLL") > 0
    # the counts of suppressed cells are published, the cells are not
    meta = load(out, "meta.json")["window"]
    assert meta["cells_suppressed"]["ROUTE"]["cells"] == 1 and meta["rules"] == {"min_flights": 10, "min_days": 3, "min_aircraft": 2}
    assert index["routes"] == 2


def test_every_type_and_operator_row_passes_the_rule_itself(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    for kind in ("types", "operators"):
        for path in (out / kind).glob("*.json"):
            if path.name == "index.json":
                continue
            for band in json.loads(path.read_text())["bands"].values():
                assert band["flights"] >= 10 and band["days"] >= 3 and band["aircraft"] >= 2, path.name


def test_no_identifier_key_and_no_single_flight_in_any_file(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    for path in out.rglob("*.json"):
        assert not sitedata.forbidden_keys(json.loads(path.read_text())), path
    text = "\n".join(p.read_text() for p in out.rglob("*.json"))
    for forbidden in ("leg_key", "aircraft_sk", "icao24", "registration", "callsign", "dep_date", "2026-12-18T"):
        assert forbidden not in text, forbidden
    assert sitedata.forbidden_keys({"a": [{"icao24": 1}], "ok": {"aircraft_sk": 2, "leg_key": 3, "registration": 4}}) == ["/a[0]/icao24", "/ok/aircraft_sk", "/ok/leg_key", "/ok/registration"]
    assert sitedata.forbidden_keys({"origin_icao": "EDDF", "operator": "DLH", "flights": 3}) == []


def test_each_day_is_read_by_release_record_not_by_file_time(lake, tmp_path):
    """Day 2 has two runs; the record of the superseded run is the newest file. The run nothing supersedes counts, its figures are the ones shown."""
    out, _ = export(lake, tmp_path)
    day = load(out, "days/2026-12-19.json")
    assert day["run_id"].endswith("0000000000bb") and day["supersedes_run_id"].endswith("0000000000aa")
    cell = load(out, "routes/EDDF-EGLL.json")["directions"][0]["route"]
    assert cell["g_per_pkm"]["median"] == 100.0  # the superseded run would have tripled it
    assert [r["run_id"][-2:] for r in load(out, "meta.json")["window"]["runs"]] == ["00", "bb", "00", "00"]


def test_a_window_built_from_a_run_that_is_no_longer_current_is_refused(lake, tmp_path):
    from windowfixture import day_legs, publish_run

    newer = "00000002-0000-4000-8000-0000000000cc"
    day = D0.replace(day=20)
    publish_run(lake, day, newer, "00000002-0000-4000-8000-000000000000", day_legs(day, newer, 2), json.loads((next(lake.glob("static/dt=2026-12-18/*/summary.json"))).read_text())["disclosure"])
    with pytest.raises(SafeError, match="current run of that day is 00000002"):
        export(lake, tmp_path)


def test_windows_of_several_lengths_for_one_end_day_are_refused_unless_one_is_named(lake, tmp_path):
    routewindow.build(lake, D0 + timedelta(days=3), 3)  # the same end day, another length
    with pytest.raises(SafeError, match="several lengths"):
        export(lake, tmp_path)
    _out, index = export(lake, tmp_path, "named", days=4)
    assert index["window"]["days"] == 4
    with pytest.raises(SafeError, match="no route window"):
        sitedata.export_site_data(lake / "nowhere", tmp_path / "x")


def test_a_changed_window_file_or_gold_file_or_audit_bundle_stops_the_export(lake, tmp_path):
    window = next(lake.glob("gold/mart_route_window/*/*/mart_route_window.parquet"))
    original = window.read_bytes()
    window.write_bytes(original + b"x")
    with pytest.raises(SafeError, match="window file does not match"):
        export(lake, tmp_path, "a")
    window.write_bytes(original)
    mart = next(lake.glob("gold/mart_leg_route_current/dep_date=2026-12-20/*.parquet"))
    data = mart.read_bytes()
    mart.write_bytes(data + b"x")
    with pytest.raises(SafeError, match="does not match its release record"):
        export(lake, tmp_path, "b")
    mart.write_bytes(data)
    bundle = next(lake.glob("audit/00000003*/audit_bundle.json"))
    text = bundle.read_text()
    bundle.write_text(text + " ")
    with pytest.raises(SafeError, match="audit bundle"):
        export(lake, tmp_path, "c")


def test_a_day_with_an_unverified_factor_set_is_refused(lake, tmp_path):
    summary = next(lake.glob("static/dt=2026-12-21/*/summary.json"))
    data = json.loads(summary.read_text())
    summary.write_text(json.dumps({**data, "factors": []}))
    with pytest.raises(SafeError, match="not verified"):
        export(lake, tmp_path)


def test_search_lists_airports_with_codes_names_and_cities_and_the_routes_of_the_window(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    search = load(out, "search.json")
    airports = {a["icao"]: a for a in search["airports"]}
    assert airports["KJFK"] == {"icao": "KJFK", "iata": "JFK", "name": "John F Kennedy International Airport", "city": "New York", "country": "US"}
    assert {(r["origin"], r["dest"]) for r in search["routes"]} == {("EDDF", "EGLL"), ("EGLL", "EDDF"), ("EGLL", "KJFK")}
    assert all(r["key"] == "-".join(sorted((r["origin"], r["dest"]))) for r in search["routes"])


def test_day_files_carry_the_gate_of_every_region_and_the_counts_of_filled_in_kinds(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    day = load(out, "days/2026-12-18.json")
    regions = {r["region"]: r for r in day["regions"]}
    assert regions["EU"]["open"] and regions["AS"]["open"] is False and regions["AS"]["legs_to_resolve_to_open"] == 90
    assert day["kinds"]["OCEAN_GAP"] == 3 and "ocean_gap" in day


def test_the_method_block_names_every_kind_with_its_share_in_the_window(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    meta = load(out, "meta.json")
    assert [k["code"] for k in meta["kinds"]] == list(disclosure.CODES)
    shares = {k["code"]: k["window_pct"] for k in meta["kinds"]}
    assert shares["OCEAN_GAP"] > 0 and shares["NOT_COMPARABLE"] > 0 and shares["FUEL_CALIBRATED"] > 0 and shares["INFERRED_AIRPORT"] == 0
    assert meta["window"]["method_sha256"] and meta["attribution"][0]["id"] == "ADSBLOL"


def test_the_fixture_of_the_site_tests_is_what_the_exporter_writes(tmp_path):
    """site/tests/fixtures/published is the export of this synthetic window, so the site tests read files of the real schema."""
    root = build_root(tmp_path)
    windowfixture.build_gap_window(root)
    (tmp_path / "airports.csv").write_text(AIRPORTS_CSV)
    (tmp_path / "airlines.dat").write_text(AIRLINES_DAT)
    out = tmp_path / "site-data"
    sitedata.export_site_data(root, out, tmp_path / "airports.csv", tmp_path / "airlines.dat")
    fixture = ROOT / "site/tests/fixtures/published"
    produced = sorted(p.relative_to(out) for p in out.rglob("*.json"))
    assert produced == sorted(p.relative_to(fixture) for p in fixture.rglob("*.json"))
    for rel in produced:
        assert json.loads((out / rel).read_text()) == json.loads((fixture / rel).read_text()), f"{rel} differs: regenerate with tests/make_site_fixture.py"


def test_the_size_of_the_data_stays_small_enough_for_a_static_host(lake, tmp_path):
    out, index = export(lake, tmp_path)
    assert index["files"] < 20000 and max(p.stat().st_size for p in out.rglob("*.json")) < 300_000 and hashlib and re


def test_the_type_mix_of_an_airline_gives_no_counts_and_only_types_that_meet_the_rule(tmp_path, monkeypatch):
    """An airline by aircraft type across routes is not a window cell. A type flown by one aircraft must not appear, and no count may let it be
    computed back from the airline's total (review: LOT's E75L, 33 flights by one aircraft, was listed with its count)."""
    import windowfixture

    plain = windowfixture.day_legs

    def one_airframe(day, run, i):  # DLH's A20N flown by a single aircraft
        return [({**a, "aircraft_sk": 7}, b) if a["doc8643_typecode"] == "A20N" else (a, b) for a, b in plain(day, run, i)]

    for name, legs in (("normal", plain), ("single", one_airframe)):
        monkeypatch.setattr(windowfixture, "day_legs", legs)
        root = windowfixture.build_root(tmp_path / name)
        windowfixture.build_window(root)
        (tmp_path / "airports.csv").write_text(AIRPORTS_CSV)
        (tmp_path / "airlines.dat").write_text(AIRLINES_DAT)
        out = tmp_path / f"out-{name}"
        sitedata.export_site_data(root, out, tmp_path / "airports.csv", tmp_path / "airlines.dat")
        mix = load(out, "operators/DLH.json")["type_mix"]
        assert all(set(t) == {"type", "name"} for t in mix)
        assert {t["type"] for t in mix} == ({"A320", "A20N"} if name == "normal" else {"A320"})


def test_the_independent_site_check_passes_on_an_export_and_catches_a_leak(lake, tmp_path):
    from airlanelog import sitecheck

    out, _ = export(lake, tmp_path)
    assert sitecheck.check(lake, out) == []
    path = out / "operators" / "DLH.json"
    body = json.loads(path.read_text())
    body["type_mix"] = [{**t, "flights": 16} for t in body["type_mix"]] + [{"type": "B738", "name": "x"}]
    body["callsign"] = "DLH123"
    path.write_text(json.dumps(body))
    route = out / "routes" / "EDDF-EGLL.json"
    r = json.loads(route.read_text())
    r["directions"][0]["route"]["flights"] += 1
    route.write_text(json.dumps(r))
    found = "\n".join(sitecheck.check(lake, out))
    for needle in ("identifier key /callsign", "identifier-like value /callsign = DLH123", "type mix carries ['flights']", "type B738 is under the rule", "against the file"):
        assert needle in found, needle


# --- regions of the type and airline pages ------------------------------------------------------------------------------------------------


def test_the_regions_of_a_type_and_an_airline_are_exported_per_region_and_pass_the_rule_themselves(lake, tmp_path):
    out, _ = export(lake, tmp_path)
    rules = routewindow.rules()
    a320 = load(out, "types/A320.json")
    assert set(a320["regions"]) == {"europe"} and a320["regions"]["europe"]["short"]["flights"] == a320["bands"]["short"]["flights"]
    b77w = load(out, "types/B77W.json")
    cell = b77w["regions"]["intercontinental"]["long"]
    assert cell["ocean_gap_share_pct"] > 50 and "ocean_gap_share_pct" not in a320["regions"]["europe"]["short"], "the ocean gap share is on intercontinental cells only"
    assert load(out, "types/A20N.json")["regions"] == {}, "a type that is not ranked has no region cell"
    for folder in ("types", "operators"):
        for row in load(out, f"{folder}/index.json")["rows"]:
            if row["not_ranked_reason"]:
                assert row["regions"] == {}
            for region, bands in row["regions"].items():
                for band, f in bands.items():
                    assert f["flights"] >= rules["min_flights"] and f["days"] >= rules["min_days"] and f["aircraft"] >= rules["min_aircraft"], (row["code"], region, band)
    meta = load(out, "meta.json")["regions"]
    assert [(r["region"], r["label"], r["types"], r["airlines"]) for r in meta] == [("europe", "Europe", 1, 2), ("intercontinental", "Intercontinental", 1, 1)]


def test_a_held_back_region_cannot_be_computed_as_the_global_figure_minus_the_shown_regions():
    import duckdb

    rules = routewindow.rules()  # 10 flights, 3 days, 2 aircraft

    def table(db, legs):
        db.execute("CREATE TEMP TABLE sel(code VARCHAR, band VARCHAR, region VARCHAR, comp BOOLEAN, dep_date INT, aircraft_sk INT, route_key VARCHAR, "
                   "intensity_g_per_pkm_modelled DOUBLE, wtw_no_rf_kg DOUBLE, fuel_rel_uncertainty_pct DOUBLE, fuel_track_coverage VARCHAR, ocean_gap_share_pct DOUBLE)")
        i = 0
        for region, n in legs:
            for _ in range(n):
                db.execute("INSERT INTO sel VALUES ('X','short',?,TRUE,?,?,?,100,1000,11,'FULL_LEG',NULL)", [region, i % 4, i % 5, f"{region}-r"])
                i += 1

    def cells(legs):
        db = duckdb.connect()
        table(db, legs)
        return sorted(sitedata.region_cells(db, "code", "X", "short", rules))

    assert cells([("europe", 20), ("north_america", 20), ("oceania", 12)]) == ["europe", "north_america", "oceania"], "every region passes and nothing is left over"
    # Oceania has 4 flights and is held back; with Europe and North America shown, Oceania = global - shown would be 4 flights. One more region goes into the remainder.
    assert cells([("europe", 20), ("north_america", 30), ("oceania", 4)]) == ["north_america"]
    assert cells([("europe", 20), ("north_america", 20), ("oceania", 4)]) == ["north_america"], "the smaller shown region joins the remainder (ties by name)"
    assert cells([("europe", 20), ("oceania", 4)]) == [], "a region of 4 beside one of 20: neither can be shown, the 20 minus the global would give the 4"
    assert cells([("europe", 20), ("unknown", 3)]) == [], "flights of unknown airports count in the remainder too"
    assert cells([("europe", 20)]) == ["europe"], "one region that is the whole global figure hides nothing"
    assert cells([("europe", 9), ("north_america", 9)]) == [], "no region passes: no region is shown"
    # the remainder must also pass on days and aircraft, not only flights: 12 flights of one day and one aircraft are not enough
    db = duckdb.connect()
    table(db, [("europe", 20)])
    for _ in range(12):
        db.execute("INSERT INTO sel VALUES ('X','short','oceania',TRUE,1,1,'oc-r',100,1000,11,'FULL_LEG',NULL)")
    assert sorted(sitedata.region_cells(db, "code", "X", "short", rules)) == [], "Oceania fails days and aircraft, so Europe cannot be shown beside it"


def test_the_site_check_catches_a_region_cell_under_the_rule_and_a_computable_remainder(lake, tmp_path):
    from airlanelog import sitecheck

    out, _ = export(lake, tmp_path)
    path = out / "types" / "A320.json"
    body = json.loads(path.read_text())
    cell = body["regions"]["europe"]["short"]
    body["regions"]["europe"]["short"] = {**cell, "days": 1}
    path.write_text(json.dumps(body))
    assert "europe short: a region cell under the rule" in "\n".join(sitecheck.check(lake, out))
    body["regions"]["europe"]["short"] = {**cell, "flights": body["bands"]["short"]["flights"] - 3}
    path.write_text(json.dumps(body))
    assert "leaves 3 flights, computable" in "\n".join(sitecheck.check(lake, out))
    body["regions"]["europe"]["short"] = cell
    body["not_ranked_reason"] = "x"
    path.write_text(json.dumps(body))
    assert "not ranked has region cells" in "\n".join(sitecheck.check(lake, out))


def test_the_site_check_recomputes_region_cells_from_gold(lake, tmp_path):
    """Review: the check of the region cells must not trust the files: a region cell whose counts are not Gold's is found from the leg marts
    (the remainder rule itself is tested on the exporter's guard above)."""
    from airlanelog import sitecheck

    out, _ = export(lake, tmp_path)
    assert sitecheck.check(lake, out) == []
    path = out / "operators" / "BAW.json"
    body = json.loads(path.read_text())
    body["regions"]["europe"]["short"]["aircraft"] = 9  # counts that are not Gold's
    path.write_text(json.dumps(body))
    found = "\n".join(sitecheck.check(lake, out))
    assert "operators/BAW.json europe short: region cell (32, 4, 9) against Gold (32, 4, 3)" in found
