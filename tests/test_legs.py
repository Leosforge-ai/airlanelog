import math
import sys
from datetime import timedelta
from itertools import pairwise
from pathlib import Path

import duckdb
import numpy as np
import polars as pl
import pytest
from test_ingest import DAY, pack, parts, trace

from airlanelog import fuel, legs, qa, tracks
from airlanelog.ingest import ingest
from airlanelog.reference import load

AIRPORTS = Path(__file__).parent / "fixtures/airports_excerpt.csv"


@pytest.mark.parametrize("calibrated", [False, True])
def test_midnight_and_unknown_model(tmp_path, calibrated):
    root = tmp_path / "local"
    start = trace()["timestamp"] - 1799
    for offset in (-1, 0, 1):
        entries = []
        for i, typ in enumerate(("A320", "A339")):
            rows = []
            for n in range(31):
                if (n >= 15) != bool(offset):
                    continue
                rows.append(
                    [
                        n * 120,
                        50.026706 + (51.470748 - 50.026706) * n / 30,
                        8.55835 + (-0.459909 - 8.55835) * n / 30,
                        30000,
                        380,
                        270,
                        0,
                        0,
                        {"flight": "DLH123", "tas": 410},
                        "adsb_icao",
                    ]
                )
            entries.append(
                trace(icao=f"{i + 1:06x}", t=typ, timestamp=start, trace=rows)
            )
        ingest(DAY + timedelta(days=offset), parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        if calibrated:
            qa.apply_schema(db)
            db.execute(
                "INSERT INTO silver_star.dim_load_prior VALUES ('A320','SYNTHETIC',5000,7000,9000,1000)"
            )
            db.execute(
                "INSERT INTO silver_star.fuel_surrogate VALUES ('EDDF','EGLL','A339','SYNTHETIC',400,500,600,25)"
            )
        legs.build(db, root, DAY, AIRPORTS, shards=1)
        assert (
            db.execute("""SELECT count(*),min(epoch(arr_ts_utc-dep_ts_utc)),min(gcd_km),
             min(origin_icao),min(dest_icao) FROM silver_stg.flight_legs_stitched""").fetchone()
            == (2, 3600, pytest.approx(655, abs=5), "EDDF", "EGLL")
        )
        assert db.execute(
            "SELECT count(*) FROM silver_stg.track_points_clean"
        ).fetchone() == (62,)
        assert db.execute(
            "SELECT list(gate_id ORDER BY gate_id) FROM control.fuel_qa WHERE NOT passed"
        ).fetchone() == ([9],)
        assert not db.execute(
            "SELECT * FROM gold.mart_leg_emissions_current"
        ).fetchall()
        ref = db.execute(
            "SELECT load_prior_ref FROM silver_star.fact_leg_fuel_estimate WHERE NOT is_fallback"
        ).fetchone()[0]
        assert ref == ("SYNTHETIC" if calibrated else "OPENAP_DIAGNOSTIC")
        f = db.execute(
            "SELECT fuel_model_code,is_fallback,trip_fuel_airborne_kg FROM silver_star.fact_leg_fuel_estimate ORDER BY 1"
        ).fetchall()
        assert f[0] == (
            ("OD_TYPE_MEDIAN", True, 500) if calibrated else ("DISTANCE", True, None)
        )
        assert f[1][:2] == ("OPENAP", False) and 500 < f[1][2] < 5000
        assert "pandas" not in sys.modules


def test_radius_and_gap(tmp_path):
    with duckdb.connect() as db:
        qa.apply_schema(db)
        load.load_airports(db, AIRPORTS)
        path = tmp_path / "p.parquet"
        df = pl.DataFrame(
            {
                "type": ["A320"] * 5,
                "aircraft_sk": [1] * 5,
                "lat": [
                    50.026706 + math.degrees(k / 6371)
                    for k in (0, 14.999, 15.001, 0, 0)
                ],
                "lon": [8.55835] * 5,
                "ts_epoch_ms": [0, 2700000, 5401000, 8102000, 22503000],
                "dt_s": [None, 2700, 2701, 2701, 14401],
                "is_on_ground": [False] * 5,
                "alt_baro_ft": [30000] * 5,
                "flight": ["DLH123"] * 5,
            }
        )
        out = tracks.split(
            df,
            db,
            load.airports_mod.reference_for(AIRPORTS)["sha256"],
            path,
        )
        assert out["leg"].to_list() == [1, 1, 2, 3, 4]
        assert out["icao_code"].to_list()[:3] == ["EDDF", "EDDF", None]


def test_burn_and_convergence_in_worker():
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        a = np.array(
            [[0, 1, 1], [120, 120, 120], [420] * 3, [33000] * 3, [0] * 3], float
        )
        low, mid, high, taxi, converged, capped = pool.submit(
            fuel.solve, "A320", a, np.array([0, 300])
        ).result()
        assert (low <= mid).all() and (mid <= high).all()
        assert 0 < mid[0] < mid[1] and taxi[0] == 0 < taxi[1]
        assert converged.all() and not capped.any()
        assert pool.submit(fuel.solve, "A339", a, np.zeros(2)).result() is None


def test_gap_interpolation_and_antimeridian():
    a = np.array(
        [
            [0, 0],
            [0, 600000],
            [0, 0],
            [179, -179],
            [300, 400],
            [30000, 31000],
            [400, 400],
        ]
    )
    values, bridge, (lat, lon) = fuel.intervals(a)
    assert bridge.all() and values[1].sum() == 600 and values[1].max() == 120
    assert (values[4] == 0).all() and values[2, 2] == 350 and values[3, 2] == 30500
    assert np.allclose(lat, 0) and abs(lon[2]) == pytest.approx(180)
    assert tracks.distance(0, 179, 0, -179) == pytest.approx(222.39, abs=0.01)


def test_clean_priority_cadence_spike_ground_and_mach():
    from airlanelog import traces

    rows = []
    for i in range(92):
        rows.append(
            (
                1,
                "A320",
                i * 1000,
                0,
                50 if i == 10 else 0,
                "ground" if i == 91 else "30000",
                390,
                0,
                0,
                300 if i < 30 else 0,
                "mlat",
                "DLH123",
                None,
                0.7,
                -40,
            )
        )
    rows.append((*rows[0][:10], "adsb_icao", "DLH123", 421, None, None))
    df = tracks.clean(traces.points(rows))
    assert df["ts_epoch_ms"].to_list() == [
        0,
        5000,
        11000,
        15000,
        20000,
        25000,
        29000,
        30000,
        60000,
        90000,
        91000,
    ]
    assert df["tas_est_kts"][0] == 421 and df["tas_source"][1] == "MODE_S_MACH"
    assert df["alt_baro_ft"][-1] is None and df["is_on_ground"][-1]


def test_nonfinite_leg_does_not_invalidate_next():
    class Unstable:
        def __init__(self):
            self.aircraft = {"limits": {"OEW": 100, "MTOW": 1000}}

        def enroute(self, m, tas, alt, vs):
            return np.array([np.nan, m[1] / 1000])

    x = np.ones(2)
    trip, _, _ = fuel.integrate(Unstable(), np.array([0, 1]), x, x, x, x, 200 * x)
    assert np.isnan(trip[0]) and np.isfinite(trip[1])


def test_tas_holes_do_not_cross_legs_or_long_gaps():
    a = pl.DataFrame(
        {
            "leg": [1, 1, 1, 1, 1, 1, 2],
            "block": [1] * 7,
            "ts_epoch_ms": [0, 60000, 120000, 180000, 241000, 250000, 260000],
            "tas_est_kts": [300, None, 400, None, 400, None, 410],
            "tas_source": ["GS_RAW"] * 7,
            "is_on_ground": [False] * 7,
        }
    )
    df = tracks.fill_short_holes(a)
    assert df["tas_est_kts"].to_list() == [300, 350, 400, None, 400, None, 410]
    assert df["tas_source"][1] == "INTERPOLATED"


def test_ground_dwell_split_at_more_than_ten_minutes(tmp_path):
    with duckdb.connect() as db:
        qa.apply_schema(db)
        load.load_airports(db, AIRPORTS)
        df = pl.DataFrame(
            {
                "type": ["A320"] * 6,
                "flight": ["DLH123"] * 6,
                "aircraft_sk": [1] * 6,
                "lat": [0.0] * 6,
                "lon": [0.0] * 6,
                "ts_epoch_ms": [0, 600000, 601000, 602000, 1202001, 1203000],
                "dt_s": [None, 600.0, 1.0, 1.0, 600.001, 0.999],
                "is_on_ground": [True, True, False, True, True, False],
                "alt_baro_ft": [None, None, 10000, None, None, 11000],
            }
        )
        out = tracks.split(
            df,
            db,
            load.airports_mod.reference_for(AIRPORTS)["sha256"],
            tmp_path / "p.parquet",
        )
        # The one-second reading without the ground flag is a flicker (ground_debounced), so the dwell runs from the first
        # to the fifth reading and is cut at its middle.
        assert out["ground_debounced"].to_list() == [False, False, True, False, False, False]
        assert out["leg"].to_list() == [1, 1, 1, 2, 2, 2]


def test_cruise_gap_retains_both_airports_and_duration(tmp_path):
    start = trace()["timestamp"] - 14400
    positions = [
        (0, 50.026706, 8.55835, 1500),
        (600, 50.2, 8.1, 22000),
        (7800, 51.2, 0.2, 22000),
        (8400, 51.470748, -0.459909, 1500),
    ]
    rows = [
        [t, x, y, z, 300, 270, 0, 0, {"flight": "DLH123"}, "adsb_icao"]
        for t, x, y, z in positions
    ]
    root = tmp_path / "local"
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=start, trace=rows)])), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        assert (
            db.execute("""SELECT origin_icao,dest_icao,gap_count,max_gap_s,gap_durations_s,
         list_contains(quality_flags,'GAP_BRIDGED') FROM silver_stg.flight_legs_stitched""").fetchall()
            == [("EDDF", "EGLL", 3, 7200, [600, 7200, 600], True)]
        )


