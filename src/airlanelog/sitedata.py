"""Static data for the public site (R4a): the route comparison, from the published releases and the route window, nothing else.

Never Bronze, Silver, positions or identifiers, and no row of a single flight. The site reads ``site/public/data/`` and nothing else:

* ``index.json``      the days, the window they form, the files and their sizes;
* ``meta.json``       the method block: kinds of filled-in values with their share, the rules, the fuel model checks, the credits;
* ``search.json``     the airports and the directed routes of the window (for the search box);
* ``routes/<KEY>.json``  one file per route, both directions: the route, its aircraft types, its operators, each with spread, uncertainty and fill shares;
* ``types/<CODE>.json``, ``operators/<ICAO>.json`` and the two indexes: per distance band, only from cells that pass the display rule;
* ``days/<day>.json`` the day totals and the gate of each region.

A cell is in the data only when it passes display rule A (10 flights on 3 days by 2 aircraft, ``seeds/route_window.toml``) and the window mart says so;
every aggregate over cells (types, operators) is built from the legs of shown cells only, and has to pass the rule itself. Each day is taken from the one
release record nothing supersedes, never from the newest file. Every file is checked against the release record and the window manifest first, and a key
that looks like an identifier stops the export.
"""

from __future__ import annotations

import csv
import json
import math
import tomllib
from importlib.resources import files
from pathlib import Path

from . import disclosure, routewindow
from .db import connect as connect_db
from .errors import SafeError
from .releasefiles import FORBIDDEN_KEY, forbidden_keys, sha256_file, verify_release  # noqa: F401  (re-exported for the tests)

SCHEMA = 2
BANDS = ("short", "medium", "long")
# Regions of the filter on the type and airline pages: the continent of both airports (OurAirports), or "intercontinental" when they differ.
CONTINENTS = {"EU": "europe", "NA": "north_america", "SA": "south_america", "AS": "asia", "AF": "africa", "OC": "oceania", "AN": "antarctica"}
INTERCONTINENTAL = "intercontinental"
REGION_ORDER = ("europe", "north_america", "oceania", "asia", "south_america", "africa", "antarctica", INTERCONTINENTAL)
REGION_LABELS = {"europe": "Europe", "north_america": "North America", "oceania": "Oceania", "asia": "Asia", "south_america": "South America", "africa": "Africa",
                 "antarctica": "Antarctica", INTERCONTINENTAL: "Intercontinental"}


def region_of(a: dict | None, b: dict | None) -> str:
    """The region of a route: the continent of its two airports when it is the same, intercontinental when the two differ, unknown without both."""
    ca, cb = CONTINENTS.get((a or {}).get("continent", "")), CONTINENTS.get((b or {}).get("continent", ""))
    if not ca or not cb:
        return "unknown"
    return ca if ca == cb else INTERCONTINENTAL


def _band_stats(db, col: str, code: str, band: str, region: str | None = None, outside: list[str] | None = None):
    """Counts and figures of the comparable legs of one type or airline in one distance band, for one region, or for the legs outside a list of regions."""
    where, params = f"{col} = ? AND band = ?", [code, band]
    if region is not None:
        where, params = where + " AND region = ?", params + [region]
    elif outside is not None:
        where, params = where + (" AND region NOT IN (SELECT unnest(?::VARCHAR[]))" if outside else ""), params + ([outside] if outside else [])
    return db.execute(
        f"""SELECT count(*) FILTER (WHERE comp), count(DISTINCT dep_date) FILTER (WHERE comp), count(DISTINCT aircraft_sk) FILTER (WHERE comp),
                   count(DISTINCT route_key) FILTER (WHERE comp), median(intensity_g_per_pkm_modelled) FILTER (WHERE comp),
                   quantile_cont(intensity_g_per_pkm_modelled, 0.25) FILTER (WHERE comp), quantile_cont(intensity_g_per_pkm_modelled, 0.75) FILTER (WHERE comp),
                   median(wtw_no_rf_kg) FILTER (WHERE comp), median(fuel_rel_uncertainty_pct) FILTER (WHERE comp), count(*), 100.0 * count(*) FILTER (WHERE fuel_track_coverage <> 'FULL_LEG') / nullif(count(*), 0),
                   median(ocean_gap_share_pct) FILTER (WHERE comp)
            FROM sel WHERE {where}""",
        params,
    ).fetchone()


