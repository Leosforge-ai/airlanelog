"""Reconstruct a single departure day in a fresh local DuckDB workspace."""

import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from datetime import timedelta
from multiprocessing import get_context
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import polars as pl

from . import codeversion, fuel, qa, routeinfer, traces, tracks
from .reference import load, load_types
from .reference.airlines import _seed
from .regions import Regions


def batch(db, frame, day, digest, tmp, pool, regions, cadence=None):
    c = pl.col
    frame = tracks.split(tracks.clean(frame, cadence), db, digest, tmp / "snap.parquet")
    frame = tracks.fill_short_holes(frame)
    legs = tracks.summarize(frame, day)
    if not legs.height:
        return
    cargo = [r["code"] for r in _seed("cargo_operators")["airlines"]] + [
        r["code"] for r in _seed("supplement")["airlines"] if r["role"] == "cargo"
    ]
    freighters = [r["code"] for r in load_types()[1] if r["role"] == "FREIGHTER"]
    convertible = [r["code"] for r in load_types()[1] if r["role"] == "PAX_FREIGHTER"]
    priors = {
        code: weights
        for code, *weights in db.execute("""SELECT doc8643_typecode,
        payload_low_kg,payload_mid_kg,payload_high_kg,reserve_fuel_kg FROM silver_star.dim_load_prior""").fetchall()
    }
    substitutes = dict(
        db.execute(
            "SELECT doc8643_typecode,model_typecode FROM silver_star.openap_surrogate"
        ).fetchall()
    )
    estimates = fuel.estimate(frame, legs, pool, priors, substitutes)
    if estimates.height != legs.height:
        raise ValueError("incomplete fuel coverage")
    legs = legs.join(estimates, on="leg", validate="1:1").with_columns(
        pl.Series("leg_key", [str(uuid4()) for _ in range(legs.height)]),
        pl.when(
            c("type").is_in(freighters)
            | (c("type").is_in(convertible) & c("flight").str.slice(0, 3).is_in(cargo))
        )
        .then(pl.lit("DEDICATED_FREIGHTER"))
        .otherwise(pl.lit("SCHEDULED_PAX_BELLY"))
        .alias("flight_purpose"),
        pl.from_epoch("departure", time_unit="ms")
        .dt.replace_time_zone("UTC")
        .alias("dep_ts_utc"),
        pl.from_epoch("arrival", time_unit="ms")
        .dt.replace_time_zone("UTC")
        .alias("arr_ts_utc"),
    )
    for side in ("origin", "dest"):
        lat, lon = legs.drop_in_place(side + "_lat"), legs.drop_in_place(side + "_lon")
        legs = legs.with_columns(
            pl.Series(
                side + "_region", regions.classify(lat.to_numpy(), lon.to_numpy())
            )
        )
    legs.write_parquet(tmp / "legs.parquet")
    db.execute(
        "INSERT INTO work BY NAME SELECT * FROM read_parquet(?)",
        [str(tmp / "legs.parquet")],
    )
    points = frame.join(
        legs.select("leg", "leg_key", "departure"), on="leg", maintain_order="left"
    ).with_columns(
        pl.from_epoch("ts_epoch_ms", time_unit="ms").dt.date().alias("flight_date"),
        pl.when(c("is_on_ground"))
        .then(
            pl.when(c("ts_epoch_ms") < c("departure"))
            .then(pl.lit("TAXI_OUT"))
            .otherwise(pl.lit("TAXI_IN"))
        )
        .otherwise(c("flight_phase"))
        .alias("flight_phase"),
        (c("ts_epoch_ms").diff().over("leg") / 1000).alias("dt_s"),
    )
    points.write_parquet(tmp / "points.parquet")
    db.execute(
        """INSERT INTO silver_stg.track_points_clean BY NAME
      SELECT ingestion_id,flight_date,aircraft_sk,ts_epoch_ms,lat,lon,is_on_ground,alt_baro_ft,
      gs_kts,track_deg,vert_rate_fpm,tas_est_kts,tas_source,flight_phase,dt_s,src_type,leg_key
      FROM read_parquet(?)""",
        [str(tmp / "points.parquet")],
    )