@pytest.mark.parametrize(
    ("typ", "flight", "alt", "hours", "degrees", "expected"),
    [
        ("A320", "DLH123", 30000, 2, 14, True),
        ("A320", "DLH123", 30000, 6, 40, True),
        ("A320", "DLH999", 30000, 2, 14, False),
        ("A320", "DLH123", 500, 2, 14, False),
        ("A320", "DLH123", 30000, 2, 0.5, False),
        ("A320", "DLH123", 30000, 2, 28, False),
        ("AT72", "DLH123", 18000, 2, 14, False),
    ],
)
def test_airborne_continuity(typ, flight, alt, hours, degrees, expected):
    frame = pl.DataFrame(
        {
            "lat": [0, 0],
            "lon": [0.0, float(degrees)],
            "type": [typ] * 2,
            "flight": ["DLH123", flight],
            "stop": [False, False],
            "alt_baro_ft": [30000, alt],
            "dt_s": [None, hours * 3600],
        }
    )
    assert frame.select(tracks.continuity_issue(frame).is_null()).item(1, 0) == expected


def test_component_lineage_and_reviewed_substitute(tmp_path):
    root = tmp_path / "local"
    codes = ["A320", "A20N", "A21N", "B38M", "A359", "E75L", "AT72", "A339", "A35K", "A321", "B772"]
    start = trace()["timestamp"] - 7200
    rows = [
        [
            n * 120,
            50.026706 + (51.470748 - 50.026706) * n / 30,
            8.55835 + (-0.459909 - 8.55835) * n / 30,
            30000,
            380,
            270,
            0,
            0,
            {"flight": "DLH123", "tas": 410},
            "adsb_icao",
        ]
        for n in range(31)
    ]
    entries = [
        trace(icao=f"{i + 1:06x}", t=typ, timestamp=start, trace=rows)
        for i, typ in enumerate(codes)
    ]
    ingest(DAY, parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        qa.apply_schema(db)
        load.load_aircraft_types(db)
        db.execute("""INSERT INTO silver_star.openap_surrogate VALUES
          ('A339','A333','SYNTHETIC','fixture only'),('A20N','A320','SYNTHETIC','must not override built-in')""")
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        result = {
            code: cols
            for code, *cols in db.execute("""SELECT a.doc8643_typecode,
            f.openap_match_mode,f.openap_typecode,f.openap_aircraft,f.openap_drag,f.openap_wrap,
            f.fuel_kg_mid,f.is_fallback,f.surrogate_review_ref,f.fuel_scale,f.fuel_comparable,f.fuel_model_unc_pct
            FROM silver_star.fact_leg_fuel_estimate f
            JOIN silver_star.fact_flight_leg USING(leg_key)
            JOIN silver_star.dim_aircraft_scd2 a USING(aircraft_version_sk)""").fetchall()
        }
        assert result["A320"][:5] == ["EXACT", "A320", "A320", "A320", "A320"]
        for code in ("B38M", "A359", "E75L", "AT72"):
            mode, selected, *_, kg, fallback, ref, scale, _comparable, unc = result[code]
            assert mode == "SYNONYM" and selected == code and kg > 0 and not fallback and ref is None and scale is None
        # R0b: a type whose own OpenAP model was found unsound runs on its reviewed sibling's model times the cited scale (seeds/fuel_models.toml).
        for code, sibling in (("A21N", "A321"), ("A20N", "A320")):
            mode, selected, properties, *_, kg, fallback, ref, scale, _comparable, unc = result[code]
            assert (mode, selected, properties) == ("SURROGATE", sibling, sibling) and not fallback and scale == 0.84 and unc > 0
        assert result["A21N"][-3:] == [0.84, True, 12.0] and result["A20N"][-3:] == [0.84, False, 15.0]
        assert result["A21N"][5] == pytest.approx(0.84 * result["A321"][5], rel=1e-9)  # the same flight on the same model, scaled
        assert result["A320"][5] > 0 and result["A320"][-3:] == [None, None, None]
        assert result["B772"][-3] == fuel.fuel_rules()["B772"]["cruise_scale"] and result["B772"][-2:] == [True, 8.0] and result["A359"][-2:] == [False, 40.0]
        assert result["AT72"][2:5] == ["E145", "E75L", "E190"]
        assert result["A339"][:2] == ["SURROGATE", "A333"]
        assert result["A339"][6:8] == [True, "SYNTHETIC"]
        assert (
            db.execute("""SELECT count(*) FROM silver_star.fact_leg_fuel_estimate f
            JOIN silver_star.dim_fuel_model m USING(model_sk,fuel_model_code)
            WHERE m.doc8643_typecode='A35K' AND m.fuel_model_code='DISTANCE'""").fetchone()
            == (1,)
        )
        assert result["A35K"][0] == "UNSUPPORTED" and result["A35K"][5] is None


def test_bad_points_and_inclusive_five_percent(tmp_path):
    root = tmp_path / "local"
    entries = []
    for i, (alt_missing, tas_zero) in enumerate(
        [((), ()), ((4,), ()), ((), (0,)), ((4,), (4,)), ((4,), (7,))]
    ):
        rows = [
            [
                n * 120,
                50.026706 + (51.470748 - 50.026706) * n / 19,
                8.55835 + (-0.459909 - 8.55835) * n / 19,
                None if n in alt_missing else 30000,
                0 if n in tas_zero else 420,
                270,
                0,
                0,
                {"flight": "DLH123"},
                "adsb_icao",
            ]
            for n in range(20)
        ]
        entries.append(
            trace(
                icao=f"{i + 1:06x}", timestamp=trace()["timestamp"] - 7200, trace=rows
            )
        )
    ingest(DAY, parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        result = db.execute("""SELECT f.bad_point_pct,f.fuel_kg_mid,f.gap_interpolated_pct,f.fallback_reason
        FROM silver_star.fact_leg_fuel_estimate f
        JOIN silver_star.fact_flight_leg USING(leg_key)
        JOIN silver_star.dim_aircraft_scd2 a USING(aircraft_version_sk) ORDER BY a.icao24""").fetchall()
        assert len(result) == 5 and result[0][0] == result[0][2] == 0
        for pct, kg, share, reason in result[1:4]:
            assert (
                pct == 5
                and kg == pytest.approx(result[0][1])
                and share > 0
                and reason is None
            )
        assert (
            result[4][0] == 10
            and result[4][1] is None
            and result[4][3] == "INCOMPLETE_TRACK"
        )


def test_regional_breakdown_includes_unsnapped_without_inference(tmp_path):
    root = tmp_path / "local"
    start = trace()["timestamp"] - 7200
    entries = []
    for i, (lat, lon) in enumerate([(50.026706, 8.55835), (44.5, -79.629421)]):
        rows = [
            [n * 60, lat, lon, 15000, 300, 90, 0, 0, {"flight": "DLH123"}, "adsb_icao"]
            for n in range(3)
        ]
        entries.append(trace(icao=f"{i + 1:06x}", timestamp=start, trace=rows))
    ingest(DAY, parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        # Gate 2 is judged per region: the European leg is open, the unsnapped North
        # American leg stays closed, so the global 50% no longer blocks the run.
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        assert db.execute("""SELECT region,legs,gate2_pct,both_airports_pct,region_open
          FROM control.gate2_by_region ORDER BY region""").fetchall() == [
            ("EU", 1, 0, 100, True),
            ("GLOBAL", 2, 50, 50, None),
            ("NA", 1, 100, 0, False),
        ]
        assert db.execute("""SELECT origin_airport_sk,dest_airport_sk,origin_source,dest_source
          FROM silver_star.fact_flight_leg WHERE origin_airport_sk=-1""").fetchall() == [
            (-1, -1, None, None)
        ]
        assert db.execute(
            "SELECT measured_value,passed FROM control.fuel_qa WHERE gate_id=2"
        ).fetchall() == [(0, True)]


def test_stale_callsign_and_implausible_chain(tmp_path):
    with duckdb.connect() as db:
        qa.apply_schema(db)
        load.load_airports(db, AIRPORTS)
        df = pl.DataFrame(
            {
                "type": ["A320"] * 6,
                "aircraft_sk": [1] * 6,
                "flight": ["DLH123", "DLH123", "DLH456", "DLH456", "DLH456", "DLH456"],
                "lat": [0.0] * 6,
                "lon": [0.0, 12.0, 12.1, 50.0, 70.0, 112.0],
                "ts_epoch_ms": [0, 7200000, 7260000, 32460000, 57660000, 82860000],
                "dt_s": [None, 7200, 60, 25200, 25200, 25200],
                "is_on_ground": [False] * 6,
                "alt_baro_ft": [30000] * 6,
            }
        )
        result = tracks.split(
            df,
            db,
            load.airports_mod.reference_for(AIRPORTS)["sha256"],
            tmp_path / "p.parquet",
        )
        assert result["leg"].to_list() == [1, 2, 2, 2, 3, 3]
        assert result["split_reason"].to_list() == [
            "WINDOW_START",
            "CALLSIGN_CHANGE",
            None,
            None,
            "CHAIN_DURATION",
            None,
        ]


def test_long_haul_fixed_point_converges():
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    seconds = np.full(360, 120.0)
    points = np.stack(
        (
            np.zeros(360),
            seconds,
            np.full(360, 470.0),
            np.full(360, 35000.0),
            np.zeros(360),
        )
    )
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        for code in ("B77W", "A359", "B789"):
            _, mid, _, _, converged, capped = pool.submit(
                fuel.solve, code, points, np.zeros(1)
            ).result()
            assert np.isfinite(mid[0]) and mid[0] > 0
            assert converged[0] and not capped[0]


def test_low_turnaround_and_stale_call(tmp_path):
    start = trace()["timestamp"] - 10000
    rows = []
    for t, lon, z, vs, call in [
        (0, 8.55835, 1000, 500, "DLH123"),
        (360, 8.7, 3000, -500, "DLH124"),
        (480, 8.6, 1650, -500, "DLH124"),
        (2580, 8.55, 2325, 500, "DLH124"),
        (2940, 8.6, 3100, 500, "DLH125"),
        (3060, 8.55, 3500, 500, "DLH125"),
    ]:
        rows.append(
            [t, 50.026706, lon, z, 220, 90, 0, vs, {"flight": call}, "adsb_icao"]
        )
    root = tmp_path / "local"
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=start, trace=rows)])), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        assert db.execute(
            "SELECT flight,split_reason FROM work ORDER BY departure"
        ).fetchall() == [("DLH124", "WINDOW_START"), ("DLH125", "SHORT_TURNAROUND")]


