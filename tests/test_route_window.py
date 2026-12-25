"""R3: the route window, its display rule and its refusals, on fixtures that look like published days."""

import hashlib
import json
from datetime import date, timedelta
from itertools import count
from pathlib import Path
from uuid import uuid4

import duckdb
import polars as pl
import pytest

from airlanelog import disclosure, routewindow
from airlanelog.errors import SafeError

RULES = routewindow.rules()
SCHEMA = {
    "leg_key": pl.String, "aircraft_sk": pl.Int64, "calc_run_id": pl.String, "dep_date": pl.Date, "origin_icao": pl.String, "dest_icao": pl.String,
    "route_key": pl.String, "doc8643_typecode": pl.String, "body_class": pl.String, "operator_icao": pl.String, "fuel_track_coverage": pl.String,
    "fill_kinds": pl.List(pl.String), "fuel_quality_grade": pl.String, "comparable": pl.Boolean, "wtw_no_rf_kg": pl.Float64, "wtw_low_kg": pl.Float64,
    "wtw_high_kg": pl.Float64, "fuel_rel_uncertainty_pct": pl.Float64, "intensity_g_per_pkm_modelled": pl.Float64, "intensity_g_per_tkm_modelled": pl.Float64,
}
SEEDS = {name: hashlib.sha256(name.encode()).hexdigest() for name in RULES["method_seeds"]}
D0 = date(2026, 12, 18)
_aircraft = count(1)


def leg(day, run, origin="EDDF", dest="EGLL", typ="A320", operator="DLH", aircraft=1, wtw=10000.0, pkm=100.0, tkm=1000.0, coverage="FULL_LEG",
        comparable=True, kinds=("MODELLED_LOAD",)):
    return {
        "leg_key": str(uuid4()), "aircraft_sk": aircraft, "calc_run_id": run, "dep_date": day, "origin_icao": origin, "dest_icao": dest,
        "route_key": "-".join(sorted((origin, dest))), "doc8643_typecode": typ, "body_class": "NARROWBODY", "operator_icao": operator,
        "fuel_track_coverage": coverage, "fill_kinds": list(kinds), "fuel_quality_grade": "B", "comparable": comparable, "wtw_no_rf_kg": wtw,
        "wtw_low_kg": wtw * 0.9, "wtw_high_kg": wtw * 1.05, "fuel_rel_uncertainty_pct": 11.0, "intensity_g_per_pkm_modelled": pkm, "intensity_g_per_tkm_modelled": tkm,
    }


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(root: Path, day: date, run: str, legs: list[dict], supersedes: str | None = None, seeds: dict | None = None, priors: str = "a" * 64, mart: bool = True):
    """Write what a published day leaves in the data dir: the leg mart, the audit bundle and the release record."""
    d = day.isoformat()
    bundle = root / "audit" / run / "audit_bundle.json"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    bundle.write_text(json.dumps({"inputs": {"seed_digests": {**SEEDS, **(seeds or {})}, "load_priors_sha256": priors, "route_table_sha256": "b" * 64},
                                  "code": {"airlanelog": "0.2.0"}}))
    files = []
    if mart:
        target = root / "gold" / routewindow.LEG_MART / f"dep_date={d}" / f"run-{run}.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        pl.DataFrame(legs, schema=SCHEMA).write_parquet(target)
        files.append({"path": str(target.relative_to(root)), "rows": len(legs), "bytes": target.stat().st_size, "sha256": sha(target)})
    record = root / "gold" / "_releases" / f"dep_date={d}" / f"release-{run}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"day": d, "run_id": run, "approval_ref": f"ref-{run[:4]}", "audit_bundle_sha256": sha(bundle), "files": files,
                                  "supersedes_run_id": supersedes}))


def cell_legs(day, run, n, aircraft, **kw):
    return [leg(day, run, aircraft=1 + i % aircraft, **kw) for i in range(n)]


def week(root, days=3, per_day=4, aircraft=2, **kw):
    """`days` days, each from one run, each with `per_day` legs of EDDF to EGLL."""
    runs = {}
    for i in range(days):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        runs[day] = run
        publish(root, day, run, cell_legs(day, run, per_day, aircraft, **kw))
    return runs


def cells(root, end, days):
    manifest = routewindow.build(root, end, days)
    db = duckdb.connect()
    path = root / "gold" / routewindow.MART / f"end={end.isoformat()}" / f"window={days}" / "mart_route_window.parquet"
    return manifest, db.execute("SELECT * FROM read_parquet(?)", [str(path)]).fetchall(), [d[0] for d in db.execute("SELECT * FROM read_parquet(?) LIMIT 0", [str(path)]).description]


