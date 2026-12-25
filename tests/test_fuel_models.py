"""R0b: the type-level fuel corrections of seeds/fuel_models.toml against the published fuel statistics they come from."""

import tomllib
from concurrent.futures import ProcessPoolExecutor
from importlib.resources import files
from multiprocessing import get_context

import numpy as np
import pytest

from airlanelog import fuel


@pytest.fixture(scope="module")
def pool():
    """Only a worker process may import OpenAP (and with it pandas): the pipeline process must stay free of them."""
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as executor:
        yield executor


SEED = tomllib.loads(files("airlanelog").joinpath("seeds", "fuel_models.toml").read_text())
CHECKS = SEED["check"]


def standard_flight(distance_km, cruise_ft=35000.0):
    """A plain airline flight of the given length: climb at 2,000 fpm, cruise at 440 kt, descend at 1,800 fpm, 30 s steps. kt, ft, fpm."""
    dt = 30.0
    cruise_ft = min(cruise_ft, 15000 + distance_km * 12)
    steps, x, h = [], 0.0, 0.0
    while h < cruise_ft:
        v = min(250 + h / cruise_ft * 190, 440)
        steps.append((v, h + 30 * 2000 / 60, 2000.0))
        h += 2000 * dt / 60
        x += v * 0.5144 * dt / 1000
    descent_km = 0.5 * (440 + 250) * 0.5144 * (cruise_ft / 1800 * 60) / 1000
    for _ in range(int(max(distance_km - x - descent_km, 0) / (440 * 0.5144 * dt / 1000))):
        steps.append((440.0, cruise_ft, 0.0))
    h = cruise_ft
    while h > 0:
        steps.append((250 + h / cruise_ft * 190, max(h - 30 * 1800 / 60, 0), -1800.0))
        h -= 1800 * dt / 60
    tas, alt, vs = (np.array(c) for c in zip(*steps, strict=True))
    return np.stack([np.zeros(len(steps)), np.full(len(steps), dt), tas, alt, vs])


def fuel_per_hour(pool, code, distance_km, corrected):
    """Mid fuel with taxi per airborne hour of the production solver, with the seed's sibling model and scale when ``corrected``."""
    rule = fuel.fuel_rules().get(code) if corrected else None
    values = standard_flight(distance_km)
    _, solved = pool.submit(
        fuel.solve_with_lineage, code, rule.get("model") if rule else None, values, np.array([1200.0]), None, 0.0, bool(rule and rule.get("model")),
        rule.get("cruise_scale", 1.0) if rule else 1.0,
    ).result()
    _, mid, _, _taxi, converged, _ = solved[:, 0]
    assert converged
    # Airborne fuel per airborne hour, as the factors were derived (the non-flight share of fuel issued, taxi included, is in the reference ratio);
    # as in 04_legs.sql the whole-flight scale of a sibling model corrects the airborne fuel; a cruise-only scale is already inside the solver.
    return mid * (rule["scale"] if rule else 1.0) / (values[1].sum() / 3600)


def test_the_seed_is_complete_and_every_correction_is_cited():
    rules = fuel.fuel_rules()
    assert len(rules) == len(SEED["type"])
    for code, r in rules.items():
        assert r["evidence"] and r["unc_pct"] > 0, code
        if r.get("model"):
            assert r["scale"] < 1.0, code  # a sibling model carries the cited neo to ceo ratio
        if not r["comparable"]:
            assert r["unc_pct"] >= 15, code  # an unvalidated type is wider than anything the yardstick measured
    assert SEED["yardstick"]["reference_ratio"] > 1 and SEED["yardstick"]["source"].startswith("BTS Form 41")
    assert {c["code"] for c in CHECKS if c["corrected"]} <= {c for c, r in rules.items() if r["scale"] != 1.0 or "cruise_scale" in r}
    for code, r in rules.items():  # a type has a whole-flight scale (on a sibling model) or a cruise-only scale (on its own model), never both
        assert not (r["scale"] != 1.0 and "cruise_scale" in r), code
        if "cruise_scale" in r:
            assert 0.5 <= r["cruise_scale"] < 1.0 and not r.get("model"), code