def test_cruise_cadence_variants_thin_only_level_cruise_and_default_is_unchanged():
    n = 360  # an hour of level cruise at 10 s, then a descent at 10 s
    ts = [1_800_000_000_000 + i * 10_000 for i in range(2 * n)]
    frame = pl.DataFrame(
        {
            "aircraft_sk": [1] * (2 * n),
            "ts_epoch_ms": ts,
            "lat": [50.0 + i * 1e-4 for i in range(2 * n)],
            "lon": [8.0] * (2 * n),
            "is_on_ground": [False] * (2 * n),
            "alt_baro_ft": [35000.0] * n + [35000.0 - 20 * i for i in range(n)],
            "vert_rate_fpm": [0.0] * n + [-1500.0] * n,
            "tas": [400.0] * (2 * n),
            "mach": [None] * (2 * n),
            "oat": [None] * (2 * n),
            "gs_kts": [400.0] * (2 * n),
            "src_type": ["adsb_icao"] * (2 * n),
        },
        schema_overrides={"mach": pl.Float64, "oat": pl.Float64},
    )
    base = tracks.clean(frame)
    assert tracks.clean(frame, {}).equals(base)
    thin = tracks.clean(frame, {"cruise_ms": 60000})
    cruise = lambda df: df.filter(pl.col("flight_phase") == "CRZ").height
    descent = lambda df: df.filter(pl.col("flight_phase") == "DES").height
    assert cruise(thin) < cruise(base) and abs(cruise(base) / cruise(thin) - 2) < 0.1
    assert descent(thin) == descent(base)  # climb and descent keep their full rate
    # Low level cruise keeps its own cadence below the altitude limit.
    low = tracks.clean(frame.with_columns(pl.lit(5000.0).alias("alt_baro_ft")), {"cruise_ms": 60000, "low_cruise_ms": 5000})
    assert cruise(low) > cruise(base)