def test_a_window_takes_each_day_from_one_run_and_names_them(tmp_path):
    runs = week(tmp_path, days=3, per_day=4)
    manifest, rows, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    assert [(u["day"], u["run_id"]) for u in manifest["runs"]] == [(d.isoformat(), r) for d, r in runs.items()]
    assert manifest["cells_shown"] == len(rows) == 3  # the route, the route by type and the route by operator
    route = dict(zip(names, next(r for r in rows if r[names.index("level")] == "ROUTE"), strict=True))
    assert (route["flights"], route["days"], route["aircraft"], route["origin_icao"], route["dest_icao"], route["route_key"]) == (12, 3, 2, "EDDF", "EGLL", "EDDF-EGLL")
    assert route["wtw_median_kg"] == 10000.0 and route["comparison_shown"] is True and route["wtw_total_kg"] == 120000.0
    assert route["pct_fill_modelled_load"] == 100.0 and route["pct_partial_legs"] == 0.0
    assert manifest["method_sha256"] and manifest["cells_suppressed"]["ROUTE"]["cells"] == 0


def test_a_day_without_a_run_is_refused_and_named(tmp_path):
    week(tmp_path, days=3)
    with pytest.raises(SafeError, match=r"2026-12-21 has no approved published run"):
        routewindow.build(tmp_path, D0 + timedelta(days=3), 4)


def test_a_day_with_two_current_runs_is_refused(tmp_path):
    runs = week(tmp_path, days=3)
    second = "99999999-0000-4000-8000-000000000000"
    publish(tmp_path, D0 + timedelta(days=1), second, cell_legs(D0 + timedelta(days=1), second, 4, 2))  # a second run that supersedes nothing
    with pytest.raises(SafeError, match=r"2026-12-19 has 2 current runs"):
        routewindow.build(tmp_path, D0 + timedelta(days=2), 3)
    assert runs  # the original runs are still there


def test_a_restated_day_counts_once_with_the_run_that_supersedes_the_other(tmp_path):
    runs = week(tmp_path, days=3)
    day = D0 + timedelta(days=1)
    newer = "77777777-0000-4000-8000-000000000000"
    publish(tmp_path, day, newer, cell_legs(day, newer, 6, 2, wtw=20000.0), supersedes=runs[day])
    manifest, rows, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    assert [u["run_id"] for u in manifest["runs"]][1] == newer
    route = dict(zip(names, next(r for r in rows if r[names.index("level")] == "ROUTE"), strict=True))
    assert route["flights"] == 4 + 6 + 4  # the superseded run of that day is not counted


@pytest.mark.parametrize(
    ("change", "what"),
    [({"seeds": {"fuel_models.toml": "c" * 64}}, "seed fuel_models.toml"), ({"seeds": {"load_sources.toml": "d" * 64}}, "seed load_sources.toml"), ({"priors": "e" * 64}, "input load_priors_sha256")],
)
def test_runs_built_with_different_methods_are_never_averaged_together(tmp_path, change, what):
    week(tmp_path, days=2)
    day, run = D0 + timedelta(days=2), "55555555-0000-4000-8000-000000000000"
    publish(tmp_path, day, run, cell_legs(day, run, 4, 2), **change)
    with pytest.raises(SafeError, match=what):
        routewindow.build(tmp_path, day, 3)
    assert not (tmp_path / "gold" / routewindow.MART).exists()  # nothing was written


def test_a_day_published_before_the_leg_mart_existed_must_be_restated(tmp_path):
    week(tmp_path, days=2)
    day, run = D0 + timedelta(days=2), "44444444-0000-4000-8000-000000000000"
    publish(tmp_path, day, run, [], mart=False)
    with pytest.raises(SafeError, match=r"published without mart_leg_route_current: restate"):
        routewindow.build(tmp_path, day, 3)


