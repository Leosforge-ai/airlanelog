# /// script
# requires-python = ">=3.12"
# dependencies = ["polars", "numpy", "scipy"]
# ///
"""Step 10: the unfiltered footprint (step 8, whole archive of one day) against the commercial view (Silver, and the "kept" class of the same run).

Reads WORK/archive_footprint_<day>.parquet and archive_footprint_cells_<day>.parquet (counts only) and the outputs of step 2/3.
Writes source_unfiltered_stats.json next to the maps and WORK/archive_arrays.npz and WORK/receiver_areas_archive.json for the renderer.
No per-aircraft data exists in the inputs. Per-cell tables stay in WORK; only region and shadow aggregates are written to the repository.
"""

import json
import math
import sys

import numpy as np
import polars as pl
from common import HERE, WORK, horizon_km
from scipy.spatial import cKDTree

DAY = sys.argv[1] if len(sys.argv) > 1 else "2026-12-29"
a = dict(np.load(WORK / "analysis.npz"))
sh = np.load(WORK / "shadows.npz")
N = a["lat"].size
REG = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania", "North Atlantic", "Pacific", "Other"]
reg = a["reg"]
fp = pl.read_parquet(WORK / f"archive_footprint_{DAY}.parquet")
cells = pl.read_parquet(WORK / f"archive_footprint_cells_{DAY}.parquet")


def arr(df, col):
    out = np.zeros(N)
    g = df.group_by("cid").agg(pl.col(col).sum())
    out[g["cid"].to_numpy()] = g[col].to_numpy()
    return out


def bands(kept_only):
    d = fp.filter(pl.col("cls") == "kept") if kept_only else fp
    return {b: arr(d.filter(pl.col("band") == b), "positions") for b in "GLMHU"}


ALL, KEPT = bands(False), bands(True)
air = lambda P: P["L"] + P["M"] + P["H"] + P["U"]
low = lambda P: P["L"] + P["G"]
mlat_all = arr(fp.filter((pl.col("src") == "mlat") & (pl.col("band") != "G")), "positions")
tisb_all = arr(fp.filter(pl.col("src").is_in(["tisb", "adsr"])), "positions")
n_all = arr(cells.filter(pl.col("cls") == "all").rename({"aircraft": "n"}), "n") if False else None
ac_all = np.zeros(N)
g = cells.filter(pl.col("cls") == "all")
ac_all[g["cid"].to_numpy()] = g["aircraft"].to_numpy()
ac_kept = np.zeros(N)
g = cells.filter(pl.col("cls") == "kept")
ac_kept[g["cid"].to_numpy()] = g["aircraft"].to_numpy()

tot = {"positions_all": int(fp["positions"].sum()), "positions_kept": int(fp.filter(pl.col("cls") == "kept")["positions"].sum()),
       "cells_with_any_position": int(((air(ALL) + ALL["G"]) > 0).sum())}
by_cls = fp.group_by("cls").agg(pl.col("positions").sum()).sort("positions", descending=True)
by_src = fp.group_by("src").agg(pl.col("positions").sum()).sort("positions", descending=True)
by_band = fp.group_by("band").agg(pl.col("positions").sum())
tot["positions_by_class"] = {r["cls"]: int(r["positions"]) for r in by_cls.iter_rows(named=True)}
tot["positions_by_source"] = {r["src"]: int(r["positions"]) for r in by_src.iter_rows(named=True)}
tot["positions_by_band"] = {r["band"]: int(r["positions"]) for r in by_band.iter_rows(named=True)}

cov = json.loads((HERE / "coverage_stats.json").read_text())
S_km, C_legs = a["S_km"], a["C_legs"]
silver_air = a["PL"] + a["PM"] + a["PH"]
evid = (air(ALL) > 0) | (S_km > 0) | (C_legs >= 10)
regions = {}
for i, r in enumerate(REG):
    m = reg == i
    e = m & evid
    row = {"cells_with_traffic_evidence_whole": int(e.sum()),
           "cells_heard_airborne": {"whole_archive": int((m & (air(ALL) > 0)).sum()), "commercial_same_day": int((m & (air(KEPT) > 0)).sum()),
                                    "commercial_silver_5_days": int((m & (silver_air > 0)).sum())},
           "cells_heard_cruise_fl250": {"whole_archive": int((m & (ALL["H"] > 0)).sum()), "commercial_same_day": int((m & (KEPT["H"] > 0)).sum())},
           "cells_heard_low_or_surface": {"whole_archive": int((m & (low(ALL) > 0)).sum()), "commercial_same_day": int((m & (low(KEPT) > 0)).sum())},
           "share_of_evidence_cells_heard": {"whole_archive": round(float((e & (air(ALL) > 0)).sum() / max(e.sum(), 1)), 3),
                                              "commercial_same_day": round(float((e & (air(KEPT) > 0)).sum() / max(e.sum(), 1)), 3),
                                              "commercial_silver_5_days": cov["regions"][r]["share_cells_with_any_position"]},
           "positions_airborne": {"whole_archive": int(air(ALL)[m].sum()), "commercial_same_day": int(air(KEPT)[m].sum())},
           "commercial_share_of_airborne_positions": round(float(air(KEPT)[m].sum() / max(air(ALL)[m].sum(), 1)), 3),
           "mlat_share_of_airborne_positions": round(float(mlat_all[m].sum() / max(air(ALL)[m].sum(), 1)), 4),
           "cells_heard_only_by_non_commercial": int((m & (air(ALL) > 0) & (air(KEPT) == 0)).sum())}
    regions[r] = row

