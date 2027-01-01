# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "matplotlib", "cartopy", "shapely", "pyproj", "fonttools", "brotli", "cairosvg", "pillow"]
# ///
"""Step 4: draw the AirLaneLog coverage and shadow map (master, LinkedIn crops), light and dark.

Usage: uv run --no-project s4_render.py [light|dark|both] [master|square|portrait|all]
Reads WORK/analysis.npz, ranges.json, shadows.npz and HERE/coverage_stats.json. Writes PNG (and PDF for the master) to HERE.
"""
from __future__ import annotations

import io
import json
import math
import sys

import matplotlib

matplotlib.use("Agg")
import cairosvg
import cartopy.crs as ccrs
import cartopy.io.shapereader as shp
import matplotlib.lines
import matplotlib.pyplot as plt
import matplotlib.text
import numpy as np
import shapely
import shapely.geometry
from cartopy import config as cconfig
from common import BRAND, HERE, NROWS, WORK, horizon_km, n_cols_for_row
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from matplotlib import patheffects as pe
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle
from PIL import Image
from pyproj import Geod
from shapely.geometry import box

cconfig["data_dir"] = str(WORK / "ne")
OUT = HERE
PC = ccrs.PlateCarree()

# ------------------------------------------------------------------ fonts (brand kit, variable woff2 pinned to static TTF)
FONT_DIR = WORK / "fonts"
FONT_DIR.mkdir(exist_ok=True)
for fam, f, ws in [("host-grotesk", "host-grotesk-latin.woff2", (500, 700)),
                   ("atkinson-hyperlegible-next", "atkinson-hyperlegible-next-latin.woff2", (400, 700))]:
    for w in ws:
        p = FONT_DIR / f"{fam}-{w}.ttf"
        if not p.exists():
            t = TTFont(BRAND / "fonts" / fam / f)
            t.flavor = None
            instancer.instantiateVariableFont(t, {"wght": w}).save(p)


def FP(family, weight, size):
    """Host Grotesk for titles and text: Atkinson Hyperlegible Next has only a slashed zero (no alternate), which reads like another character."""
    weight = 700 if weight >= 600 else 500
    return FontProperties(fname=str(FONT_DIR / f"host-grotesk-{weight}.ttf"), size=size)


# ------------------------------------------------------------------ colour: one single-hue ramp (OKLCH, lightness monotonic)
def oklch_to_srgb(L, C, h):
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_**3, m_**3, s_**3
    rgb = np.array([4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
                    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
                    -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s])
    rgb = np.clip(rgb, 0, 1)
    return np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)


def ramp(n, L0, L1, hue=86.0):
    t = np.linspace(0, 1, n)
    L = L0 + (L1 - L0) * t
    C = 0.035 + 0.125 * np.sin(np.pi * np.clip(t * 0.92 + 0.04, 0, 1)) ** 0.9
    return np.array([oklch_to_srgb(l, c, hue) for l, c in zip(L, C)])


THEMES = {
    "light": {"bg": "#f6f5f2", "ocean": "#e6e5e0", "land": "#fbfaf8", "coast": "#6f706d", "border": "#bdbcb7", "ink": "#16171a",
              "ink2": "#55575d", "ink3": "#66676a", "accent": "#816200", "mark": "#b38700", "panel": "#ffffff", "line": "#8c8c89",
              "halo": "#f6f5f2", "hatch": "#16171a", "ramp": ramp(256, 0.965, 0.30), "lockup": "light", "ring": "#16171a",
              "ref": "#55575d"},
    "dark": {"bg": "#111214", "ocean": "#0b0c0d", "land": "#1c1d20", "coast": "#8a8a8d", "border": "#3a3b3f", "ink": "#ecebe7",
             "ink2": "#a6a7ab", "ink3": "#8a8a8d", "accent": "#e6b219", "mark": "#e6b219", "panel": "#18191c", "line": "#656567",
             "halo": "#111214", "hatch": "#ecebe7", "ramp": ramp(256, 0.32, 0.975), "lockup": "dark", "ring": "#ecebe7",
             "ref": "#a6a7ab"},
}

# ------------------------------------------------------------------ data
A = np.load(WORK / "analysis.npz")
RNG = json.loads((WORK / "ranges.json").read_text())
SH = np.load(WORK / "shadows.npz")
STATS = json.loads((HERE / "coverage_stats.json").read_text())
rows_all, cols_all = A["rows"], A["cols"]
OFFSET = np.concatenate([[0], np.cumsum(n_cols_for_row(np.arange(NROWS)))])
NCOLS = n_cols_for_row(np.arange(NROWS))
PH = A["PH"]
PL = A["PL"]
N_SH = int(SH["n"])
P95 = RNG["range_by_band"]["H"]["p95_km"]
P50 = RNG["range_by_band"]["H"]["p50_km"]
HOR = horizon_km(35000)
geod = Geod(ellps="WGS84")

D_LAND = A["d_land"]
HOR35 = horizon_km(35000)
SRC = json.loads((HERE / "source_stats.json").read_text())
VMIN, VMAX = 5.0, float(np.quantile(PH[PH > 0], 0.995))


def t_of(n):
    return np.clip((np.log10(np.maximum(n, 1)) - math.log10(VMIN)) / (math.log10(VMAX) - math.log10(VMIN)), 0, 1)


def cell_lookup(lon, lat):
    row = np.clip(np.floor((lat + 90.0) / 0.5), 0, NROWS - 1).astype(np.int64)
    nc = NCOLS[row]
    col = np.clip(np.floor((((lon + 180.0) % 360.0) / 360.0) * nc), 0, nc - 1).astype(np.int64)
    return OFFSET[row] + col


def projected_grid(crs, extent, wpx, hpx):
    xs = np.linspace(extent[0], extent[1], wpx)
    ys = np.linspace(extent[3], extent[2], hpx)
    X, Y = np.meshgrid(xs, ys)
    pts = PC.transform_points(crs, X, Y)
    lon, lat = pts[..., 0], pts[..., 1]
    ok = np.isfinite(lon) & np.isfinite(lat) & (np.abs(lat) <= 90)
    lon = np.where(ok, lon, 0.0)
    lat = np.where(ok, lat, 0.0)
    return xs, ys, lon, lat, ok


def density_rgba(theme, idx, ok):
    n = PH[idx]
    has = ok & (n > 0)
    lut = THEMES[theme]["ramp"]
    t = t_of(n)
    rgb = lut[(t * 255).astype(int)]
    rgba = np.zeros(n.shape + (4,), float)
    rgba[..., :3] = rgb
    rgba[..., 3] = has
    return rgba


# ------------------------------------------------------------------ geometry helpers
def load_geoms(name, cat="physical", res="50m"):
    return list(shp.Reader(shp.natural_earth(res, cat, name)).geometries())


LAND = load_geoms("land")
BORDERS = load_geoms("admin_0_boundary_lines_land", "cultural")
COAST = load_geoms("coastline")


def cell_box(i):
    r, c = int(rows_all[i]), int(cols_all[i])
    nc = int(NCOLS[r])
    return box(-180 + c / nc * 360, -90 + r * 0.5, -180 + (c + 1) / nc * 360, -90 + (r + 1) * 0.5)


def shadow_geometry(j):
    cells = SH[f"cells_{j}"]
    u = shapely.union_all([cell_box(i) for i in cells])
    u = u.buffer(0.45).buffer(-0.45).simplify(0.08)
    return u


SHADOW_GEOMS = [shadow_geometry(j) for j in range(N_SH)]


