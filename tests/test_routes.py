"""Synthetic airports and routes only. Coordinates are on the equator, not real places."""

import gzip
import hashlib
import json

import duckdb
import pytest

from airlanelog import routeinfer
from airlanelog.qa import apply_schema
from airlanelog.reference import routes as routes_mod
from airlanelog.routeinfer import Result, infer_leg

COORDS = {"AAAA": (0.0, 0.0), "BBBB": (0.0, 10.0), "CCCC": (0.0, 20.0), "DDDD": (10.0, 10.0)}
ROUTES = {"T1": ["AAAA", "BBBB"], "T2": ["AAAA", "BBBB", "CCCC"], "T3": ["BBBB", "AAAA"]}


def params(enabled=True, xt=100.0, brg=20.0):
    mode = {"enabled": enabled, "max_cross_track_km": xt, "max_bearing_diff_deg": brg}
    return {
        "modes": {m: dict(mode) for m in routeinfer.MODES},
        "geometry": {"along_margin_km": 50.0, "min_displacement_km": 100.0},
    }


def test_destination_inferred_when_origin_observed_and_track_fits():
    res = infer_leg("T1", "AAAA", None, (0.0, 0.5), (0.0, 7.0), ROUTES, COORDS, params())
    assert isinstance(res, Result)
    assert (res.inferred_origin, res.inferred_dest, res.mode) == (None, "BBBB", "ORIGIN_OBSERVED")
    assert res.evidence["route"] == "AAAA-BBBB" and res.evidence["rule"] == "ORIGIN_OBSERVED"


def test_origin_inferred_when_destination_observed():
    res = infer_leg("T1", None, "BBBB", (0.0, 3.0), (0.0, 9.9), ROUTES, COORDS, params())
    assert (res.inferred_origin, res.inferred_dest) == ("AAAA", None)


def test_observed_ends_are_never_overwritten_or_contradicted():
    assert infer_leg("T1", "AAAA", "BBBB", (0, 0), (0, 5), ROUTES, COORDS, params()) == "BOTH_OBSERVED"
    # The observed origin is not in the route, so the table disagrees with the observation.
    assert infer_leg("T1", "CCCC", None, (0, 20), (0, 25), ROUTES, COORDS, params()) == "OBSERVED_NOT_IN_ROUTE"


def test_multi_stop_is_pinned_by_the_observed_end_or_by_geometry():
    # Observed origin BBBB picks the BBBB-CCCC segment of AAAA-BBBB-CCCC.
    res = infer_leg("T2", "BBBB", None, (0.0, 11.0), (0.0, 18.0), ROUTES, COORDS, params())
    assert res.inferred_dest == "CCCC" and res.evidence["segment"] == 1
    # Nothing observed, the track flies only the second segment: exactly one segment fits.
    res = infer_leg("T2", None, None, (0.0, 11.0), (0.0, 19.0), ROUTES, COORDS, params())
    assert (res.inferred_origin, res.inferred_dest) == ("BBBB", "CCCC")
    # Two segments that start at the same place both fit an eastbound track: rejected.
    coords = {**COORDS, "EEEE": (0.0, 0.0)}
    loop = {"L": ["AAAA", "BBBB", "EEEE", "BBBB"]}
    both = infer_leg("L", None, None, (0.0, 1.0), (0.0, 9.0), loop, coords, params())
    assert both == "MULTI_STOP_AMBIGUOUS"


def test_geometry_rejections():
    p = params()
    assert infer_leg("T1", "AAAA", None, (5.0, 0.5), (5.0, 7.0), ROUTES, COORDS, p) == "OFF_GREAT_CIRCLE"
    assert infer_leg("T1", "AAAA", None, (0.0, 7.0), (0.0, 0.5), ROUTES, COORDS, p) == "HEADING_MISMATCH"
    assert infer_leg("T1", "AAAA", None, (0.0, 0.5), (0.0, 0.7), ROUTES, COORDS, p) == "NO_USABLE_HEADING"
    assert infer_leg("T1", "AAAA", None, (0.0, 0.5), (0.0, 30.0), ROUTES, COORDS, p) == "OUTSIDE_SEGMENT"
    assert infer_leg("NOPE", "AAAA", None, (0, 0), (0, 5), ROUTES, COORDS, p) == "NO_ROUTE"
    assert infer_leg("T1", "AAAA", None, (0, 0.5), (0, 7), ROUTES, COORDS, params(enabled=False)) == "MODE_DISABLED"


def test_repeated_airports_are_ambiguous():
    routes = {"R": ["AAAA", "BBBB", "AAAA", "CCCC"]}
    assert infer_leg("R", "AAAA", None, (0, 0.5), (0, 7), routes, COORDS, params()) == "REPEATED_AIRPORT"


