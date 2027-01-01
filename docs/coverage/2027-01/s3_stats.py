# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=2.0.1,<2.1", "numpy", "scipy"]
# ///
"""Step 3: named shadow areas, coverage by region, airports without reception, what would close the top 3.

Reads the outputs of steps 1 and 2 (WORK) and writes coverage_stats.json next to this script (HERE) and
shadows.npz (cell ids per shadow area) to WORK for the renderer.
"""
from __future__ import annotations

import gzip
import json
import math
from collections import defaultdict

import duckdb
import numpy as np
from common import DATA, REF, WORK, horizon_km
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2, "temp_directory": str(WORK / "tmp")})
a = dict(np.load(WORK / "analysis.npz"))
g = dict(np.load(WORK / "gapchords.npz"))
REGIONS = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania",
           "North Atlantic", "Pacific", "Other"]
lat, lon, area, reg = a["lat"], a["lon"], a["area"], a["reg"]
N = lat.size
unit = lambda la, lo: np.c_[np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)),
                            np.sin(np.radians(la))]
U = unit(lat, lon)
CELL_KM = 55.6
S, R, P_air = a["S_km"], a["R_km"], a["PL"] + a["PM"] + a["PH"]
P_all = P_air + a["PG"]
legs = con.sql(f"select * from read_parquet('{WORK}/legs.parquet')").fetchnumpy()
T_START, T_END = 1798156800000, 1798651912880
n_legs = len(legs["leg_key"])
gold = con.sql(f"""
  select r.leg_key, r.origin_source, r.dest_source, r.comparable, r.fill_kinds
  from read_parquet('{DATA}/gold/mart_leg_route_current/dep_date=2026-12-2[5-9]/*.parquet') r""").fetchnumpy()
gold_idx = {k: i for i, k in enumerate(gold["leg_key"])}
leg_gold = np.array([gold_idx.get(k, -1) for k in legs["leg_key"]])
fk = gold["fill_kinds"]
g_gapfill = np.array([("INTERPOLATED_GAP" in x) or ("OCEAN_GAP" in x) for x in fk])
g_ocean = np.array(["OCEAN_GAP" in x for x in fk])
g_partial = np.array(["PARTIAL_TRACK" in x for x in fk])
g_inferred = np.array(["INFERRED_AIRPORT" in x for x in fk])
g_notcmp = ~np.array(gold["comparable"], dtype=bool)
g_unknown = np.array([(o == "NONE") or (d == "NONE") for o, d in zip(gold["origin_source"], gold["dest_source"])])

# All 270,612 legs have a row in fact_flight_leg (closed regions are not in Gold, they are here).
ff = con.sql(f"""select leg_key, origin_source, dest_source, gap_km, track_dist_km, origin_missing_km, dest_missing_km
                 from read_parquet('{DATA}/runs/*/fact_flight_leg/**/*.parquet', union_by_name=true)""").fetchnumpy()
ff_idx = {k: i for i, k in enumerate(ff["leg_key"])}
sel = np.array([ff_idx[k] for k in legs["leg_key"]])
F_gap = np.nan_to_num(np.array(ff["gap_km"], float)[sel])
F_trk = np.nan_to_num(np.array(ff["track_dist_km"], float)[sel])
F_omiss = np.nan_to_num(np.array(ff["origin_missing_km"], float)[sel])
F_dmiss = np.nan_to_num(np.array(ff["dest_missing_km"], float)[sel])
F_osrc = np.array([x if x is not None else "NONE" for x in np.array(ff["origin_source"], dtype=object)[sel]])
F_dsrc = np.array([x if x is not None else "NONE" for x in np.array(ff["dest_source"], dtype=object)[sel]])
F_gapfill = F_gap > 0
F_unknown = (F_osrc == "NONE") | (F_dsrc == "NONE")
F_inferred = (F_osrc == "CALLSIGN_ROUTE_TABLE") | (F_dsrc == "CALLSIGN_ROUTE_TABLE")