def day_rows(ground, air_low=(), flight="DLH123"):
    """Rows of one aircraft near EDDF: (t, lat, lon, alt, flag) with alt 'ground' or feet."""
    return [
        [t, lat, lon, alt, 5 if alt == "ground" else 120, 270, 0, 0, {"flight": flight, "tas": 120}, "adsb_icao"]
        for t, lat, lon, alt in sorted([*ground, *air_low], key=lambda r: r[0])
    ]


def build_day(tmp_path, rows):
    start = trace()["timestamp"] - 7200
    root = tmp_path / "local"
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=start, trace=rows)])), root)
    db = duckdb.connect()
    legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
    return db


EDDF = (50.026706, 8.55835)


def test_a_flickering_ground_flag_on_a_parked_aircraft_creates_no_leg(tmp_path):
    parked = [(t, *EDDF, "ground") for t in range(0, 1500, 30)]
    flicker = [(t, EDDF[0], EDDF[1], 400) for t in (800, 810, 820)]  # three readings without the ground flag in the second half of the stop, 10 seconds
    with build_day(tmp_path, day_rows(parked, flicker)) as db:
        assert db.execute("SELECT count(*) FROM silver_star.fact_flight_leg").fetchone() == (0,)


def test_a_genuine_circuit_back_to_the_same_airport_stays_a_flagged_leg(tmp_path):
    ground = [(t, *EDDF, "ground") for t in range(0, 120, 30)] + [(t, *EDDF, "ground") for t in range(1500, 1620, 30)]
    circuit = [(120 + 60 * i, EDDF[0] + 0.05 * (i % 2), EDDF[1] + 0.05 * (i % 3), 3000) for i in range(23)]
    circuit[0] = (120, EDDF[0], EDDF[1], 900)
    circuit[-1] = (120 + 60 * 22, EDDF[0], EDDF[1], 900)
    with build_day(tmp_path, day_rows(ground, circuit)) as db:
        assert db.execute(
            "SELECT count(*), min(origin_icao), min(dest_icao), bool_and(list_contains(quality_flags, 'SAME_AIRPORT')) FROM silver_stg.flight_legs_stitched"
        ).fetchone() == (1, "EDDF", "EDDF", True)