@pytest.mark.parametrize("check", [c for c in CHECKS if c["corrected"]], ids=lambda c: c["code"])
def test_a_corrected_type_agrees_with_its_yardstick_and_the_unscaled_model_did_not(pool, check):
    ref, tol = SEED["yardstick"]["reference_ratio"], SEED["yardstick"]["test_tolerance_pct"] / 100
    target = check["yardstick_kg_per_hour"] / ref
    corrected = fuel_per_hour(pool, check["code"], check["stage_km"], True) / target
    assert abs(corrected - 1) <= tol, f"{check['code']} corrected model is {corrected:.3f} of the yardstick"
    unscaled = fuel_per_hour(pool, check["code"], check["stage_km"], False) / target
    assert abs(unscaled - 1) > tol, f"{check['code']} unscaled model is {unscaled:.3f} of the yardstick: the correction is not needed"


@pytest.mark.parametrize("check", [c for c in CHECKS if not c["corrected"]], ids=lambda c: c["code"])
def test_a_type_left_alone_agrees_with_its_yardstick(pool, check):
    ref, tol = SEED["yardstick"]["reference_ratio"], SEED["yardstick"]["test_tolerance_pct"] / 100
    got = fuel_per_hour(pool, check["code"], check["stage_km"], True) / (check["yardstick_kg_per_hour"] / ref)
    assert abs(got - 1) <= tol, f"{check['code']} is {got:.3f} of the yardstick"


def test_the_new_engine_airbus_types_no_longer_burn_far_less_than_their_predecessors(pool):
    """The finding of R0b: the A321neo burned 40% less than the A321. The yardstick says 14 to 18% (same carrier, fuel per hour)."""
    for neo, old in (("A21N", "A321"),):
        for km in (1000, 2000):
            ratio = fuel_per_hour(pool, neo, km, True) / fuel_per_hour(pool, old, km, True)
            assert 0.78 <= ratio <= 0.90, (neo, km, ratio)
            assert fuel_per_hour(pool, neo, km, False) / fuel_per_hour(pool, old, km, False) < 0.70  # before the correction


def test_the_sibling_model_is_the_aircraft_the_seed_names(pool):
    values = standard_flight(1000)
    for code in ("A21N", "A20N", "A19N"):
        rule = fuel.fuel_rules()[code]
        lineage, _ = pool.submit(fuel.solve_with_lineage, code, rule["model"], values, np.array([1200.0]), None, 0.0, True).result()
        assert lineage[:2] == ("SURROGATE", rule["model"])


# Independent checks (review of R0b). The per-type test above compares a factor with the very number it was derived from, so it only shows
# that the arithmetic is consistent. The checks below use BTS lines of carriers that were not used to derive any factor.


@pytest.mark.parametrize("check", SEED["holdout_check"], ids=lambda c: c["code"])
def test_a_corrected_type_agrees_with_carriers_held_out_of_its_factor(pool, check):
    ref, tol = SEED["yardstick"]["reference_ratio"], SEED["holdout"]["holdout_tolerance_pct"] / 100
    got = fuel_per_hour(pool, check["code"], check["stage_km"], True) / (check["yardstick_kg_per_hour"] / ref)
    assert abs(got - 1) <= tol, f"{check['code']} corrected model is {got:.3f} of the held-out carriers ({check['carriers']})"
    unscaled = fuel_per_hour(pool, check["code"], check["stage_km"], False) / (check["yardstick_kg_per_hour"] / ref)
    assert unscaled - 1 > abs(got - 1), f"{check['code']} unscaled model is {unscaled:.3f}, no farther than the corrected {got:.3f}: the held-out carriers do not support the factor"


