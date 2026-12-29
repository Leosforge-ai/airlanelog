"""An independent check of exported site data against the Gold it came from (review of the route comparison site, 2026-12-25).

``python -m airlanelog.sitecheck DATA_DIR SITE_DATA_DIR`` reads every JSON file of the site data and the leg marts of the window's runs (chosen by the release
record chain, not by file time) and reports: identifier-like keys or values, any route, type or airline cell under display rule A, counts that differ from
Gold, a remainder of a route minus its shown type or airline cells that can be computed back without meeting the rule, and airline type mixes that do
not meet the rule or carry counts. It does not reuse the exporter's code paths, so it can catch the exporter's mistakes. Exit 1 when anything is found.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from . import routewindow
from .db import connect as connect_db

KEY = re.compile(r"icao24|regist|callsign|^flight$|flight_?(no|number)|^hex$|^tail|aircraft_sk|leg_key|ownop", re.IGNORECASE)
HEX = re.compile(r"^[0-9a-f]{6}$")
CALLSIGN = re.compile(r"^[A-Z]{3}[0-9]{1,4}[A-Z]{0,2}$")
REGISTRATION = re.compile(r"^(N[0-9]{1,5}[A-Z]{0,2}|[A-Z]-[A-Z]{4}|[A-Z]{2}-[A-Z]{3})$")
TYPE_CODES = {"CRJ2", "CRJ7", "CRJ9", "CRJX"}  # ICAO type designators that look like a callsign


def _walk(value, path: str, name: str, out: list[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            if KEY.search(str(k)):
                out.append(f"{name}: identifier key {path}/{k}")
            _walk(v, f"{path}/{k}", name, out)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _walk(v, f"{path}[{i}]", name, out)
    elif isinstance(value, str) and value not in TYPE_CODES and (HEX.match(value) or CALLSIGN.match(value) or REGISTRATION.match(value)):
        out.append(f"{name}: identifier-like value {path} = {value}")


def check(root: Path, site: Path) -> list[str]:
    root, site = Path(root), Path(site)
    rules = routewindow.rules()
    lim = (rules["min_flights"], rules["min_days"], rules["min_aircraft"])
    problems: list[str] = []
    for path in sorted(site.rglob("*.json")):
        _walk(json.loads(path.read_text()), "", str(path.relative_to(site)), problems)
    meta = json.loads((site / "meta.json").read_text())
    files = []
    for run in meta["window"]["runs"]:
        release = routewindow.current_run(root, run["day"])
        if release["run_id"] != run["run_id"]:
            problems.append(f"{run['day']}: the site used run {run['run_id'][:8]}, the current release is {release['run_id'][:8]}")
        files += [str(root / f["path"]) for f in release["files"] if f"/{routewindow.LEG_MART}/" in "/" + f["path"]]
    db = connect_db(spill=root / "spill")
    db.execute("CREATE TABLE legs AS SELECT * FROM read_parquet(?) WHERE origin_icao IS NOT NULL AND dest_icao IS NOT NULL", [files])

    def stats(where: str, params) -> tuple:
        return db.execute(f"SELECT count(*), count(DISTINCT dep_date), count(DISTINCT aircraft_sk) FROM legs WHERE {where}", list(params)).fetchone()

    def ok(s) -> bool:
        return s[0] >= lim[0] and s[1] >= lim[1] and s[2] >= lim[2]

    for path in sorted((site / "routes").glob("*.json")):
        route = json.loads(path.read_text())
        for d in route["directions"]:
            o, de, base = d["origin"], d["dest"], "origin_icao = ? AND dest_icao = ?"
            s = stats(base, (o, de))
            if (d["route"]["flights"], d["route"]["days"], d["route"]["aircraft"]) != s or not ok(s):
                problems.append(f"{path.name} {o}-{de}: route {s} against the file, or under the rule")
            for level, col, key in (("types", "doc8643_typecode", "type"), ("operators", "operator_icao", "operator")):
                for c in d[level]:
                    s = stats(f"{base} AND {col} = ?", (o, de, c[key]))
                    if (c["flights"], c["days"], c["aircraft"]) != s or not ok(s):
                        problems.append(f"{path.name} {o}-{de} {c[key]}: {s} against the file, or under the rule")
                rem = stats(f"{base} AND ({col} IS NULL OR NOT list_contains(?, {col}))", (o, de, [c[key] for c in d[level]]))
                if rem[0] and not ok(rem):
                    problems.append(f"{path.name} {o}-{de} {level}: the route minus its shown cells {rem} can be computed back")
    for path in sorted((site / "operators").glob("*.json")):
        if path.name == "index.json":
            continue
        body = json.loads(path.read_text())
        for t in body.get("type_mix", []):
            if set(t) - {"type", "name"}:
                problems.append(f"operators/{path.name}: the type mix carries {sorted(set(t) - {'type', 'name'})}")
            if not ok(stats("operator_icao = ? AND doc8643_typecode = ?", (body["code"], t["type"]))):
                problems.append(f"operators/{path.name}: type {t['type']} is under the rule on all its legs")
    # Regions of the type and airline pages: every region cell passes the rule, a type that is not ranked has none, and the flights of a band that
    # no shown region accounts for (the global cell minus the shown regions) are none or enough to pass the rule themselves.
    for folder in ("types", "operators"):
        for path in sorted((site / folder).glob("*.json")):
            body = json.loads(path.read_text())
            for row in body["rows"] if path.name == "index.json" else [body]:
                if row["not_ranked_reason"] and row["regions"]:
                    problems.append(f"{folder}/{path.name} {row.get('code')}: a type or airline that is not ranked has region cells")
                for band, g in row["bands"].items():
                    cells = [(rg, cs[band]) for rg, cs in row["regions"].items() if band in cs]
                    for rg, c in cells:
                        if not all(x >= y for x, y in zip((c["flights"], c["days"], c["aircraft"]), lim, strict=True)):
                            problems.append(f"{folder}/{path.name} {row.get('code')} {rg} {band}: a region cell under the rule")
                    left = g["flights"] - sum(c["flights"] for _, c in cells)
                    if cells and 0 < left < lim[0]:
                        problems.append(f"{folder}/{path.name} {row.get('code')} {band}: the global cell minus the shown regions leaves {left} flights, computable")
                for rg, cs in row["regions"].items():
                    for band in cs:
                        if band not in row["bands"]:
                            problems.append(f"{folder}/{path.name} {row.get('code')} {rg} {band}: a region cell without a global cell")
    problems += _check_regions_from_gold(db, site, rules, lim)
    return problems


def _check_regions_from_gold(db, site: Path, rules: dict, lim: tuple) -> list[str]:
    """Region cells of the type and airline pages recomputed from Gold, independently of the exporter.

    The legs are those of the shown route-by-type (or route-by-airline) cells of the route files; band and region come from the route file
    (its distance and the continents of its two airports). For every band with a global cell: each shown region cell must have the counts of
    Gold and pass the rule, and the comparable, fully observed legs outside the shown regions must be none or pass the rule (flights, days and
    aircraft), else a held-back region could be computed as the global cell minus the shown ones.
    """
    problems: list[str] = []
    limits = rules["band_limits_km"]
    cont = {"EU": "europe", "NA": "north_america", "SA": "south_america", "AS": "asia", "AF": "africa", "OC": "oceania", "AN": "antarctica"}
    db.execute("CREATE OR REPLACE TEMP TABLE shown_cells(origin VARCHAR, dest VARCHAR, col VARCHAR, code VARCHAR, band VARCHAR, region VARCHAR)")
    rows = []
    for path in sorted((site / "routes").glob("*.json")):
        r = json.loads(path.read_text())
        km = r.get("distance_km")
        band = None if km is None else "short" if km < limits[0] else "medium" if km < limits[1] else "long"
        a, b = (r["airports"].get(k, {}).get("continent") for k in r["route_key"].split("-"))
        region = "unknown" if not cont.get(a or "") or not cont.get(b or "") else cont[a] if a == b else "intercontinental"
        for d in r["directions"]:
            rows += [(d["origin"], d["dest"], "doc8643_typecode", c["type"], band, region) for c in d["types"]]
            rows += [(d["origin"], d["dest"], "operator_icao", c["operator"], band, region) for c in d["operators"]]
    if rows:
        db.executemany("INSERT INTO shown_cells VALUES (?, ?, ?, ?, ?, ?)", rows)
    for folder, col in (("types", "doc8643_typecode"), ("operators", "operator_icao")):
        db.execute(
            f"""CREATE OR REPLACE TEMP TABLE region_legs AS SELECT l.{col} AS code, s.band, s.region, l.dep_date, l.aircraft_sk
                FROM legs l JOIN shown_cells s ON s.col = '{col}' AND s.origin = l.origin_icao AND s.dest = l.dest_icao AND s.code = l.{col}
                WHERE l.comparable AND l.fuel_track_coverage = 'FULL_LEG'"""
        )
        for path in sorted((site / folder).glob("*.json")):
            if path.name == "index.json":
                continue
            body = json.loads(path.read_text())
            for band, g in body["bands"].items():
                total = db.execute("SELECT count(*) FROM region_legs WHERE code = ? AND band = ?", [body["code"], band]).fetchone()[0]
                if total != g["flights"]:
                    problems.append(f"{folder}/{path.name} {band}: global cell {g['flights']} flights, Gold {total}")
                shown = [rg for rg, cells in body.get("regions", {}).items() if band in cells]
                for rg in shown:
                    c = body["regions"][rg][band]
                    s = db.execute("SELECT count(*), count(DISTINCT dep_date), count(DISTINCT aircraft_sk) FROM region_legs WHERE code = ? AND band = ? AND region = ?",
                                   [body["code"], band, rg]).fetchone()
                    if (c["flights"], c["days"], c["aircraft"]) != s or not all(x >= y for x, y in zip(s, lim, strict=True)):
                        problems.append(f"{folder}/{path.name} {rg} {band}: region cell {(c['flights'], c['days'], c['aircraft'])} against Gold {s}, or under the rule")
                if shown:
                    rest = db.execute(
                        "SELECT count(*), count(DISTINCT dep_date), count(DISTINCT aircraft_sk) FROM region_legs WHERE code = ? AND band = ? AND NOT list_contains(?, region)",
                        [body["code"], band, shown]).fetchone()
                    if rest[0] and not all(x >= y for x, y in zip(rest, lim, strict=True)):
                        problems.append(f"{folder}/{path.name} {band}: the global cell minus the shown regions {rest} can be computed back")
    return problems


def main(argv=None) -> int:
    args = (argv if argv is not None else sys.argv[1:])
    if len(args) != 2:
        print("usage: python -m airlanelog.sitecheck DATA_DIR SITE_DATA_DIR", file=sys.stderr)
        return 2
    problems = check(Path(args[0]), Path(args[1]))
    for p in problems[:50]:
        print(p)
    print(f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