def test_a_flicker_during_taxi_in_does_not_move_the_arrival(tmp_path):
    egll = (51.470748, -0.459909)
    flight = [(t, EDDF[0] + (egll[0] - EDDF[0]) * (t - 60) / 3000, EDDF[1] + (egll[1] - EDDF[1]) * (t - 60) / 3000, 30000) for t in range(120, 3000, 120)]
    flight = [(60, *EDDF, 800), *flight, (3060, *egll, 800)]
    landed = [(t, *egll, "ground") for t in range(3090, 3500, 30)]
    flicker = [(t, egll[0], egll[1], 150) for t in (3250, 3260, 3270)]
    start = [(t, *EDDF, "ground") for t in range(0, 60, 30)]
    with build_day(tmp_path, day_rows(start + landed, flight + flicker)) as db:
        arrival = db.execute("SELECT epoch(arr_ts_utc) - epoch(dep_ts_utc) FROM silver_star.fact_flight_leg").fetchone()[0]
        assert db.execute("SELECT count(*) FROM silver_star.fact_flight_leg").fetchone() == (1,)
        assert arrival == pytest.approx(3000, abs=10)  # first airborne reading to the last one before landing, not to the flicker


def test_debounce_only_bridges_short_runs_between_ground_readings_of_one_aircraft():
    def frame(ground, times, keys=None):
        n = len(ground)
        return pl.DataFrame(
            {
                "aircraft_sk": keys or [1] * n,
                "ts_epoch_ms": [t * 1000 for t in times],
                "is_on_ground": ground,
                "dt_s": [None] + [float(b - a) for a, b in pairwise(times)],
            }
        )

    # flicker of 20 s between ground readings: bridged
    out = tracks.debounce_ground(frame([True, False, False, True], [0, 10, 30, 40]))
    assert out["is_on_ground"].to_list() == [True, True, True, True]
    # a run of 100 s: a flight, not a flicker
    out = tracks.debounce_ground(frame([True, False, False, True], [0, 10, 110, 120]))
    assert out["is_on_ground"].to_list() == [True, False, False, True]
    # an unobserved gap of 300 s before the airborne run: not bridged
    out = tracks.debounce_ground(frame([True, False, False, True], [0, 300, 310, 320]))
    assert out["is_on_ground"].to_list() == [True, False, False, True]
    # no ground reading before it (the aircraft was already flying) or after it
    out = tracks.debounce_ground(frame([False, False, True], [0, 10, 20]))
    assert out["is_on_ground"].to_list() == [False, False, True]
    out = tracks.debounce_ground(frame([True, False, False], [0, 10, 20]))
    assert out["is_on_ground"].to_list() == [True, False, False]
    # the ground readings belong to another aircraft
    out = tracks.debounce_ground(frame([True, False, True], [0, 10, 20], keys=[1, 2, 3]))
    assert out["is_on_ground"].to_list() == [True, False, True]


