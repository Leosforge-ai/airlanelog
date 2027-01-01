# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=2.0.1,<2.1", "numpy", "scipy", "shapely", "cartopy"]
# ///
"""Step 2: cell evidence, estimated receiver areas, measured ranges, shadow areas, coverage by region.

Reads the aggregates of step 1 (WORK) and, read only, the Gold route table, the airports table and the
VRS route table. Writes WORK/analysis.npz-style Parquet/JSON files that step 3 draws and step 4 summarises.
Nothing here is a product calculation: it is a one-off analysis of a fixed window.
"""
from __future__ import annotations

import json
from collections import defaultdict

import duckdb
import numpy as np
import shapely
from cartopy import config as cconfig
from cartopy.io import shapereader
from common import (
    DATA,
    NROWS,
    REF,
    WORK,
    cell_area_km2,
    cell_centre,
    cell_of,
    gc_points,
    haversine_km,
    horizon_km,
    n_cols_for_row,
)
from scipy.spatial import cKDTree

cconfig["data_dir"] = str(WORK / "ne")
con = duckdb.connect(config={"memory_limit": "1GB", "threads": 2, "temp_directory": str(WORK / "tmp")})

# ------------------------------------------------------------------ grid and regions
rows_all = np.repeat(np.arange(NROWS), n_cols_for_row(np.arange(NROWS)))
cols_all = np.concatenate([np.arange(n) for n in n_cols_for_row(np.arange(NROWS))])
N = rows_all.size
lat_c, lon_c = cell_centre(rows_all, cols_all)
area_all = cell_area_km2(rows_all)
offset = np.concatenate([[0], np.cumsum(n_cols_for_row(np.arange(NROWS)))])  # cell index = offset[row] + col


def cid(row, col):
    return offset[np.asarray(row)] + np.asarray(col)


REGIONS = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania",
           "North Atlantic", "Pacific", "Other"]
RIDX = {r: i for i, r in enumerate(REGIONS)}
ASIA_SUB = {"Western Asia": "Middle East", "Southern Asia": "South Asia", "Central Asia": "South Asia",
            "South-Eastern Asia": "East Asia", "Eastern Asia": "East Asia"}


def region_of_country(rec, lon):
    a = rec.attributes
    cont, sub, iso = a["CONTINENT"], a["SUBREGION"], a["ADM0_A3"]
    if iso == "RUS":
        return "Europe" if lon < 60 else "East Asia"
    if iso == "IRN":
        return "Middle East"
    if iso in ("CYP", "TUR"):
        return "Middle East" if iso == "TUR" or lon > 32 else "Europe"
    if cont == "Europe":
        return "Europe"
    if cont == "North America":
        return "North America"
    if cont == "South America":
        return "South America"
    if cont == "Africa":
        return "Africa"
    if cont == "Oceania":
        return "Oceania"
    if cont == "Asia":
        return ASIA_SUB.get(sub, "East Asia")
    return "Other"


def build_regions():
    recs = list(shapereader.Reader(shapereader.natural_earth("50m", "cultural", "admin_0_countries")).records())
    geoms = [r.geometry for r in recs]
    tree = shapely.STRtree(geoms)
    pts = shapely.points(lon_c, lat_c)
    hit_pt, hit_g = tree.query(pts, predicate="within")
    reg = np.full(N, -1, dtype=np.int8)
    for p, g in zip(hit_pt, hit_g):
        reg[p] = RIDX[region_of_country(recs[g], lon_c[p])]
    land = reg >= 0
    # Coastal waters (up to 300 km from a land cell centre) belong to the land region next to them.
    xyz = lambda la, lo: np.c_[np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)),
                               np.sin(np.radians(la))]
    kd = cKDTree(xyz(lat_c[land], lon_c[land]))
    d, j = kd.query(xyz(lat_c, lon_c))
    d_km = 2 * 6371.0088 * np.arcsin(np.clip(d / 2, 0, 1))
    land_idx = np.flatnonzero(land)
    sea = ~land
    near = sea & (d_km <= 300)
    reg[near] = reg[land_idx[j[near]]]
    far = sea & (d_km > 300)
    na = far & (lat_c > 0) & (lat_c < 72) & (lon_c > -82) & (lon_c < -3)
    pac = far & ~na & (lat_c > -60) & (lat_c < 66) & ((lon_c >= 105) | (lon_c <= -78) | (lon_c < -100))
    reg[na] = RIDX["North Atlantic"]
    reg[pac] = RIDX["Pacific"]
    reg[reg < 0] = RIDX["Other"]
    return reg, land, d_km


REG, IS_LAND, D_LAND = build_regions()
print("regions built", flush=True)

# ------------------------------------------------------------------ cell evidence from step 1
cells = con.sql(f"select * from read_parquet('{WORK}/cells.parquet')").fetchnumpy()
ci = cid(cells["row"], cells["col"])
band = cells["band"]


