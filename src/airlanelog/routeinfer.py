"""Consistency-checked airport inference from the CC0 callsign route table.

An inferred airport never replaces an observed one and never creates observed
fuel. A candidate is accepted only when the route is unambiguous for the
callsign and the observed track agrees with it geometrically.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from itertools import pairwise

R_KM = 6371.0
MODES = ("ORIGIN_OBSERVED", "DEST_OBSERVED", "NEITHER_OBSERVED")


def _vec(lat, lon):
    a, b = math.radians(lat), math.radians(lon)
    return (math.cos(a) * math.cos(b), math.cos(a) * math.sin(b), math.sin(a))


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    return math.sqrt(_dot(a, a))


def gc_km(p, q):
    a, b = _vec(*p), _vec(*q)
    return R_KM * math.atan2(_norm(_cross(a, b)), _dot(a, b))


def bearing(p, q):
    la1, la2, dl = math.radians(p[0]), math.radians(q[0]), math.radians(q[1] - p[1])
    y = math.sin(dl) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def cross_along(a, b, p):
    """Signed distance of p from the great circle a to b and the along-track distance from a."""
    va, vb, vp = _vec(*a), _vec(*b), _vec(*p)
    n = _cross(va, vb)
    nn = _norm(n)
    if nn == 0:
        return math.inf, math.inf
    n = (n[0] / nn, n[1] / nn, n[2] / nn)
    xt = R_KM * math.asin(max(-1.0, min(1.0, _dot(vp, n))))
    # Along-track: angle in the plane of the circle, measured from a toward b.
    t = _cross(n, va)
    along = R_KM * math.atan2(_dot(vp, t), _dot(vp, va))
    return xt, along


def angle_diff(x, y):
    d = abs(x - y) % 360
    return min(d, 360 - d)


@dataclass
class Result:
    mode: str
    segment: str
    inferred_origin: str | None
    inferred_dest: str | None
    evidence: dict

    def json(self) -> str:
        return json.dumps(self.evidence, sort_keys=True, separators=(",", ":"))


def _fits(a, b, p1, p2, mode_params, geom):
    """Geometry of one candidate segment. Returns evidence or a rejection reason."""
    length = gc_km(a, b)
    if length < 1:
        return "DEGENERATE_SEGMENT"
    xt1, al1 = cross_along(a, b, p1)
    xt2, al2 = cross_along(a, b, p2)
    m = geom["along_margin_km"]
    if max(abs(xt1), abs(xt2)) > mode_params["max_cross_track_km"]:
        return "OFF_GREAT_CIRCLE"
    if not (-m <= al1 <= length + m and -m <= al2 <= length + m):
        return "OUTSIDE_SEGMENT"
    disp = gc_km(p1, p2)
    ev = {
        "length_km": round(length, 1),
        "xt_first_km": round(abs(xt1), 1),
        "xt_last_km": round(abs(xt2), 1),
        "along_first_km": round(al1, 1),
        "along_last_km": round(al2, 1),
        "displacement_km": round(disp, 1),
    }
    if disp >= geom["min_displacement_km"]:
        diff = angle_diff(bearing(p1, p2), bearing(a, b))
        ev["bearing_diff_deg"] = round(diff, 1)
        if diff > mode_params["max_bearing_diff_deg"]:
            return "HEADING_MISMATCH"
    else:
        ev["bearing_diff_deg"] = None
        return "NO_USABLE_HEADING"
    return ev


def infer_leg(call, obs_o, obs_d, p1, p2, routes, coords, params):
    """Return a Result, or a rejection reason string. Observed ends are inputs, never changed."""
    if obs_o and obs_d:
        return "BOTH_OBSERVED"
    seq = routes.get(call)
    if not seq:
        return "NO_ROUTE"
    mode = "ORIGIN_OBSERVED" if obs_o else "DEST_OBSERVED" if obs_d else "NEITHER_OBSERVED"
    mp = params["modes"][mode]
    if not mp["enabled"]:
        return "MODE_DISABLED"
    if obs_o:
        if obs_o not in seq[:-1]:
            return "OBSERVED_NOT_IN_ROUTE"
        segs = [seq.index(obs_o)]
        if seq.count(obs_o) > 1:
            return "REPEATED_AIRPORT"
    elif obs_d:
        if obs_d not in seq[1:]:
            return "OBSERVED_NOT_IN_ROUTE"
        if seq.count(obs_d) > 1:
            return "REPEATED_AIRPORT"
        segs = [seq.index(obs_d) - 1]
    else:
        segs = list(range(len(seq) - 1))
    passed = []
    last_reason = "NO_SEGMENT"
    for i in segs:
        a, b = seq[i], seq[i + 1]
        if a not in coords or b not in coords:
            last_reason = "AIRPORT_NOT_IN_REFERENCE"
            continue
        out = _fits(coords[a], coords[b], p1, p2, mp, params["geometry"])
        if isinstance(out, dict):
            passed.append((i, a, b, out))
        else:
            last_reason = out
    if not passed:
        return last_reason
    if len(passed) > 1:
        return "MULTI_STOP_AMBIGUOUS"
    i, a, b, ev = passed[0]
    ev.update(rule=mode, route="-".join(seq), segment=i)
    return Result(
        mode,
        f"{a}-{b}",
        None if obs_o else a,
        None if obs_d else b,
        ev,
    )


def _airports(db):
    coords, sks = {}, {}
    for icao, lat, lon, sk in db.execute(
        """SELECT icao_code, latitude_deg, longitude_deg, airport_sk FROM silver_star.dim_airport
           WHERE airport_sk <> -1 AND latitude_deg IS NOT NULL AND longitude_deg IS NOT NULL"""
    ).fetchall():
        coords[icao], sks[icao] = (lat, lon), sk
    return coords, sks


def evaluate(rows, routes, coords, params):
    """Hold out each end of legs with both airports observed, infer it and compare.

    Returns {mode: counters}. ``rows`` are (call, origin, dest, p1, p2).
    """
    out = {m: {"tested": 0, "accepted": 0, "correct": 0, "reasons": {}} for m in MODES}
    base = {"both_observed_legs": 0, "with_route": 0, "exact_pair": 0, "pair_in_route": 0}
    for call, o, d, p1, p2 in rows:
        if not (o and d and call):
            continue
        base["both_observed_legs"] += 1
        seq = routes.get(call)
        if not seq:
            continue
        base["with_route"] += 1
        pairs = list(pairwise(seq))
        base["exact_pair"] += (o, d) in pairs
        base["pair_in_route"] += o in seq and d in seq
        for mode, (ho, hd) in {
            "DEST_OBSERVED": (None, d),
            "ORIGIN_OBSERVED": (o, None),
            "NEITHER_OBSERVED": (None, None),
        }.items():
            res = infer_leg(call, ho, hd, p1, p2, routes, coords, params)
            c = out[mode]
            c["tested"] += 1
            if isinstance(res, Result):
                c["accepted"] += 1
                got = (res.inferred_origin or o, res.inferred_dest or d)
                c["correct"] += got == (o, d)
            else:
                c["reasons"][res] = c["reasons"].get(res, 0) + 1
    return out, base


def apply(db, path, *, params=None, record=True):
    """Fill the inference columns of the temp table ``work`` and record the measurement.

    Rows are keyed by ``leg_key``: ``leg`` restarts in every shard and is not unique.
    """
    from .reference.routes import load_params, load_routes

    params = params or load_params()
    routes, digest = load_routes(path, params["table"]["sha256"])
    coords, sks = _airports(db)
    rows = db.execute(
        "SELECT leg_key, flight, x, y, u, v, origin_icao, dest_icao FROM work"
    ).fetchall()
    updates, ev_rows = [], []
    for leg_key, flight, x, y, u, v, o, d in rows:
        call = (flight or "").strip().upper()
        ev_rows.append((call, o, d, (x, y), (u, v)))
        if not call or (o and d):
            continue
        res = infer_leg(call, o, d, (x, y), (u, v), routes, coords, params)
        if isinstance(res, Result):
            updates.append(
                (
                    leg_key,
                    res.inferred_origin,
                    sks.get(res.inferred_origin),
                    res.inferred_dest,
                    sks.get(res.inferred_dest),
                    res.json(),
                )
            )
    db.execute(
        "CREATE OR REPLACE TEMP TABLE route_updates(leg_key UUID, o_icao VARCHAR, o_sk BIGINT,"
        " d_icao VARCHAR, d_sk BIGINT, evidence VARCHAR)"
    )
    db.executemany("INSERT INTO route_updates VALUES (?,?,?,?,?,?)", updates)
    db.execute(
        """UPDATE work SET origin_icao_inferred = u.o_icao, origin_airport_inferred_sk = u.o_sk,
                  dest_icao_inferred = u.d_icao, dest_airport_inferred_sk = u.d_sk,
                  inference_evidence = u.evidence, route_table_sha256 = ?
           FROM route_updates u WHERE work.leg_key = u.leg_key""",
        [digest],
    )
    if record:
        measured, base = evaluate(ev_rows, routes, coords, params)
        db.execute(
            """CREATE TABLE IF NOT EXISTS control.route_inference_eval(
               route_table_sha256 VARCHAR, mode VARCHAR, max_cross_track_km DOUBLE,
               max_bearing_diff_deg DOUBLE, enabled BOOLEAN, tested BIGINT, accepted BIGINT,
               correct BIGINT, reasons VARCHAR, baseline VARCHAR)"""
        )
        for mode, c in measured.items():
            mp = params["modes"][mode]
            db.execute(
                "INSERT INTO control.route_inference_eval VALUES (?,?,?,?,?,?,?,?,?,?)",
                [digest, mode, mp["max_cross_track_km"], mp["max_bearing_diff_deg"], mp["enabled"],
                 c["tested"], c["accepted"], c["correct"], json.dumps(c["reasons"], sort_keys=True),
                 json.dumps(base, sort_keys=True)],
            )
    return len(updates), digest


def calibrate(db, path, cross_track_km, bearing_deg, params=None):
    """Hold-out precision for each mode over a grid of thresholds, on the temp table ``work``.

    This is the only code that reproduces the choice of the thresholds in ``seeds/route_inference.toml``: every
    cross-track distance (km) and bearing difference (degrees) of the grid is tried, each pair gives tested, accepted
    and correct counts per mode, and each setting is the tightest grid point that keeps coverage within about one
    point of the loosest one. Run it on a built day workspace (``python -m airlanelog.routeinfer calibrate``).
    Returns (rows, base), rows being dicts of mode, xt, brg, tested, accepted, correct.
    """
    from .reference.routes import load_params, load_routes

    params = params or load_params()
    routes, _ = load_routes(path, params["table"]["sha256"])
    coords, _ = _airports(db)
    rows = [
        ((f or "").strip().upper(), o, d, (x, y), (u, v))
        for f, x, y, u, v, o, d in db.execute(
            "SELECT flight, x, y, u, v, origin_icao, dest_icao FROM work"
        ).fetchall()
    ]
    out, base = [], None
    for xt in cross_track_km:
        for brg in bearing_deg:
            trial = {
                "modes": {
                    m: {"enabled": True, "max_cross_track_km": xt, "max_bearing_diff_deg": brg}
                    for m in MODES
                },
                "geometry": params["geometry"],
            }
            measured, base = evaluate(rows, routes, coords, trial)
            for mode, c in measured.items():
                out.append({"mode": mode, "xt": xt, "brg": brg, **{k: c[k] for k in ("tested", "accepted", "correct")}})
    return out, base


def main(argv=None) -> int:
    """Build one ingested day in a scratch workspace, calibrate the thresholds on it and print the grid as JSON.

    ``python -m airlanelog.routeinfer calibrate --data-dir DIR --day 2026-12-18 --routes routes.csv.gz``

    The hold-out needs the callsign of every leg, which is never stored in Silver, so the day is rebuilt in a scratch
    database that exists only for the run and is deleted afterwards (the pattern of ``airlanelog.uncertainty``). The
    route table must be the one pinned in seeds/route_inference.toml. Needs the Bronze of the day and its two neighbours.
    """
    import argparse
    import sys
    from datetime import date
    from pathlib import Path

    import duckdb

    from . import legs as legs_mod
    from . import qa
    from .reference import load

    parser = argparse.ArgumentParser(prog="python -m airlanelog.routeinfer", description=main.__doc__)
    parser.add_argument("command", choices=["calibrate"])
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    parser.add_argument("--day", type=date.fromisoformat, default=date(2026, 12, 18))
    parser.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
    parser.add_argument("--routes", type=Path, required=True)
    parser.add_argument("--cross-track-km", nargs="+", type=float, default=[25, 50, 100, 200, 500])
    parser.add_argument("--bearing-deg", nargs="+", type=float, default=[10, 20, 30, 45, 60])
    args = parser.parse_args(argv)
    scratch = args.data_dir / "routeinfer_scratch.duckdb"
    for f in args.data_dir.glob("routeinfer_scratch.duckdb*"):
        f.unlink()
    # legs.build also writes the run's fact Parquet and Silver positions under the data directory. Remember what was
    # there, and remove whatever the build added, so that a calibration leaves positions and facts nowhere.
    subs = ("runs", "silver", "spill")
    existed = {sub: (args.data_dir / sub).exists() for sub in subs}
    keep = {p for sub in subs for p in (args.data_dir / sub).rglob("*")}
    try:
        with duckdb.connect(str(scratch), config={"threads": 3, "memory_limit": "4GB", "temp_directory": str(args.data_dir / "spill")}) as db:
            qa.apply_schema(db)
            load.load_allocation_rules(db)
            load.load_aircraft_types(db)
            try:
                legs_mod.build(db, args.data_dir, args.day, args.airports)  # no routes: the hold-out is measured here, not applied
            except qa.BlockingQAError:
                pass
            rows, base = calibrate(db, args.routes, args.cross_track_km, args.bearing_deg)
    finally:
        for f in args.data_dir.glob("routeinfer_scratch.duckdb*"):
            f.unlink()
        for sub in subs:
            top = args.data_dir / sub
            added = [p for p in top.rglob("*") if p not in keep]
            for p in sorted(added, key=lambda q: len(q.parts), reverse=True):  # deepest first, so directories are empty
                p.rmdir() if p.is_dir() else p.unlink()
            if not existed[sub] and top.is_dir() and not any(top.iterdir()):
                top.rmdir()
    json.dump({"day": str(args.day), "grid": rows, "base": base}, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