def ring_xy(lon, lat, r_km, n=90):
    az = np.linspace(0, 360, n)
    lo, la, _ = geod.fwd(np.full(n, lon), np.full(n, lat), az, np.full(n, r_km * 1000.0))
    jump = np.flatnonzero(np.abs(np.diff(lo)) > 180)  # ring crosses the antimeridian: break the line there
    if len(jump):
        lo, la = np.insert(lo, jump + 1, np.nan), np.insert(la, jump + 1, np.nan)
    return lo, la


def short(name):
    return SHORT.get(name, name)


SHORT = {
    "Mid-Atlantic, North Atlantic Tracks": "Mid-Atlantic",
}


# ------------------------------------------------------------------ brand logo
def logo_rgba(theme, height_px):
    svg = (BRAND / "airlanelog" / "svg" / f"airlanelog-lockup-{THEMES[theme]['lockup']}.svg").read_bytes()
    png = cairosvg.svg2png(bytestring=svg, output_height=int(height_px))
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"))


# ------------------------------------------------------------------ drawing of one map panel
def set_view(ax, extent):
    """Set the view in projected coordinates (cartopy's set_extent shrinks a Robinson rectangle that touches the domain edge)."""
    ax.set_aspect("auto")
    ax.set_xlim(extent[0], extent[1])
    ax.set_ylim(extent[2], extent[3])
    ax.set_autoscale_on(False)


def base_map(ax, theme, crs, extent, wpx, hpx, *, grid_label=None, low_outline=False, lw=1.0, reach=False, outline=None):
    T = THEMES[theme]
    set_view(ax, extent)
    ax.set_facecolor(T["ocean"])
    ax.patch.set_facecolor(T["ocean"])
    ax.spines["geo"].set_edgecolor(T["line"])
    ax.spines["geo"].set_linewidth(0.6 * lw)
    ax.add_geometries(LAND, PC, facecolor=T["land"], edgecolor="none", zorder=1)
    xs, ys, lon, lat, ok = projected_grid(crs, extent, wpx, hpx)
    idx = cell_lookup(lon, lat)
    ax.imshow(density_rgba(theme, idx, ok), extent=extent, transform=crs, origin="upper", zorder=2, interpolation="lanczos",
              regrid_shape=None)
    if reach:  # open water farther than the FL350 horizon from any land: no ground receiver can hear it (computed, not measured)
        plt.rcParams["hatch.linewidth"] = 0.5 * lw
        mask = ok & (D_LAND[idx] > HOR35)
        cs = ax.contourf(xs, ys, mask.astype(float), levels=[0.5, 1.5], colors="none", hatches=[".."], zorder=2.5)
        cs.set_edgecolor(T["ink3"])
        cs.set_linewidth(0)
    ax.add_geometries(BORDERS, PC, facecolor="none", edgecolor=T["border"], linewidth=0.35 * lw, zorder=3)
    ax.add_geometries(COAST, PC, facecolor="none", edgecolor=T["coast"], linewidth=0.4 * lw, zorder=3)
    if outline is not None:  # edge of the area heard by commercial flights only (comparison line)
        ax.contour(xs, ys, (ok & outline[idx]).astype(float), levels=[0.5], colors=[T["ink2"]], linewidths=0.9 * lw, linestyles="-", zorder=4)
    if low_outline:
        m = ok & (PL[idx] >= 30)
        ax.contour(xs, ys, m.astype(float), levels=[0.5], colors=[T["ink"]], linewidths=0.8 * lw, linestyles="-", zorder=4)
    return xs, ys, lon, lat, ok


def draw_shadows(ax, theme, lw=1.0, hatch_density=2):
    T = THEMES[theme]
    plt.rcParams["hatch.linewidth"] = 0.55 * lw
    for g in SHADOW_GEOMS:
        ax.add_geometries([g], PC, facecolor=(1, 1, 1, 0.22) if theme == "light" else (0, 0, 0, 0.30), edgecolor="none", zorder=5)
        ax.add_geometries([g], PC, facecolor="none", edgecolor=T["hatch"], hatch="/" * hatch_density, linewidth=0, zorder=6, alpha=0.75)
        ax.add_geometries([g], PC, facecolor="none", edgecolor=T["hatch"], linewidth=0.9 * lw, linestyle=(0, (5, 2.2)), zorder=7)


def pick_examples(crs, extent, k):
    """Farthest-point sample of k areas inside the extent that have a measured cruise range of their own (deterministic)."""
    x0, x1, y0, y1 = extent
    cand = []
    for n, a in enumerate(RNG["receiver_areas"]):
        pt = crs.transform_point(a["lon"], a["lat"], PC)
        mx, my = (x1 - x0) * 0.08, (y1 - y0) * 0.08
        if x0 + mx <= pt[0] <= x1 - mx and y0 + my <= pt[1] <= y1 - my and a.get("H"):
            cand.append((n, pt, a["H"]["positions"]))
    if not cand:
        return []
    cand.sort(key=lambda c: -c[2])
    chosen = [cand[0]]
    while len(chosen) < min(k, len(cand)):
        best = max(cand, key=lambda c: min(math.hypot(c[1][0] - d[1][0], c[1][1] - d[1][1]) for d in chosen))
        chosen.append(best)
    return [c[0] for c in chosen]


def draw_receivers(ax, theme, crs, extent, *, rings="p95", examples=0, ms=4.0, lw=1.0):
    T = THEMES[theme]
    x0, x1, y0, y1 = extent
    ex = set(pick_examples(crs, extent, examples)) if examples else set()
    for n, a in enumerate(RNG["receiver_areas"]):
        pt = crs.transform_point(a["lon"], a["lat"], PC)
        if not (x0 - 8e5 <= pt[0] <= x1 + 8e5 and y0 - 8e5 <= pt[1] <= y1 + 8e5):
            continue
        h = a.get("H")
        r95 = h["p95_km"] if h else P95
        r50 = h["p50_km"] if h else P50
        if n in ex:
            for r, ls, col, w in ((HOR, (0, (4, 3)), T["ref"], 0.9), (max(r95, 60), "-", T["ring"], 1.2), (max(r50, 40), (0, (1, 1.8)), T["ring"], 1.2)):
                lo, la = ring_xy(a["lon"], a["lat"], r)
                ax.plot(lo, la, transform=PC, color=col, lw=w * lw, ls=ls, zorder=8, path_effects=[pe.Stroke(linewidth=w * lw + 1.2, foreground=T["halo"], alpha=0.7), pe.Normal()])
        elif rings == "p95":
            lo, la = ring_xy(a["lon"], a["lat"], max(r95, 60))
            ax.plot(lo, la, transform=PC, color=T["ring"], lw=0.45 * lw, ls="-", zorder=8, alpha=0.6)
    lons = np.array([a["lon"] for a in RNG["receiver_areas"]])
    lats = np.array([a["lat"] for a in RNG["receiver_areas"]])
    ax.plot(lons, lats, transform=PC, ls="none", marker="D", ms=ms, mfc=T["ink"], mec=T["bg"], mew=0.5 * lw, zorder=9)
    return sorted(ex)


def scale_bar(ax, theme, crs, extent, km, x_frac=0.04, y_frac=0.06, fs=9, lat0=None, lon0=None):
    T = THEMES[theme]
    x0, x1, y0, y1 = extent
    xm, ym = x0 + (x1 - x0) * x_frac, y0 + (y1 - y0) * y_frac
    lo, la = PC.transform_point(xm, ym, crs)
    lo2, la2, _ = geod.fwd(lo, la, 90, km * 1000)
    xa, ya = crs.transform_point(lo, la, PC)
    xb, yb = crs.transform_point(lo2, la2, PC)
    ax.plot([xa, xb], [ya, yb], color=T["ink"], lw=1.6, solid_capstyle="butt", zorder=10,
            path_effects=[pe.Stroke(linewidth=3.6, foreground=T["halo"]), pe.Normal()])
    ax.text((xa + xb) / 2, ya + (y1 - y0) * 0.018, f"{km:,} km", ha="center", va="bottom", zorder=10, fontproperties=FP("text", 400, fs),
            color=T["ink"], path_effects=[pe.withStroke(linewidth=2.5, foreground=T["halo"])])


