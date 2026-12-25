"""Numerical OpenAP worker. Only the child process imports the model package."""

import re
import warnings
from functools import lru_cache

import numpy as np

# Payload fraction of the payload capacity that the solver uses for its middle estimate when no load factor is known.
# The low and high estimates are always an empty and a full aircraft. A leg with a resolved passenger load factor gets
# its middle estimate interpolated between these three runs in the emissions step (05_emissions.sql), see METHODOLOGY.
DEFAULT_LOAD_FRACTION = 0.8


@lru_cache
def fuel_rules() -> dict:
    """The type-level corrections of seeds/fuel_models.toml by type code (a sibling model, a scale, the comparable flag, the uncertainty)."""
    import tomllib
    from importlib.resources import files

    data = tomllib.loads(files("airlanelog").joinpath("seeds", "fuel_models.toml").read_text())
    rules = {}
    for row in data["type"]:
        scale, cruise = float(row.get("scale", 1.0)), row.get("cruise_scale")
        if row["code"] in rules or not (0.3 <= scale <= 1.5) or not row.get("evidence") or float(row["unc_pct"]) <= 0:
            raise ValueError(f"invalid fuel model rule for {row['code']}")
        if row.get("model") and not row.get("scale"):
            raise ValueError(f"a sibling model needs its cited scale: {row['code']}")
        if cruise is not None and (row.get("model") or row.get("scale") or not 0.3 <= float(cruise) <= 1.5):
            raise ValueError(f"a cruise scale is for a type on its own model, and replaces the whole-flight scale: {row['code']}")
        if not row["comparable"] and not row.get("reason"):
            raise ValueError(f"a type that is not comparable needs a reason in plain words: {row['code']}")
        rules[row["code"]] = {**row, "scale": scale, **({"cruise_scale": float(cruise)} if cruise is not None else {})}
    return rules


def load_calibration(db) -> int:
    """Install seeds/fuel_models.toml as silver_star.dim_fuel_calibration of this workspace. Returns the number of types."""
    db.execute("DELETE FROM silver_star.dim_fuel_calibration")
    db.executemany(
        "INSERT INTO silver_star.dim_fuel_calibration VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (code, r["scale"], bool(r["comparable"]), float(r["unc_pct"]), r.get("model"), r["evidence"], r.get("cruise_scale"))
            for code, r in sorted(fuel_rules().items())
        ],
    )
    return len(fuel_rules())


@lru_cache
def model(code):
    """Resolve the actual components in the pinned OpenAP 2.6.2 API.

    WRAP exposes its resolved code. Aircraft and drag expose their
    substitutions in constructor warnings, not in their public ac fields.
    """
    from openap import FuelFlow

    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always", UserWarning)
        try:
            flow = FuelFlow(code, use_synonym=True)
        except ValueError as exc:
            if "not available" not in str(exc):
                raise
            return None
    target = {"Aircraft": code, "Drag polar": code}
    for item in messages:
        text = str(item.message)
        if "synonym" in text:
            match = re.fullmatch(
                r"(Aircraft|Drag polar): using synonym (\w+) for (\w+)", text
            )
            if not match or match[3].upper() != code:
                raise RuntimeError("unrecognised OpenAP synonym notice")
            target[match[1]] = match[2].upper()
    return flow, target["Aircraft"], target["Drag polar"], flow.wrap.ac.upper()


def solve_with_lineage(code, substitute, values, taxi, payload, reserve, force=False, cruise_scale=1.0):
    """Use a reviewed substitute only after OpenAP's own resolution fails, or instead of OpenAP's own model when ``force`` is set.

    ``force`` is the sibling model of seeds/fuel_models.toml for a type whose own OpenAP model was found unsound against published fuel statistics.
    """
    selected = code
    resolved = model(code)
    if substitute and (resolved is None or force):
        selected = substitute
        resolved = model(selected)
        if resolved is None:
            raise ValueError("reviewed OpenAP substitute unavailable")
    if resolved is None:
        return ("UNSUPPORTED", None, None, None, None), None
    _, properties, drag, wrap = resolved
    mode = "EXACT" if properties == drag == wrap == code else "SYNONYM"
    if selected != code:
        mode = "SURROGATE"
    result = (
        solve(selected, values, taxi, payload, reserve, cruise_scale) if values.shape[1] else None
    )
    return (mode, selected, properties, drag, wrap), result


# A reading climbing faster than this is a climb: the calibration of seeds/fuel_models.toml leaves it alone. Everything else (cruise, level
# stretches, descent) is the low-thrust part of the flight, where OpenAP's generic fuel-flow curve is wrong (METHODOLOGY, "Cruise-only scaling").
CLIMB_FPM = 300.0