def per_band(b, field):
    out = np.zeros(N)
    m = band == b
    np.add.at(out, ci[m], cells[field][m].astype(float))
    return out


P = {b: per_band(b, "n") for b in "GLMH"}
P_adsb_G = per_band("G", "n_adsb")
AC = {b: per_band(b, "aircraft") for b in "GLMH"}
DAYS = {b: np.zeros(N) for b in "GLMH"}
for b in "GLMH":
    m = band == b
    np.maximum.at(DAYS[b], ci[m], cells["days"][m].astype(float))
R_km = np.zeros(N)
m = np.isin(band, ["L", "M", "H"])
np.add.at(R_km, ci[m], cells["km_received"][m])
P_air = P["L"] + P["M"] + P["H"]

legs = con.sql(f"select * from read_parquet('{WORK}/legs.parquet')").fetchnumpy()
gaps = con.sql(f"select * from read_parquet('{WORK}/gaps.parquet')").fetchnumpy()
T_START, T_END = 1798156800000, 1798651912880  # window of the data (UTC ms)

# ------------------------------------------------------------------ gap chords -> bridged km per cell
MIN_V, MAX_V = 300.0, 1150.0  # km/h: chord speeds outside are stops or artefacts, not a flight through the gap
g_d = haversine_km(gaps["lat0"], gaps["lon0"], gaps["lat1"], gaps["lon1"])
g_v = g_d / (gaps["dt_s"] / 3600.0)
g_ok = (g_v >= MIN_V) & (g_v <= MAX_V) & (g_d >= 150)
print(f"gaps {g_ok.size}, flight-like {int(g_ok.sum())}", flush=True)
S_km = np.zeros(N)
S_legs_pairs = []  # (leg_index, cell) for distinct counts
leg_index = {k: i for i, k in enumerate(legs["leg_key"])}
gap_leg = np.array([leg_index[k] for k in gaps["leg_key"]])
gap_regions = np.zeros(g_ok.size, dtype=np.int8)
gap_mid = np.zeros((g_ok.size, 2))
gap_cells_leg, gap_cells_cell = [], []
for i in np.flatnonzero(g_ok):
    la, lo, seg = gc_points(gaps["lat0"][i], gaps["lon0"][i], gaps["lat1"][i], gaps["lon1"][i], step_km=20.0)
    r, c = cell_of(la, lo)
    cc = cid(r, c)
    np.add.at(S_km, cc, seg)
    u = np.unique(cc)
    gap_cells_cell.append(u)
    gap_cells_leg.append(np.full(u.size, gap_leg[i]))
    mid = len(la) // 2
    gap_mid[i] = (la[mid], lo[mid])
gap_cells_cell = np.concatenate(gap_cells_cell)
gap_cells_leg = np.concatenate(gap_cells_leg)
pairs = np.unique(np.c_[gap_cells_leg, gap_cells_cell], axis=0)
S_legs = np.bincount(pairs[:, 1], minlength=N).astype(float)  # distinct legs bridged through each cell
gm_r, gm_c = cell_of(gap_mid[:, 0], gap_mid[:, 1])
gap_regions = REG[cid(gm_r, gm_c)]

# ------------------------------------------------------------------ track ends in the air
legs_ok = (legs["t0"] > T_START + 600_000) & (legs["t1"] < T_END - 600_000) & (legs["n"] >= 20)
start_air = legs_ok & (~legs["gnd0"].astype(bool)) & (legs["alt0"] >= 5000)
end_air = legs_ok & (~legs["gnd1"].astype(bool)) & (legs["alt1"] >= 5000)
E_start = np.bincount(cid(*cell_of(legs["lat0"][start_air], legs["lon0"][start_air])), minlength=N).astype(float)
E_end = np.bincount(cid(*cell_of(legs["lat1"][end_air], legs["lon1"][end_air])), minlength=N).astype(float)

# ------------------------------------------------------------------ Gold legs (read only): endpoints, fill kinds
gold = con.sql(f"""
  select r.leg_key, r.origin_icao, r.dest_icao, r.origin_source, r.dest_source, r.comparable, r.fill_kinds,
         f.ocean_gap_share_pct
  from read_parquet('{DATA}/gold/mart_leg_route_current/dep_date=2026-12-2[5-9]/*.parquet') r
  left join read_parquet('{DATA}/gold/mart_leg_flags_current/dep_date=2026-12-2[5-9]/*.parquet', union_by_name=true) f using (leg_key)
""").fetchnumpy()
print("gold legs", len(gold["leg_key"]), flush=True)

# ------------------------------------------------------------------ route chords of legs with a known airport pair
apt = con.sql(f"""select ident, latitude_deg lat, longitude_deg lon, type, scheduled_service ss, iata_code iata, name, municipality,
                         iso_country, continent from read_csv('{REF}/airports.csv')""").fetchnumpy()