# ------------------------------------------------------------------ shadow areas
S_CORE, FRAC_CORE = 4000.0, 0.6
core = (S >= S_CORE) & (S / np.maximum(S + R, 1e-9) >= FRAC_CORE)
idx = np.flatnonzero(core)
kd = cKDTree(U[idx])
pairs = kd.query_pairs(1.7 * CELL_KM / 6371.0088, output_type="ndarray")
gr = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(idx), len(idx)))
ncomp, lab = connected_components(gr, directed=False)


def kmeans_split(members, k, seed=7):
    """Deterministic k-means on the sphere (farthest-point start) to cut a very large shadow into regions of about equal size."""
    X = U[members]
    rng = np.random.default_rng(seed)
    c = [X[rng.integers(len(X))]]
    for _ in range(k - 1):
        d = np.min([np.linalg.norm(X - ci, axis=1) for ci in c], axis=0)
        c.append(X[np.argmax(d)])
    c = np.array(c)
    for _ in range(40):
        lbl = np.argmin(((X[:, None, :] - c[None]) ** 2).sum(-1), axis=1)
        c = np.array([X[lbl == j].mean(0) if (lbl == j).any() else c[j] for j in range(k)])
        c /= np.linalg.norm(c, axis=1, keepdims=True)
    return lbl


MAX_AREA = 2.4e6
groups = []
for k in range(ncomp):
    m = idx[lab == k]
    if area[m].sum() < 1.2e5:
        continue
    if area[m].sum() > MAX_AREA:
        kk = math.ceil(area[m].sum() / 1.6e6)
        lbl = kmeans_split(m, kk)
        for j in range(kk):
            if (lbl == j).any():
                groups.append(m[lbl == j])
    else:
        groups.append(m)

# Gazetteer for labels only: nearest named place to the shadow's centre of mass (names are descriptive, not data).
GAZ = [
    ("Mid-Atlantic tracks", 50, -35), ("Newfoundland offshore", 49, -52), ("Bahamas to Bermuda", 27, -68), ("West of Ireland", 54, -20),
    ("Off Iberia and Morocco", 36, -16), ("Tropical Atlantic", 5, -30), ("South Atlantic", -15, -15), ("Caribbean", 14, -72),
    ("Central America", 14, -88), ("Gulf of Mexico", 25, -90), ("Mexican highlands", 25, -105), ("Canadian Arctic", 68, -95),
    ("Northern Canada", 58, -110), ("Kurils and NW Pacific", 46, 153), ("Aleutians, North Pacific", 52, -170), ("Central Pacific", 20, -150),
    ("South Pacific", -20, -140), ("Off western Mexico", 12, -110), ("Philippine Sea", 20, 135), ("Amazon basin", -4, -62),
    ("Brazil north-east", -12, -39), ("Andes and Pacific coast", -18, -73), ("Patagonia", -40, -68), ("Sahara and Sahel", 20, 5),
    ("Central Africa", 0, 22), ("Angola and southern Africa", -14, 20), ("East Africa", 0, 37), ("Atlantic Morocco coast", 30, -15),
    ("Egypt and Libya", 28, 22), ("Red Sea and Sudan", 20, 35), ("Syria, Iraq, SE Turkey", 36, 41), ("Eastern Mediterranean", 34, 28),
    ("Northern Russia", 62, 50), ("Caucasus and Black Sea", 42, 42), ("Iran and Caspian", 34, 53), ("Saudi Arabia and Gulf", 24, 47),
    ("Arabian Sea, west India", 20, 68), ("Afghanistan, Pakistan", 33, 67), ("Central Asia", 44, 65), ("North India, Himalaya", 28, 80),
    ("Bay of Bengal, Myanmar", 17, 92), ("Indian Ocean", -8, 75), ("Southern Ocean", -40, 80), ("Siberia", 62, 95),
    ("Mongolia, north China", 44, 107), ("West and central China", 33, 100), ("Central-eastern China", 29, 113), ("Indochina", 17, 103),
    ("South China Sea", 14, 113), ("East China Sea, Ryukyu", 28, 127), ("Sumatra, Java Sea, Borneo", 0, 110), ("Philippines", 12, 123),
    ("Australian outback", -25, 135), ("Coral Sea", -20, 160), ("Tasman Sea", -38, 160), ("Western Australia coast", -22, 115),
]
gaz_u = unit(np.array([x[1] for x in GAZ], float), np.array([x[2] for x in GAZ], float))