def integrate(flow, starts, seconds, tas, alt, vs, base, cruise_scale=1.0):
    """Flat, contiguous per-leg intervals. Return trip burn and mass diagnostics.

    ``cruise_scale`` multiplies the fuel flow of every interval that is not a climb (vertical speed at most CLIMB_FPM), also inside the mass iteration.
    """
    limits = flow.aircraft["limits"]
    mtow = limits["MTOW"]
    mass = np.clip(base + 0.25 * np.maximum(0, mtow - base), limits["OEW"], mtow)
    counts = np.diff(np.r_[starts, len(seconds)])
    weights = np.where(np.asarray(vs) > CLIMB_FPM, 1.0, float(cruise_scale))

    def burn(m):
        # Extreme input ratios can overflow OpenAP's soft limit. Fail that
        # leg explicitly without propagating a NaN into later prefix sums.
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            return seconds * flow.enroute(m, tas, alt, vs) * weights

    previous = None
    for _ in range(10):
        initial = mass.repeat(counts)
        first = burn(initial)
        failed = np.logical_or.reduceat(~np.isfinite(first), starts)
        first = np.where(np.isfinite(first), first, 0)
        prefix = np.cumsum(first) - first
        midpoint = initial - (prefix - prefix[starts].repeat(counts) + 0.5 * first)
        trip = np.add.reduceat(burn(np.maximum(midpoint, limits["OEW"])), starts)
        trip[failed] = np.nan
        target = base + trip
        updated = np.minimum(target, mtow)
        # Test the fixed-point residual, never the size of an accelerated step.
        residual = updated - mass
        converged = np.abs(residual) <= 25
        if (converged | ~np.isfinite(trip)).all():
            break
        next_mass = updated
        if previous is not None:
            old_mass, old_residual = previous
            with np.errstate(divide="ignore", invalid="ignore"):
                secant = mass - residual * (mass - old_mass) / (residual - old_residual)
            # Reject extrapolations outside physical bounds. Capped legs
            # should hit the bound directly and retain their cap flag.
            safe = (
                np.isfinite(secant)
                & (secant >= base)
                & (secant <= mtow)
                & (target <= mtow)
            )
            next_mass = np.where(safe, secant, updated)
        previous = mass, residual
        mass = np.where(converged, mass, next_mass)
    return trip, converged, target > mtow


def solve(code, intervals, taxi_seconds, payload=None, reserve=0.0, cruise_scale=1.0):
    """Arrays sorted by leg then time. Optional payload is a 3 x legs kg matrix. ``cruise_scale`` is the cruise-only calibration of the type."""
    resolved = model(code)
    if resolved is None:
        return None
    flow = resolved[0]
    group, dt, tas, alt, vs = intervals
    starts = np.r_[0, np.flatnonzero(np.diff(group)) + 1]
    ac = flow.aircraft
    if payload is None:
        # Diagnostic envelope using OpenAP mass.from_range's payload capacity
        # and default load factor. No inferred passenger or cargo counts.
        capacity = max(0, ac["mtow"] - ac["oew"] - ac["mfc"] * 0.8025)
        payload = np.broadcast_to(
            np.array([0.0, DEFAULT_LOAD_FRACTION, 1.0])[:, None] * capacity, (3, len(starts))
        )
    results = [
        integrate(flow, starts, dt, tas, alt, vs, ac["oew"] + p + reserve, cruise_scale)
        for p in payload
    ]
    taxi = taxi_seconds * flow.engine["ff_idl"] * ac["engine"]["number"]
    return np.stack([*(r[0] for r in results), taxi, results[1][1], results[1][2]])


def solve_at_fraction(code, intervals, taxi_seconds, fraction, reserve=0.0, cruise_scale=1.0):
    """The exact middle estimate at a payload fraction of capacity, the reference for the interpolation of the emissions step.

    The emissions step interpolates between the low, default and high runs instead of solving again (05_emissions.sql);
    this solves again, and is used to measure the error of that shortcut (METHODOLOGY, load priors).
    """
    resolved = model(code)
    if resolved is None:
        return None
    ac = resolved[0].aircraft
    capacity = max(0, ac["mtow"] - ac["oew"] - ac["mfc"] * 0.8025)
    starts = np.r_[0, np.flatnonzero(np.diff(intervals[0])) + 1]
    payload = np.broadcast_to(np.array([0.0, fraction, 1.0])[:, None] * capacity, (3, len(starts)))
    return solve(code, intervals, taxi_seconds, payload, reserve, cruise_scale)[1]