apt_ll = {a: (la, lo) for a, la, lo in zip(apt["ident"], apt["lat"], apt["lon"])}
pair_count: dict[tuple[str, str], int] = defaultdict(int)
for o, d_ in zip(gold["origin_icao"], gold["dest_icao"]):
    if o and d_ and o in apt_ll and d_ in apt_ll and o != d_:
        pair_count[(o, d_)] += 1
C_km = np.zeros(N)  # chord km of legs with a known pair (weighted by legs)
C_legs = np.zeros(N)
for (o, d_), k in pair_count.items():
    (la0, lo0), (la1, lo1) = apt_ll[o], apt_ll[d_]
    if haversine_km(la0, lo0, la1, lo1) < 400:
        continue  # short hops may stay below the horizon of everyone; keep to legs that climb to a cruise
    la, lo, seg = gc_points(la0, lo0, la1, lo1, step_km=20.0)
    cc = cid(*cell_of(la, lo))
    np.add.at(C_km, cc, seg * k)
    np.add.at(C_legs, np.unique(cc), k)
print(f"route pairs {len(pair_count)}", flush=True)

# ------------------------------------------------------------------ estimated receiver areas (from surface reception)
MIN_N, MIN_DAYS, MIN_AC = 100, 3, 5
cand = np.flatnonzero((P_adsb_G >= MIN_N) & (DAYS["G"] >= MIN_DAYS) & (AC["G"] >= MIN_AC))
# Merge neighbouring candidate cells (centres closer than 1.6 cells, about 90 km) into one area.
xy = np.c_[cand, lat_c[cand], lon_c[cand]]
pos_tree = cKDTree(np.c_[np.cos(np.radians(lat_c[cand])) * np.cos(np.radians(lon_c[cand])),
                         np.cos(np.radians(lat_c[cand])) * np.sin(np.radians(lon_c[cand])), np.sin(np.radians(lat_c[cand]))])
link = 1.6 * 55.6 / 6371.0088
comp = -np.ones(cand.size, int)
k = 0
for s in range(cand.size):
    if comp[s] >= 0:
        continue
    stack = [s]
    comp[s] = k
    while stack:
        u = stack.pop()
        for v in pos_tree.query_ball_point(pos_tree.data[u], link):
            if comp[v] < 0:
                comp[v] = k
                stack.append(v)
    k += 1
anchors = []  # one per component: cell with most surface positions, snapped to its cell centre
for j in range(k):
    mem = cand[comp == j]
    best = mem[np.argmax(P_adsb_G[mem])]
    anchors.append(best)
anchors = np.array(anchors)
A_lat, A_lon = lat_c[anchors], lon_c[anchors]
A_reg = REG[anchors]
A_n = np.array([P_adsb_G[cand[comp == j]].sum() for j in range(k)])
A_cells = np.array([(comp == j).sum() for j in range(k)])
print(f"receiver areas: {len(anchors)} (from {cand.size} cells)", flush=True)

unit = lambda la, lo: np.c_[np.cos(np.radians(la)) * np.cos(np.radians(lo)), np.cos(np.radians(la)) * np.sin(np.radians(lo)),
                            np.sin(np.radians(la))]
akd = cKDTree(unit(A_lat, A_lon))
d_chord, nearest = akd.query(unit(lat_c, lon_c))
D_ANCH = 2 * 6371.0088 * np.arcsin(np.clip(d_chord / 2, 0, 1))  # km from each cell centre to the nearest area
NEAREST = nearest


def wq(values, weights, qs):
    o = np.argsort(values)
    v, w = values[o], weights[o]
    cw = np.cumsum(w)
    return [float(v[min(np.searchsorted(cw, q * cw[-1]), len(v) - 1)]) if len(v) else None for q in qs]


HORIZON = {"L": horizon_km(3000), "M": horizon_km(15000), "H": horizon_km(35000)}
FAR_CAP = {"L": 1.35 * horizon_km(3000), "M": 1.35 * horizon_km(25000), "H": 1.35 * horizon_km(45000)}
range_by_band = {}
for b in "LMH":
    w = P[b]
    use = (w > 0) & (D_ANCH <= FAR_CAP[b])
    q = wq(D_ANCH[use], w[use], [0.5, 0.95])
    range_by_band[b] = {"p50_km": q[0], "p95_km": q[1], "positions": int(w.sum()), "positions_anchored": int(w[use].sum()),
                        "share_beyond_cap": float(w[(w > 0) & ~use].sum() / max(w.sum(), 1)), "cap_km": FAR_CAP[b],
                        "horizon_km": HORIZON[b]}