# Evidence per leg: which legs were bridged through which cell.
leg_index = {k: i for i, k in enumerate(legs["leg_key"])}
ok = g["ok"]
from common import NROWS, cell_of, gc_points, n_cols_for_row

offset = np.concatenate([[0], np.cumsum(n_cols_for_row(np.arange(NROWS)))])
pl, pc = [], []
for i in np.flatnonzero(ok):
    la, lo, _ = gc_points(g["lat0"][i], g["lon0"][i], g["lat1"][i], g["lon1"][i], step_km=20.0)
    r_, c_ = cell_of(la, lo)
    u = np.unique(offset[r_] + c_)
    pc.append(u)
    pl.append(np.full(u.size, g["leg"][i]))
pl, pc = np.concatenate(pl), np.concatenate(pc)

shadows = []
for m in groups:
    w = S[m]
    cen = (U[m] * w[:, None]).sum(0)
    cen /= np.linalg.norm(cen)
    cla, clo = math.degrees(math.asin(cen[2])), math.degrees(math.atan2(cen[1], cen[0]))
    name = GAZ[int(np.argmin(np.linalg.norm(gaz_u - cen, axis=1)))][0]
    shadows.append({"cells": m, "lat": cla, "lon": clo, "name": name, "S": float(S[m].sum()), "area": float(area[m].sum())})
shadows.sort(key=lambda s: -s["S"])
# Unique names: a second area with the same nearest place gets the compass word of its offset from the first one.
first = {}
for s_ in shadows:
    nm = s_["name"]
    if nm not in first:
        first[nm] = s_
        continue
    ref = first[nm]
    dla, dlo = s_["lat"] - ref["lat"], (s_["lon"] - ref["lon"]) * math.cos(math.radians(ref["lat"]))
    word = ("north" if dla > 0 else "south") if abs(dla) >= abs(dlo) else ("east" if dlo > 0 else "west")
    s_["name"] = f"{nm}, {word}"

cell_shadow = -np.ones(N, int)
for j, s in enumerate(shadows):
    cell_shadow[s["cells"]] = j
leg_sh = cell_shadow[pc]
pair_set = np.unique(np.c_[pl[leg_sh >= 0], leg_sh[leg_sh >= 0]], axis=0)
legs_in = defaultdict(set)
for lg, sh in pair_set:
    legs_in[int(sh)].add(int(lg))

TOP = shadows[:12]
out_sh = []
for j, s in enumerate(TOP):
    m = s["cells"]
    L = np.array(sorted(legs_in[j]), dtype=int)
    gl = leg_gold[L]
    gl = gl[gl >= 0]
    e_s, e_e = float(a["E_start"][m].sum()), float(a["E_end"][m].sum())
    near = np.unique(np.concatenate(cKDTree(U).query_ball_point(U[m], 1.7 * CELL_KM / 6371.0088)))
    e_s_n, e_e_n = float(a["E_start"][near].sum()), float(a["E_end"][near].sum())
    out_sh.append({
        "rank": j + 1, "name": s["name"], "centre_lat": round(s["lat"], 1), "centre_lon": round(s["lon"], 1),
        "area_km2": int(round(s["area"], -3)), "cells": len(m), "bridged_km": int(s["S"]), "received_km": int(R[m].sum()),
        "bridged_share_of_track_km": round(float(S[m].sum() / (S[m].sum() + R[m].sum())), 3),
        "legs_bridged_through": len(L), "legs_bridged_share_of_all_legs": round(len(L) / n_legs, 4),
        "legs_gapfilled_by_product": int(F_gapfill[L].sum()), "legs_unknown_airport": int(F_unknown[L].sum()),
        "legs_unknown_airport_share": round(float(F_unknown[L].mean()), 3) if len(L) else None,
        "legs_inferred_airport": int(F_inferred[L].sum()),
        "legs_gap_km_mean": round(float(F_gap[L].mean()), 0) if len(L) else None,
        "legs_gap_share_of_distance": round(float(F_gap[L].sum() / max(F_trk[L].sum() + F_gap[L].sum(), 1)), 3) if len(L) else None,
        "gold_legs_bridged_through": len(gl),
        "gold_legs_gapfilled": int(g_gapfill[gl].sum()), "gold_legs_not_comparable": int(g_notcmp[gl].sum()),
        "gold_legs_with_unknown_airport": int(g_unknown[gl].sum()), "gold_legs_partial_track": int(g_partial[gl].sum()),
        "gold_legs_ocean_gap": int(g_ocean[gl].sum()),
        "tracks_first_seen_in_air_inside": int(e_s), "tracks_last_seen_in_air_inside": int(e_e),
        "tracks_first_seen_in_air_within_one_cell": int(e_s_n), "tracks_last_seen_in_air_within_one_cell": int(e_e_n),
        "route_chord_legs_max_cell": int(a["C_legs"][m].max()) if len(m) else 0,
        "region_majority": REGIONS[int(np.bincount(reg[m]).argmax())],
    })

