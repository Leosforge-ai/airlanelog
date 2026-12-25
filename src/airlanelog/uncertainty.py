"""Measure the uncertainty of the fuel estimate on real legs, and turn it into a per-leg band and grade.

Every figure is a measurement on one day of data (percent change of a leg's fuel when one input is
changed), or an explicitly labelled assumption. Nothing here is a validation against measured
fuel: no operator fuel data is available. The experiments need the workspace of a build in the same
process (the temp table ``work`` and the cleaned positions), see ``run_experiments``.
"""

from __future__ import annotations

import tomllib
from importlib.resources import files

import numpy as np

DISTANCE_BANDS = ((0, 500, "0-500"), (500, 1500, "500-1500"), (1500, 3500, "1500-3500"), (3500, 1e9, "3500+"))
# Same-family neighbours: leave the exact model out and use the nearest type's model instead.
PROXY_PAIRS = {
    "A21N": "A20N", "A319": "A320", "A321": "A320", "A333": "A332", "B739": "B738", "B734": "B738",
    "B773": "B772", "B77W": "B772", "B789": "B788", "E195": "E190", "E75L": "E170", "B744": "B748",
    "A359": "A333", "B38M": "B738", "B738": "B739", "A320": "A319", "A332": "A333", "B788": "B789",
    "A20N": "A320", "B752": "B763", "E190": "E170",
}
# The same pair listed in the other direction is added by the experiment, A320 to A321 as well.
EXTRA_PAIRS = {"A320": "A321"}
GAP_SHARES = (10, 20, 40)
TRUNCATE_KM = (25, 50, 100, 200, 400, 800)


def band_of(km: float) -> str:
    for lo, hi, name in DISTANCE_BANDS:
        if lo <= km < hi:
            return name
    return DISTANCE_BANDS[-1][2]


def summarize(delta_pct) -> dict:
    """Distribution of signed percent changes: count, median, P5, P95 and the 68th and 90th percentile of |change|."""
    d = np.asarray([x for x in delta_pct if np.isfinite(x)], dtype=float)
    if not len(d):
        return {"n": 0}
    a = np.abs(d)
    return {
        "n": len(d),
        "median_pct": round(float(np.median(d)), 3),
        "p5_pct": round(float(np.percentile(d, 5)), 3),
        "p95_pct": round(float(np.percentile(d, 95)), 3),
        "abs_p68_pct": round(float(np.percentile(a, 68)), 3),
        "abs_p90_pct": round(float(np.percentile(a, 90)), 3),
    }


def remove_cruise_block(times_ms, share_pct: float, airborne_mask=None):
    """Mask that drops a contiguous block of ``share_pct`` of a leg's duration around its midpoint.

    The first and last 15 percent of the leg are always kept, so the block lies in cruise.
    Returns (keep_mask, removed_share_pct).
    """
    t = np.asarray(times_ms, dtype=float)
    if len(t) < 6:
        return np.ones(len(t), dtype=bool), 0.0
    span = t[-1] - t[0]
    centre = t[0] + span / 2
    half = span * share_pct / 200
    lo = max(centre - half, t[0] + 0.15 * span)
    hi = min(centre + half, t[-1] - 0.15 * span)
    drop = (t > lo) & (t < hi)
    return ~drop, 100.0 * (hi - lo) / span


def combine(components_pct) -> float:
    """Root-sum-square of independent relative components. Only valid for independent errors."""
    return float(np.sqrt(sum(c * c for c in components_pct if c is not None)))


def load_seed() -> dict:
    return tomllib.loads(files("airlanelog").joinpath("seeds", "fuel_uncertainty.toml").read_text())


def load_load_seed() -> dict:
    """Measured error of each load-prior layer (seeds/load_uncertainty.toml)."""
    return tomllib.loads(files("airlanelog").joinpath("seeds", "load_uncertainty.toml").read_text())


# --- experiments on a built day -------------------------------------------------------------------