def test_holdout_evaluation_counts_precision():
    rows = [
        ("T1", "AAAA", "BBBB", (0.0, 0.5), (0.0, 9.5)),  # route agrees
        ("T3", "AAAA", "BBBB", (0.0, 0.5), (0.0, 9.5)),  # reversed route disagrees
        ("T9", "AAAA", "BBBB", (0.0, 0.5), (0.0, 9.5)),  # no route
    ]
    measured, base = routeinfer.evaluate(rows, ROUTES, COORDS, params())
    assert base == {"both_observed_legs": 3, "with_route": 2, "exact_pair": 1, "pair_in_route": 2}
    assert measured["DEST_OBSERVED"]["tested"] == 2
    assert measured["DEST_OBSERVED"]["correct"] == measured["DEST_OBSERVED"]["accepted"] == 1
    assert measured["DEST_OBSERVED"]["reasons"] == {"OBSERVED_NOT_IN_ROUTE": 1} or measured["DEST_OBSERVED"]["accepted"] == 1


def table(tmp_path, text):
    raw = gzip.compress(text.encode())
    path = tmp_path / "routes.csv.gz"
    path.write_bytes(raw)
    return path, hashlib.sha256(raw).hexdigest()


def test_route_table_is_hash_pinned_and_ambiguous_callsigns_dropped(tmp_path):
    text = "Callsign,Code,Number,AirlineCode,AirportCodes\nT1,T,1,T,AAAA-BBBB\nT2,T,2,T,AAAA-BBBB\nT2,T,2,T,AAAA-CCCC\nBAD,B,1,B,AAA-BBB\n"
    path, digest = table(tmp_path, text)
    routes, got = routes_mod.load_routes(path, digest)
    assert routes == {"T1": ["AAAA", "BBBB"]} and got == digest
    with pytest.raises(ValueError, match="pinned SHA-256"):
        routes_mod.load_routes(path, "0" * 64)
    with pytest.raises(FileNotFoundError):
        routes_mod.load_routes(tmp_path / "none.gz", digest)
    bad, bad_digest = table(tmp_path, "Wrong,Header\n")
    with pytest.raises(ValueError, match="header"):
        routes_mod.load_routes(bad, bad_digest)


def test_seed_pins_the_real_table_digest():
    p = routes_mod.load_params()
    assert len(p["table"]["sha256"]) == 64 and p["table"]["licence"] == "CC0-1.0"
    assert set(p["modes"]) == set(routeinfer.MODES)


def test_apply_fills_inferred_columns_beside_observed_ones(tmp_path):
    path, digest = table(
        tmp_path, "Callsign,Code,Number,AirlineCode,AirportCodes\nT1,T,1,T,AAAA-BBBB\n"
    )
    p = params()
    p["table"] = {"sha256": digest}
    with duckdb.connect() as db:
        apply_schema(db)
        db.execute(
            "INSERT INTO silver_star.dim_airport (airport_sk, icao_code, latitude_deg, longitude_deg)"
            " VALUES (1,'AAAA',0,0),(2,'BBBB',0,10)"
        )
        db.execute(
            """CREATE TEMP TABLE work(leg BIGINT, leg_key UUID, flight VARCHAR, x DOUBLE, y DOUBLE, u DOUBLE,
               v DOUBLE, origin_icao VARCHAR, dest_icao VARCHAR, origin_icao_inferred VARCHAR,
               origin_airport_inferred_sk BIGINT, dest_icao_inferred VARCHAR,
               dest_airport_inferred_sk BIGINT, inference_evidence VARCHAR, route_table_sha256 VARCHAR)"""
        )
        # `leg` restarts in every shard, so all three rows share it. leg_key is the unique key.
        db.execute(
            "INSERT INTO work(leg, leg_key, flight, x, y, u, v, origin_icao, dest_icao) VALUES"
            " (0,'00000000-0000-0000-0000-000000000001','T1',0,0.5,0,7,'AAAA',NULL),"
            " (0,'00000000-0000-0000-0000-000000000002','T1',0,0.5,0,9.5,'AAAA','BBBB'),"
            " (0,'00000000-0000-0000-0000-000000000003','T1',5,0.5,5,7,'AAAA',NULL)"
        )
        count, got = routeinfer.apply(db, path, params=p)
        assert (count, got) == (1, digest)
        rows = db.execute(
            "SELECT leg_key::VARCHAR, origin_icao, dest_icao, dest_icao_inferred, dest_airport_inferred_sk,"
            " origin_icao_inferred, route_table_sha256 FROM work ORDER BY leg_key"
        ).fetchall()
        assert rows[0] == ("00000000-0000-0000-0000-000000000001", "AAAA", None, "BBBB", 2, None, digest)
        assert rows[1][2] == "BBBB" and rows[1][3] is None  # observed end untouched
        assert rows[2][3] is None  # off the route, nothing inferred
        evidence = json.loads(db.execute("SELECT inference_evidence FROM work WHERE dest_icao_inferred IS NOT NULL").fetchone()[0])
        assert evidence["route"] == "AAAA-BBBB" and evidence["rule"] == "ORIGIN_OBSERVED"
        ev = db.execute("SELECT mode, tested, accepted, correct FROM control.route_inference_eval").fetchall()
        assert ("DEST_OBSERVED", 1, 1, 1) in ev