def waypoint(lat0, lon0, lat1, lon1, f):
    """Spherical linear interpolation, including antimeridian crossings."""

    def xyz(lat, lon):
        a, b = np.radians(lat), np.radians(lon)
        return np.array([np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)])

    p, q = xyz(lat0, lon0), xyz(lat1, lon1)
    angle = np.arccos(np.clip((p * q).sum(axis=0), -1, 1))
    # sinc weights avoid division by zero for coincident endpoints.
    x, y, z = p * (1 - f) * np.sinc((1 - f) * angle / np.pi) + q * f * np.sinc(
        f * angle / np.pi
    )
    return np.degrees(np.arctan2(z, np.hypot(x, y))), np.degrees(np.arctan2(y, x))


def intervals(points, repaired=None):
    """Subdivide long airborne gaps on a great circle, returning flat model inputs."""
    group, t, lat, lon, tas, alt, vs = points
    end = np.flatnonzero(np.diff(group) == 0) + 1
    dt = (t[end] - t[end - 1]) / 1000
    n = np.ceil(dt / 120).astype(int)
    i = np.repeat(end, n)
    fraction = (np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n) + 0.5) / np.repeat(
        n, n
    )

    def interp(values):
        return values[i - 1] + fraction * (values[i] - values[i - 1])

    cruise = np.repeat(dt > 300, n)
    j = i[cruise]
    coords = waypoint(lat[j - 1], lon[j - 1], lat[j], lon[j], fraction[cruise])
    speed = interp(tas)
    height = interp(alt)
    rate = np.where(cruise, 0, interp(vs))
    if repaired is not None:
        cruise = cruise | repaired[i] | repaired[i - 1]
    return (
        np.stack((group[i], np.repeat(dt / n, n), speed, height, rate)),
        cruise,
        coords,
    )


MAX_BAD_POINT_PCT = 5.0
# No commercial aircraft of the allowlist flies slower than this over the ground this high above the ground: a jet
# is far above its stall speed there, and even a turboprop in a strong headwind seldom drops below it for more than a few
# readings. Positions that report it for a stretch of the flight (the signature of spoofed or jammed position data: on
# 2026-12-18 a constant 54 kt at a median 8,000 ft) are invalid points, repaired when rare and otherwise the leg gets no fuel.
# The height is the barometric altitude less the elevation of an airport within 15 km of the reading (tracks.snap), so a
# take-off roll or taxi reported as airborne at Denver, Quito or La Paz is not mistaken for it; elsewhere it is the altitude.
MIN_AIRBORNE_SPEED_KT = 80.0
MIN_SPEED_CHECK_ALT_FT = 3000.0


def implausible_speed(tas, alt, ground=0.0):
    """Readings that claim a speed no airliner flies at that height above a nearby airport (sea level where none is near)."""
    with np.errstate(invalid="ignore"):
        return (tas > 0) & (tas < MIN_AIRBORNE_SPEED_KT) & (alt - np.nan_to_num(ground) > MIN_SPEED_CHECK_ALT_FT)


def repair_points(points, short_holes, ground=0.0):
    """Repair sparse errors within a leg, counting the original bad pings once.

    Keep times and coordinates unchanged. np.interp holds the nearest valid
    sample at an unbracketed edge. There is no cross-leg interpolation.
    """
    group, t, _, _, tas, alt, vs = points
    starts = np.r_[0, np.flatnonzero(np.diff(group)) + 1]
    ends = np.r_[starts[1:], len(group)]
    masks = (~np.isfinite(tas) | (tas <= 0) | implausible_speed(tas, alt, ground), ~np.isfinite(alt), ~np.isfinite(vs))
    invalid = np.logical_or.reduce(masks)
    observed_bad = invalid | short_holes
    pct = 100 * np.add.reduceat(observed_bad.astype(int), starts) / (ends - starts)
    for k in np.flatnonzero((pct > 0) & (pct <= MAX_BAD_POINT_PCT)):
        sl = slice(starts[k], ends[k])
        for series, mask in zip((tas, alt, vs), masks, strict=True):
            bad = mask[sl]
            if bad.any():
                times = t[sl]
                series[sl][bad] = np.interp(times[bad], times[~bad], series[sl][~bad])
    return pct, observed_bad & np.repeat(pct <= MAX_BAD_POINT_PCT, ends - starts)


