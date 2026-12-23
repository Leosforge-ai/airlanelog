"""Uncertainty measures, band and grade on synthetic legs. The seed values are read, never retyped."""

import math

import duckdb
import numpy as np
import pytest
from test_emissions import DESNZ, PRIMARY, db, leg, stitch, world  # noqa: F401 - fixtures

from airlanelog import emissions, uncertainty
from airlanelog.qa import run_qa

SEED = uncertainty.load_seed()
A, M = SEED["assumptions"], SEED["measured"]


def test_summarize_reports_median_percentiles_and_absolute_percentiles():
    s = uncertainty.summarize([-10, -2, 0, 2, 10, float("nan")])
    assert s["n"] == 5 and s["median_pct"] == 0 and s["p5_pct"] < -8 and s["p95_pct"] > 8
    assert s["abs_p68_pct"] == pytest.approx(np.percentile([10, 2, 0, 2, 10], 68))
    assert uncertainty.summarize([]) == {"n": 0}


def test_distance_bands_cover_every_distance():
    assert [uncertainty.band_of(x) for x in (0, 499.9, 500, 1499, 1500, 3499, 3500, 15000)] == [
        "0-500", "0-500", "500-1500", "500-1500", "1500-3500", "1500-3500", "3500+", "3500+"
    ]


def test_a_removed_block_is_in_the_middle_and_has_the_asked_share():
    t = np.arange(0, 3_600_000, 10_000)
    keep, share = uncertainty.remove_cruise_block(t, 20)
    assert share == pytest.approx(20, abs=1) and keep[:30].all() and keep[-30:].all() and not keep.all()
    dropped = np.flatnonzero(~keep)
    assert (np.diff(dropped) == 1).all()  # one contiguous block
    all_kept, none = uncertainty.remove_cruise_block(t, 0)
    assert all_kept.all() and none == 0
    short, zero = uncertainty.remove_cruise_block(np.arange(4), 40)
    assert short.all() and zero == 0


def test_combine_is_a_root_sum_of_squares_and_ignores_missing_parts():
    assert uncertainty.combine([3, 4, None]) == 5
    assert uncertainty.combine([]) == 0


def test_piecewise_linear_sql_matches_numpy_interpolation():
    sql = uncertainty.interp_sql("x", [0.0, 10.0, 20.0, 40.0], [0.0, 0.2, 0.5, 2.8])
    with duckdb.connect() as con:
        for x in (-1, 0, 5, 10, 15, 20, 30, 40, 80):
            got = con.execute(f"SELECT {sql} FROM (SELECT {x}::DOUBLE AS x)").fetchone()[0]
            assert got == pytest.approx(np.interp(x, [0, 10, 20, 40], [0, 0.2, 0.5, 2.8]))
    with duckdb.connect() as con:
        assert con.execute(f"SELECT {sql} FROM (SELECT NULL::DOUBLE AS x)").fetchone() == (None,)
    with pytest.raises(ValueError):
        uncertainty.interp_sql("x", [1.0], [1.0])


def test_the_seed_holds_measured_tables_that_are_ordered_and_complete():
    assert M["gap_share_pct"] == sorted(M["gap_share_pct"]) and len(M["gap_share_pct"]) == len(M["gap_abs_p68_pct"])
    assert M["missing_km"] == sorted(M["missing_km"]) and len(M["missing_km"]) == len(M["shortfall_start_median_pct"]) == len(M["shortfall_end_median_pct"])
    # Missing take-off and climb costs more fuel than missing the descent.
    assert all(s > e for s, e in zip(M["shortfall_start_median_pct"], M["shortfall_end_median_pct"], strict=True))
    assert all(v > 0 for v in M["model_swap_abs_p68_pct"].values()) and "all" in M["model_swap_abs_p68_pct"] and M["ground_speed_full_abs_p68_pct"] > 0 and 0 < M["ground_speed_mixed_gs_share"] <= 1 and A["load_factor_sigma_points"] > 0
    assert set(SEED["grade"]) >= {"b", "c", "d", "gap_c_over_pct"}