# ------------------------------------------------------------------ what would close the top 3: best land cell for a receiver
land = a["is_land"].astype(bool)
land_idx = np.flatnonzero(land)
kd_all = cKDTree(U)
P95_H = json.loads((WORK / "ranges.json").read_text())["range_by_band"]["H"]["p95_km"]
closers = []
land_kd = cKDTree(U[land_idx])
for j, s in enumerate(TOP):
    m = s["cells"]
    pts, wts = U[m], S[m]
    kd_m = cKDTree(pts)
    for radius_name, rad_km in (("measured_p95", P95_H), ("theoretical_fl350", horizon_km(35000))):
        r_chord = 2 * math.sin(rad_km / 6371.0088 / 2)
        near_land = np.unique(np.concatenate([np.asarray(x, int) for x in land_kd.query_ball_point(pts, r_chord)] or [np.array([], int)]))
        if not len(near_land):
            closers.append((j, radius_name, int(land_idx[0]), 0.0))
            continue
        hits = cKDTree(U[land_idx[near_land]]).query_ball_tree(kd_m, r_chord)
        cover = np.array([wts[h].sum() if h else 0.0 for h in hits])
        b = int(np.argmax(cover))
        closers.append((j, radius_name, int(land_idx[near_land[b]]), float(cover[b] / wts.sum())))
close_by = defaultdict(dict)
for j, nm, c, share in closers:
    close_by[j][nm] = {"site_cell_lat": round(float(lat[c]), 1), "site_cell_lon": round(float(lon[c]), 1),
                       "site_region": REGIONS[int(reg[c])], "shadow_bridged_km_share_in_range": round(share, 3)}


def greedy_sites(j, rad_km, max_sites=10, cells=None, weights=None):
    """Greedy cover of the shadow's bridged km by ground receivers on land cells (radius = radio range). Returns sites and the cumulative share."""
    m = TOP[j]["cells"] if cells is None else cells
    pts, wts = U[m], (S[m].copy() if weights is None else weights.copy())
    tot = wts.sum()
    r_chord = 2 * math.sin(rad_km / 6371.0088 / 2)
    kd_m = cKDTree(pts)
    near_land = np.unique(np.concatenate([np.asarray(x, int) for x in land_kd.query_ball_point(pts, r_chord)] or [np.array([], int)]))
    if not len(near_land):
        return []
    hits = cKDTree(U[land_idx[near_land]]).query_ball_tree(kd_m, r_chord)
    out, got = [], 0.0
    for _ in range(max_sites):
        cover = np.array([wts[h].sum() if h else 0.0 for h in hits])
        b = int(np.argmax(cover))
        if cover[b] <= 0:
            break
        got += cover[b]
        c = int(land_idx[near_land[b]])
        out.append({"lat": round(float(lat[c]), 1), "lon": round(float(lon[c]), 1), "region": REGIONS[int(reg[c])],
                    "added_share": round(float(cover[b] / tot), 3), "cumulative_share": round(float(got / tot), 3)})
        wts[hits[b]] = 0.0
    return out


for j, o in enumerate(out_sh):
    o["would_close"] = close_by[j]
    o["greedy_receiver_sites_at_measured_p95"] = greedy_sites(j, P95_H)