def chip(ax, x, y, k, theme, size=9, crs=None, zorder=12):
    T = THEMES[theme]
    ax.text(x, y, str(k), ha="center", va="center", zorder=zorder, clip_on=True, fontproperties=FP("display", 700, size), color=T["bg"],
            bbox={"boxstyle": "circle,pad=0.22", "fc": T["ink"], "ec": T["halo"], "lw": 0.8})


# shadow labels: rank -> [dx_pt, dy_pt, ha] offsets of the text from the mark, set per layout after visual and programmatic collision checks
LABEL_OFFSETS = json.loads((HERE / "label_offsets.json").read_text()) if (HERE / "label_offsets.json").exists() else {}
_PROJ_CACHE = {}


def projected_shadows(crs):
    key = id(crs)
    if key not in _PROJ_CACHE:
        _PROJ_CACHE[key] = [crs.project_geometry(g, PC) for g in SHADOW_GEOMS]
    return _PROJ_CACHE[key]


def anchor_of(ax, crs, j):
    g = SHADOW_GEOMS[j]
    big = max(g.geoms, key=lambda p: p.area) if g.geom_type == "MultiPolygon" else g
    rp = big.representative_point()
    x, y = crs.transform_point(rp.x, rp.y, PC)
    ex0, ex1 = ax.get_xlim()
    ey0, ey1 = ax.get_ylim()
    return (x, y) if (ex0 <= x <= ex1 and ey0 <= y <= ey1) else None


def label_shadows(ax, theme, crs, ranks, fs=9, chip_size=8.5, with_text=True, offsets=None, names=None, chips=True):
    """Number chips on the shadows; text labels sit in open space and are tied to their shadow by a thin leader line.
    Returns the text artists and the chip artists, so that the caller can run check_labels."""
    T = THEMES[theme]
    offsets = offsets or {}
    texts, marks = [], []
    for j in ranks:
        pt = anchor_of(ax, crs, j)
        if pt is None:
            continue
        x, y = pt
        if chips:
            chip(ax, x, y, j + 1, theme, chip_size)
            marks.append((j, x, y))
        else:
            ax.plot([x], [y], marker="o", ms=chip_size, mfc=T["ink"], mec=T["halo"], mew=1.0, zorder=12, ls="none")
            marks.append((j, x, y))
        if not with_text:
            continue
        o = offsets.get(str(j + 1), [10, 0, "left"])
        dx, dy = o[0], o[1]
        ha = o[2] if len(o) > 2 else ("left" if dx >= 0 else "right")
        if ha == "center":
            relpos = (0.5, 1.0 if dy < 0 else 0.0)
        else:
            relpos = (0.0, 0.5) if ha == "left" else (1.0, 0.5)
        label = (names or {}).get(j + 1) or short(str(SH["names"][j]))
        has_leader = abs(dx) > 14 or abs(dy) > 8
        t = ax.annotate(label, (x, y), xytext=(dx, dy), textcoords="offset points", ha=ha, va="center",
                        fontproperties=FP("text", 700, fs), color=T["ink"], zorder=13, annotation_clip=False,
                        path_effects=[pe.withStroke(linewidth=2.6, foreground=T["halo"])],
                        arrowprops={"arrowstyle": "-", "color": T["ink"], "lw": 0.7, "shrinkA": 1.5, "shrinkB": 3.0, "relpos": relpos,
                                    "path_effects": [pe.withStroke(linewidth=2.0, foreground=T["halo"])]} if has_leader else None)
        texts.append((j, t))
    return texts, marks


def check_labels(fig, ax, crs, texts, marks, what):
    """Report any text label that touches another label, a chip, a receiver marker or a shadow (hatched) area."""
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    inv = ax.transData.inverted()
    boxes = {}
    for j, t in texts:
        bb = matplotlib.text.Text.get_window_extent(t, rend).padded(1.5)
        (x0, y0), (x1, y1) = inv.transform((bb.x0, bb.y0)), inv.transform((bb.x1, bb.y1))
        boxes[j] = shapely.geometry.box(x0, y0, x1, y1)
    shadows = projected_shadows(crs)
    pts = [crs.transform_point(a["lon"], a["lat"], PC) for a in RNG["receiver_areas"]]
    x0_, x1_ = ax.get_xlim()
    pt_unit = (x1_ - x0_) / (ax.bbox.width * 72 / fig.dpi)  # data units per point
    problems = []
    for j, b in boxes.items():
        for j2, b2 in boxes.items():
            if j2 > j and b.intersects(b2):
                problems.append(f"{j + 1} x label {j2 + 1}")
        for jm, x, y in marks:
            if b.intersects(shapely.geometry.Point(x, y).buffer(pt_unit * 6)):
                problems.append(f"{j + 1} x mark {jm + 1}")
        for n, g in enumerate(shadows):
            if b.intersects(g):
                problems.append(f"{j + 1} x hatch {n + 1}")
        if any(b.contains(shapely.geometry.Point(p)) for p in pts):
            problems.append(f"{j + 1} x receiver marker")
    print(f"label check {what}: " + ("clean" if not problems else "; ".join(problems)), flush=True)
    return problems


# ------------------------------------------------------------------ the three layouts
def fmt_int(n):
    return f"{int(n):,}"


def title_block(fig, theme, x, y, title, sub, fs_t, fs_s, width_chars=None):
    T = THEMES[theme]
    fig.text(x, y, title, fontproperties=FP("display", 700, fs_t), color=T["ink"], ha="left", va="top")
    fig.text(x, y - fs_t * 1.55 / 72 / fig.get_figheight(), sub, fontproperties=FP("text", 400, fs_s), color=T["ink2"], ha="left", va="top",
             linespacing=1.35)


def put_logo(fig, theme, x_right, y_top, height_in, dpi):
    im = logo_rgba(theme, height_in * dpi)
    h_in = height_in
    w_in = h_in * im.shape[1] / im.shape[0]
    fw, fh = fig.get_size_inches()
    ax = fig.add_axes([x_right - w_in / fw, y_top - h_in / fh, w_in / fw, h_in / fh])
    ax.imshow(im, interpolation="lanczos")
    ax.axis("off")


def put_logo_left(fig, theme, x_in, y_top_in, height_in, dpi):
    im = logo_rgba(theme, height_in * dpi)
    w_in = height_in * im.shape[1] / im.shape[0]
    fw, fh = fig.get_size_inches()
    ax = fig.add_axes([x_in / fw, 1 - (y_top_in + height_in) / fh, w_in / fw, height_in / fh])
    ax.imshow(im, interpolation="lanczos")
    ax.axis("off")


def world_crs():
    return ccrs.Robinson(central_longitude=0)


def world_extent(crs):
    x_max = crs.transform_point(180, 0, PC)[0]
    y0 = crs.transform_point(0, -58, PC)[1]
    y1 = crs.transform_point(0, 84, PC)[1]
    return (-x_max, x_max, y0, y1)


def laea(lon, lat):
    return ccrs.LambertAzimuthalEqualArea(central_longitude=lon, central_latitude=lat)


def headline_numbers():
    tot = STATS["totals"]
    return tot