def _points(db, keys):
    """Airborne and ground points of the sampled legs as a polars frame, with a dense ``leg`` id."""
    import polars as pl

    db.execute("CREATE OR REPLACE TEMP TABLE sample_keys(leg_key UUID, leg INTEGER)")
    db.executemany("INSERT INTO sample_keys VALUES (?, ?)", [(k, i) for i, k in enumerate(keys)])
    got = db.execute(
        """SELECT s.leg, w.type, p.ts_epoch_ms, p.lat, p.lon, p.tas_est_kts, p.gs_kts, p.alt_baro_ft,
                  p.vert_rate_fpm, p.tas_source, p.is_on_ground
           FROM silver_stg.track_points_clean p JOIN sample_keys s USING (leg_key) JOIN work w USING (leg_key)
           ORDER BY s.leg, p.ts_epoch_ms"""
    ).fetchnumpy()
    cols = {}
    for name, arr in got.items():
        cols[name] = np.ma.filled(arr.astype(float), np.nan) if np.ma.isMaskedArray(arr) and arr.dtype.kind == "f" else (
            arr.tolist() if np.ma.isMaskedArray(arr) else arr
        )
    frame = pl.DataFrame(cols).with_columns(pl.col("leg").cast(pl.UInt32))
    taxi = db.execute(
        "SELECT s.leg, w.taxi_s FROM sample_keys s JOIN work w USING (leg_key) ORDER BY s.leg"
    ).fetchall()
    legs = pl.DataFrame({"leg": [t[0] for t in taxi], "taxi_s": [float(t[1] or 0) for t in taxi]}).with_columns(
        pl.col("leg").cast(pl.UInt32)
    )
    return frame, legs


def _fuel(frame, legs, pool):
    """fuel_kg_mid per leg id from the production estimator. Missing for legs it could not model."""
    from . import fuel

    out = fuel.estimate(frame, legs, pool, {}, {})
    return {int(r["leg"]): r["fuel_kg_mid"] for r in out.iter_rows(named=True) if r["fuel_kg_mid"] is not None}


def _sample(db, where, n, seed, per_type=None):
    rows = db.execute(
        f"""SELECT f.leg_key, w.type, coalesce(t.body_class, 'UNKNOWN'), w.gcd_km, f.fuel_kg_mid, w.track_dist_km
            FROM silver_star.fact_leg_fuel_estimate f JOIN work w USING (leg_key)
            LEFT JOIN silver_star.dim_aircraft_type t ON t.doc8643_typecode = w.type
            WHERE f.fuel_model_code = 'OPENAP' AND f.fuel_kg_mid IS NOT NULL AND {where}
            ORDER BY hash(w.type || '|' || w.departure::VARCHAR || '|' || round(w.gcd_km, 1)::VARCHAR || '|{seed}'), w.type, w.departure"""
    ).fetchall()
    if per_type:
        seen, out = {}, []
        for r in rows:
            if seen.get(r[1], 0) < per_type:
                seen[r[1]] = seen.get(r[1], 0) + 1
                out.append(r)
        return out[:n]
    return rows[:n]


def _by(results, key_index):
    """Summaries by body class, distance band and overall for rows (type, body, gcd, delta)."""
    groups = {"ALL": [r[3] for r in results]}
    for r in results:
        groups.setdefault(f"body:{r[key_index]}", []).append(r[3])
        groups.setdefault(f"distance:{band_of(r[2])}", []).append(r[3])
    return {k: summarize(v) for k, v in groups.items()}