def test_an_altitude_spike_between_distant_ground_readings_creates_no_same_airport_leg(tmp_path):
    parked = [(t, *EDDF, "ground") for t in range(0, 1500, 300)]
    spike = [(t, EDDF[0], EDDF[1], 20000) for t in (800, 810, 820)]  # 20 s, ground readings 200 s away on both sides
    with build_day(tmp_path, day_rows(parked, spike)) as db:
        assert db.execute("SELECT count(*) FROM silver_star.fact_flight_leg").fetchone() == (0,)


def test_interpolating_the_default_runs_stays_close_to_solving_again_at_the_load_factor():
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    n = 240  # four hours of cruise, climb and descent are not needed for the mass dependence
    flight = np.array([[0] * n, [60.0] * n, [440.0] * n, [35000.0] * n, [0.0] * n])
    taxi = np.array([0.0])
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        for code in ("A320", "B738", "A333"):
            low, mid, high, *_ = pool.submit(fuel.solve, code, flight, taxi).result()
            for lf in (0.3, 0.55, 0.7, 0.9, 0.97):
                exact = pool.submit(fuel.solve_at_fraction, code, flight, taxi, lf).result()[0]
                d = fuel.DEFAULT_LOAD_FRACTION
                quad = low[0] * (lf - d) * (lf - 1) / d + mid[0] * lf * (lf - 1) / (d * (d - 1)) + high[0] * lf * (lf - d) / (1 - d)
                assert quad == pytest.approx(exact, rel=0.001), (code, lf)  # within 0.1 percent of the exact solve