def estimate(frame, legs, pool, priors, substitutes):
    """Keep fallback quantities missing pending calibrated or M5 distance inputs."""
    import polars as pl

    c = pl.col
    points = frame.filter(~c("is_on_ground")).join(
        legs.select("leg"), on="leg", maintain_order="left"
    )
    output = []
    for (code,), batch in points.partition_by("type", as_dict=True).items():
        batch = batch.sort("leg", "ts_epoch_ms")
        groups = batch["leg"].unique().sort()
        meta = legs.filter(c("leg").is_in(groups.implode())).sort("leg")
        arrays = (
            batch.select(
                "leg",
                "ts_epoch_ms",
                "lat",
                "lon",
                "tas_est_kts",
                "alt_baro_ft",
                c("vert_rate_fpm").fill_null(0),
            )
            .to_numpy(writable=True)
            .T
        )
        # Before the repair: how much of each leg claims a speed no airliner flies at that height.
        ground = batch["elev_ft"].cast(pl.Float64).to_numpy() if "elev_ft" in batch.columns else 0.0
        first = np.r_[0, np.flatnonzero(np.diff(arrays[0])) + 1]
        fake = 100 * np.add.reduceat(implausible_speed(arrays[4], arrays[5], ground).astype(int), first) / np.diff(np.r_[first, arrays.shape[1]])
        pct, repaired = repair_points(
            arrays, (batch["tas_source"] == "INTERPOLATED").to_numpy(), ground
        )
        values, bridge, _ = intervals(arrays, repaired)
        if not len(values[0]):
            continue
        starts = np.r_[0, np.flatnonzero(np.diff(values[0])) + 1]
        seconds = values[1]
        share = (
            100
            * np.add.reduceat(seconds * bridge, starts)
            / np.add.reduceat(seconds, starts)
        )
        invalid = ~np.isfinite(values).all(axis=0) | (values[2] <= 0)
        bad = (pct > MAX_BAD_POINT_PCT) | np.logical_or.reduceat(invalid, starts)
        valid = (~bad).repeat(np.diff(np.r_[starts, len(seconds)]))
        result = None
        payload = None
        reserve = 0.0
        if code in priors:
            *weights, reserve = priors[code]
            payload = np.broadcast_to(
                np.array(weights)[:, None], (3, int((~bad).sum()))
            )
        lineage, solved = pool.submit(
            solve_with_lineage,
            code,
            fuel_rules().get(code, {}).get("model") or substitutes.get(code),
            values[:, valid],
            meta["taxi_s"].to_numpy()[~bad],
            payload,
            reserve,
            bool(fuel_rules().get(code, {}).get("model")),
            fuel_rules().get(code, {}).get("cruise_scale", 1.0),
        ).result()
        if solved is not None:
            result = np.full((6, len(groups)), np.nan)
            result[:, ~bad] = solved
        for j, g in enumerate(groups):
            reason = None
            if bad[j]:
                reason = "IMPLAUSIBLE_SPEED" if fake[j] > MAX_BAD_POINT_PCT else "INCOMPLETE_TRACK"
            elif result is None:
                reason = "NO_NATIVE_MODEL"
            elif not np.isfinite(result[:, j]).all() or np.any(result[:3, j] <= 0):
                reason = "MODEL_DOMAIN"
            if reason:
                output.append(
                    (
                        g,
                        "DISTANCE",
                        True,
                        reason,
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        None,
                        float(share[j]),
                        float(pct[j]),
                        *lineage,
                    )
                )
            else:
                low, mid, high, taxi, conv, cap = result[:, j]
                output.append(
                    (
                        g,
                        "OPENAP",
                        lineage[0] == "SURROGATE" and not fuel_rules().get(code, {}).get("model"),
                        None,
                        mid,
                        taxi,
                        low + taxi,
                        mid + taxi,
                        high + taxi,
                        bool(conv),
                        bool(cap),
                        float(share[j]),
                        float(pct[j]),
                        *lineage,
                    )
                )
    return pl.DataFrame(
        output,
        schema={
            "leg": pl.UInt32,
            "fuel_model_code": pl.String,
            "is_fallback": pl.Boolean,
            "fallback_reason": pl.String,
            "trip_fuel_airborne_kg": pl.Float64,
            "taxi_lto_fuel_kg": pl.Float64,
            "fuel_kg_low": pl.Float64,
            "fuel_kg_mid": pl.Float64,
            "fuel_kg_high": pl.Float64,
            "mass0_converged": pl.Boolean,
            "is_payload_capped": pl.Boolean,
            "gap_interpolated_pct": pl.Float64,
            "bad_point_pct": pl.Float64,
            "openap_match_mode": pl.String,
            "openap_typecode": pl.String,
            "openap_aircraft": pl.String,
            "openap_drag": pl.String,
            "openap_wrap": pl.String,
        },
        orient="row",
    )