def legend_panel(fig, theme, rect, fs=10.5):
    T = THEMES[theme]
    ax = fig.add_axes(rect)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    step = 0.104 if OUTLINE is not None else 0.112
    y = 0.955
    bold = lambda yy, s_: ax.text(0.21, yy, s_, fontproperties=FP("text", 700, fs), color=T["ink"], va="center", ha="left")
    avail = rect[2] * fig.get_size_inches()[0] * 0.79 - 0.05  # inches between the text start and the right margin

    def sub(yy, s_):
        lines = wrap_to_width(fig, s_, FP("text", 400, fs - 0.5), avail)
        for k, ln in enumerate(lines):
            ax.text(0.21, yy - k * 0.036, ln, fontproperties=FP("text", 400, fs - 0.5), color=T["ink2"], va="center", ha="left")
    ax.text(0.0, y, "How to read it", fontproperties=FP("display", 700, fs + 3), color=T["ink"], va="center", ha="left")
    y -= step * 0.95
    ax.imshow(T["ramp"][None, ::4], extent=(0.0, 0.17, y - 0.04, y + 0.04), aspect="auto", zorder=2)
    ax.add_patch(Rectangle((0.0, y - 0.04), 0.17, 0.08, fill=False, ec=T["line"], lw=0.6))
    bold(y + 0.028, "Received positions, cruise (FL250+)")
    sub(y - 0.03, f"5 to {int(round(VMAX, -2)):,} per cell; " + ("darker = more" if theme == "light" else "brighter = more"))
    y -= step
    ax.add_patch(Rectangle((0.0, y - 0.04), 0.17, 0.08, fill=False, ec=T["hatch"], hatch="///", lw=0.8))
    bold(y + 0.028, "Shadow area (numbered)")
    sub(y - 0.03, "flights go in and come out, none heard inside")
    y -= step
    if OUTLINE is not None:
        ax.plot([0.0, 0.17], [y, y], color=T["ink2"], lw=1.6)
        bold(y + 0.028, "Edge of the area airliners hear")
        sub(y - 0.03, "commercial flights only, same day (comparison)")
        y -= step
    ax.add_patch(Rectangle((0.0, y - 0.04), 0.17, 0.08, fill=False, ec=T["ink3"], hatch="....", lw=0.6))
    bold(y + 0.028, "Beyond any land receiver")
    sub(y - 0.03, f"open water over {HOR35:.0f} km from land (computed)")
    y -= step
    ax.plot([0.085], [y], marker="D", ms=6.5, mfc=T["ink"], mec=T["bg"], ls="none")
    bold(y + 0.028, "Estimated receiver area")
    sub(y - 0.03, "from surface reception, shown as 55 km cell")
    y -= step
    for k_, (ls, a_, b_) in enumerate([("-", "Measured range, 95%", f"{P95:.0f} km from the nearest area (cruise)"),
                                         ((0, (1, 1.8)), "Measured range, 50%", f"{P50:.0f} km (cruise)"),
                                         ((0, (4, 3)), "Theoretical radio horizon, reference", f"FL350 = {HOR:.0f} km, not measured")]):
        ax.plot([0.0, 0.17], [y, y], color=T["ref"] if k_ == 2 else T["ring"], lw=(1.7 if k_ == 0 else 1.3), ls=ls)
        bold(y + 0.028, a_)
        sub(y - 0.03, b_)
        y -= step
    stair = np.array([[0.0, -0.03], [0.0, 0.0], [0.04, 0.0], [0.04, 0.03], [0.09, 0.03], [0.09, -0.01], [0.13, -0.01], [0.13, 0.02], [0.17, 0.02], [0.17, -0.03]])
    ax.plot(stair[:, 0], y + stair[:, 1], color=T["ink"], lw=0.9)
    bold(y + 0.028, "Edge of low-level reception")
    sub(y - 0.03, "below 3,000 ft, insets only")
    return ax


def wrap_to_width(fig, text, fp, width_in):
    """Greedy word wrap by measured width (inches) in the given font."""
    rend = fig.canvas.get_renderer()
    out, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        t = fig.text(0, 0, trial, fontproperties=fp)
        w = t.get_window_extent(rend).width / fig.dpi
        t.remove()
        if w > width_in and cur:
            out.append(cur)
            cur = word
        else:
            cur = trial
    return out + [cur]


def footer_text(fig, theme, x, y, lines, fs, width_in):
    T = THEMES[theme]
    wrapped = [ln2 for ln in lines for ln2 in wrap_to_width(fig, ln, FP("text", 400, fs), width_in)]
    fig.text(x, y, "\n".join(wrapped), fontproperties=FP("text", 400, fs), color=T["ink2"], ha="left", va="top", linespacing=1.45)


CREDIT = ("Positions: adsb.lol archive (ODbL-1.0), cleaned and thinned by AirLaneLog.  Basemap: Natural Earth (public domain).  "
          "Projections: Robinson (world), Lambert azimuthal equal-area (insets).  Produced by script docs/coverage/2027-01/, data of 25 to 30 December 2026.")
def dropped_line():
    w = SRC["allowlist_window_25_29_dec"]
    d = w["dropped_share_by_reason"]
    cells = SRC["thinning_29_dec"]["cells"]["airborne"]["share_lost"]
    th = SRC["thinning_29_dec"]["points_by_band_and_source"]
    kept_pts = sum(v["silver"] for k, v in th.items() if k in "GLMHU") / sum(v["bronze"] for k, v in th.items() if k in "GLMHU")
    return (f"This map is the archive minus a filter, not the whole archive. Of the aircraft in the archive (25 to 29 Dec) {w['kept_share'] * 100:.0f}% are counted; "
            f"left out: no or other category, mostly general aviation and helicopters {d['category'] * 100:.0f}%, types not on the airliner list {d['type'] * 100:.0f}%, non-ICAO addresses {d['non_icao'] * 100:.0f}%, "
            f"unlisted operators {d['designator'] * 100:.0f}%, military, state or privacy-flagged {d['flags'] * 100:.0f}%, other callsigns {d['callsign'] * 100:.0f}%. "
            f"Cleaning keeps {kept_pts * 100:.0f}% of the positions of the aircraft that remain and loses {cells * 100:.1f}% of the occupied cells.")


METHOD_LINES = [
    dropped_line(),
    "Measured: the received positions, the gaps inside tracks (a flight disappears and reappears), and the ranges. Estimated: the receiver areas.",
    "adsb.lol gives no receiver id or position per aircraft position, so each area is a 55 km cell where aircraft on the ground were heard on 3 or more days and from 5 or more aircraft.",
    "A range is the distance from a received position to the nearest estimated area; for one single receiver it is a lower bound. Shadows: at least 4,000 km of bridged gap in a cell and bridged km above 60% of all track km.",
]