# ---- the 12 shadows: how many of their cells does the whole archive hear, by altitude band
names = [str(x) for x in sh["names"]]
shadows = []
for j, nm in enumerate(names):
    c = sh[f"cells_{j}"]
    w = S_km[c]

    def share(mask, c=c):
        return round(float(mask[c].mean()), 3)

    upper_all, upper_kept = ALL["M"] + ALL["H"], KEPT["M"] + KEPT["H"]
    dark_all, dark_kept = 1 - share(upper_all > 0), 1 - share(upper_kept > 0)
    sub = (upper_all[c] >= 10)
    verdict = ("disappears" if dark_all < 0.25 else "shrinks" if dark_kept - dark_all >= 0.10 else "unchanged")
    shadows.append({"rank": j + 1, "name": nm, "cells": len(c),
                    "cells_heard_above_3000ft": {"whole_archive": share(upper_all > 0), "commercial_same_day": share(upper_kept > 0)},
                    "cells_heard_at_cruise_fl250": {"whole_archive": share(ALL["H"] > 0), "commercial_same_day": share(KEPT["H"] > 0)},
                    "cells_with_10_or_more_positions_above_3000ft_whole_archive": round(float(sub.mean()), 3),
                    "cells_heard_low_or_surface": {"whole_archive": share(low(ALL) > 0), "commercial_same_day": share(low(KEPT) > 0)},
                    "cells_heard_only_by_non_commercial": int(((air(ALL)[c] > 0) & (air(KEPT)[c] == 0)).sum()),
                    "bridged_km_share_in_cells_heard_above_3000ft_whole_archive": round(float(w[upper_all[c] >= 10].sum() / w.sum()), 3),
                    "dark_share_of_cells_above_3000ft": {"whole_archive": round(dark_all, 3), "commercial_same_day": round(dark_kept, 3)},
                    "verdict": verdict})

# ---- receiver areas from surface reception in the whole archive (one day: 100 ADS-B surface positions, 5 aircraft; the product's rule also asks 3 days)
surf = fp.filter((pl.col("band") == "G") & (pl.col("src") == "adsb"))
sp, st = arr(surf, "positions"), arr(surf, "traces")
unit = lambda la, lo: np.c_[np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)), np.sin(np.radians(la))]


def areas(pos, trc):
    cand = np.flatnonzero((pos >= 100) & (trc >= 5))
    kd = cKDTree(unit(a["lat"][cand], a["lon"][cand]))
    lab = -np.ones(len(cand), int)
    k = 0
    for s in range(len(cand)):
        if lab[s] >= 0:
            continue
        stack, lab[s] = [s], k
        while stack:
            u = stack.pop()
            for v in kd.query_ball_point(kd.data[u], 1.6 * 55.6 / 6371.0088):
                if lab[v] < 0:
                    lab[v] = k
                    stack.append(v)
        k += 1
    anchors = np.array([cand[lab == j][np.argmax(pos[cand[lab == j]])] for j in range(k)])
    return anchors


anch_all = areas(sp, st)
surf_k = fp.filter((pl.col("band") == "G") & (pl.col("src") == "adsb") & (pl.col("cls") == "kept"))
anch_kept = areas(arr(surf_k, "positions"), arr(surf_k, "traces"))
area_count = {"whole_archive": len(anch_all), "commercial_same_day": len(anch_kept), "product_rule_5_days_silver": len(a["anchors"]),
              "per_region_whole_archive": {r: int((reg[anch_all] == i).sum()) for i, r in enumerate(REG)},
              "per_region_commercial_same_day": {r: int((reg[anch_kept] == i).sum()) for i, r in enumerate(REG)}}

# ---- measured ranges with the whole-archive areas (distance of each cell to the nearest area, weighted by positions)
def wq(v, w, qs):
    o = np.argsort(v)
    v, w = v[o], w[o]
    cw = np.cumsum(w)
    return [float(v[min(np.searchsorted(cw, q * cw[-1]), len(v) - 1)]) for q in qs]