def run_experiments(db, pool, n=1200, seed=1) -> dict:
    """All measurements. Needs the temp table ``work`` and cleaned positions of the built day."""
    out = {}
    # E0, the load envelope already in the fuel fact.
    env = db.execute(
        """SELECT w.type, coalesce(t.body_class, 'UNKNOWN'), w.gcd_km,
                  (f.fuel_kg_high - f.fuel_kg_low) / 2.0 * 100 / f.fuel_kg_mid, (f.fuel_kg_low - f.fuel_kg_mid) * 100 / f.fuel_kg_mid,
                  (f.fuel_kg_high - f.fuel_kg_mid) * 100 / f.fuel_kg_mid
           FROM silver_star.fact_leg_fuel_estimate f JOIN work w USING (leg_key)
           LEFT JOIN silver_star.dim_aircraft_type t ON t.doc8643_typecode = w.type
           WHERE f.fuel_model_code = 'OPENAP' AND f.fuel_kg_mid > 0"""
    ).fetchall()
    out["E0_envelope_half_width_pct"] = _by([(r[0], r[1], r[2], r[3]) for r in env], 1)
    out["E0_envelope_low_pct"] = _by([(r[0], r[1], r[2], r[4]) for r in env], 1)
    out["E0_envelope_high_pct"] = _by([(r[0], r[1], r[2], r[5]) for r in env], 1)

    def run(label, where, mutate, per_type=None, size=n):
        sample = _sample(db, where, size, seed, per_type)
        if not sample:
            out[label] = {"sampled": 0, "evaluated": 0}
            return []
        keys = [r[0] for r in sample]
        frame, legs = _points(db, keys)
        alt_frame, alt_legs = mutate(frame, legs)
        base = {i: r[4] for i, r in enumerate(sample)}
        changed = _fuel(alt_frame, alt_legs, pool)
        res = [(sample[i][1], sample[i][2], sample[i][3], 100.0 * (changed[i] - base[i]) / base[i]) for i in changed if base.get(i)]
        out[label] = {**_by(res, 1), "sampled": len(sample), "evaluated": len(res)}
        return res

    import polars as pl

    # E1 model swap: the exact model of a type replaced by its neighbour's model.
    pair_res = {}
    for x, y in [*PROXY_PAIRS.items(), *EXTRA_PAIRS.items()]:
        res = run(f"E1_swap_{x}_to_{y}", f"w.type = '{x}' AND f.openap_match_mode = 'EXACT'",
                  lambda f, l, y=y: (f.with_columns(pl.lit(y).alias("type")), l), size=150)
        pair_res[f"{x}->{y}"] = res
    allswap = [r for rs in pair_res.values() for r in rs]
    out["E1_swap_all"] = {**_by(allswap, 1), "pairs": len(pair_res)}

    # E2 ground speed in place of the true airspeed, on legs that broadcast their TAS.
    # Almost no leg broadcasts its airspeed all the way, so take legs where at least half of the points do and scale
    # the change by the share of points replaced. Both the Mach-with-temperature and the TAS broadcast count as observed.
    share_sql = "avg(CASE WHEN tas_source IN ('MODE_S_TAS','MODE_S_MACH') THEN 1.0 ELSE 0.0 END)"
    observed = (
        "f.gap_interpolated_pct = 0 AND w.leg_key IN (SELECT leg_key FROM silver_stg.track_points_clean "
        f"GROUP BY leg_key HAVING {share_sql} >= 0.5)"
    )
    out["E2_mean_observed_share"] = db.execute(
        f"SELECT avg(share) FROM (SELECT {share_sql} AS share FROM silver_stg.track_points_clean GROUP BY leg_key HAVING {share_sql} >= 0.5)"
    ).fetchone()[0]
    out["E7_observed_airspeed_share_quartiles"] = db.execute(
        f"SELECT quantile_cont(share, [0.1, 0.25, 0.5, 0.75, 0.9]) FROM (SELECT {share_sql} AS share FROM silver_stg.track_points_clean GROUP BY leg_key)"
    ).fetchone()[0]
    run("E2_ground_speed_as_airspeed", observed, lambda f, l: (f.with_columns(pl.col("gs_kts").alias("tas_est_kts")), l))
    out["E7_leg_tas_source_share"] = {
        k: v
        for k, v in db.execute(
            "SELECT coalesce(tas_source, 'NONE'), count(*) FROM silver_star.fact_leg_fuel_estimate WHERE fuel_model_code = 'OPENAP' GROUP BY 1"
        ).fetchall()
    }
    out["E7_legs_with_half_observed_airspeed"] = db.execute(
        f"SELECT count(*) FILTER (WHERE share >= 0.5), count(*) FROM (SELECT {share_sql} AS share FROM silver_stg.track_points_clean GROUP BY leg_key)"
    ).fetchone()

    # E3 a stretch of cruise removed and bridged.
    for share in GAP_SHARES:
        def gap(f, l, share=share):
            parts = []
            for g, sub in f.group_by("leg", maintain_order=True):
                keep, _ = remove_cruise_block(sub["ts_epoch_ms"].to_numpy(), share)
                parts.append(sub.filter(pl.Series(keep)))
            return pl.concat(parts), l

        run(f"E3_gap_{share}pct", "w.gap_count = 0 AND f.gap_interpolated_pct = 0 AND f.bad_point_pct = 0 AND w.track_dist_km > 800", gap)

    # E4 the first or last D km of the track missing (what a partial track leaves out).
    from .tracks import distance

    for km in TRUNCATE_KM:
        for end in ("start", "end"):
            def cut(f, l, km=km, end=end):
                parts = []
                for g, sub in f.group_by("leg", maintain_order=True):
                    lat, lon = sub["lat"].to_numpy(), sub["lon"].to_numpy()
                    step = np.r_[0.0, distance(lat[1:], lon[1:], lat[:-1], lon[:-1])]
                    run_km = np.cumsum(step)
                    keep = run_km >= km if end == "start" else run_km <= run_km[-1] - km
                    parts.append(sub.filter(pl.Series(keep)))
                return pl.concat(parts), l

            run(f"E4_missing_{km}km_{end}", f"w.track_dist_km > {km * 2.5} AND w.gap_count = 0", cut, size=600)

    # E6 how far the unseen part of a partial track extends (from the route evidence).
    miss = db.execute(
        """SELECT json_extract_string(inference_evidence, '$.rule'),
                  greatest(0, json_extract(inference_evidence, '$.along_first_km')::DOUBLE),
                  greatest(0, json_extract(inference_evidence, '$.length_km')::DOUBLE - json_extract(inference_evidence, '$.along_last_km')::DOUBLE)
           FROM silver_stg.flight_legs_stitched WHERE inference_evidence IS NOT NULL"""
    ).fetchall()
    start = [r[1] for r in miss if r[0] in ("DEST_OBSERVED", "NEITHER_OBSERVED") and r[1] is not None]
    end = [r[2] for r in miss if r[0] in ("ORIGIN_OBSERVED", "NEITHER_OBSERVED") and r[2] is not None]
    quart = lambda v: [round(float(np.percentile(v, q)), 1) for q in (25, 50, 75, 90)] if v else None
    out["E6_missing_km_start_p25_p50_p75_p90"] = quart(start)
    out["E6_missing_km_end_p25_p50_p75_p90"] = quart(end)
    out["E6_counts"] = [len(start), len(end)]
    out["_seed"] = seed
    return out