def range_panel(fig, theme, rect, fs=10):
    """Measured range (50% and 95% of received positions from the nearest estimated area) against the radio horizon, per altitude band."""
    T = THEMES[theme]
    ax = fig.add_axes(rect)
    ax.set_facecolor(T["bg"])
    for sp in ax.spines.values():
        sp.set_edgecolor(T["line"])
        sp.set_linewidth(0.6)
    rb = RNG["range_by_band"]
    rows = [("Cruise, FL250+", "H", 35000), ("Mid, to FL250", "M", 15000), ("Low, under 3,000 ft", "L", 3000)]
    ax.set_xlim(0, 470)
    ax.set_ylim(0, 4.0)
    ax.set_yticks([])
    ax.set_xticks([0, 100, 200, 300, 400])
    ax.tick_params(axis="x", colors=T["ink2"], labelsize=fs - 1, length=2.5, width=0.5, pad=2)
    for lbl in ax.get_xticklabels():
        lbl.set_fontproperties(FP("text", 400, fs - 1))
    ax.set_xlabel("km from the nearest estimated receiver area", fontproperties=FP("text", 400, fs - 1), color=T["ink2"], labelpad=1)
    for lab in [ax.xaxis.label, *ax.get_xticklabels()]:
        lab.set_path_effects([pe.withStroke(linewidth=2.4, foreground=T["bg"])])
    ax.text(8, 3.62, "Range by altitude", fontproperties=FP("display", 700, fs + 1.5), color=T["ink"], va="center", ha="left")
    ax.text(462, 3.62, "50%  /  95%  /  horizon", fontproperties=FP("text", 400, fs - 1), color=T["ink2"], va="center", ha="right")
    for n, (lab, b, h_ft) in enumerate(rows):
        y0 = 2.0 - n * 1.0
        r = rb[b]
        hz = horizon_km(h_ft)
        ax.add_patch(Rectangle((0, y0 + 0.08), r["p95_km"], 0.34, fc=T["ramp"][90], ec="none", zorder=2))
        ax.add_patch(Rectangle((0, y0 + 0.08), max(r["p50_km"], 0.0), 0.34, fc=T["ramp"][215], ec="none", zorder=3))
        ax.plot([hz, hz], [y0 + 0.0, y0 + 0.5], color=T["ink"], lw=1.2, ls=(0, (3, 2)), zorder=4)
        ax.text(8, y0 + 0.72, lab, fontproperties=FP("text", 700, fs), color=T["ink"], va="center", ha="left")
        p50 = "<30" if r["p50_km"] < 28 else f"{r['p50_km']:.0f}"
        ax.text(462, y0 + 0.72, f"{p50}  /  {r['p95_km']:.0f}  /  {hz:.0f}", fontproperties=FP("text", 400, fs - 0.5), color=T["ink2"], va="center", ha="right")
    return ax


def box_outline(ax, theme, world_crs_, inset_crs, e, lw=1.0):
    T = THEMES[theme]
    n = 60
    xs = np.r_[np.linspace(e[0], e[1], n), np.full(n, e[1]), np.linspace(e[1], e[0], n), np.full(n, e[0])]
    ys = np.r_[np.full(n, e[2]), np.linspace(e[2], e[3], n), np.full(n, e[3]), np.linspace(e[3], e[2], n)]
    ll = PC.transform_points(inset_crs, xs, ys)
    ax.plot(ll[:, 0], ll[:, 1], transform=PC, color=T["ink"], lw=1.1 * lw, ls="-", zorder=11,
            path_effects=[pe.Stroke(linewidth=2.6 * lw, foreground=T["halo"]), pe.Normal()])


def render_master(theme, dpi=300):
    T = THEMES[theme]
    W, H = 16.0, 15.8
    MT = 2.1  # top of the world map
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    tot = STATS["totals"]
    n_areas = len(RNG["receiver_areas"])
    f = lambda xin, yin_top, win, hin: [xin / W, 1 - (yin_top + hin) / H, win / W, hin / H]
    put_logo_left(fig, theme, 0.5, 0.3, 0.55, dpi)
    fig.text(0.5 / W, 1 - 1.08 / H, "adsb.lol network coverage, 25 to 30 December 2026", fontproperties=FP("display", 700, 28), color=T["ink"], va="top")
    sub_txt = (f"seen through commercial flights   ·   {tot['positions'] / 1e6:.1f} million positions, {tot['legs']:,} flights   ·   "
               f"equal-area grid, 55 km cells   ·   {n_areas} estimated receiver areas   ·   {N_SH} largest shadow areas numbered")
    fig.text(0.5 / W, 1 - 1.66 / H, "\n".join(wrap_to_width(fig, sub_txt, FP("text", 400, 13), W - 1.0)), fontproperties=FP("text", 400, 13),
             color=T["ink2"], va="top")

    crs = world_crs()
    ext = world_extent(crs)
    map_w = 15.0
    map_h = map_w * (ext[3] - ext[2]) / (ext[1] - ext[0])
    ax = fig.add_axes(f(0.5, MT, map_w, map_h), projection=crs)
    base_map(ax, theme, crs, ext, int(map_w * dpi), int(map_h * dpi), lw=1.0, reach=True)
    draw_shadows(ax, theme, lw=1.0)
    draw_receivers(ax, theme, crs, ext, rings="p95", ms=3.2, lw=1.0)
    panels = [("Europe and the Mediterranean", laea(22, 46), (-2950e3, 2950e3, -2190e3, 2190e3)),
              ("East and South-East Asia", laea(112, 30), (-3300e3, 3300e3, -2440e3, 2440e3))]
    for _, c, e in panels:
        box_outline(ax, theme, crs, c, e, lw=0.7)
    texts, marks = label_shadows(ax, theme, crs, range(N_SH), fs=10.5, chip_size=9, offsets=LABEL_OFFSETS.get("world", {}))
    check_labels(fig, ax, crs, texts, marks, f"master {theme}")
    scale_bar(ax, theme, crs, ext, 2000, x_frac=0.03, y_frac=0.05, fs=10)
    set_view(ax, ext)

    y_top = MT + map_h + 0.35
    w_in = 5.2
    for n, (name, c, e) in enumerate(panels):
        h_in = w_in * (e[3] - e[2]) / (e[1] - e[0])
        x_in = 0.5 + n * (w_in + 0.3)
        fig.text(x_in / W, 1 - y_top / H, name, fontproperties=FP("display", 700, 14), color=T["ink"], va="top")
        a2 = fig.add_axes(f(x_in, y_top + 0.42, w_in, h_in), projection=c)
        base_map(a2, theme, c, e, int(w_in * dpi), int(h_in * dpi), low_outline=True, lw=1.3)
        draw_shadows(a2, theme, lw=1.3)
        draw_receivers(a2, theme, c, e, rings=None, examples=6, ms=4.8, lw=1.4)
        label_shadows(a2, theme, c, range(N_SH), fs=9.5, chip_size=8.5, with_text=False)
        scale_bar(a2, theme, c, e, 500, x_frac=0.04, y_frac=0.06, fs=10)
        set_view(a2, e)
    range_panel(fig, theme, f(2.05, MT + 4.25, 3.0, 1.5), fs=10)
    x_leg = 0.5 + 2 * (w_in + 0.3)
    legend_panel(fig, theme, f(x_leg, y_top + 0.42, W - 0.5 - x_leg, 3.9), fs=10.5)
    y_f = y_top + 0.42 + 3.95 + 0.25
    footer_text(fig, theme, 0.5 / W, 1 - y_f / H, METHOD_LINES + [CREDIT], 9.6, W - 1.0)
    return fig


CROP_NAMES = {1: "Iraq and Syria", 2: "Central China", 3: "Arabian Sea", 4: "South China Sea", 7: "Mid-Atlantic"}


def fit_text(fig, x, y, s_, fp_fn, width_in, min_size, max_size, **kw):
    """Place text, shrinking the font until it is no wider than width_in."""
    size = max_size
    while True:
        t = fig.text(x, y, s_, fontproperties=fp_fn(size), **kw)
        fig.canvas.draw()
        w = t.get_window_extent(fig.canvas.get_renderer()).width / fig.dpi
        if w <= width_in or size <= min_size:
            return t
        t.remove()
        size -= 0.5


def crop_scaffold(fig, theme, W, H, dpi, title, m, y_title):
    T = THEMES[theme]
    put_logo_left(fig, theme, m, 0.26, 0.34, dpi)
    fig.text(m / W, 1 - y_title / H, title, fontproperties=FP("display", 700, 23), color=T["ink"], va="top", linespacing=0.92)