@pytest.mark.parametrize(
    ("flights", "days", "aircraft", "shown", "reason"),
    [
        (10, 3, 2, True, None),
        (9, 3, 2, False, "too_few_flights"),
        (10, 2, 2, False, "too_few_days"),
        (10, 3, 1, False, "too_few_aircraft"),
        (30, 5, 4, True, None),
    ],
)
def test_the_display_rule_suppresses_a_cell_at_each_threshold_and_counts_it(tmp_path, flights, days, aircraft, shown, reason):
    legs_by_day = {}
    for i in range(days):
        legs_by_day[D0 + timedelta(days=i)] = flights // days + (1 if i < flights % days else 0)
    for i in range(5):  # a window of five days; the cell flies only on `days` of them
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        n = legs_by_day.get(day, 0)
        publish(tmp_path, day, run, [leg(day, run, aircraft=1 + (j + i * 3) % aircraft) for j in range(n)] + [leg(day, run, origin="LFPG", dest="EHAM", aircraft=1 + j % 3) for j in range(12)])
    manifest, rows, names = cells(tmp_path, D0 + timedelta(days=4), 5)
    frankfurt = [r for r in rows if r[names.index("origin_icao")] == "EDDF"]
    assert bool(frankfurt) is shown
    lv = manifest["cells_suppressed"]["ROUTE"]
    assert lv["cells"] == (0 if shown else 1) and (lv[reason] == 1 if reason else True)
    assert (lv["flights"] == (0 if shown else flights))
    # Whatever is suppressed never reaches the file, and the manifest counts it per level.
    assert sum(v["cells"] for v in manifest["cells_suppressed"].values()) == (0 if shown else 3) and manifest["cells_shown"] == len(rows)
    assert routewindow.verify_window(tmp_path / "gold" / routewindow.MART / f"end={(D0 + timedelta(days=4)).isoformat()}" / "window=5" / "mart_route_window.parquet", manifest) == []


def test_a_type_that_is_not_comparable_stays_in_the_totals_and_out_of_the_comparison(tmp_path):
    for i in range(3):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        legs_ = cell_legs(day, run, 4, 2, typ="A320", wtw=10000.0) + cell_legs(day, run, 4, 2, typ="A20N", wtw=7000.0, comparable=False, kinds=("NOT_COMPARABLE",))
        publish(tmp_path, day, run, legs_)
    _, rows, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    got = {(r[names.index("level")], r[names.index("doc8643_typecode")]): dict(zip(names, r, strict=True)) for r in rows}
    route = got[("ROUTE", None)]
    assert route["flights"] == 24 and route["wtw_total_kg"] == 12 * 10000 + 12 * 7000  # totals use every flight
    assert route["flights_compared"] == 12 and route["wtw_median_kg"] == 10000.0  # the comparison only the comparable ones
    assert route["pct_not_comparable"] == 50.0 and route["pct_fill_not_comparable"] == 50.0
    neo = got[("ROUTE_TYPE", "A20N")]
    assert neo["flights"] == 12 and neo["comparison_shown"] is False and neo["wtw_total_kg"] == 84000
    assert neo["wtw_median_kg"] is None and neo["g_per_pkm_median"] is None and neo["g_per_tkm_median"] is None  # never dropped, never compared
    assert got[("ROUTE_TYPE", "A320")]["comparison_shown"] is True


def test_partial_legs_count_in_the_totals_and_the_share_but_not_in_the_medians(tmp_path):
    for i in range(3):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        publish(tmp_path, day, run, cell_legs(day, run, 6, 2, wtw=10000.0) + cell_legs(day, run, 2, 2, wtw=3000.0, coverage="OBSERVED_SEGMENT_ONLY"))
    _, rows, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    route = dict(zip(names, next(r for r in rows if r[names.index("level")] == "ROUTE"), strict=True))
    assert route["flights"] == 24 and route["flights_compared"] == 18 and route["pct_partial_legs"] == 25.0
    assert route["wtw_median_kg"] == 10000.0 and route["wtw_total_kg"] == 18 * 10000 + 6 * 3000


def test_the_window_mart_has_no_identifier_and_the_check_catches_one_or_a_small_cell(tmp_path):
    week(tmp_path, days=3, per_day=4)
    manifest, _, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    assert not [n for n in names if routewindow.FORBIDDEN_KEY.search(n)] and "aircraft_sk" not in names and "leg_key" not in names
    good = tmp_path / "gold" / routewindow.MART / f"end={(D0 + timedelta(days=2)).isoformat()}" / "window=3" / "mart_route_window.parquet"
    assert routewindow.verify_window(good, manifest) == []
    # A file with an identifier column, a cell under the rule and comparison columns without comparable flights is refused.
    bad = tmp_path / "bad.parquet"
    pl.DataFrame({"level": ["ROUTE"], "flights": [3], "days": [1], "aircraft": [1], "flights_compared": [1], "days_compared": [1], "aircraft_compared": [1],
                  "comparison_shown": [True], "wtw_median_kg": [1.0], "g_per_pkm_median": [1.0], "g_per_tkm_median": [1.0], "icao24": ["abc123"]}).write_parquet(bad)
    problems = " ".join(routewindow.verify_window(bad, {"cells_shown": 1, "runs": manifest["runs"]}))
    assert "identifier column icao24" in problems and "fewer than 10 flights" in problems and "fewer than 3 days" in problems and "fewer than 2 aircraft" in problems
    assert "without enough comparable flights" in problems
    dup = {"cells_shown": 1, "runs": [*manifest["runs"], manifest["runs"][0]]}
    assert "a day appears with more than one run" in " ".join(routewindow.verify_window(bad, dup))


