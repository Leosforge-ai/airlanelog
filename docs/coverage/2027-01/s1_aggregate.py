# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=2.0.1,<2.1", "numpy"]
# ///
"""Step 1: read the Silver positions (read only) and write small aggregates to the scratch area.

DuckDB runs with memory_limit 1GB and 2 threads; the spill folder is on the main disk.
Outputs in WORK: cells.parquet (cell x band), legs.parquet (one row per leg), gaps.parquet (one row per gap > 300 s).
"""
import time

import duckdb
from common import CELL_DEG, DATA, GAP_S, HIGH_FT, LOW_FT, WORK

WORK.mkdir(exist_ok=True)
(WORK / "tmp").mkdir(exist_ok=True)
con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2, "temp_directory": str(WORK / "tmp"),
                             "max_temp_directory_size": "20GB"})
SRC = f"read_parquet('{DATA}/silver/positions/*/*.parquet')"
NR = int(180 / CELL_DEG) - 1
con.execute(f"""
create macro rowof(lat) as least(greatest(floor((lat + 90.0) / {CELL_DEG})::int, 0), {NR});
create macro ncols(r) as greatest(1, round(360.0 / {CELL_DEG} * cos(radians(-90.0 + (r + 0.5) * {CELL_DEG})))::int);
create macro colof(lon, r) as least(greatest(floor(((lon + 180.0) % 360.0) / 360.0 * ncols(r))::int, 0), ncols(r) - 1);
create view pos as
  select leg_key, aircraft_sk, ts_epoch_ms, lat, lon, is_on_ground, alt_baro_ft, gs_kts, dt_s, src_type, flight_phase,
         rowof(lat) as r, colof(lon, rowof(lat)) as c,
         case when is_on_ground then 'G' when alt_baro_ft < {LOW_FT} then 'L' when alt_baro_ft < {HIGH_FT} then 'M'
              when alt_baro_ft >= {HIGH_FT} then 'H' else 'U' end as band
  from {SRC} where lat is not null and lon is not null and abs(lat) <= 90;
""")


def step(name, sql):
    t = time.time()
    con.execute(sql)
    print(f"{name}: {time.time() - t:.0f}s", flush=True)


step("cells", f"""copy (
  select r as row, c as col, band, count(*) as n,
         sum((src_type = 'adsb_icao')::int) as n_adsb, sum((src_type = 'mlat')::int) as n_mlat,
         approx_count_distinct(aircraft_sk) as aircraft,
         approx_count_distinct(ts_epoch_ms // 86400000) as days,
         sum(case when dt_s <= {GAP_S} and not is_on_ground and gs_kts is not null then gs_kts * 1.852 * dt_s / 3600.0 else 0 end) as km_received
  from pos group by all) to '{WORK}/cells.parquet' (format parquet, compression zstd)""")

step("legs", f"""copy (
  select leg_key, count(*) as n, min(ts_epoch_ms) as t0, max(ts_epoch_ms) as t1,
         arg_min(lat, ts_epoch_ms) as lat0, arg_min(lon, ts_epoch_ms) as lon0, arg_min(alt_baro_ft, ts_epoch_ms) as alt0,
         arg_min(is_on_ground, ts_epoch_ms) as gnd0,
         arg_max(lat, ts_epoch_ms) as lat1, arg_max(lon, ts_epoch_ms) as lon1, arg_max(alt_baro_ft, ts_epoch_ms) as alt1,
         arg_max(is_on_ground, ts_epoch_ms) as gnd1,
         sum((dt_s > {GAP_S} and not is_on_ground)::int) as n_gaps,
         sum(case when dt_s > {GAP_S} and not is_on_ground then dt_s else 0 end) as gap_s
  from pos group by leg_key) to '{WORK}/legs.parquet' (format parquet, compression zstd)""")

# Each gap is the row after the gap (dt_s > 300 s since the previous sample) joined to the row before it.
step("gaps", f"""copy (
  with g as (select leg_key, ts_epoch_ms as t1, dt_s, lat as lat1, lon as lon1, alt_baro_ft as alt1
             from pos where dt_s > {GAP_S} and not is_on_ground),
       gl as (select distinct leg_key from g)
  select g.leg_key, g.t1, g.dt_s, p.lat as lat0, p.lon as lon0, p.alt_baro_ft as alt0, g.lat1, g.lon1, g.alt1
  from g join (select * from pos where leg_key in (select leg_key from gl)) p
    on p.leg_key = g.leg_key and abs(p.ts_epoch_ms - (g.t1 - g.dt_s * 1000.0)) < 1500 and not p.is_on_ground
  ) to '{WORK}/gaps.parquet' (format parquet, compression zstd)""")
print(con.sql("select count(*), min(ts_epoch_ms), max(ts_epoch_ms) from pos").fetchall())