def _passes(r, rules: dict) -> bool:
    return bool(r[9]) and r[0] >= rules["min_flights"] and r[1] >= rules["min_days"] and r[2] >= rules["min_aircraft"]


def _band_cell(r, ocean: bool) -> dict:
    cell = {"flights": r[0], "days": r[1], "aircraft": r[2], "routes": r[3], "g_per_pkm": {"median": _num(r[4]), "p25": _num(r[5]), "p75": _num(r[6])},
            "co2e_per_flight_kg": _num(r[7]), "method_band_pct": _num(r[8]), "pct_partial_legs": _num(r[10])}
    if ocean and r[11] is not None:
        cell["ocean_gap_share_pct"] = _num(r[11])
    return cell


def region_cells(db, col: str, code: str, band: str, rules: dict) -> dict[str, dict]:
    """The cells of one type or airline and distance band per region, each passing display rule A itself.

    Differencing guard: the global cell of the band is shown, so a region cell that is held back would be its flights minus the shown regions. The legs
    outside the shown regions (held-back regions, regions without a filter entry, unknown airports) therefore have to pass rule A themselves, or be
    empty. If they do not, the smallest shown region goes into that remainder until they do (or no region is shown): the same complementary suppression
    as in the route window.
    """
    present = [r for (r,) in db.execute(f"SELECT DISTINCT region FROM sel WHERE {col} = ? AND band = ? AND comp", [code, band]).fetchall()]
    shown: dict[str, tuple] = {}
    for region in present:
        r = _band_stats(db, col, code, band, region=region)
        if _passes(r, rules):
            shown[region] = r
    while shown:
        rest = _band_stats(db, col, code, band, outside=list(shown))
        if rest[0] == 0 or _passes(rest, rules):
            break
        shown.pop(min(shown, key=lambda k: (shown[k][0], k)))
    return {k: _band_cell(v, k == INTERCONTINENTAL) for k, v in shown.items()}


def _write(path: Path, value) -> int:
    bad = forbidden_keys(value)
    if bad:
        raise SafeError(f"the site data would carry identifier-like fields: {', '.join(bad[:5])}")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    return len(text.encode())


def _num(value, digits=1):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return round(float(value), digits)


# --- reference names -------------------------------------------------------------------------------------------------------------------------