def test_a_window_is_written_once_and_never_changed(tmp_path):
    week(tmp_path, days=3)
    first = routewindow.build(tmp_path, D0 + timedelta(days=2), 3)
    assert routewindow.build(tmp_path, D0 + timedelta(days=2), 3) == first
    runs = {d: r for d, r in zip((D0 + timedelta(days=i) for i in range(3)), sorted((tmp_path / "audit").iterdir()), strict=True)}
    day = D0 + timedelta(days=2)
    newer = "66666666-0000-4000-8000-000000000000"
    publish(tmp_path, day, newer, cell_legs(day, newer, 9, 2), supersedes=runs[day].name)
    with pytest.raises(SafeError, match="exists with a different window"):
        routewindow.build(tmp_path, D0 + timedelta(days=2), 3)


def test_the_display_rule_and_the_method_seeds_are_in_the_seed():
    assert (RULES["min_flights"], RULES["min_days"], RULES["min_aircraft"]) == (10, 3, 2)
    assert "fuel_models.toml" in RULES["method_seeds"] and "load_sources.toml" in RULES["method_seeds"] and "regions.toml" in RULES["method_seeds"]
    assert len(disclosure.CODES) == 17


def test_the_two_directions_of_a_route_are_two_cells_with_one_direction_free_key(tmp_path):
    for i in range(3):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        publish(tmp_path, day, run, cell_legs(day, run, 4, 2) + cell_legs(day, run, 4, 2, origin="EGLL", dest="EDDF", wtw=12000.0))
    _, rows, names = cells(tmp_path, D0 + timedelta(days=2), 3)
    routes = {(r[names.index("origin_icao")], r[names.index("dest_icao")]): r[names.index("route_key")] for r in rows if r[names.index("level")] == "ROUTE"}
    assert routes == {("EDDF", "EGLL"): "EDDF-EGLL", ("EGLL", "EDDF"): "EDDF-EGLL"}


def test_a_suppressed_cell_cannot_be_computed_back_from_the_route_minus_its_shown_siblings(tmp_path):
    """Route of 15 flights: 12 by A320 (shown on its own) and 3 by one B738. Without complementary suppression the route total minus the A320 cell
    would give the B738's flights and CO2e; so the A320 cell is suppressed as well, and the route keeps its own total."""
    root = tmp_path / "lake"
    for i in range(3):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        legs = [leg(day, run, typ="A320", aircraft=1 + j % 2) for j in range(4)] + [leg(day, run, typ="B738", aircraft=9, wtw=12000.0, operator="DLH")]
        publish(root, day, run, legs)
    manifest, rows, names = cells(root, D0 + timedelta(days=2), 3)
    got = [dict(zip(names, r, strict=True)) for r in rows]
    assert [(c["level"], c["flights"]) for c in got if c["level"] == "ROUTE"] == [("ROUTE", 15)]
    assert [c for c in got if c["level"] == "ROUTE_TYPE"] == []  # A320 suppressed with the B738, so nothing can be subtracted
    assert manifest["cells_suppressed"]["ROUTE_TYPE"]["complementary"] == 1 and manifest["cells_suppressed"]["ROUTE_TYPE"]["too_few_aircraft"] == 1
    # one operator for all 15 flights: the operator cell equals the route, and nothing is hidden behind it
    assert [(c["operator_icao"], c["flights"]) for c in got if c["level"] == "ROUTE_OPERATOR"] == [("DLH", 15)]


def test_a_remainder_that_meets_the_rule_on_its_own_needs_no_complementary_cell(tmp_path):
    root = tmp_path / "lake"
    for i in range(3):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        legs = ([leg(day, run, typ="A320", aircraft=1 + j % 2) for j in range(4)] + [leg(day, run, typ=t, aircraft=10 + k) for k, t in enumerate(("B738", "B738", "A20N", "A20N"))])
        publish(root, day, run, legs)
    manifest, rows, names = cells(root, D0 + timedelta(days=2), 3)
    got = [dict(zip(names, r, strict=True)) for r in rows]
    # B738 and A20N: 6 flights each, both suppressed; together 12 flights, 3 days, 4 aircraft: the remainder meets the rule, the A320 cell stays
    assert sorted((c["doc8643_typecode"], c["flights"]) for c in got if c["level"] == "ROUTE_TYPE") == [("A320", 12)]
    assert manifest["cells_suppressed"]["ROUTE_TYPE"]["complementary"] == 0 and manifest["cells_suppressed"]["ROUTE_TYPE"]["cells"] == 2