def big_numbers(fig, theme, W, H, m, y_top, items, num_size, txt_size, fr=(0.28, 0.33, 0.39)):
    T = THEMES[theme]
    x = m
    for n, (num, l1, l2) in enumerate(items):
        col = (W - 2 * m) * fr[n]
        fit_text(fig, x / W, 1 - y_top / H, num, lambda z: FP("display", 700, z), col - 0.2, 20, num_size, color=T["ink"], va="top")
        for k, line in enumerate((l1, l2)):
            fit_text(fig, x / W, 1 - (y_top + 0.5 + k * 0.2) / H, line, lambda z: FP("text", 500, z), col - 0.16, 10, txt_size, color=T["ink2"], va="top")
        if n:
            fig.add_artist(matplotlib.lines.Line2D([(x - 0.1) / W] * 2, [1 - (y_top + 0.04) / H, 1 - (y_top + 0.88) / H], color=T["line"], lw=0.6))
        x += col


def legend_row(fig, theme, W, H, m, y, fs, items=None):
    """One row of swatch + label pairs; the font shrinks until the row fits between the margins."""
    T = THEMES[theme]
    items = items or (("hatch", "Shadow: traffic seen, none received"), ("marker", "Estimated receiver area"))
    ax = fig.add_axes([0, 0, 1, 1], facecolor="none")
    ax.set_xlim(0, W)
    ax.set_ylim(H, 0)
    ax.axis("off")
    plt.rcParams["hatch.linewidth"] = 0.8
    rend = fig.canvas.get_renderer()
    while True:
        widths = []
        for _, lab in items:
            t = ax.text(0, y, lab, fontproperties=FP("text", 500, fs))
            widths.append(t.get_window_extent(rend).width / fig.dpi)
            t.remove()
        total = sum(0.4 + w for w in widths) + 0.22 * (len(items) - 1)
        if total <= W - 2 * m or fs <= 9.5:
            break
        fs -= 0.25
    x = m
    for (kind, lab), w in zip(items, widths, strict=True):
        if kind == "hatch":
            ax.add_patch(Rectangle((x, y - 0.08), 0.3, 0.16, fill=False, ec=T["hatch"], hatch="////", lw=0.8))
        elif kind == "line":
            ax.plot([x, x + 0.3], [y, y], color=T["ink2"], lw=1.6)
        elif kind == "dots":
            ax.add_patch(Rectangle((x, y - 0.08), 0.3, 0.16, fill=False, ec=T["ink3"], hatch="....", lw=0.6))
        else:
            ax.plot([x + 0.15], [y], marker="D", ms=6.5, mfc=T["ink"], mec=T["bg"], ls="none")
        ax.text(x + 0.4, y, lab, fontproperties=FP("text", 500, fs), color=T["ink"], va="center")
        x += 0.4 + w + 0.22


def credit_line(fig, theme, W, H, m, y_bottom, fs=10.5, text="Data: adsb.lol (ODbL-1.0), 25 to 30 Dec 2026. Map: Natural Earth."):
    T = THEMES[theme]
    fit_text(fig, m / W, 1 - y_bottom / H, text, lambda z: FP("text", 500, z),
             W - 2 * m, 9.5, fs, color=T["ink2"], va="bottom")


def stat_items():
    tot = STATS["totals"]
    reg = STATS["regions"]
    return [(f"{tot['legs_with_gap_share'] * 100:.0f}%", f"of {tot['legs']:,} flights", "hold a track gap"),
            (f"{reg['Europe']['share_cells_with_any_position'] * 100:.0f}% / {reg['Africa']['share_cells_with_any_position'] * 100:.0f}%",
             "of cells heard, Europe", "against Africa"),
            (f"{len(RNG['receiver_areas'])}", "estimated receiver areas,",
             f"range {RB_H['p50_km']:.0f} km, 95%: {RB_H['p95_km']:.0f}")]


RB_H = RNG["range_by_band"]["H"]


def render_world_crop(theme, W, H, dpi=200):
    """Shared layout of the LinkedIn images (1200x1200 and 1080x1350): logo, two-line title, world map, three numbers, legend, credit."""
    T = THEMES[theme]
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    m = 0.3 if W >= 6 else 0.27
    extra = H - 6.0
    crop_scaffold(fig, theme, W, H, dpi, "Where AirLaneLog\ncannot hear aircraft", m, 0.78)
    crs = world_crs()
    ext = world_extent(crs)
    w_in = W - 2 * m
    h_in = w_in * (ext[3] - ext[2]) / (ext[1] - ext[0])
    y_map = 1.72 + extra * 0.35
    ax = fig.add_axes([m / W, 1 - (y_map + h_in) / H, w_in / W, h_in / H], projection=crs)
    base_map(ax, theme, crs, ext, int(w_in * dpi), int(h_in * dpi), lw=0.9)
    draw_shadows(ax, theme, lw=1.0)
    draw_receivers(ax, theme, crs, ext, rings=None, ms=2.8, lw=0.8)
    texts, marks = label_shadows(ax, theme, crs, [0, 1, 2, 6], fs=11, chip_size=3.5, offsets=LABEL_OFFSETS.get("crop_world", {}), names=CROP_NAMES, chips=False)
    set_view(ax, ext)
    check_labels(fig, ax, crs, texts, marks, f"world crop {W}x{H} {theme}")
    y_num = y_map + h_in + 0.3 + extra * 0.4
    big_numbers(fig, theme, W, H, m, y_num, stat_items(), 25, 11)
    y_leg = y_num + 1.1 + extra * 0.35
    legend_row(fig, theme, W, H, m, y_leg, 11)
    credit_line(fig, theme, W, H, m, H - 0.17)
    return fig


def source_items():
    w = SRC["allowlist_window_25_29_dec"]
    reach = 1 - SRC["shadows_total"]["bridged_km_beyond_any_land_receiver"]
    reg = STATS["regions"]
    return [(f"{reg['Europe']['share_cells_with_any_position'] * 100:.0f}% / {reg['Africa']['share_cells_with_any_position'] * 100:.0f}%", "of cells heard, Europe", "against Africa"),
            (f"{reach * 100:.0f}%", "of shadow track km is", "within reach of land"),
            (f"{w['kept_share'] * 100:.0f}%", "of the day's aircraft", "are in this view")]


def render_source_crop(theme, W=6.0, H=6.0, dpi=200):
    """1200x1200 (and 1080x1350) on the source: the same shared layout, about the adsb.lol network, with the land-reach layer."""
    T = THEMES[theme]
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    m = 0.3 if W >= 6 else 0.27
    extra = H - 6.0
    crop_scaffold(fig, theme, W, H, dpi, "Where adsb.lol\ncannot hear aircraft", m, 0.78)
    crs = world_crs()
    ext = world_extent(crs)
    w_in = W - 2 * m
    h_in = w_in * (ext[3] - ext[2]) / (ext[1] - ext[0])
    y_map = 1.72 + extra * 0.35
    ax = fig.add_axes([m / W, 1 - (y_map + h_in) / H, w_in / W, h_in / H], projection=crs)
    base_map(ax, theme, crs, ext, int(w_in * dpi), int(h_in * dpi), lw=0.9, reach=True)
    draw_shadows(ax, theme, lw=1.0)
    draw_receivers(ax, theme, crs, ext, rings=None, ms=2.8, lw=0.8)
    texts, marks = label_shadows(ax, theme, crs, [0, 1, 2, 6], fs=11, chip_size=3.5, offsets=LABEL_OFFSETS.get("crop_world", {}), names=CROP_NAMES, chips=False)
    set_view(ax, ext)
    check_labels(fig, ax, crs, texts, marks, f"source crop {W}x{H} {theme}")
    y_num = y_map + h_in + 0.3 + extra * 0.4
    big_numbers(fig, theme, W, H, m, y_num, source_items(), 25, 11, fr=(0.33, 0.33, 0.34))
    y_leg = y_num + 1.1 + extra * 0.35
    legend_row(fig, theme, W, H, m, y_leg, 11, items=(("hatch", "Shadow (seen, not heard)"), ("dots", "Beyond land"), ("marker", "Est. receiver area")))
    credit_line(fig, theme, W, H, m, H - 0.17, text="Data: adsb.lol (ODbL-1.0), 25 to 30 Dec 2026, commercial flights. Map: Natural Earth.")
    return fig