def publish_legs(db, world, make):  # noqa: F811
    """Build legs with ``make(run, build) -> {name: leg_key}``, calculate, pass QA and approve."""
    run, build = world
    keys = make(run, build)
    for k in keys.values():
        stitch(db, build, k, "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    return keys


def make_legs(db):  # noqa: F811
    def make(run, build):
        keys = {
            "clean": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0),
            "synonym": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, mode="SYNONYM"),
            "gap": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0),
            "partial": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=-1),
            "capped": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, converged=False),
            "gs": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0),
            "mixed": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0),
        }
        db.execute(
            "UPDATE silver_star.fact_leg_fuel_estimate SET gap_interpolated_pct=0, bad_point_pct=0,"
            " tas_source='MODE_S_TAS', is_payload_capped=FALSE, load_prior_ref='REVIEWED'"
        )
        db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET gap_interpolated_pct=15 WHERE leg_key=?", [keys["gap"]])
        db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET tas_source='GS_RAW' WHERE leg_key=?", [keys["gs"]])
        db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET tas_source='MIXED' WHERE leg_key=?", [keys["mixed"]])
        db.execute(
            "UPDATE silver_star.fact_flight_leg SET origin_airport_inferred_sk=1, origin_source='CALLSIGN_ROUTE_TABLE',"
            " origin_missing_km=50, inference_mode='DEST_OBSERVED' WHERE leg_key=?",
            [keys["partial"]],
        )
        return keys

    return make


def test_grade_band_envelope_and_shortfall_per_leg(db, world):  # noqa: F811
    keys = publish_legs(db, world, make_legs(db))
    got = {
        name: db.execute(
            "SELECT fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg, wtw_no_rf_kg, fuel_partial_shortfall_pct"
            " FROM gold.mart_leg_flags_current WHERE leg_key=?",
            [key],
        ).fetchone()
        for name, key in keys.items()
    }
    # Ground speed is flagged and widens the band but does not set the grade.
    assert {n: g[0] for n, g in got.items()} == {"clean": "A", "synonym": "B", "gap": "B", "partial": "C", "capped": "D", "gs": "A", "mixed": "A"}
    # The envelope scales the leg's total by the fuel scenarios 0.9 and 1.1 of the fixture.
    clean = tuple(float(x) if hasattr(x, "as_tuple") else x for x in got["clean"])
    assert clean[2] == pytest.approx(clean[4] * 0.9) and clean[3] == pytest.approx(clean[4] * 1.1)
    # Mass component: load-factor sigma times the spread between the empty and full scenarios, as percent of the mid.
    mass = A["load_factor_sigma_points"] / 100 * (1.1 - 0.9) * 100
    assert clean[1] == pytest.approx(mass)
    assert got["synonym"][1] == pytest.approx(math.hypot(mass, M["model_swap_abs_p68_pct"]["all"]))
    full = M["ground_speed_full_abs_p68_pct"]
    assert got["gs"][1] == pytest.approx(math.hypot(mass, full))
    assert got["mixed"][1] == pytest.approx(math.hypot(mass, full * M["ground_speed_mixed_gs_share"]))
    gap_pct = float(np.interp(15, [0, *M["gap_share_pct"]], [0, *M["gap_abs_p68_pct"]]))
    assert got["gap"][1] == pytest.approx(math.hypot(mass, gap_pct))
    # A partial track reports its shortfall separately and keeps the band free of it.
    assert got["partial"][5] == pytest.approx(float(np.interp(50, [0, *M["missing_km"]], [0, *M["shortfall_start_median_pct"]])))
    assert got["partial"][1] == pytest.approx(mass) and got["clean"][5] is None


def test_aggregates_keep_partial_legs_out_of_the_envelope_sum_and_show_the_grades(db, world):  # noqa: F811
    keys = publish_legs(db, world, make_legs(db))
    (row,) = db.execute(
        "SELECT legs, legs_observed_segment_only, wtw_full_leg_low_kg, wtw_full_leg_high_kg, wtw_full_leg_kg,"
        " pct_grade_a, pct_grade_b, pct_grade_c, pct_grade_d FROM gold.mart_emissions_by_operator_day"
    ).fetchall()
    assert row[0] == 7 and row[1] == 1
    # Four legs are fully observed, so the envelope is the plain sum of their envelopes.
    full = float(row[4])
    assert row[2] == pytest.approx(full * 0.9) and row[3] == pytest.approx(full * 1.1)
    assert row[5:] == pytest.approx((300 / 7, 200 / 7, 100 / 7, 100 / 7))
    assert len(keys) == 7


def test_every_leg_level_view_that_shows_a_band_shows_the_grade_and_the_check_agrees(db, world):  # noqa: F811
    from airlanelog import disclosure

    publish_legs(db, world, make_legs(db))
    assert disclosure.verify_gold(db) == []
    for view in ("v_agent_iata_current", "v_agent_icao_cmp", "mart_leg_emissions_current", "mart_leg_flags_current"):
        cols = {r[0] for r in db.execute(f"DESCRIBE gold.{view}").fetchall()}
        assert {"fuel_quality_grade", "fuel_rel_uncertainty_pct", "wtw_low_kg", "wtw_high_kg"} <= cols
    db.execute("CREATE VIEW gold.mart_band_only AS SELECT leg_key, wtw_low_kg FROM silver_star.v_publishable")
    assert any("uncertainty shown without fuel_quality_grade" in p for p in disclosure.verify_gold(db))