akd = cKDTree(unit(a["lat"][anch_all], a["lon"][anch_all]))
dch, near = akd.query(unit(a["lat"], a["lon"]))
D = 2 * 6371.0088 * np.arcsin(np.clip(dch / 2, 0, 1))
caps = {"L": 1.35 * horizon_km(3000), "M": 1.35 * horizon_km(25000), "H": 1.35 * horizon_km(45000)}
ranges = {}
for b in "LMH":
    use = (ALL[b] > 0) & (D <= caps[b])
    q = wq(D[use], ALL[b][use], [0.5, 0.95])
    ranges[b] = {"p50_km": q[0], "p95_km": q[1], "positions": int(ALL[b].sum()), "positions_anchored": int(ALL[b][use].sum()),
                 "share_beyond_cap": float(ALL[b][(ALL[b] > 0) & ~use].sum() / max(ALL[b].sum(), 1)), "cap_km": caps[b],
                 "horizon_km": {"L": horizon_km(3000), "M": horizon_km(15000), "H": horizon_km(35000)}[b]}
per_area = []
for j, c in enumerate(anch_all):
    o = {"lat": float(a["lat"][c]), "lon": float(a["lon"][c]), "region": REG[int(reg[c])], "surface_positions": int(sp[c])}
    for b in "LMH":
        use = (near == j) & (ALL[b] > 0) & (D <= caps[b])
        if ALL[b][use].sum() >= 2000:
            q = wq(D[use], ALL[b][use], [0.5, 0.95])
            o[b] = {"p50_km": q[0], "p95_km": q[1], "positions": int(ALL[b][use].sum())}
    per_area.append(o)
(WORK / "receiver_areas_archive.json").write_text(json.dumps({"receiver_areas": per_area, "range_by_band": ranges}))
np.savez_compressed(WORK / "archive_arrays.npz", PG=ALL["G"], PL=ALL["L"], PM=ALL["M"], PH=ALL["H"], KG=KEPT["G"], KL=KEPT["L"], KM=KEPT["M"], KH=KEPT["H"],
                    ac=ac_all, ac_kept=ac_kept)

# ---- low-level footprint, whole world
lowfp = {"cells_low_or_surface": {"whole_archive": int((low(ALL) > 0).sum()), "commercial_same_day": int((low(KEPT) > 0).sum()),
                                  "commercial_silver_5_days": int(((a["PL"] + a["PG"]) > 0).sum())},
         "cells_low_only_below_3000ft": {"whole_archive": int((ALL["L"] > 0).sum()), "commercial_same_day": int((KEPT["L"] > 0).sum())},
         "cells_cruise": {"whole_archive": int((ALL["H"] > 0).sum()), "commercial_same_day": int((KEPT["H"] > 0).sum())},
         "cells_airborne": {"whole_archive": int((air(ALL) > 0).sum()), "commercial_same_day": int((air(KEPT) > 0).sum())}}
run = {}
log = (WORK / "s8_full.log")
if log.exists():
    import re

    last = [ln for ln in log.read_text().splitlines() if ln.startswith("done in")]
    if last:
        m = re.match(r"done in (\d+)s: ([\d,]+) traces, ([\d,]+) positions, ([\d,]+) count rows, .* free disk ([\d.]+) -> ([\d.]+) GB, peak memory ([\d.]+) GB", last[0])
        run = {"seconds": int(m[1]), "traces": int(m[2].replace(",", "")), "positions": int(m[3].replace(",", "")), "count_rows": int(m[4].replace(",", "")),
               "free_disk_gb_before": float(m[5]), "free_disk_gb_after": float(m[6]), "peak_memory_gb": float(m[7]),
               "source": "adsb.lol release v2026.12.29-planes-readsb-prod-0 (two parts, 3.42 GB), streamed, nothing stored"}
out = {"day": DAY, "run": run, "totals": tot, "regions": regions, "shadows": shadows, "receiver_areas": area_count, "ranges_measured_whole_archive_km": ranges,
       "ranges_measured_commercial_silver_km": cov["ranges_measured_km"], "low_level_footprint": lowfp}
(HERE / "source_unfiltered_stats.json").write_text(json.dumps(out, indent=1))
print(json.dumps({"tot": tot, "lowfp": lowfp, "areas": {k: v for k, v in area_count.items() if not k.startswith("per")}, "ranges": ranges}, indent=1))
_ = math
_src = json.loads((HERE / "source_stats.json").read_text())
_src["unfiltered_footprint"] = out
(HERE / "source_stats.json").write_text(json.dumps(_src, indent=1))