class use_archive:
    """Swap the module-level view (positions, ranges, receiver areas) for the whole-archive one while a figure is built."""

    names = ("PH", "PL", "VMAX", "RNG", "P95", "P50", "OUTLINE")

    def __enter__(self):
        g = globals()
        self.old = {k: g[k] for k in self.names}
        arc = np.load(WORK / "archive_arrays.npz")
        g["PH"], g["PL"] = arc["PH"], arc["PL"] + arc["PG"] * 0
        g["VMAX"] = float(np.quantile(g["PH"][g["PH"] > 0], 0.995))
        g["RNG"] = json.loads((WORK / "receiver_areas_archive.json").read_text())
        g["P95"], g["P50"] = g["RNG"]["range_by_band"]["H"]["p95_km"], g["RNG"]["range_by_band"]["H"]["p50_km"]
        g["OUTLINE"] = (arc["KL"] + arc["KM"] + arc["KH"]) > 0
        g["UNF"] = json.loads((HERE / "source_unfiltered_stats.json").read_text())
        return self

    def __exit__(self, *exc):
        globals().update(self.old)


OUTLINE = None
UNF = None


def render_archive_master(theme, dpi=300):
    with use_archive():
        return _render_archive_master(theme, dpi)


def _render_archive_master(theme, dpi):
    T = THEMES[theme]
    W, H = 16.0, 16.5
    MT = 2.1
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    u = UNF["totals"]
    lf = UNF["low_level_footprint"]
    n_areas = len(RNG["receiver_areas"])
    f = lambda xin, yin_top, win, hin: [xin / W, 1 - (yin_top + hin) / H, win / W, hin / H]
    put_logo_left(fig, theme, 0.5, 0.3, 0.55, dpi)
    fig.text(0.5 / W, 1 - 1.08 / H, "Whole adsb.lol archive, 29 December 2026", fontproperties=FP("display", 700, 28), color=T["ink"], va="top")
    sub_txt = (f"every trace of the day, nothing filtered   ·   {u['positions_all'] / 1e6:.1f} million positions from 61,722 aircraft   ·   equal-area grid, 55 km cells   ·   "
               f"{n_areas} estimated receiver areas   ·   {N_SH} shadow areas of commercial flights, numbered")
    fig.text(0.5 / W, 1 - 1.66 / H, "\n".join(wrap_to_width(fig, sub_txt, FP("text", 400, 13), W - 1.0)), fontproperties=FP("text", 400, 13), color=T["ink2"], va="top")
    crs = world_crs()
    ext = world_extent(crs)
    map_w = 15.0
    map_h = map_w * (ext[3] - ext[2]) / (ext[1] - ext[0])
    ax = fig.add_axes(f(0.5, MT, map_w, map_h), projection=crs)
    base_map(ax, theme, crs, ext, int(map_w * dpi), int(map_h * dpi), lw=1.0, reach=True, outline=OUTLINE)
    draw_shadows(ax, theme, lw=1.0)
    draw_receivers(ax, theme, crs, ext, rings="p95", ms=3.2, lw=1.0)
    panels = [("Europe and the Mediterranean", laea(22, 46), (-2950e3, 2950e3, -2190e3, 2190e3)),
              ("East and South-East Asia", laea(112, 30), (-3300e3, 3300e3, -2440e3, 2440e3))]
    for _, c, e in panels:
        box_outline(ax, theme, crs, c, e, lw=0.7)
    texts, marks = label_shadows(ax, theme, crs, range(N_SH), fs=10.5, chip_size=9, offsets=LABEL_OFFSETS.get("world_archive", {}))
    check_labels(fig, ax, crs, texts, marks, f"archive master {theme}")
    scale_bar(ax, theme, crs, ext, 2000, x_frac=0.03, y_frac=0.05, fs=10)
    set_view(ax, ext)
    y_top = MT + map_h + 0.35
    w_in = 5.2
    for n, (name, c, e) in enumerate(panels):
        h_in = w_in * (e[3] - e[2]) / (e[1] - e[0])
        x_in = 0.5 + n * (w_in + 0.3)
        fig.text(x_in / W, 1 - y_top / H, name, fontproperties=FP("display", 700, 14), color=T["ink"], va="top")
        a2 = fig.add_axes(f(x_in, y_top + 0.42, w_in, h_in), projection=c)
        base_map(a2, theme, c, e, int(w_in * dpi), int(h_in * dpi), low_outline=True, lw=1.3, outline=OUTLINE)
        draw_shadows(a2, theme, lw=1.3)
        draw_receivers(a2, theme, c, e, rings=None, examples=6, ms=4.8, lw=1.4)
        label_shadows(a2, theme, c, range(N_SH), fs=9.5, chip_size=8.5, with_text=False)
        scale_bar(a2, theme, c, e, 500, x_frac=0.04, y_frac=0.06, fs=10)
        set_view(a2, e)
    range_panel(fig, theme, f(2.05, MT + 4.25, 3.0, 1.5), fs=10)
    x_leg = 0.5 + 2 * (w_in + 0.3)
    legend_panel(fig, theme, f(x_leg, y_top + 0.42, W - 0.5 - x_leg, 4.55), fs=10.5)
    r = UNF["regions"]
    air_w = sum(v["cells_heard_airborne"]["whole_archive"] for v in r.values())
    air_k = sum(v["cells_heard_airborne"]["commercial_same_day"] for v in r.values())
    kept_share = u["positions_kept"] / u["positions_all"]
    lines = [
        (f"This map is the whole archive of 29 December 2026: all 61,722 traces, {u['positions_all'] / 1e6:.1f} million positions, no filter. Commercial flights, the view of the earlier map, are "
         f"29% of the aircraft and {kept_share * 100:.0f}% of the positions; the grey line is the edge of the area they hear. The whole archive hears {air_w:,} cells in the air against {air_k:,} "
         f"({(air_w / air_k - 1) * 100:.0f}% more) and {lf['cells_low_or_surface']['whole_archive']:,} cells at low level or on the ground against {lf['cells_low_or_surface']['commercial_same_day']:,} "
         f"({lf['cells_low_or_surface']['whole_archive'] / lf['cells_low_or_surface']['commercial_same_day']:.1f} times). None of the twelve shadows disappears."),
        ("Measured: the received positions of the day and the ranges. Estimated: the receiver areas (a 55 km cell with at least 100 ADS-B surface positions from 5 or more aircraft on this one day). "
        "Shadows: the areas of the commercial view (at least 4,000 km of bridged gap in a cell, 25 to 29 December), drawn for comparison."),
        "Military, privacy-flagged and private aircraft count towards the footprint like any other aircraft; none is listed or looked up. The day was streamed and counted; no raw data was stored.",
        ("Positions: adsb.lol archive of 29 December 2026 (ODbL-1.0), counted by AirLaneLog.  Basemap: Natural Earth (public domain).  Projections: Robinson (world), Lambert azimuthal equal-area (insets).  "
        "Produced by script docs/coverage/2027-01/."),
    ]
    y_f = y_top + 0.42 + 4.6 + 0.25
    footer_text(fig, theme, 0.5 / W, 1 - y_f / H, lines, 9.6, W - 1.0)
    return fig