# Receivers needed to close the shadow-dominated part of a whole region (South America and Africa: the earlier question of this project).
region_needs = {}
for rname in ("South America", "Africa"):
    ri = REGIONS.index(rname)
    m = np.flatnonzero((reg == ri) & ((S + a["C_km"]) > R) & ((S > 0) | (a["C_legs"] >= 10)))
    w = np.maximum(S[m], 1.0)
    sites = greedy_sites(0, P95_H, max_sites=60, cells=m, weights=w)
    cum = [x["cumulative_share"] for x in sites]
    need = lambda t, cum=cum: next((i + 1 for i, v in enumerate(cum) if v >= t), None)
    region_needs[rname] = {"shadow_dominated_cells": len(m), "area_km2": int(round(area[m].sum(), -3)),
                           "receivers_for_50pct_of_bridged_km": need(0.5), "receivers_for_80pct": need(0.8),
                           "share_with_60_receivers": cum[-1] if cum else None, "radius_km": round(P95_H),
                           "note": "land cells only, each receiver covering the measured cruise p95 range; bridged km as weight"}

# ------------------------------------------------------------------ method check: estimated receiver areas against airports with scheduled service
apt_s = con.sql(f"""select latitude_deg lat, longitude_deg lon from read_csv('{REF}/airports.csv')
                    where type in ('large_airport', 'medium_airport') and scheduled_service = 'yes'""").fetchnumpy()
akd = cKDTree(unit(apt_s["lat"], apt_s["lon"]))
d_anchor, _ = akd.query(unit(a["A_lat"], a["A_lon"]))
d_anchor_km = 2 * 6371.0088 * np.arcsin(np.clip(d_anchor / 2, 0, 1))
anchor_check = {"areas": len(d_anchor_km), "within_60km_of_scheduled_airport_share": round(float((d_anchor_km <= 60).mean()), 3),
                "median_km_to_scheduled_airport": round(float(np.median(d_anchor_km)), 1)}

# ------------------------------------------------------------------ coverage by region
first_cell = None
lr, lc = cell_of(legs["lat0"], legs["lon0"])
first_cell = offset[lr] + lc
leg_reg = reg[first_cell]
has_gap = legs["n_gaps"] > 0
stats_regions = {}
# distinct legs with a bridged gap passing through each region (ocean regions have almost no departures of their own)
reg_pairs = np.unique(np.c_[pl, reg[pc]], axis=0)
legs_through = np.bincount(reg_pairs[:, 1], minlength=len(REGIONS))
evid_cell = (P_air > 0) | (S > 0) | (a["C_legs"] >= 10)
for i, name in enumerate(REGIONS):
    m = (reg == i)
    ev = m & evid_cell
    lm = leg_reg == i
    gm = lm & (leg_gold >= 0)
    gg = leg_gold[gm]
    rec = {
        "cells_with_traffic_evidence": int(ev.sum()),
        "area_with_traffic_evidence_km2": int(round(area[ev].sum(), -3)),
        "share_cells_with_any_position": round(float((ev & (P_air > 0)).sum() / max(ev.sum(), 1)), 3),
        "share_cells_mostly_received": round(float((ev & (R >= S) & (R > 0)).sum() / max(ev.sum(), 1)), 3),
        "share_cells_shadow_dominated": round(float((ev & (S > R)).sum() / max(ev.sum(), 1)), 3),
        "positions_airborne": int(P_air[m].sum()), "positions_surface": int(a["PG"][m].sum()),
        "positions_cruise_fl250_up": int(a["PH"][m].sum()), "positions_low_below_3000ft": int(a["PL"][m].sum()),
        "bridged_km": int(S[m].sum()), "received_km": int(R[m].sum()),
        "bridged_share_of_track_km": round(float(S[m].sum() / max(S[m].sum() + R[m].sum(), 1)), 3),
        "legs_departing_here": int(lm.sum()), "legs_with_gap_share": round(float(has_gap[lm].mean()), 3) if lm.any() else None,
        "legs_gapfilled_share": round(float(F_gapfill[lm].mean()), 3) if lm.any() else None,
        "legs_unknown_airport_share": round(float(F_unknown[lm].mean()), 3) if lm.any() else None,
        "legs_inferred_airport_share": round(float(F_inferred[lm].mean()), 3) if lm.any() else None,
        "gap_km_share_of_distance": round(float(F_gap[lm].sum() / max(F_trk[lm].sum() + F_gap[lm].sum(), 1)), 3) if lm.any() else None,
        "gold_legs_in_published_tables": len(gg),
        "gold_not_comparable_share": round(float(g_notcmp[gg].mean()), 3) if len(gg) else None,
        "receiver_areas": int((a["A_reg"] == i).sum()),
        "legs_with_bridged_gap_through": int(legs_through[i]),
        "legs_with_bridged_gap_through_share_of_all_legs": round(float(legs_through[i] / n_legs), 3),
    }
    stats_regions[name] = rec

