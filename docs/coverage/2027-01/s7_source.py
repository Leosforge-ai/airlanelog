# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=2.0.1,<2.1", "numpy"]
# ///
"""Step 7: what the map leaves out of the adsb.lol archive, and which shadows no ground receiver can reach.

Reads, read only: the Bronze ingest manifests (aircraft counts dropped per reason, every day on disk), Bronze and Silver positions of
one day (thinning), and the outputs of steps 2 and 3. Writes source_stats.json next to the maps.
"""

import json

import duckdb
import numpy as np
from common import DATA, HERE, WORK, horizon_km

con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2, "temp_directory": str(WORK / "tmp")})

# ---- step A: the Pre-Bronze allowlist, per day, from the manifests the product wrote
days = []
for p in sorted((DATA / "manifests/ingest").glob("dt=*.json")):
    m = json.loads(p.read_text())
    tot = m["raw_stream_records_total"]
    days.append({"day": m["day"], "aircraft_in_archive": tot, "aircraft_kept": m["bronze_written_records"],
                 "kept_share": round(m["bronze_written_records"] / tot, 4),
                 "dropped_share_by_reason": {k: round(v / tot, 4) for k, v in sorted(m["dropped"].items(), key=lambda kv: -kv[1])},
                 "kept_points": m["kept_points"], "hours_present": m["coverage_hours_present"]})
window = [d for d in days if "2026-12-25" <= d["day"] <= "2026-12-29"]
agg = {"aircraft_in_archive": sum(d["aircraft_in_archive"] for d in window), "aircraft_kept": sum(d["aircraft_kept"] for d in window)}
reasons = {}
for p in sorted((DATA / "manifests/ingest").glob("dt=*.json")):
    m = json.loads(p.read_text())
    if "2026-12-25" <= m["day"] <= "2026-12-29":
        for k, v in m["dropped"].items():
            reasons[k] = reasons.get(k, 0) + v
agg["kept_share"] = round(agg["aircraft_kept"] / agg["aircraft_in_archive"], 4)
agg["dropped_share_by_reason"] = {k: round(v / agg["aircraft_in_archive"], 4) for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])}

# ---- step B: Silver thinning and cleaning, measured on 29 December (Bronze kept points against Silver points of the same UTC day)
t0 = 1798502400000
t1 = t0 + 86400000
B = f"read_parquet('{DATA}/bronze/dt=2026-12-29/*.parquet')"
S = f"read_parquet('{DATA}/silver/positions/*/*.parquet')"
band = "case when is_on_ground then 'G' when alt_baro_ft < 3000 then 'L' when alt_baro_ft < 25000 then 'M' when alt_baro_ft >= 25000 then 'H' else 'U' end"
thin = {}
for name, src in (("bronze", B), ("silver", S)):
    for b, n in con.sql(f"select {band} b, count(*) from {src} where ts_epoch_ms >= {t0} and ts_epoch_ms < {t1} group by 1").fetchall():
        thin.setdefault(b, {})[name] = n
    for t, n in con.sql(f"select lower(substr(coalesce(src_type,''),1,4)) t, count(*) from {src} where ts_epoch_ms >= {t0} and ts_epoch_ms < {t1} group by 1").fetchall():
        thin.setdefault("src_" + t, {})[name] = n
for k, v in thin.items():
    v["silver_share"] = round(v.get("silver", 0) / v["bronze"], 3)
con.execute("""create macro rowof(lat) as least(greatest(floor((lat + 90.0) / 0.5)::int, 0), 359);
create macro ncols(r) as greatest(1, round(360.0 / 0.5 * cos(radians(-90.0 + (r + 0.5) * 0.5)))::int);
create macro colof(lon, r) as least(greatest(floor(((lon + 180.0) % 360.0) / 360.0 * ncols(r))::int, 0), ncols(r) - 1);""")
cells = {}
for name, cond in (("airborne", "not is_on_ground"), ("cruise_fl250", "alt_baro_ft >= 25000 and not is_on_ground"), ("low_3000ft", "alt_baro_ft < 3000 and not is_on_ground")):
    q = lambda src, cond=cond: f"select distinct rowof(lat) r, colof(lon, rowof(lat)) c from {src} where ts_epoch_ms >= {t0} and ts_epoch_ms < {t1} and {cond}"
    nb, ns, lost = con.sql(f"with b as ({q(B)}), s as ({q(S)}) select (select count(*) from b), (select count(*) from s), (select count(*) from b anti join s using (r, c))").fetchall()[0]
    cells[name] = {"cells_in_bronze": nb, "cells_in_silver": ns, "cells_only_in_bronze": lost, "share_lost": round(lost / nb, 4)}
legs_b = con.sql(f"select count(distinct aircraft_sk) from {B}").fetchall()[0][0]
legs_s = con.sql(f"select count(distinct aircraft_sk) from {S} where ts_epoch_ms >= {t0} and ts_epoch_ms < {t1}").fetchall()[0][0]

# ---- step C: which shadow areas can a ground receiver reach at all (distance from the cell centre to the nearest land cell)
a = dict(np.load(WORK / "analysis.npz"))
sh = np.load(WORK / "shadows.npz")
names = [str(x) for x in sh["names"]]
S_km, d_land = a["S_km"], a["d_land"]
H35, P95 = horizon_km(35000), json.loads((WORK / "ranges.json").read_text())["range_by_band"]["H"]["p95_km"]
reach = []
for j, nm in enumerate(names):
    m = sh[f"cells_{j}"]
    w = S_km[m]
    reach.append({"rank": j + 1, "name": nm,
                  "bridged_km_within_measured_p95_of_land": round(float(w[d_land[m] <= P95].sum() / w.sum()), 3),
                  "bridged_km_within_fl350_horizon_of_land": round(float(w[d_land[m] <= H35].sum() / w.sum()), 3),
                  "bridged_km_beyond_any_land_receiver": round(float(w[d_land[m] > H35].sum() / w.sum()), 3),
                  "median_km_to_land": round(float(np.median(d_land[m])), 0)})
allm = np.concatenate([sh[f"cells_{j}"] for j in range(len(names))])
tot = {"bridged_km_beyond_any_land_receiver": round(float(S_km[allm][d_land[allm] > H35].sum() / S_km[allm].sum()), 3)}
cov = json.loads((HERE / "coverage_stats.json").read_text())
regions = a["reg"]
REG = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania", "North Atlantic", "Pacific", "Other"]
ev = (a["PL"] + a["PM"] + a["PH"] > 0) | (S_km > 0)
beyond = {r: round(float((ev & (regions == i) & (d_land > H35)).sum() / max((ev & (regions == i)).sum(), 1)), 3) for i, r in enumerate(REG)}

out = {"allowlist_window_25_29_dec": agg, "allowlist_per_day": days, "thinning_29_dec": {"points_by_band_and_source": thin, "cells": cells,
       "aircraft_bronze": legs_b, "aircraft_silver": legs_s},
       "shadow_reach_from_land": reach, "shadows_total": tot, "horizon_fl350_km": round(H35), "measured_p95_km": round(P95),
       "traffic_evidence_cells_beyond_land_reach_by_region": beyond}
(HERE / "source_stats.json").write_text(json.dumps(out, indent=1))
print(json.dumps({"window": agg, "thin": thin, "cells": cells, "reach": reach, "tot": tot, "beyond": beyond}, indent=1))