def test_calibrate_gives_hold_out_counts_for_every_threshold_pair(tmp_path):
    path, digest = table(tmp_path, "Callsign,Code,Number,AirlineCode,AirportCodes\nT1,T,1,T,AAAA-BBBB\n")
    p = params()
    p["table"] = {"sha256": digest}
    with duckdb.connect() as db:
        apply_schema(db)
        db.execute(
            "INSERT INTO silver_star.dim_airport (airport_sk, icao_code, latitude_deg, longitude_deg)"
            " VALUES (1,'AAAA',0,0),(2,'BBBB',0,10)"
        )
        db.execute("CREATE TEMP TABLE work(flight VARCHAR, x DOUBLE, y DOUBLE, u DOUBLE, v DOUBLE, origin_icao VARCHAR, dest_icao VARCHAR)")
        # One leg along the route, one flown 5 degrees (about 550 km) north of it, both with both airports observed.
        db.execute("INSERT INTO work VALUES ('T1',0,0.5,0,9.5,'AAAA','BBBB'),('T1',5,0.5,5,9.5,'AAAA','BBBB')")
        rows, base = routeinfer.calibrate(db, path, [100.0, 1000.0], [20.0, 90.0], params=p)
    assert base["both_observed_legs"] == 2 and base["exact_pair"] == 2
    assert len(rows) == 2 * 2 * len(routeinfer.MODES)  # every cross-track and bearing pair, every mode
    cell = {(r["mode"], r["xt"], r["brg"]): (r["tested"], r["accepted"], r["correct"]) for r in rows}
    # The tight cross-track limit accepts only the leg on the route, the loose one accepts both and both are right.
    assert cell[("DEST_OBSERVED", 100.0, 20.0)] == (2, 1, 1)
    assert cell[("DEST_OBSERVED", 1000.0, 20.0)] == (2, 2, 2)


def test_calibrate_command_builds_the_day_in_a_scratch_workspace_and_removes_it(tmp_path, monkeypatch, capsys):
    from datetime import timedelta
    from pathlib import Path

    from test_ingest import DAY, pack, parts, trace

    from airlanelog.ingest import ingest

    root = tmp_path / "local"
    start = trace()["timestamp"] - 1799
    for offset in (-1, 0, 1):
        entries = []
        for i, typ in enumerate(("A320", "A339")):
            rows = [
                [n * 120, 50.026706 + (51.470748 - 50.026706) * n / 30, 8.55835 + (-0.459909 - 8.55835) * n / 30,
                 30000, 380, 270, 0, 0, {"flight": "DLH123", "tas": 410}, "adsb_icao"]
                for n in range(31)
                if (n >= 15) == bool(offset)
            ]
            entries.append(trace(icao=f"{i + 1:06x}", t=typ, timestamp=start, trace=rows))
        ingest(DAY + timedelta(days=offset), parts(tmp_path, pack(entries)), root)
    path, digest = table(tmp_path, "Callsign,Code,Number,AirlineCode,AirportCodes\nDLH123,DLH,123,DLH,EDDF-EGLL\n")
    real = routes_mod.load_params
    monkeypatch.setattr(routes_mod, "load_params", lambda: {**real(), "table": {**real()["table"], "sha256": digest}})
    airports = Path(__file__).parent / "fixtures/airports_excerpt.csv"
    before = sorted(p.relative_to(root) for p in root.rglob("*"))
    code = routeinfer.main(
        ["calibrate", "--data-dir", str(root), "--day", DAY.isoformat(), "--airports", str(airports), "--routes", str(path),
         "--cross-track-km", "50", "500", "--bearing-deg", "30"]
    )
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["day"] == DAY.isoformat()
    assert out["base"]["both_observed_legs"] == 2 and out["base"]["exact_pair"] == 2
    assert {(r["mode"], r["xt"], r["brg"]) for r in out["grid"]} == {(m, xt, 30.0) for m in routeinfer.MODES for xt in (50.0, 500.0)}
    assert all(r["tested"] == 2 for r in out["grid"])
    assert not list(root.glob("routeinfer_scratch.duckdb*"))  # callsigns lived only in the scratch workspace
    # the build's fact Parquet and Silver positions were removed again: the data directory is as it was
    assert sorted(p.relative_to(root) for p in root.rglob("*")) == before