# ------------------------------------------------------------------ major airports with scheduled traffic and no reception
apt = con.sql(f"""select ident, latitude_deg lat, longitude_deg lon, type, scheduled_service ss, iata_code iata, name,
                         municipality city, iso_country cc from read_csv('{REF}/airports.csv')
                  where type = 'large_airport' and scheduled_service = 'yes' and iata_code is not null""").fetchnumpy()
vrs = defaultdict(int)
with gzip.open(REF / "vrs/routes.csv.gz", "rt") as f:
    next(f)
    for line in f:
        parts = line.rstrip("\n").split(",")
        if len(parts) >= 5:
            for c in set(parts[4].split("-")):
                vrs[c] += 1
PG_L = a["PG"] + a["PL"]
rad = 2.0 * CELL_KM / 6371.0088 * 0.75
dark = []
ar, ac_ = cell_of(apt["lat"], apt["lon"])
ac_id = offset[ar] + ac_
nb = kd_all.query_ball_point(unit(apt["lat"], apt["lon"]), rad)
for i in range(len(apt["ident"])):
    n_low = float(PG_L[nb[i]].sum())
    n_route = vrs.get(apt["ident"][i], 0)
    if n_route >= 10 and n_low < 100:
        dark.append({"icao": apt["ident"][i], "iata": apt["iata"][i], "name": apt["name"][i], "country": apt["cc"][i],
                     "lat": round(float(apt["lat"][i]), 2), "lon": round(float(apt["lon"][i]), 2), "route_callsigns": n_route,
                     "low_and_surface_positions_within_80km": int(n_low)})
dark.sort(key=lambda d: -d["route_callsigns"])

# ------------------------------------------------------------------ oceanic and totals
stats = {
    "regions": stats_regions,
    "shadow_areas": out_sh,
    "airports_scheduled_service_without_low_reception": dark[:40],
    "receiver_area_check": anchor_check, "region_receiver_needs": region_needs,
    "airports_checked": len(apt["ident"]),
    "airports_without_low_reception_count": len(dark),
    "totals": {
        "positions": int(P_all.sum() + 2649), "legs": n_legs, "legs_with_gap": int(has_gap.sum()),
        "legs_with_gap_share": round(float(has_gap.mean()), 3), "gaps_over_300s": len(g["ok"]),
        "gaps_flight_like_used": int(g["ok"].sum()), "bridged_km_total": int(S.sum()), "received_km_total": int(R.sum()),
        "legs_gapfilled_by_product": int(F_gapfill.sum()), "legs_gapfilled_share": round(float(F_gapfill.mean()), 3),
        "legs_unknown_airport_share": round(float(F_unknown.mean()), 3), "legs_inferred_airport_share": round(float(F_inferred.mean()), 3),
        "gold_legs_25_29_dec": len(gold_idx), "gold_gapfilled_share": round(float(g_gapfill.mean()), 3),
        "gold_ocean_gap_legs": int(g_ocean.sum()), "gold_partial_track_share": round(float(g_partial.mean()), 3),
        "gold_unknown_airport_share": round(float(g_unknown.mean()), 3),
    },
}
(WORK / "stats_part3.json").write_text(json.dumps(stats, indent=1))
np.savez_compressed(WORK / "shadows.npz", n=len(TOP), **{f"cells_{j}": s["cells"] for j, s in enumerate(TOP)},
                    names=np.array([s["name"] for s in TOP]), all_cell_shadow=cell_shadow)
print(json.dumps(out_sh, indent=1))
print(json.dumps(stats_regions, indent=1))
print(len(dark), "airports dark;", json.dumps(dark[:25]))