def render_archive_crop(theme, W=6.0, H=6.0, dpi=200):
    with use_archive():
        return _render_archive_crop(theme, W, H, dpi)


def _render_archive_crop(theme, W, H, dpi):
    T = THEMES[theme]
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    m = 0.3
    crop_scaffold(fig, theme, W, H, dpi, "Where adsb.lol\ncannot hear aircraft", m, 0.78)
    crs = world_crs()
    ext = world_extent(crs)
    w_in = W - 2 * m
    h_in = w_in * (ext[3] - ext[2]) / (ext[1] - ext[0])
    y_map = 1.72
    ax = fig.add_axes([m / W, 1 - (y_map + h_in) / H, w_in / W, h_in / H], projection=crs)
    base_map(ax, theme, crs, ext, int(w_in * dpi), int(h_in * dpi), lw=0.9, outline=OUTLINE)
    draw_shadows(ax, theme, lw=1.0)
    draw_receivers(ax, theme, crs, ext, rings=None, ms=2.8, lw=0.8)
    texts, marks = label_shadows(ax, theme, crs, [0, 1, 2, 6], fs=11, chip_size=3.5, offsets=LABEL_OFFSETS.get("crop_world", {}), names=CROP_NAMES, chips=False)
    set_view(ax, ext)
    check_labels(fig, ax, crs, texts, marks, f"archive crop {theme}")
    r = UNF["regions"]
    lf = UNF["low_level_footprint"]["cells_low_or_surface"]
    items = [(f"{r['Europe']['share_of_evidence_cells_heard']['whole_archive'] * 100:.0f}% / {r['Africa']['share_of_evidence_cells_heard']['whole_archive'] * 100:.0f}%",
              "of cells heard, Europe", "against Africa"),
             (f"{lf['whole_archive'] / lf['commercial_same_day']:.1f}x", "more cells heard at low", "level than by airliners"),
             ("0 of 12", "shadows disappear when", "every aircraft counts")]
    y_num = y_map + h_in + 0.3
    big_numbers(fig, theme, W, H, m, y_num, items, 25, 11, fr=(0.33, 0.33, 0.34))
    legend_row(fig, theme, W, H, m, y_num + 1.1, 11, items=(("hatch", "Shadow (seen, not heard)"), ("line", "Airliner edge"), ("marker", "Est. receiver area")))
    credit_line(fig, theme, W, H, m, H - 0.17, text="Data: adsb.lol (ODbL-1.0), whole archive of 29 Dec 2026. Map: Natural Earth.")
    return fig


def render_asia(theme, dpi=200):
    """1200 x 1200 second image: Asia zoom, same header, numbers and credit style."""
    T = THEMES[theme]
    W = H = 6.0
    m = 0.3
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor=T["bg"])
    crop_scaffold(fig, theme, W, H, dpi, "Where AirLaneLog\ncannot hear: Asia", m, 0.78)
    c = laea(92, 28)
    e = (-4900e3, 4900e3, -2700e3, 2700e3)
    w_in = W - 2 * m
    h_in = w_in * (e[3] - e[2]) / (e[1] - e[0])
    y_map = 1.6
    ax = fig.add_axes([m / W, 1 - (y_map + h_in) / H, w_in / W, h_in / H], projection=c)
    base_map(ax, theme, c, e, int(w_in * dpi), int(h_in * dpi), lw=1.4)
    draw_shadows(ax, theme, lw=1.4)
    draw_receivers(ax, theme, c, e, rings=None, ms=4.0, lw=1.4)
    set_view(ax, e)
    texts, marks = label_shadows(ax, theme, c, [1, 2, 7], fs=11, chip_size=4, offsets=LABEL_OFFSETS.get("asia", {}), names={2: "Central-eastern China", 3: "Arabian Sea", 4: "South China Sea", 8: "Bay of Bengal"}, chips=False)
    check_labels(fig, ax, c, texts, marks, f"asia {theme}")
    ea = STATS["regions"]["East Asia"]
    y0 = y_map + h_in + 0.2
    lines = [f"Only {ea['share_cells_with_any_position'] * 100:.0f}% of East Asian cells with traffic evidence are heard.",
             f"{ea['legs_with_gap_share'] * 100:.0f}% of flights leaving East Asia hold a gap in their track."]
    for k, ln in enumerate(lines):
        fit_text(fig, m / W, 1 - (y0 + k * 0.27) / H, ln, lambda z: FP("text", 700, z), W - 2 * m, 10.5, 12.5, color=T["ink"], va="top")
    legend_row(fig, theme, W, H, m, y0 + 0.62, 11)
    credit_line(fig, theme, W, H, m, H - 0.17)
    return fig


def check_margins(fig, name, margin_in, tol=0.03):
    """No text may leave the canvas or cross the margin (same margin on the left and right)."""
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    W, H = fig.get_size_inches()
    bad = []
    for t in fig.findobj(matplotlib.text.Text):
        if not t.get_visible() or not t.get_text().strip():
            continue
        bb = matplotlib.text.Text.get_window_extent(t, rend)
        x0, x1, y0, y1 = bb.x0 / fig.dpi, bb.x1 / fig.dpi, bb.y0 / fig.dpi, bb.y1 / fig.dpi
        if x0 < margin_in - tol or x1 > W - margin_in + tol or y0 < margin_in * 0.4 - tol or y1 > H - tol:
            bad.append(f"'{t.get_text()[:40]}' x {x0:.2f}-{x1:.2f} of {W:.2f}, y {y0:.2f}-{y1:.2f}")
    print(f"margin check {name}: " + ("clean" if not bad else "; ".join(bad)), flush=True)
    return bad


def save(fig, stem, dpi, svg=False, margin=0.3):
    if check_margins(fig, stem, margin):
        raise SystemExit(f"text outside margins in {stem}")
    fig.savefig(OUT / f"{stem}.png", dpi=dpi, facecolor=fig.get_facecolor())
    if svg:
        fig.savefig(OUT / f"{stem}.pdf", facecolor=fig.get_facecolor())
    plt.close(fig)
    im = Image.open(OUT / f"{stem}.png").convert("L")
    im.save(WORK / f"{stem}_grey.png")
    print("wrote", stem, Image.open(OUT / f"{stem}.png").size, flush=True)


if __name__ == "__main__":
    themes = ["light", "dark"] if len(sys.argv) < 2 or sys.argv[1] == "both" else [sys.argv[1]]
    kinds = ["master", "square", "portrait", "asia", "source", "archive"] if len(sys.argv) < 3 or sys.argv[2] == "all" else [sys.argv[2]]
    for th in themes:
        if "master" in kinds:
            save(render_master(th), f"airlanelog_coverage_master_{th}", 300, svg=True, margin=0.5)
        if "square" in kinds:
            save(render_world_crop(th, 6.0, 6.0), f"airlanelog_coverage_1200x1200_{th}", 200)
        if "portrait" in kinds:
            save(render_world_crop(th, 5.4, 6.75), f"airlanelog_coverage_1080x1350_{th}", 200, margin=0.27)
        if "archive" in kinds:
            save(render_archive_master(th), f"airlanelog_archive_master_{th}", 300, svg=True, margin=0.5)
            save(render_archive_crop(th), f"airlanelog_archive_1200x1200_{th}", 200)
        if "source" in kinds:
            save(render_source_crop(th), f"airlanelog_coverage_1200x1200_source_{th}", 200)
        if "asia" in kinds:
            save(render_asia(th), f"airlanelog_coverage_1200x1200_asia_{th}", 200)