def build(db, root: Path, day, airports: Path, *, partial=False, shards=32, routes: Path | None = None, cadence=None):
    """Use a fresh workspace per departure day. Partial mode is diagnostic only."""
    qa.apply_schema(db)
    if db.execute(
        "SELECT EXISTS (FROM silver_star.dim_run_manifest) OR EXISTS (FROM bronze.ingestion_manifest)"
    ).fetchone()[0]:
        raise ValueError("build requires a fresh workspace")
    db.execute("LOAD spatial; SET geometry_always_xy=true; SET TimeZone='UTC'")
    load.load_airports(db, airports)
    load.load_aircraft_types(db)
    regions = Regions.from_airports(airports)
    digest = hashlib.sha256(airports.read_bytes()).hexdigest()
    run = uuid4()
    build_id = uuid4()
    sources = []
    for offset in [0] if partial else [-1, 0, 1]:
        d = day + timedelta(days=offset)
        part = root / "bronze" / f"dt={d}"
        path = part / "_manifest.json"
        m = json.loads(path.read_text())
        if (
            m["day"] != str(d)
            or m["seeds"]
            != {"types": traces.TYPE_REF, "designators": traces.DESIGNATOR_REF}
            or m["pre_bronze_filter_ver"] != traces.FILTER_VERSION
        ):
            raise ValueError("unexpected Bronze day or admission rules")
        qa.load_manifest(db, path)
        if m["kept_points"]:
            sources.append(str(part / "*.parquet"))
        if offset == 0:
            source = m["run_id"]
    code = codeversion.git_state()
    db.execute(
        """INSERT INTO silver_star.dim_run_manifest(run_id,leg_build_run_id,ingestion_id,primary_factor_sk,openap_ver,git_commit_sha,code_dirty)
       VALUES (?,?,?,-1,'2.6.2',?,?)""",
        [run, build_id, source, code["commit"], code["dirty"]],
    )
    db.execute("""CREATE TEMP TABLE work(leg BIGINT,aircraft_sk BIGINT,type VARCHAR,flight VARCHAR,
      departure BIGINT,arrival BIGINT,track_dist_km DOUBLE,max_gap_s DOUBLE,gap_count INTEGER,gap_km DOUBLE,gap_durations_s DOUBLE[],split_reason VARCHAR,x DOUBLE,y DOUBLE,u DOUBLE,v DOUBLE,
      origin_region VARCHAR,dest_region VARCHAR,tas_source VARCHAR,origin_airport_sk BIGINT,dest_airport_sk BIGINT,origin_icao VARCHAR,dest_icao VARCHAR,
      origin_snap_dist_km DOUBLE,dest_snap_dist_km DOUBLE,first_ping BIGINT,last_ping BIGINT,ground_start BOOLEAN,ground_end BOOLEAN,taxi_s DOUBLE,
      gcd_km DOUBLE,leg_key UUID,flight_purpose VARCHAR,dep_ts_utc TIMESTAMPTZ,arr_ts_utc TIMESTAMPTZ,
      fuel_model_code VARCHAR,is_fallback BOOLEAN,fallback_reason VARCHAR,trip_fuel_airborne_kg DOUBLE,taxi_lto_fuel_kg DOUBLE,
      fuel_kg_low DOUBLE,fuel_kg_mid DOUBLE,fuel_kg_high DOUBLE,mass0_converged BOOLEAN,is_payload_capped BOOLEAN,gap_interpolated_pct DOUBLE,bad_point_pct DOUBLE,
      openap_typecode VARCHAR,openap_match_mode VARCHAR,openap_aircraft VARCHAR,openap_drag VARCHAR,openap_wrap VARCHAR,
      origin_icao_inferred VARCHAR,origin_airport_inferred_sk BIGINT,dest_icao_inferred VARCHAR,dest_airport_inferred_sk BIGINT,
      inference_evidence VARCHAR,route_table_sha256 VARCHAR)""")
    if not sources:
        raise ValueError("no retained points in window")
    with (
        TemporaryDirectory(dir=root) as scratch,
        ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool,
    ):
        tmp = Path(scratch)
        db.execute(
            """COPY (SELECT p.*,b.run_id AS ingestion_id,aircraft_sk%$n AS shard
            FROM read_parquet($paths,hive_partitioning=true) p
            JOIN bronze.ingestion_manifest b ON b.day=p.dt)
            TO $dest (FORMAT parquet, PARTITION_BY(shard),COMPRESSION zstd)""",
            {"n": shards, "paths": sources, "dest": str(tmp / "blocks")},
        )
        for directory in sorted((tmp / "blocks").glob("shard=*")):
            frame = pl.read_parquet(directory / "*.parquet")
            batch(db, frame, day, digest, tmp, pool, regions, cadence)
    if routes:
        _, route_digest = routeinfer.apply(db, routes)
        db.execute(
            "UPDATE silver_star.dim_run_manifest SET route_table_sha256=? WHERE run_id=?",
            [route_digest, run],
        )
    fuel.load_calibration(db)
    params = {
        "run": run,
        "build": build_id,
        "date": day,
        "identities": str(root / "silver/aircraft/*.parquet"),
        "partial": partial,
    }
    for statement in db.extract_statements((qa.SQL / "04_legs.sql").read_text()):
        db.execute(statement, {k: params[k] for k in statement.named_parameters})
    if db.execute(
        "SELECT (SELECT count(*) FROM work) != (SELECT count(*) FROM silver_star.fact_flight_leg)"
    ).fetchone()[0]:
        raise ValueError("missing or ambiguous Silver airframe mapping")
    dest = root / "runs" / str(run)
    dest.mkdir(parents=True)
    # Cleaned positions are Silver personal-data-adjacent state with a hard 90-day life, so
    # they live in their own date partitions where the purge job finds them.
    for table, key, target, name in (
        ("silver_stg.track_points_clean", "flight_date", root / "silver" / "positions", f"run-{run}-{{i}}"),
        ("silver_star.fact_flight_leg", "dep_date_sk", dest / "fact_flight_leg", "data_{i}"),
        ("silver_star.fact_leg_fuel_estimate", "dep_date_sk", dest / "fact_leg_fuel_estimate", "data_{i}"),
    ):
        target.mkdir(parents=True, exist_ok=True)
        db.execute(
            f"COPY {table} TO ? (FORMAT parquet,COMPRESSION zstd,PARTITION_BY({key}),FILENAME_PATTERN '{name}',OVERWRITE_OR_IGNORE)",
            [str(target)],
        )
    qa.fuel_qa(db, run)
    return run