# per area (cruise band) and per region
per_area = []
for j, a in enumerate(anchors):
    out = {"lat": float(A_lat[j]), "lon": float(A_lon[j]), "region": REGIONS[A_reg[j]], "surface_positions": int(A_n[j]),
           "cells": int(A_cells[j])}
    for b in "LMH":
        use = (NEAREST == j) & (P[b] > 0) & (D_ANCH <= FAR_CAP[b])
        if P[b][use].sum() >= 2000:
            q = wq(D_ANCH[use], P[b][use], [0.5, 0.95])
            out[b] = {"p50_km": q[0], "p95_km": q[1], "positions": int(P[b][use].sum())}
    per_area.append(out)
range_by_region = {}
for r, name in enumerate(REGIONS):
    sel_a = A_reg == r
    rec = {"areas": int(sel_a.sum())}
    cellsel = REG[NEAREST] == r  # cells served by areas of that region
    for b in "LMH":
        use = (P[b] > 0) & (D_ANCH <= FAR_CAP[b]) & (REG[anchors[NEAREST]] == r)
        if P[b][use].sum() >= 5000:
            q = wq(D_ANCH[use], P[b][use], [0.5, 0.95])
            rec[b] = {"p50_km": q[0], "p95_km": q[1], "positions": int(P[b][use].sum())}
    range_by_region[name] = rec
# cruise positions with no area inside the cap: unanchored coverage (receivers we cannot place from surface reception)
una = (P["H"] > 0) & (D_ANCH > FAR_CAP["H"])

# ------------------------------------------------------------------ shadow evidence per cell
def nbr_sum(x, k=2):
    """Sum over a (2k+1) x (2k+1) neighbourhood on the equal-area grid (neighbours by centre distance)."""
    out = np.zeros_like(x)
    # use a kd-tree on cell centres with radius k*55.6*1.05 km
    return out


evid = (P_air > 0) | (S_km > 0) | (C_km > 0)
cell_kd = cKDTree(unit(lat_c, lon_c))
RAD = 2.2 * 55.6 / 6371.0088
nbr = cell_kd.query_ball_point(unit(lat_c[evid | (E_start > 0) | (E_end > 0)], lon_c[evid | (E_start > 0) | (E_end > 0)]), RAD)
sel_idx = np.flatnonzero(evid | (E_start > 0) | (E_end > 0))
R_nb = np.zeros(N)
C_nb = np.zeros(N)
for i, lst in zip(sel_idx, nbr):
    R_nb[i] = R_km[lst].sum()
    C_nb[i] = C_km[lst].sum()

SHADOW_S_MIN = 1500.0  # bridged km in a cell over the window (about 25+ crossings)
SHADOW_C_MIN = 3000.0
frac_gap = S_km / np.maximum(S_km + R_km, 1e-9)
A = (S_km >= SHADOW_S_MIN) & (frac_gap >= 0.5)
B = (C_km >= SHADOW_C_MIN) & (R_nb < 0.1 * np.maximum(C_nb, 1e-9)) & (P_air < 20)
shadow_cell = A | B

(WORK / "ranges.json").write_text(json.dumps(
    {"receiver_areas": per_area, "range_by_band": range_by_band, "range_by_region": range_by_region,
     "params": {"min_surface_positions": MIN_N, "min_days": MIN_DAYS, "min_aircraft": MIN_AC}}, indent=1))
np.savez_compressed(
    WORK / "analysis.npz", rows=rows_all, cols=cols_all, lat=lat_c, lon=lon_c, area=area_all, reg=REG, is_land=IS_LAND,
    d_land=D_LAND, PG=P["G"], PL=P["L"], PM=P["M"], PH=P["H"], R_km=R_km, S_km=S_km, S_legs=S_legs, C_km=C_km,
    C_legs=C_legs, E_start=E_start, E_end=E_end, R_nb=R_nb, C_nb=C_nb, A_cell=A, B_cell=B, shadow_cell=shadow_cell,
    d_anch=D_ANCH, nearest=NEAREST, anchors=anchors, A_lat=A_lat, A_lon=A_lon, A_reg=A_reg, A_n=A_n, una=una)
np.savez_compressed(WORK / "gapchords.npz", ok=g_ok, lat0=gaps["lat0"], lon0=gaps["lon0"], lat1=gaps["lat1"], lon1=gaps["lon1"],
                    dt=gaps["dt_s"], alt0=gaps["alt0"], alt1=gaps["alt1"], leg=gap_leg, region=gap_regions, v=g_v, d=g_d)
print("cells with evidence:", int(evid.sum()), "shadow cells A/B/any:", int(A.sum()), int(B.sum()), int(shadow_cell.sum()), flush=True)
print("range by band:", json.dumps(range_by_band, indent=1), flush=True)
print("unanchored cruise positions share:", float(P["H"][una].sum() / P["H"].sum()), flush=True)