def main(argv=None) -> int:
    """Build one day in a scratch workspace and write the measurements as JSON."""
    import argparse
    import json
    from concurrent.futures import ProcessPoolExecutor
    from datetime import date
    from multiprocessing import get_context
    from pathlib import Path

    import duckdb

    from . import legs as legs_mod
    from . import qa
    from .reference import load

    parser = argparse.ArgumentParser(prog="python -m airlanelog.uncertainty", description=main.__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--day", type=date.fromisoformat, default=date(2026, 12, 18))
    parser.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
    parser.add_argument("--routes", type=Path, default=None)
    parser.add_argument("--n", type=int, default=1200)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    path = args.data_dir / "uncertainty.db"
    for f in args.data_dir.glob("uncertainty.db*"):
        f.unlink()
    with duckdb.connect(str(path), config={"threads": 3, "memory_limit": "4GB", "temp_directory": str(args.data_dir / "spill")}) as db:
        qa.apply_schema(db)
        load.load_allocation_rules(db)
        load.load_aircraft_types(db)
        try:
            legs_mod.build(db, args.data_dir, args.day, args.airports, routes=args.routes)
        except qa.BlockingQAError:
            pass
        with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
            result = run_experiments(db, pool, n=args.n)
    for f in args.data_dir.glob("uncertainty.db*"):
        f.unlink()
    text = json.dumps(result, indent=1, sort_keys=True)
    (args.out or args.data_dir / "uncertainty.json").write_text(text)
    print(text[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# --- per-leg band and grade ------------------------------------------------------------------------


def interp_sql(expr: str, xs, ys) -> str:
    """A piecewise-linear SQL function of ``expr`` through the points (xs, ys), flat outside them, NULL for NULL."""
    if len(xs) != len(ys) or len(xs) < 2:
        raise ValueError("need matching points")
    cases = [f"WHEN {expr} IS NULL THEN NULL", f"WHEN {expr} <= {xs[0]} THEN {ys[0]}"]
    for (x0, y0), (x1, y1) in zip(zip(xs, ys, strict=True), list(zip(xs, ys, strict=True))[1:], strict=False):
        slope = (y1 - y0) / (x1 - x0)
        cases.append(f"WHEN {expr} <= {x1} THEN {y0} + {slope!r} * ({expr} - {x0})")
    return f"(CASE {' '.join(cases)} ELSE {ys[-1]} END)"


def band_columns(seed: dict | None = None) -> str:
    """SQL columns for ``v_candidate``: the load envelope, the quantified relative uncertainty and the grade.

    ``fuel_rel_uncertainty_pct`` combines only the components that were measured or assumed in
    ``seeds/fuel_uncertainty.toml``, as independent errors (root of the sum of squares). It does not
    contain the OpenAP model's own error and it does not contain the shortfall of a partial track.
    """
    seed = seed or load_seed()
    loads = load_load_seed()
    a, m = seed["assumptions"], seed["measured"]
    lf_cases = " ".join(f"WHEN '{g}' THEN {v!r}" for g, v in loads["lf_sigma_points"].items())
    lf_sigma = f"(CASE load_grain {lf_cases} ELSE {a['load_factor_sigma_points']!r} END)"
    cargo_cases = " ".join(f"WHEN '{g}' THEN {v!r}" for g, v in loads["cargo_sigma_kg_per_departure"].items())
    cargo_sigma = f"(CASE cargo_grain {cargo_cases} ELSE 0.0 END)"
    seat_cases = " ".join(f"WHEN '{b}' THEN {v!r}" for b, v in loads["seat_sigma_pct"].items())
    seats_sigma = f"(CASE seat_basis {seat_cases} ELSE 0.0 END)"
    mass = f"({lf_sigma} / 100.0 * (fe_fuel_kg_high - fe_fuel_kg_low) * 100.0 / nullif(fe_fuel_kg_mid, 0))"
    swap = m["model_swap_abs_p68_pct"]
    by_body = " ".join(f"WHEN '{k.upper()}' THEN {v!r}" for k, v in swap.items() if k != "all")
    syn = f"IF(fuel_model_class IN ('SYNONYM', 'SURROGATE'), CASE body_class {by_body} ELSE {swap['all']!r} END, 0.0)"
    full_gs, mixed = m["ground_speed_full_abs_p68_pct"], m["ground_speed_mixed_gs_share"]
    gs = f"CASE fe_tas_source WHEN 'GS_RAW' THEN {full_gs!r} WHEN 'MIXED' THEN {full_gs * mixed!r} ELSE 0.0 END"
    # The share of the track filled in: the larger of the time share bridged and, on a leg between Europe and North America, the distance share with
    # no positions received. The measurement (E3) reaches 40%; beyond it the error is extrapolated as the share over 40% to the power of an assumed
    # exponent (assumption, METHODOLOGY), because no stretch longer than 40% was removed and compared.
    share = "greatest(coalesce(fe_gap_interpolated_pct, 0), coalesce(ocean_gap_share_pct, 0))"
    last_share, last_abs = m["gap_share_pct"][-1], m["gap_abs_p68_pct"][-1]
    gap = (
        f"IF({share} > {last_share!r}, {last_abs!r} * pow({share} / {last_share!r}, {a['gap_extrapolation_exponent']!r}), "
        + interp_sql(share, [0.0, *m["gap_share_pct"]], [0.0, *m["gap_abs_p68_pct"]])
        + ")"
    )
    start = interp_sql("origin_missing_km", [0.0, *m["missing_km"]], [0.0, *m["shortfall_start_median_pct"]])
    end = interp_sql("dest_missing_km", [0.0, *m["missing_km"]], [0.0, *m["shortfall_end_median_pct"]])
    grade = seed["grade"]
    return f"""
       sqrt(coalesce({mass}, 0.0) ^ 2 + {syn} ^ 2 + {gs} ^ 2 + {gap} ^ 2 + coalesce(fe_model_unc_pct, 0.0) ^ 2) AS fuel_rel_uncertainty_pct,
       CASE WHEN list_has_any(fill_kinds, {sql_list(grade['d'])}) THEN 'D'
            WHEN list_has_any(fill_kinds, {sql_list(grade['c'])}) OR coalesce(fe_gap_interpolated_pct, 0) > {grade['gap_c_over_pct']!r} THEN 'C'
            WHEN list_has_any(fill_kinds, {sql_list(grade['b'])}) THEN 'B'
            ELSE 'A' END AS fuel_quality_grade,
       wtw_no_rf_kg * fe_fuel_kg_low / nullif(fe_fuel_kg_mid, 0) AS wtw_low_kg,
       wtw_no_rf_kg * fe_fuel_kg_high / nullif(fe_fuel_kg_mid, 0) AS wtw_high_kg,
       IF(origin_missing_km IS NULL AND dest_missing_km IS NULL, NULL,
          coalesce({start}, 0.0) + coalesce({end}, 0.0)) AS fuel_partial_shortfall_pct,
       IF(pax_km IS NOT NULL AND seats_installed > 0 AND pax_carried > 0,
          sqrt(fuel_rel_uncertainty_pct ^ 2 + ({lf_sigma} / (pax_carried * 1.0 / seats_installed)) ^ 2
               + {seats_sigma} ^ 2), NULL) AS intensity_pkm_rel_uncertainty_pct,
       IF(freight_tkm > 0 AND cargo_kg > 0,
          least(sqrt(fuel_rel_uncertainty_pct ^ 2 + ({cargo_sigma} / cargo_kg * 100.0) ^ 2), 999.0), NULL) AS intensity_tkm_rel_uncertainty_pct"""


def sql_list(codes) -> str:
    return "[" + ", ".join(f"'{c}'" for c in codes) + "]"
