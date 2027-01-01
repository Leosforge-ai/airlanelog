"""Shared constants for the AirLaneLog coverage map (analysis only, not a product dependency)."""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np

# Read-only product data of the main checkout (override with the environment variables).
_HOME = Path.home() / "lharaujo"
DATA = Path(os.environ.get("AIRLANELOG_DATA", _HOME / "airlanelog/data/candidate-2026-12-18"))
REF = Path(os.environ.get("AIRLANELOG_REF", _HOME / "airlanelog/data/reference"))
# Scratch area outside every repository (intermediate Parquet, Natural Earth downloads, DuckDB spill).
WORK = Path(os.environ.get("COVERAGE_WORK", _HOME / "airlanelog-coverage-work"))
HERE = Path(__file__).resolve().parent
BRAND = Path(os.environ.get("LEOSFORGE_BRAND_KIT", _HOME / "leosforge-brand/kit"))

CELL_DEG = 0.5  # latitude band height; about 55.6 km
R_EARTH = 6371.0088
LOW_FT = 3000.0  # below: low band
HIGH_FT = 25000.0  # at or above: cruise band (FL250)
GAP_S = 300.0  # the product's own gap threshold (METHODOLOGY: dt_s > 300)

NROWS = int(180 / CELL_DEG)


def n_cols_for_row(row):
    """Columns in a latitude band: equal-area cells (about 55 km wide at every latitude)."""
    lat_c = -90.0 + (np.asarray(row) + 0.5) * CELL_DEG
    return np.maximum(1, np.round(360.0 / CELL_DEG * np.cos(np.radians(lat_c)))).astype(np.int64)


def cell_of(lat, lon):
    lat = np.asarray(lat, float)
    lon = np.asarray(lon, float)
    row = np.clip(np.floor((lat + 90.0) / CELL_DEG), 0, NROWS - 1).astype(np.int64)
    nc = n_cols_for_row(row)
    col = np.clip(np.floor((((lon + 180.0) % 360.0) / 360.0) * nc), 0, nc - 1).astype(np.int64)
    return row, col


def cell_centre(row, col):
    row = np.asarray(row)
    col = np.asarray(col)
    nc = n_cols_for_row(row)
    lat = -90.0 + (row + 0.5) * CELL_DEG
    lon = -180.0 + (col + 0.5) / nc * 360.0
    return lat, lon


def cell_area_km2(row):
    lat0 = np.radians(-90.0 + np.asarray(row) * CELL_DEG)
    lat1 = np.radians(-90.0 + (np.asarray(row) + 1) * CELL_DEG)
    nc = n_cols_for_row(row)
    return R_EARTH**2 * (2 * math.pi / nc) * (np.sin(lat1) - np.sin(lat0))


def haversine_km(lat0, lon0, lat1, lon1):
    p0, p1 = np.radians(lat0), np.radians(lat1)
    dl = np.radians(lon1) - np.radians(lon0)
    a = np.sin((p1 - p0) / 2) ** 2 + np.cos(p0) * np.cos(p1) * np.sin(dl / 2) ** 2
    return 2 * R_EARTH * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def horizon_km(height_ft):
    """Radio horizon of an aircraft over a receiver at ground level: 1.23 x sqrt(ft) nautical miles."""
    return 1.23 * math.sqrt(height_ft) * 1.852


def gc_points(lat0, lon0, lat1, lon1, step_km=20.0):
    """Points along the great circle from 0 to 1 every step_km (endpoints included). Returns lat, lon, seg_km."""
    d = float(haversine_km(lat0, lon0, lat1, lon1))
    n = max(2, math.ceil(d / step_km) + 1)
    f = np.linspace(0, 1, n)
    p0, l0, p1, l1 = map(math.radians, (lat0, lon0, lat1, lon1))
    delta = d / R_EARTH
    if delta < 1e-9:
        return np.full(n, lat0), np.full(n, lon0), d / (n - 1)
    a = np.sin((1 - f) * delta) / math.sin(delta)
    b = np.sin(f * delta) / math.sin(delta)
    x = a * math.cos(p0) * math.cos(l0) + b * math.cos(p1) * math.cos(l1)
    y = a * math.cos(p0) * math.sin(l0) + b * math.cos(p1) * math.sin(l1)
    z = a * math.sin(p0) + b * math.sin(p1)
    return np.degrees(np.arctan2(z, np.hypot(x, y))), np.degrees(np.arctan2(y, x)), d / (n - 1)