def test_a_leg_with_an_impossible_speed_at_altitude_gets_no_fuel_estimate(tmp_path):
    """The signature of spoofed or jammed positions: a steady 54 kt over the ground at 8,000 ft."""
    root = tmp_path / "local"
    entries = []
    for i, slow in enumerate((0, 1, 4, 12)):  # readings out of 20 that claim 54 kt at 30,000 ft
        rows = [
            [n * 120, 50.026706 + (51.470748 - 50.026706) * n / 19, 8.55835 + (-0.459909 - 8.55835) * n / 19, 30000,
             54 if n < slow else 420, 270, 0, 0, {"flight": "DLH123"}, "adsb_icao"]
            for n in range(20)
        ]
        entries.append(trace(icao=f"{i + 1:06x}", timestamp=trace()["timestamp"] - 7200, trace=rows))
    ingest(DAY, parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        result = db.execute(
            """SELECT f.bad_point_pct, f.fuel_kg_mid, f.fallback_reason FROM silver_star.fact_leg_fuel_estimate f
               JOIN silver_star.fact_flight_leg USING(leg_key) JOIN silver_star.dim_aircraft_scd2 a USING(aircraft_version_sk) ORDER BY a.icao24"""
        ).fetchall()
    assert [r[0] for r in result] == [0, 5, 20, 60]
    assert result[0][2] is None and result[1][2] is None  # none, and one reading in twenty is repaired like any other bad point
    assert result[1][1] == pytest.approx(result[0][1], rel=0.05)
    assert [r[2] for r in result[2:]] == ["IMPLAUSIBLE_SPEED", "IMPLAUSIBLE_SPEED"] and result[2][1] is None and result[3][1] is None


def test_a_slow_ground_speed_in_the_approach_below_3000_feet_is_not_flagged():
    from airlanelog import fuel

    tas = np.array([450.0, 60.0, 54.0, 120.0, 54.0])
    alt = np.array([35000.0, 2500.0, 3000.0, 3001.0, 3001.0])
    assert fuel.implausible_speed(tas, alt).tolist() == [False, False, False, False, True]
    assert fuel.implausible_speed(np.array([0.0, np.nan]), np.array([9000.0, 9000.0])).tolist() == [False, False]  # zero and missing are handled elsewhere
    # the height counts from a nearby airport: 54 kt at 5,800 ft is a take-off roll at Denver, not at sea level
    assert fuel.implausible_speed(np.array([54.0, 54.0, 54.0]), np.array([5800.0, 5800.0, 9000.0]), np.array([5431.0, np.nan, 5431.0])).tolist() == [False, True, True]


@pytest.mark.parametrize(("elevation", "flagged"), [(364, True), (5431, False)])
def test_slow_readings_at_a_high_airport_are_the_ground_roll_not_spoofing(tmp_path, elevation, flagged):
    """Readings at 54 kt and 5,300 ft barometric at the departure airport (as at Denver on 18 December): spoofing only if the airport is low."""
    airports = tmp_path / "airports.csv"
    airports.write_text(AIRPORTS.read_text().replace("Frankfurt Main Airport,50.026706,8.55835,364,", f"Frankfurt Main Airport,50.026706,8.55835,{elevation},"))
    assert f",{elevation}," in airports.read_text()
    root = tmp_path / "local"
    rows = [[n * 10, *EDDF, 5300, 54, 270, 0, 0, {"flight": "DLH123"}, "adsb_icao"] for n in range(4)] + [
        [40 + n * 120, 50.026706 + (51.470748 - 50.026706) * n / 19, 8.55835 + (-0.459909 - 8.55835) * n / 19, 30000, 420, 270, 0, 0, {"flight": "DLH123"}, "adsb_icao"]
        for n in range(1, 20)
    ]
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=trace()["timestamp"] - 7200, trace=rows)])), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, airports, partial=True, shards=1)
        (pct, reason), = db.execute("SELECT bad_point_pct, fallback_reason FROM silver_star.fact_leg_fuel_estimate").fetchall()
    assert (reason == "IMPLAUSIBLE_SPEED") is flagged
    assert (pct > 5) is flagged


