"""The footprint harness on synthetic positions and synthetic fuel tables."""

import duckdb
import polars as pl
import pytest

from airlanelog import footprint


@pytest.fixture
def positions(tmp_path):
    n = 5000
    frame = pl.DataFrame(
        {
            "ingestion_id": ["00000000-0000-0000-0000-000000000001"] * n,
            "aircraft_sk": [i % 7 + 1 for i in range(n)],
            "ts_epoch_ms": [1_800_000_000_000 + 5000 * i for i in range(n)],
            "lat": [50.0 + i * 1.234567e-4 for i in range(n)],
            "lon": [8.0 + i * 2.345678e-4 for i in range(n)],
            "is_on_ground": [False] * n,
            "alt_baro_ft": [30000.0 + (i % 50) for i in range(n)],
            "gs_kts": [400.0 + (i % 9) for i in range(n)],
            "track_deg": [270.0] * n,
            "vert_rate_fpm": [0.0] * n,
            "tas_est_kts": [410.0] * n,
            "tas_source": ["MODE_S_TAS"] * n,
            "flight_phase": ["CRZ"] * (n // 2) + ["CLB"] * (n - n // 2),
            "dt_s": [5.0] * n,
            "src_type": ["adsb_icao"] * n,
            "leg_key": ["00000000-0000-0000-0000-0000000000aa"] * n,
            "rssi": [None] * n,
        },
        schema_overrides={"rssi": pl.Float64},
    )
    path = tmp_path / "p.parquet"
    frame.write_parquet(path, compression="zstd")
    return [path]


def test_column_breakdown_sums_to_the_whole_and_ranks_coordinates_first(positions):
    cols = footprint.column_breakdown(positions)
    assert abs(sum(c[2] for c in cols) - 100) < 0.1
    assert {c[0] for c in cols[:2]} == {"lat", "lon"} and {c[0]: c[1] for c in cols}["rssi"] < 200
    assert dict(footprint.phase_counts(positions)) == {"CRZ": 2500, "CLB": 2500}


def test_integer_coordinates_make_the_file_smaller(positions):
    sizes = footprint.encoding_sizes(positions)
    assert sizes["stored_bytes"] == positions[0].stat().st_size
    assert sizes["coordinates_integer_microdegrees_v2_zstd9_sorted"] < 0.8 * sizes["stored_bytes"]
    assert sizes["plus_integer_altitude_speeds_track_rate"] <= sizes["coordinates_integer_microdegrees_v2_zstd9_sorted"]


def write_fuel(path, rows):
    with duckdb.connect() as db:
        db.execute("CREATE TABLE f(aircraft_sk BIGINT, dep_ts_utc TIMESTAMPTZ, arr_ts_utc TIMESTAMPTZ, origin_icao VARCHAR, dest_icao VARCHAR, fuel_kg_mid DOUBLE)")
        db.executemany("INSERT INTO f VALUES (?,?,?,?,?,?)", rows)
        db.execute(f"COPY f TO '{path}' (FORMAT parquet)")


def test_fuel_comparison_matches_legs_and_reports_the_distribution(tmp_path):
    t = "2026-12-18 10:00:00+00"
    base = [(1, t, "2026-12-18 12:00:00+00", "AAAA", "BBBB", 1000.0), (2, t, "2026-12-18 12:00:00+00", "AAAA", "BBBB", 2000.0),
            (3, t, "2026-12-18 12:00:00+00", "AAAA", "BBBB", 3000.0)]
    var = [(1, "2026-12-18 10:01:00+00", "2026-12-18 12:01:00+00", "AAAA", "BBBB", 1015.0),
           (2, t, "2026-12-18 12:00:00+00", "AAAA", "CCCC", 1880.0),
           (3, t, "2026-12-18 15:00:00+00", "AAAA", "BBBB", 9000.0)]  # a different leg: not matched
    write_fuel(tmp_path / "b.parquet", base)
    write_fuel(tmp_path / "v.parquet", var)
    r = footprint.compare_fuel(tmp_path / "b.parquet", tmp_path / "v.parquet")
    assert r["matched"] == 2 and r["airport_changes"] == 1
    assert r["legs_over_1pct"] == 2 and r["legs_over_5pct"] == 1
    assert r["max_abs_pct"] == pytest.approx(6.0) and r["p5_pct"] < r["median_pct"] < r["p95_pct"]
    assert r["total_pct"] == pytest.approx((1015 + 1880) * 100 / 3000 - 100)
    assert (r["base_legs_with_fuel"], r["variant_legs_with_fuel"]) == (3, 3)


def test_variants_are_named_and_the_default_stays_unthinned():
    assert footprint.VARIANTS["base"] is None
    assert footprint.VARIANTS["c60"] == {"cruise_ms": 60000}
