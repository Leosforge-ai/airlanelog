"""Measure the storage and fuel effect of thinning and re-encoding Silver positions.

This is the harness behind the footprint table in PROGRESS.md. It changes nothing in the pipeline:
variants run through ``tracks.clean(cadence=...)`` and encodings are only written to temporary files.

  python -m airlanelog.footprint variant NAME --data-dir DIR   # build one cadence variant of a day
  python -m airlanelog.footprint compare --data-dir DIR        # fuel per leg against the base variant
  python -m airlanelog.footprint encode --data-dir DIR         # column breakdown and encoding sizes
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
import time
from datetime import date
from pathlib import Path

import duckdb

VARIANTS = {
    "base": None,
    "c60": {"cruise_ms": 60000},
    "c120": {"cruise_ms": 120000},
    "c60_low5": {"cruise_ms": 60000, "low_cruise_ms": 5000},
}
KEEP = (
    "aircraft_sk, ts_epoch_ms, is_on_ground, alt_baro_ft, gs_kts, track_deg, vert_rate_fpm,"
    " tas_est_kts, tas_source, flight_phase, dt_s, src_type, leg_key"
)
OPTIONS = "COMPRESSION zstd, COMPRESSION_LEVEL 9, PARQUET_VERSION V2"


def _files(files) -> str:
    return repr([str(f) for f in files])


def column_breakdown(files) -> list[tuple[str, int, float]]:
    """Compressed bytes and share per column of the given Parquet files."""
    with duckdb.connect() as db:
        rows = db.execute(
            "SELECT path_in_schema, sum(total_compressed_size) FROM parquet_metadata(" + _files(files) + ") GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall()
    total = sum(r[1] for r in rows) or 1
    return [(name, int(size), round(100 * size / total, 2)) for name, size in rows]


def phase_counts(files) -> list[tuple[str, int]]:
    with duckdb.connect() as db:
        return db.execute(
            "SELECT flight_phase, count(*) FROM read_parquet(" + _files(files) + ") GROUP BY 1 ORDER BY 2 DESC"
        ).fetchall()


def encoding_sizes(files, workdir: Path | None = None) -> dict[str, int]:
    """Size of the same rows written with other settings. Lossy options are labelled."""
    with duckdb.connect() as db, tempfile.TemporaryDirectory(dir=workdir) as tmp:
        db.execute("CREATE VIEW p AS SELECT * FROM read_parquet(" + _files(files) + ")")

        def size(sql: str, opts: str = "COMPRESSION zstd") -> int:
            out = Path(tmp) / "t.parquet"
            db.execute(f"COPY ({sql}) TO '{out}' (FORMAT parquet, {opts})")
            n = out.stat().st_size
            out.unlink()
            return n

        order = "ORDER BY aircraft_sk, ts_epoch_ms"
        coords = "round(lat*1e6)::INTEGER lat_u, round(lon*1e6)::INTEGER lon_u"
        ints = (
            "round(alt_baro_ft)::INTEGER alt_baro_ft, round(gs_kts)::INTEGER gs_kts, round(track_deg)::INTEGER track_deg,"
            " round(vert_rate_fpm)::INTEGER vert_rate_fpm, round(tas_est_kts)::INTEGER tas_est_kts"
        )
        rest = "aircraft_sk, ts_epoch_ms, is_on_ground, tas_source, flight_phase, dt_s, src_type, leg_key"
        return {
            "stored_bytes": sum(os.path.getsize(f) for f in files),
            "rewritten_same_settings": size("SELECT * FROM p"),
            "sorted_by_aircraft_and_time": size(f"SELECT * FROM p {order}"),
            "coordinates_integer_microdegrees_v2_zstd9_sorted": size(
                f"SELECT {coords}, {KEEP} FROM p {order}", OPTIONS
            ),
            "plus_integer_altitude_speeds_track_rate": size(
                f"SELECT {coords}, {ints}, {rest} FROM p {order}", OPTIONS
            ),
        }


def compare_fuel(base: Path, variant: Path, tolerance_s: int = 300) -> dict:
    """Percent change of fuel per leg against the base run, legs matched by aircraft.

    Both departure and arrival must be within ``tolerance_s`` of the base leg.
    """
    with duckdb.connect() as db:
        q = f"""
        WITH b AS (SELECT * FROM read_parquet('{base}') WHERE fuel_kg_mid IS NOT NULL),
             v AS (SELECT * FROM read_parquet('{variant}') WHERE fuel_kg_mid IS NOT NULL),
             j AS (SELECT b.fuel_kg_mid b_f, v.fuel_kg_mid v_f, b.origin_icao bo, b.dest_icao bd, v.origin_icao vo, v.dest_icao vd
                   FROM b ASOF JOIN v ON b.aircraft_sk=v.aircraft_sk AND b.dep_ts_utc>=v.dep_ts_utc - INTERVAL {tolerance_s} SECOND
                   WHERE abs(epoch(b.dep_ts_utc)-epoch(v.dep_ts_utc))<={tolerance_s}
                     AND abs(epoch(b.arr_ts_utc)-epoch(v.arr_ts_utc))<={tolerance_s}),
             d AS (SELECT (v_f-b_f)*100/b_f AS pct, abs(v_f-b_f)*100/b_f AS apct, * FROM j)
        SELECT count(*), median(pct), quantile_cont(pct,0.05), quantile_cont(pct,0.95), quantile_cont(apct,0.99),
               quantile_cont(apct,0.999), max(apct), count(*) FILTER (WHERE apct>1), count(*) FILTER (WHERE apct>5),
               sum(v_f)*100/sum(b_f)-100, count(*) FILTER (WHERE coalesce(bo,'-')<>coalesce(vo,'-') OR coalesce(bd,'-')<>coalesce(vd,'-'))
        FROM d"""
        row = db.execute(q).fetchone()
        legs = db.execute(
            f"SELECT (SELECT count(*) FROM read_parquet('{base}') WHERE fuel_kg_mid IS NOT NULL),"
            f" (SELECT count(*) FROM read_parquet('{variant}') WHERE fuel_kg_mid IS NOT NULL)"
        ).fetchone()
    keys = ("matched", "median_pct", "p5_pct", "p95_pct", "p99_abs_pct", "p999_abs_pct", "max_abs_pct",
            "legs_over_1pct", "legs_over_5pct", "total_pct", "airport_changes")
    return {**dict(zip(keys, row, strict=True)), "base_legs_with_fuel": legs[0], "variant_legs_with_fuel": legs[1]}


def run_variant(name: str, root: Path, day: date, airports: Path, desnz: Path, routes: Path | None) -> dict:
    """Build one cadence variant in a scratch workspace and keep only the fuel table and a summary."""
    from . import emissions, legs, qa
    from .reference import factors as fx
    from .reference import load
    from .reference.factor_set import STANDARD_ID_DESNZ

    root = Path(root)
    path = root / f"var_{name}.db"
    started = time.monotonic()
    with duckdb.connect(str(path), config={"threads": 3, "memory_limit": "4GB", "temp_directory": str(root / "spill")}) as db:
        qa.apply_schema(db)
        load.load_factor_set(db, fx.parse(desnz))
        load.load_allocation_rules(db)
        load.load_aircraft_types(db)
        iso = load.load_iso_factor(db)
        try:
            run = legs.build(db, root, day, airports, routes=routes, cadence=VARIANTS[name])
        except qa.BlockingQAError:
            run = db.execute("SELECT run_id FROM silver_star.dim_run_manifest").fetchone()[0]
        db.execute("UPDATE silver_star.dim_run_manifest SET run_status='STAGED' WHERE run_id=?", [run])
        (desnz_sk,) = db.execute(
            "SELECT factor_sk FROM silver_star.dim_factor_set WHERE standard_id=? AND basis='FUEL'", [STANDARD_ID_DESNZ]
        ).fetchone()
        emissions.calculate(db, run, iso, desnz_sk)
        try:
            qa.run_qa(db, run)
        except qa.BlockingQAError:
            pass
        out = {
            "name": name,
            "run": str(run),
            "seconds": round(time.monotonic() - started),
            "points": [(str(d), n) for d, n in db.execute("SELECT flight_date, count(*) FROM silver_stg.track_points_clean GROUP BY 1 ORDER BY 1").fetchall()],
            "files": {p.parent.name: p.stat().st_size for p in (root / "silver/positions").glob(f"*/run-{run}-*.parquet")},
            "gates": db.execute("SELECT gate_id, round(measured_value,3), passed FROM silver_star.fact_pipeline_qa WHERE calc_run_id=? ORDER BY 1", [run]).fetchall(),
            "regions": db.execute("SELECT region, legs, round(gate2_pct,2), round(gate2_pct_with_inferred,2), region_open FROM control.gate2_by_region WHERE calc_run_id=? ORDER BY legs DESC", [run]).fetchall(),
        }
        db.execute(
            """COPY (SELECT l.leg_key, s.aircraft_sk, l.dep_ts_utc, l.arr_ts_utc, s.origin_icao, s.dest_icao,
                   f.fuel_kg_mid, f.trip_fuel_airborne_kg, f.taxi_lto_fuel_kg, f.mass0_converged
                FROM silver_star.fact_flight_leg l JOIN silver_stg.flight_legs_stitched s USING (leg_key)
                JOIN silver_star.fact_leg_fuel_estimate f ON f.leg_key=l.leg_key) TO ? (FORMAT parquet)""",
            [str(root / f"fuel_{name}.parquet")],
        )
    for f in root.glob(f"var_{name}.db*"):
        f.unlink()
    (root / f"var_{name}.json").write_text(json.dumps(out, default=str, indent=1))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m airlanelog.footprint", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("variant", "compare", "encode"):
        p = sub.add_parser(name)
        p.add_argument("--data-dir", type=Path, default=Path("data"))
        if name == "variant":
            p.add_argument("name", choices=sorted(VARIANTS))
            p.add_argument("--day", type=date.fromisoformat, default=date(2026, 12, 18))
            p.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
            p.add_argument("--desnz", type=Path, default=Path("data/reference/desnz-2026-flat.xlsx"))
            p.add_argument("--routes", type=Path, default=None)
        if name == "encode":
            p.add_argument("--variant", default="base")
            p.add_argument("--flight-date", default="2026-12-18")
    args = parser.parse_args(argv)
    root = args.data_dir
    if args.command == "variant":
        print(json.dumps(run_variant(args.name, root, args.day, args.airports, args.desnz, args.routes), default=str)[:800])
    elif args.command == "compare":
        for name in sorted(set(VARIANTS) - {"base"}):
            if (root / f"fuel_{name}.parquet").exists():
                print(name, json.dumps(compare_fuel(root / "fuel_base.parquet", root / f"fuel_{name}.parquet")))
    else:
        run = json.loads((root / f"var_{args.variant}.json").read_text())["run"]
        files = sorted((root / "silver/positions" / f"flight_date={args.flight_date}").glob(f"run-{run}-*.parquet"))
        print(json.dumps({"columns": column_breakdown(files), "phases": phase_counts(files), "sizes": encoding_sizes(files)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