def great_circle(a, b, fractions):
    """Points at the given fractions of the great circle from a to b (degrees)."""
    p, q = (np.array([np.cos(np.radians(x)) * np.cos(np.radians(y)), np.cos(np.radians(x)) * np.sin(np.radians(y)), np.sin(np.radians(x))]) for x, y in (a, b))
    angle = np.arccos(np.clip(p @ q, -1, 1))
    out = []
    for f in fractions:
        v = (np.sin((1 - f) * angle) * p + np.sin(f * angle) * q) / np.sin(angle)
        out.append((float(np.degrees(np.arcsin(v[2]))), float(np.degrees(np.arctan2(v[1], v[0])))))
    return out


def build_transatlantic(tmp_path, keep):
    """EGLL to KJFK, a position every 120 s on the fractions of the way for which `keep` is true; the stitched leg and its ocean gap share."""
    heathrow, kennedy = (51.470748, -0.459909), (40.639447, -73.779317)
    tmp_path.mkdir(parents=True, exist_ok=True)
    start = trace()["timestamp"] - 30000
    fractions = [f for f in np.linspace(0, 1, 188) if keep(f)]
    rows = [
        [round(f * 187 * 120), lat, lon, 1500 if i in (0, len(fractions) - 1) else 36000, 440, 270, 0, 0, {"flight": "DLH400"}, "adsb_icao"]
        for i, (f, (lat, lon)) in enumerate(zip(fractions, great_circle(heathrow, kennedy, fractions), strict=True))
    ]
    root = tmp_path / "local"
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=start, trace=rows)])), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        return db.execute(
            "SELECT s.origin_region, s.dest_region, s.gap_km, s.track_dist_km, l.ocean_gap_share_pct FROM silver_stg.flight_legs_stitched s "
            "JOIN silver_star.fact_flight_leg l USING (leg_key)"
        ).fetchone()


def test_a_transatlantic_leg_carries_the_share_of_its_distance_with_no_positions(tmp_path):
    whole = build_transatlantic(tmp_path / "a", lambda f: True)
    assert whole[:2] == ("EU", "NA") and whole[2] == 0 and whole[4] == 0.0  # positions all the way: a share of zero, not an unknown share
    gapped = build_transatlantic(tmp_path / "b", lambda f: f <= 0.2 or f >= 0.8)  # the middle 60 percent was never received
    assert gapped[0:2] == ("EU", "NA")
    # The share is the distance across the gap over the distance of the track, computed from the positions themselves.
    assert gapped[4] == pytest.approx(100 * gapped[2] / gapped[3], abs=0.06) and gapped[4] == pytest.approx(60, abs=3)


def test_a_leg_inside_one_region_has_no_ocean_gap_share(tmp_path):
    start = trace()["timestamp"] - 14400
    positions = [(0, 50.026706, 8.55835, 1500), (600, 50.2, 8.1, 22000), (7800, 51.2, 0.2, 22000), (8400, 51.470748, -0.459909, 1500)]
    rows = [[t, x, y, z, 300, 270, 0, 0, {"flight": "DLH123"}, "adsb_icao"] for t, x, y, z in positions]
    root = tmp_path / "local"
    ingest(DAY, parts(tmp_path, pack([trace(timestamp=start, trace=rows)])), root)
    with duckdb.connect() as db:
        legs.build(db, root, DAY, AIRPORTS, partial=True, shards=1)
        gap_km, share = db.execute("SELECT s.gap_km, l.ocean_gap_share_pct FROM silver_stg.flight_legs_stitched s JOIN silver_star.fact_flight_leg l USING (leg_key)").fetchone()
        assert gap_km > 100 and share is None  # the gap is recorded for every leg, the share only where two continents are paired