@pytest.mark.parametrize("check", SEED["ratio_check"], ids=lambda c: c["code"])
def test_a_borrowed_neo_ratio_agrees_with_a_same_carrier_ratio_not_used_for_it(pool, check):
    for km in (1000, 2000):
        got = fuel_per_hour(pool, check["code"], km, True) / fuel_per_hour(pool, check["sibling"], km, True)
        assert abs(got / check["ratio"] - 1) <= 0.05, (check["code"], km, got)


# --- Cruise-only scaling (this change) ----------------------------------------------------------------------------------------------------------
# Structural tests: they check where the scale acts and what that means for flights of different length, not the value of a factor.


def burns(pool, code, values, cruise_scale):
    _, solved = pool.submit(fuel.solve_with_lineage, code, None, values, np.array([1200.0]), None, 0.0, False, cruise_scale).result()
    low, mid, high, taxi, converged, _ = solved[:, 0]
    return mid, taxi, low, high, converged


def flight(vs_fpm, steps=40):
    """A flight that does nothing but climb, level off or descend, so the effect of the scale on that phase can be read off alone."""
    alt = {2000.0: np.linspace(2000, 30000, steps), 0.0: np.full(steps, 35000.0), -1800.0: np.linspace(30000, 2000, steps)}[vs_fpm]
    return np.stack([np.zeros(steps), np.full(steps, 30.0), np.full(steps, 330.0), alt, np.full(steps, vs_fpm)])


def test_the_scale_leaves_a_climb_and_the_taxi_fuel_alone_and_scales_cruise_and_descent(pool):
    for code in ("B772", "B763"):
        climb_plain = burns(pool, code, flight(2000.0), 1.0)
        climb_scaled = burns(pool, code, flight(2000.0), 0.7)
        assert climb_scaled[0] == pytest.approx(climb_plain[0], rel=1e-12) and climb_scaled[1] == climb_plain[1]
        for vs in (0.0, -1800.0):
            plain, scaled = burns(pool, code, flight(vs), 1.0), burns(pool, code, flight(vs), 0.7)
            assert 0.69 < scaled[0] / plain[0] < 0.73, (code, vs)  # the burn itself, a little more than the factor because the aircraft is lighter
            assert scaled[1] == plain[1]  # taxi: the ICAO idle fuel flow times the taxi time, never scaled
            assert scaled[2] < plain[2] and scaled[3] < plain[3] and scaled[4]  # low and high follow, and the mass iteration still settles


def test_a_short_flight_is_corrected_less_than_a_long_one(pool):
    """The reason for the change: with one factor per flight a short widebody flight was over-corrected (the climb is a big part of it)."""
    for code in ("B772", "B77W", "B752", "B763", "B789"):
        c = fuel.fuel_rules()[code]["cruise_scale"]
        eff = {km: burns(pool, code, standard_flight(km), c)[0] / burns(pool, code, standard_flight(km), 1.0)[0] for km in (800, 2500, 7000)}
        assert eff[800] > eff[2500] > eff[7000] >= c - 0.03, (code, eff)
        assert eff[800] - eff[7000] > 0.03, (code, eff)  # at least three points between a short and a long flight


def test_climb_and_cruise_are_told_apart_by_the_vertical_speed_alone(pool):
    """Through the solver: a slow climb of 301 ft/min is left alone, 300 ft/min counts as level flight and is scaled."""
    assert fuel.CLIMB_FPM == 300.0
    for vs, scaled_expected in ((301.0, False), (300.0, True)):
        alt = 30000.0 + vs * 0.5 * np.arange(40)  # 30 s steps at that vertical speed
        values = np.stack([np.zeros(40), np.full(40, 30.0), np.full(40, 450.0), alt, np.full(40, vs)])
        plain, scaled = burns(pool, "B772", values, 1.0)[0], burns(pool, "B772", values, 0.7)[0]
        if scaled_expected:
            assert 0.69 < scaled / plain < 0.73, vs
        else:
            assert scaled == pytest.approx(plain, rel=1e-12), vs