def airport_table(airports_csv: Path | None, wanted: set[str]) -> dict[str, dict]:
    """Name, city, codes and position of the airports used, from the OurAirports snapshot (public domain)."""
    if not airports_csv or not Path(airports_csv).is_file():
        return {}
    out = {}
    with open(airports_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            code = row.get("icao_code") or row.get("ident")
            if code in wanted and code not in out:
                out[code] = {
                    "icao": code, "iata": row.get("iata_code") or None, "name": row["name"], "city": row.get("municipality") or None,
                    "country": row["iso_country"], "continent": row["continent"],
                    "lat": float(row["latitude_deg"]), "lon": float(row["longitude_deg"]),
                }
    return out


def airline_names(airlines_dat: Path | None, wanted: set[str]) -> dict[str, str]:
    """Names of the airlines by ICAO designator, from OpenFlights airlines.dat (ODbL-1.0)."""
    if not airlines_dat or not Path(airlines_dat).is_file():
        return {}
    out = {}
    with open(airlines_dat, newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) > 4 and row[4] in wanted and row[4] not in out and row[1] not in ("", "\\N"):
                out[row[4]] = row[1]
    return out


def type_names() -> dict[str, str]:
    data = tomllib.loads(files("airlanelog").joinpath("seeds", "types.toml").read_text())
    return {a["code"]: a["name"] for a in data["aircraft"]}


def distance_km(a: dict, b: dict) -> float:
    la1, lo1, la2, lo2 = (math.radians(x) for x in (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742.0 * math.asin(math.sqrt(h))


def band_of(km: float | None, limits: list[float]) -> str | None:
    if km is None:
        return None
    return BANDS[0] if km < limits[0] else BANDS[1] if km < limits[1] else BANDS[2]


# --- the window and the legs behind it ---------------------------------------------------------------------------------------------------------


def find_window(root: Path, end: str | None, days: int | None) -> Path:
    """The one window the site shows. Several lengths for one end day are refused: two overlapping windows can be differenced to a suppressed cell."""
    base = root / "gold" / routewindow.MART
    windows = sorted(base.glob("end=*/window=*/manifest.json")) if base.is_dir() else []
    if end:
        windows = [w for w in windows if w.parent.parent.name == f"end={end}"]
    if days:
        windows = [w for w in windows if w.parent.name == f"window={days}"]
    if not windows:
        raise SafeError("no route window found: run `airlanelog route-window` first")
    last = max(w.parent.parent.name for w in windows)
    windows = [w for w in windows if w.parent.parent.name == last]
    if len(windows) > 1:
        raise SafeError(f"the end day {last.removeprefix('end=')} has windows of several lengths ({', '.join(w.parent.name for w in windows)}): name one with --days, the site shows one")
    return windows[0]


def _updated_at(root: Path, runs: list[dict]) -> str | None:
    """When the newest day of the window was published: the time of the publish step of the run record, none when the record is gone."""
    times = []
    for entry in runs:
        try:
            manifest = json.loads((root / "runs" / entry["run_id"] / "pipeline_manifest.json").read_text())
            times.append(str(manifest["steps"]["publish"]["at"]))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return max(times) if times else None


def load_window(root: Path, manifest_path: Path) -> tuple[dict, Path, list[dict], dict[str, dict]]:
    """The manifest, the verified window file, and for every day the release (from the record, not the file time) with its verified Gold files."""
    manifest = json.loads(manifest_path.read_text())
    parquet = manifest_path.parent / manifest["file"]
    if sha256_file(parquet) != manifest["file_sha256"]:
        raise SafeError("the window file does not match its manifest")
    problems = routewindow.verify_window(parquet, manifest)
    if problems:
        raise SafeError("the window fails its own check: " + "; ".join(problems))
    releases, marts = [], {}
    for entry in manifest["runs"]:
        release = routewindow.current_run(root, entry["day"])
        if release["run_id"] != entry["run_id"]:
            raise SafeError(f"the window used run {entry['run_id'][:8]} for {entry['day']}, but the current run of that day is {release['run_id'][:8]}: build the window again")
        paths = verify_release(root, release)
        if sha256_file(paths[routewindow.LEG_MART]) != entry["leg_mart_sha256"]:
            raise SafeError(f"the leg mart of {entry['day']} is not the one the window was built from")
        releases.append(release)
        marts[entry["day"]] = paths
    return manifest, parquet, releases, marts


def _leg_table(db, marts: dict[str, dict]) -> None:
    """One row per published leg of the window, with the load layer, seat basis and ocean gap share from the flags mart, no identifier column."""
    leg_files = [str(p[routewindow.LEG_MART]) for p in marts.values()]
    flag_files = [str(p["mart_leg_flags_current"]) for p in marts.values()]
    db.execute("CREATE TEMP TABLE leg_mart AS SELECT * FROM read_parquet(?)", [leg_files])
    db.execute("CREATE TEMP TABLE flags AS SELECT leg_key, load_grain, seat_basis, ocean_gap_share_pct FROM read_parquet(?)", [flag_files])
    db.execute(
        """CREATE TEMP TABLE legs AS
           SELECT m.*, f.load_grain, f.seat_basis, f.ocean_gap_share_pct,
                  (m.comparable AND m.fuel_track_coverage = 'FULL_LEG') AS comp
           FROM leg_mart m LEFT JOIN flags f USING (leg_key)
           WHERE m.origin_icao IS NOT NULL AND m.dest_icao IS NOT NULL"""
    )


def _shares(db, keys: str, where: str, column: str) -> dict:
    """Share in percent of each value of ``column`` among the legs of a cell, for the cells in ``shown``."""
    out: dict = {}
    for row in db.execute(
        f"""SELECT {keys}, {column}, 100.0 * count(*) / sum(count(*)) OVER (PARTITION BY {keys}) FROM legs l
            WHERE {column} IS NOT NULL AND EXISTS (SELECT 1 FROM shown s WHERE {where}) GROUP BY {keys}, {column}"""
    ).fetchall():
        out.setdefault(tuple(row[:-2]), {})[row[-2]] = round(row[-1], 1)
    return out


# --- cells -----------------------------------------------------------------------------------------------------------------------------------


def _cell(row: dict, kinds: list[str], extra: dict) -> dict:
    fills = {k: round(row[f"pct_fill_{k.lower()}"], 1) for k in kinds if (row.get(f"pct_fill_{k.lower()}") or 0) > 0}
    return {
        "flights": int(row["flights"]), "days": int(row["days"]), "aircraft": int(row["aircraft"]),
        "flights_compared": int(row["flights_compared"]), "compared": bool(row["comparison_shown"]),
        "co2e_per_flight_kg": {"median": _num(row["wtw_median_kg"]), "p25": _num(row["wtw_p25_kg"]), "p75": _num(row["wtw_p75_kg"])},
        "g_per_pkm": {"median": _num(row["g_per_pkm_median"]), "p25": _num(row["g_per_pkm_p25"]), "p75": _num(row["g_per_pkm_p75"])},
        "g_per_tkm": {"median": _num(row["g_per_tkm_median"]), "p25": _num(row["g_per_tkm_p25"]), "p75": _num(row["g_per_tkm_p75"])},
        "total_co2e_kg": _num(row["wtw_total_kg"], 0), "method_band_pct": _num(row["method_band_pct"]),
        "pct_partial_legs": _num(row["pct_partial_legs"]), "pct_not_comparable": _num(row["pct_not_comparable"]), "fills": fills, **extra,
    }


def _group(value, reference, threshold: float) -> tuple[str | None, float | None]:
    """Lower, about the same or higher than the reference (the route's median per passenger), in percent difference. Never a rank."""
    if value is None or not reference:
        return None, None
    diff = round(100.0 * (value - reference) / reference, 9)  # rounded so that exactly the threshold is the same on both sides (85 / 100 - 1 is not -0.15)
    return ("lower" if diff < -threshold else "higher" if diff > threshold else "same"), round(diff, 1)


def _type_reason(code: str, rules: dict, share_not_comparable: float | None, limit: float) -> str | None:
    """Why a type is listed apart, in words; None when it can be ranked."""
    from .fuel import fuel_rules

    rule = fuel_rules().get(code)
    if rule is not None and not rule["comparable"]:
        return rule["reason"]
    if share_not_comparable is not None and share_not_comparable > 100.0 - limit:
        return "Most of its flights are not comparable (a very large part of the flight was filled in over the ocean, or the fuel model could not be checked)."
    return None


# --- the export ------------------------------------------------------------------------------------------------------------------------------


def export_site_data(root: Path, out: Path, airports_csv: Path | None = None, airlines_dat: Path | None = None, end: str | None = None, days: int | None = None) -> dict:
    """Write the site data of the window under ``out`` and return the index."""
    root, out = Path(root), Path(out)
    manifest_path = find_window(root, end, days)
    manifest, parquet, releases, marts = load_window(root, manifest_path)
    rules = routewindow.rules()
    limits, threshold = rules["band_limits_km"], float(rules["group_threshold_pct"])
    min_share = float(rules["type_comparable_min_share_pct"])
    kinds = list(disclosure.CODES)

    db = connect_db(spill=Path(root) / "spill")
    _leg_table(db, marts)
    db.execute("CREATE TEMP TABLE cells AS SELECT * FROM read_parquet(?)", [str(parquet)])
    cur = db.execute("SELECT * FROM cells")
    names = [d[0] for d in cur.description]
    cells = [dict(zip(names, r, strict=True)) for r in cur.fetchall()]
    if not cells:
        left = manifest.get("missing_days", [])
        raise SafeError(
            f"the window of {manifest.get('start') or manifest['runs'][0]['day']} to {manifest['end']} has no cell that meets display rule A, so there is nothing to export "
            f"({len(manifest['runs'])} day(s) in it: {', '.join(r['day'] for r in manifest['runs'])}; "
            + (f"left out: {'; '.join(m['day'] + ' (' + m['reason'] + ')' for m in left[:3])}{' ...' if len(left) > 3 else ''}" if left else "no day left out")
            + "). The site keeps showing the previous window" + ("; fix the days that were left out first." if left else ".")
        )
    db.execute("CREATE TEMP TABLE shown AS SELECT level, origin_icao, dest_icao, doc8643_typecode, operator_icao FROM cells")
    layer = {
        "ROUTE": _shares(db, "l.origin_icao, l.dest_icao", "s.level = 'ROUTE' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao", "l.load_grain"),
        "ROUTE_TYPE": _shares(db, "l.origin_icao, l.dest_icao, l.doc8643_typecode", "s.level = 'ROUTE_TYPE' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao AND s.doc8643_typecode = l.doc8643_typecode", "l.load_grain"),
        "ROUTE_OPERATOR": _shares(db, "l.origin_icao, l.dest_icao, l.operator_icao", "s.level = 'ROUTE_OPERATOR' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao AND s.operator_icao = l.operator_icao", "l.load_grain"),
    }
    seats = {
        "ROUTE": _shares(db, "l.origin_icao, l.dest_icao", "s.level = 'ROUTE' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao", "l.seat_basis"),
        "ROUTE_TYPE": _shares(db, "l.origin_icao, l.dest_icao, l.doc8643_typecode", "s.level = 'ROUTE_TYPE' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao AND s.doc8643_typecode = l.doc8643_typecode", "l.seat_basis"),
        "ROUTE_OPERATOR": _shares(db, "l.origin_icao, l.dest_icao, l.operator_icao", "s.level = 'ROUTE_OPERATOR' AND s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao AND s.operator_icao = l.operator_icao", "l.seat_basis"),
    }
    gap = {
        (o, d): (_num(m), _num(p))
        for o, d, m, p in db.execute(
            """SELECT origin_icao, dest_icao, median(ocean_gap_share_pct), quantile_cont(ocean_gap_share_pct, 0.95) FROM legs
               WHERE ocean_gap_share_pct IS NOT NULL GROUP BY 1, 2"""
        ).fetchall()
    }

    used = {c["origin_icao"] for c in cells} | {c["dest_icao"] for c in cells}
    airports = airport_table(airports_csv, used)
    tnames = type_names()
    onames = airline_names(airlines_dat, {c["operator_icao"] for c in cells if c["operator_icao"]})
    sizes: dict[str, int] = {}

    # routes: one file per direction-free key, both directions inside
    by_route: dict[str, dict] = {}
    for c in cells:
        d = by_route.setdefault(c["route_key"], {})
        d.setdefault((c["origin_icao"], c["dest_icao"]), []).append(c)
    route_rows = []
    for key, directions in sorted(by_route.items()):
        a, b = key.split("-")
        dist = distance_km(airports[a], airports[b]) if a in airports and b in airports else None
        entry = {"schema": SCHEMA, "route_key": key, "distance_km": _num(dist, 0), "band": band_of(dist, limits),
                 "airports": {k: airports[k] for k in (a, b) if k in airports}, "directions": []}
        for (o, dd), rows in sorted(directions.items()):
            route = next((r for r in rows if r["level"] == "ROUTE"), None)
            if route is None:
                continue
            ref = route["g_per_pkm_median"] if route["comparison_shown"] else None
            ocean = gap.get((o, dd))
            rc = _cell(route, kinds, {"load_layers": layer["ROUTE"].get((o, dd), {}), "seat_basis": seats["ROUTE"].get((o, dd), {})})
            if ocean and ocean[0] is not None:
                rc["ocean_gap_share_pct"] = {"median": ocean[0], "p95": ocean[1]}
            row_types, row_ops = [], []
            for r in rows:
                if r["level"] == "ROUTE_TYPE":
                    code = r["doc8643_typecode"]
                    grp, diff = _group(r["g_per_pkm_median"] if r["comparison_shown"] else None, ref, threshold)
                    reason = _type_reason(code, rules, r["pct_not_comparable"], min_share)
                    row_types.append({"type": code, "name": tnames.get(code), **_cell(r, kinds, {"load_layers": layer["ROUTE_TYPE"].get((o, dd, code), {}), "seat_basis": seats["ROUTE_TYPE"].get((o, dd, code), {})}),
                                      "group": grp, "vs_route_pct": diff, "not_compared_reason": None if r["comparison_shown"] else (reason or "Fewer than 10 comparable, fully observed flights on 3 days by 2 aircraft.")})
                elif r["level"] == "ROUTE_OPERATOR":
                    code = r["operator_icao"]
                    grp, diff = _group(r["g_per_pkm_median"] if r["comparison_shown"] else None, ref, threshold)
                    row_ops.append({"operator": code, "name": onames.get(code), **_cell(r, kinds, {"load_layers": layer["ROUTE_OPERATOR"].get((o, dd, code), {}), "seat_basis": seats["ROUTE_OPERATOR"].get((o, dd, code), {})}),
                                    "group": grp, "vs_route_pct": diff, "not_compared_reason": None if r["comparison_shown"] else "Fewer than 10 comparable, fully observed flights on 3 days by 2 aircraft."})
            key_f = lambda x: (-x["flights"], x.get("type") or x.get("operator"))
            entry["directions"].append({"origin": o, "dest": dd, "route": rc, "types": sorted(row_types, key=key_f), "operators": sorted(row_ops, key=key_f)})
            route_rows.append({"key": key, "origin": o, "dest": dd, "flights": rc["flights"], "days": rc["days"], "compared": rc["compared"]})
        sizes[f"routes/{key}.json"] = _write(out / "routes" / f"{key}.json", entry)

    # the search index
    search = {
        "schema": SCHEMA,
        "airports": [{"icao": k, **{f: v[f] for f in ("iata", "name", "city", "country")}} for k, v in sorted(airports.items())],
        "routes": sorted(route_rows, key=lambda r: (-r["flights"], r["key"], r["origin"])),
    }
    sizes["search.json"] = _write(out / "search.json", search)

    # types and operators: only legs of shown cells, per distance band, each row has to pass the display rule itself
    dist_of = {k: distance_km(airports[k.split("-")[0]], airports[k.split("-")[1]]) for k in by_route if k.split("-")[0] in airports and k.split("-")[1] in airports}
    db.execute("CREATE TEMP TABLE dist(route_key VARCHAR, km DOUBLE)")
    if dist_of:
        db.executemany("INSERT INTO dist VALUES (?, ?)", list(dist_of.items()))
    db.execute("CREATE TEMP TABLE reg(route_key VARCHAR, region VARCHAR)")
    if by_route:
        db.executemany("INSERT INTO reg VALUES (?, ?)", [(k, region_of(airports.get(k.split("-")[0]), airports.get(k.split("-")[1]))) for k in by_route])
    region_counts: dict[str, dict[str, int]] = {}
    for level, col, folder, labels in (("ROUTE_TYPE", "doc8643_typecode", "types", tnames), ("ROUTE_OPERATOR", "operator_icao", "operators", onames)):
        join = f"s.origin_icao = l.origin_icao AND s.dest_icao = l.dest_icao AND s.{col} = l.{col}"
        db.execute(
            f"""CREATE OR REPLACE TEMP TABLE sel AS SELECT l.*, d.km, g.region,
                       CASE WHEN d.km IS NULL THEN NULL WHEN d.km < {limits[0]} THEN 'short' WHEN d.km < {limits[1]} THEN 'medium' ELSE 'long' END AS band
                FROM legs l JOIN dist d USING (route_key) JOIN reg g USING (route_key)
                WHERE EXISTS (SELECT 1 FROM shown s WHERE s.level = '{level}' AND {join})"""
        )
        rank_rows = []
        for (code,) in db.execute(f"SELECT DISTINCT {col} FROM sel WHERE {col} IS NOT NULL ORDER BY 1").fetchall():
            tot, notc = db.execute(f"SELECT count(*), 100.0 * count(*) FILTER (WHERE NOT comparable) / count(*) FROM sel WHERE {col} = ?", [code]).fetchone()
            bands = {}
            for band in BANDS:
                r = _band_stats(db, col, code, band)
                if _passes(r, rules):
                    bands[band] = _band_cell(r, False)
            reason = _type_reason(code, rules, notc, min_share) if level == "ROUTE_TYPE" else None
            if level == "ROUTE_OPERATOR" and notc is not None and notc > 100.0 - min_share:
                reason = "Most of its flights are not comparable."
            # per region: only a type or airline that is ranked at all, so that one listed apart stays unranked in every region
            regions: dict[str, dict] = {}
            if reason is None:
                for band in bands:
                    for region, cell in region_cells(db, col, code, band, rules).items():
                        regions.setdefault(region, {})[band] = cell
                for region in regions:
                    region_counts.setdefault(region, {}).setdefault(folder, 0)
                    region_counts[region][folder] += 1
            fills = {k: round(v, 1) for k, v in db.execute(
                f"SELECT k, 100.0 * count(*) / (SELECT count(*) FROM sel WHERE {col} = ?) FROM sel, unnest(fill_kinds) u(k) WHERE {col} = ? GROUP BY k", [code, code]).fetchall()}
            top = db.execute(
                f"""SELECT l.route_key, l.origin_icao, l.dest_icao, count(*) FILTER (WHERE comp) n, median(intensity_g_per_pkm_modelled) FILTER (WHERE comp) FROM sel l
                    WHERE {col} = ? GROUP BY ALL HAVING count(*) FILTER (WHERE comp) >= ? ORDER BY n DESC, 1, 2, 3 LIMIT 40""", [code, rules["min_flights"]]).fetchall()
            mix = []
            if level == "ROUTE_OPERATOR":
                # An airline by aircraft type across routes is a level of its own that the window does not suppress. Only the types whose legs here
                # meet display rule A themselves (flights, days and aircraft), and no count: a count per type would let the remainder (a type flown
                # by one aircraft, say) be computed back from the airline's total.
                mix = [{"type": t, "name": tnames.get(t)} for (t,) in db.execute(
                    """SELECT doc8643_typecode FROM sel WHERE operator_icao = ? AND doc8643_typecode IS NOT NULL GROUP BY 1
                       HAVING count(*) >= ? AND count(DISTINCT dep_date) >= ? AND count(DISTINCT aircraft_sk) >= ? ORDER BY count(*) DESC, 1 LIMIT 8""",
                    [code, rules["min_flights"], rules["min_days"], rules["min_aircraft"]]).fetchall()]
            body = {"schema": SCHEMA, "code": code, "name": labels.get(code), "flights": tot, "pct_not_comparable": _num(notc), "not_ranked_reason": reason,
                    "bands": bands, "regions": regions, "fills": fills, "routes": [{"route_key": k, "origin": o, "dest": d, "flights": n, "g_per_pkm_median": _num(m)} for k, o, d, n, m in top], "type_mix": mix}
            if level == "ROUTE_TYPE":
                body["body_class"] = db.execute("SELECT any_value(body_class) FROM sel WHERE doc8643_typecode = ?", [code]).fetchone()[0]
            sizes[f"{folder}/{code}.json"] = _write(out / folder / f"{code}.json", body)
            rank_rows.append({"code": code, "name": labels.get(code), "flights": tot, "not_ranked_reason": reason,
                              "bands": {b: {**v["g_per_pkm"], "method_band_pct": v["method_band_pct"], "flights": v["flights"], "days": v["days"], "aircraft": v["aircraft"]} for b, v in bands.items()},
                              "regions": {rg: {b: {**v["g_per_pkm"], "method_band_pct": v["method_band_pct"], "flights": v["flights"], "days": v["days"], "aircraft": v["aircraft"],
                                                   **({"ocean_gap_share_pct": v["ocean_gap_share_pct"]} if "ocean_gap_share_pct" in v else {})} for b, v in cells.items()} for rg, cells in regions.items()},
                              **({"body_class": body["body_class"]} if level == "ROUTE_TYPE" else {})})
        sizes[f"{folder}/index.json"] = _write(out / folder / "index.json", {"schema": SCHEMA, "rows": sorted(rank_rows, key=lambda r: (-r["flights"], r["code"]))})

    # days: the totals and the gate of every region, from the static files of the run of that day
    day_entries = []
    last_summary = None
    for release in releases:
        static = json.loads((root / release["static"]["dir"] / "summary.json").read_text())
        if static["run_id"] != release["run_id"]:
            raise SafeError(f"the static files of {release['day']} belong to another run than the release record")
        if not static.get("factors") or not all(f.get("is_factor_verified") is True for f in static["factors"]):
            raise SafeError(f"the factor set of {release['day']} is not verified: nothing of it goes on the site")
        block = static["disclosure"]
        kinds_day = {k["code"]: k["legs"] for k in block["kinds"]}
        regions = []
        for r in static["regions"]:
            legs_, limit = r["legs"], r["threshold_pct"]
            regions.append({"region": r["region"], "legs": legs_, "open": r["open"], "limit_pct": limit, "pct_observed": _num(r["pct_observed"]), "pct_with_inferred": _num(r["pct_with_inferred"]),
                            "legs_to_resolve_to_open": max(0, math.ceil(legs_ * (r["pct_with_inferred"] - limit) / 100 - 1e-9))})
        entry = {"schema": SCHEMA, "day": release["day"], "run_id": release["run_id"], "supersedes_run_id": release.get("supersedes_run_id"), "legs": static["totals"]["legs"],
                 "totals": {k: _num(static["totals"][k], 0) for k in ("wtw_full_leg_kg", "wtw_observed_segment_only_kg")} | {"legs_observed_segment_only": static["totals"]["legs_observed_segment_only"]},
                 "regions": sorted(regions, key=lambda r: r["region"]), "kinds": kinds_day, "ocean_gap": block.get("ocean_gap"), "withheld": block.get("withheld", {}).get("legs_withheld")}
        sizes[f"days/{release['day']}.json"] = _write(out / "days" / f"{release['day']}.json", entry)
        day_entries.append({"day": release["day"], "run_id": release["run_id"], "legs": static["totals"]["legs"]})
        last_summary = static

    # the method block
    block = last_summary["disclosure"]
    window_kinds = {
        k: v for k, v in db.execute(
            "SELECT k, round(100.0 * count(*) / (SELECT count(*) FROM legs), 1) FROM legs, unnest(fill_kinds) u(k) GROUP BY k").fetchall()
    }
    meta = {
        "schema": SCHEMA,
        "window": {"start": manifest.get("start") or manifest["runs"][0]["day"], "end": manifest["end"], "days": manifest["days"],
                   "included_days": [r["day"] for r in manifest["runs"]], "missing_days": manifest.get("missing_days", []), "updated_at": _updated_at(root, manifest["runs"]), "runs": [{"day": r["day"], "run_id": r["run_id"]} for r in manifest["runs"]], "method_sha256": manifest["method_sha256"],
                   "rules": manifest["rules"], "group_threshold_pct": threshold, "band_limits_km": limits, "cells_shown": manifest["cells_shown_by_level"],
                   "cells_suppressed": {lv: {"cells": s["cells"], "complementary": s.get("complementary", 0)} for lv, s in manifest["cells_suppressed"].items()},
                   "disclosure": manifest["disclosure"], "legs": int(db.execute("SELECT count(*) FROM legs").fetchone()[0])},
        "regions": [{"region": r, "label": REGION_LABELS[r], "types": region_counts[r].get("types", 0), "airlines": region_counts[r].get("operators", 0)}
                    for r in REGION_ORDER if r in region_counts],
        "kinds": [{"code": k["code"], "title": k["title"], "text": k["text"], "window_pct": window_kinds.get(k["code"], 0.0)} for k in block["kinds"]],
        "general": block["general"], "intensity_rules": block["intensity_rules"], "uncertainty": block["uncertainty"], "factor_verification": block["factor_verification"],
        "fuel_models": block.get("fuel_models"), "load_cell_rule": block.get("load_cell_rule"), "ocean_gap": block.get("ocean_gap"), "sources": block["sources"], "source_notes": block["source_notes"],
        "attribution": last_summary["attribution"], "factors": last_summary["factors"],
    }
    sizes["meta.json"] = _write(out / "meta.json", meta)
    index = {"schema": SCHEMA, "window": {"start": manifest.get("start") or manifest["runs"][0]["day"], "end": manifest["end"], "days": manifest["days"], "updated_at": _updated_at(root, manifest["runs"])}, "days": day_entries, "routes": len(by_route), "files": len(sizes) + 1, "bytes": sum(sizes.values())}
    _write(out / "index.json", index)
    return index
