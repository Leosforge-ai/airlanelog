"""Load local DuckDB reference dimensions without touching published run facts."""

from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from . import aircraft as aircraft_mod
from . import airports as airports_mod
from . import body_class as body_class_mod
from . import factor_set as factor_set_mod
from . import glec as glec_mod
from . import iso14083 as iso_mod
from .factors import Factor


def _parquet_path(frame: pl.DataFrame) -> Path:
    """Hand a Polars frame to DuckDB as ZSTD Parquet, never Arrow/PyArrow."""
    handle, name = tempfile.mkstemp(suffix=".parquet")
    os.close(handle)
    path = Path(name)
    frame.write_parquet(path, compression="zstd")
    return path


OURAIRPORTS_SHA256 = "8de02b2b84e2188775173fc6b12e6efcc0a9f0266101df4171c5a2078d452f96"


def load_airports(
    db: duckdb.DuckDBPyConnection, source: Path, *, downloaded_on: date | None = None
) -> int:
    """Match by ICAO and allocate new keys above the existing maximum.

    A caller may supply the acquisition date of another snapshot. Never infer
    it from the file's modification time or from the database load time.
    Once referenced by a leg, a dimension row is frozen. Use airport_snapshot
    with the selected source digest for subsequent airport snapping.
    """
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest == OURAIRPORTS_SHA256:
        downloaded_on = downloaded_on or date(2026, 12, 22)
    points = airports_mod.load_airports(raw)
    try:
        db.execute("LOAD spatial")
    except duckdb.Error:
        point_expr = "NULL"
    else:
        db.execute("SET geometry_always_xy=true")
        point_expr = "ST_Point(s.longitude_deg, s.latitude_deg)"
    path = _parquet_path(points)
    try:
        db.begin()
        db.execute(
            """
            INSERT INTO silver_star.airport_source (sha256,downloaded_on,byte_size)
            VALUES (?, ?, ?)
            ON CONFLICT (sha256) DO UPDATE SET downloaded_on=coalesce(airport_source.downloaded_on, excluded.downloaded_on)
        """,
            [digest, downloaded_on, len(raw)],
        )
        db.execute(
            f"""
            MERGE INTO silver_star.dim_airport AS d
            USING (
                WITH used AS (
                    SELECT origin_airport_sk AS sk FROM silver_star.fact_flight_leg
                    UNION SELECT dest_airport_sk FROM silver_star.fact_flight_leg
                )
                SELECT p.*, used.sk IS NOT NULL AS frozen,
                       greatest(0, (SELECT max(airport_sk) FROM silver_star.dim_airport))
                       + row_number() OVER (ORDER BY p.icao_code) AS new_sk
                FROM read_parquet(?) p
                LEFT JOIN silver_star.dim_airport a USING (icao_code)
                LEFT JOIN used ON used.sk = a.airport_sk
            ) AS s ON d.icao_code = s.icao_code
            WHEN MATCHED AND NOT s.frozen AND d.source_sha256 IS DISTINCT FROM ? THEN UPDATE SET
                iata_code = s.iata_code, country_iso2 = s.country_iso2,
                elev_ft = s.elev_ft, latitude_deg = s.latitude_deg,
                longitude_deg = s.longitude_deg, geom_point = {point_expr}, source_sha256 = ?
            WHEN NOT MATCHED THEN INSERT (
                airport_sk, icao_code, iata_code, country_iso2, elev_ft, latitude_deg,
                longitude_deg, geom_point, source_sha256
            ) VALUES (s.new_sk, s.icao_code, s.iata_code, s.country_iso2, s.elev_ft,
                      s.latitude_deg, s.longitude_deg, {point_expr}, ?)
        """,
            [str(path), digest, digest, digest],
        )
        db.execute(
            f"""
            INSERT INTO silver_star.airport_snapshot
            SELECT ?, d.airport_sk, s.icao_code, s.iata_code, s.country_iso2,
                   s.elev_ft, s.latitude_deg, s.longitude_deg, {point_expr}
            FROM read_parquet(?) s
            JOIN silver_star.dim_airport d USING (icao_code)
            ON CONFLICT DO NOTHING
            """,
            [digest, str(path)],
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        path.unlink(missing_ok=True)
    return db.execute("SELECT count(*) FROM silver_star.dim_airport").fetchone()[0]


def load_factor_set(
    db: duckdb.DuckDBPyConnection,
    factors: list[Factor],
    *,
    include_freight: bool = True,
    include_passenger: bool = True,
) -> int:
    """Load DESNZ fuel, WTT, freight and passenger rows into ``dim_factor_set``."""
    rows = factor_set_mod.desnz_rows(factors)
    if include_freight:
        rows.extend(factor_set_mod.defra_freight_rows(factors))
    if include_passenger:
        rows.extend(factor_set_mod.defra_passenger_rows(factors))
    if rows:
        path = _parquet_path(pl.DataFrame([r.__dict__ for r in rows]))
        try:
            # Never silently retain stale m3-1 freight totals or a detached WTT row.
            conflict = db.execute(
                """
                SELECT count(*) FROM silver_star.dim_factor_set d
                JOIN read_parquet(?) s USING (factor_sk)
                WHERE d.standard_id IS DISTINCT FROM s.standard_id
                   OR d.source_row_ref IS DISTINCT FROM s.source_row_ref
                   OR d.ttw_co2e_kg_per_unit IS DISTINCT FROM s.ttw_co2e_kg_per_unit
                   OR d.ttw_co2_kg_per_unit IS DISTINCT FROM s.ttw_co2_kg_per_unit
                   OR d.wtt_co2e_kg_per_unit IS DISTINCT FROM s.wtt_co2e_kg_per_unit
                   OR d.is_disaggregation_verified IS DISTINCT FROM s.is_disaggregation_verified
                   OR d.rfi_co2_basis IS DISTINCT FROM s.rfi_co2_basis
            """,
                [str(path)],
            ).fetchone()[0]
            if conflict:
                raise ValueError("factor key conflict, use a fresh reference database")
            db.execute(
                """
                INSERT INTO silver_star.dim_factor_set BY NAME
                SELECT * FROM read_parquet(?)
                ON CONFLICT (factor_sk) DO NOTHING
            """,
                [str(path)],
            )
        finally:
            path.unlink(missing_ok=True)
    return db.execute(
        "SELECT count(*) FROM silver_star.dim_factor_set WHERE standard_id = ?",
        [factor_set_mod.STANDARD_ID_DESNZ],
    ).fetchone()[0]


def load_aircraft_types(db: duckdb.DuckDBPyConnection) -> int:
    """Load type priors only. M4 owns per-aircraft versions."""
    if (
        db.execute(
            "SELECT count(*) FROM silver_star.dim_aircraft_scd2 WHERE aircraft_sk=-1"
        ).fetchone()[0]
        != 1
    ):
        raise ValueError("invalid legacy sentinel rows, use a fresh reference database")
    aircraft_mod.validate_coverage()
    entries, ref = aircraft_mod.load_registry()
    db.executemany(
        """
        INSERT INTO silver_star.dim_aircraft_type
            (doc8643_typecode, seat_prior, mtow_prior_kg, seat_source, mtow_source,
             seat_verified, mtow_verified, registry_version, registry_sha256)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT DO NOTHING
        """,
        [
            (
                e.code,
                e.seats,
                e.mtow_kg,
                e.seat_source or None,
                e.mtow_source or None,
                e.seat_verified,
                e.mtow_verified,
                ref["version"],
                ref["sha256"],
            )
            for e in entries.values()
        ],
    )
    classes, _ = body_class_mod.load_body_classes()
    db.executemany(
        "UPDATE silver_star.dim_aircraft_type SET body_class=? WHERE doc8643_typecode=?",
        [(cls, code) for code, cls in classes.items()],
    )
    return db.execute("SELECT count(*) FROM silver_star.dim_aircraft_type").fetchone()[
        0
    ]


def load_allocation_rules(db: duckdb.DuckDBPyConnection) -> None:
    """Equal-mass (100 kg per passenger), ICAO plus 50 kg per seat and freighter."""
    db.execute(
        """
        INSERT INTO silver_star.dim_allocation_rule
            (alloc_rule_sk, rule_code, pax_mass_kg, seat_struct_mass_kg)
        VALUES (1,'IATA_EQUAL_MASS',100,0), (2,'ICAO_PLUS_50KG_SEAT',100,50), (3,'FREIGHTER_100',0,0)
        ON CONFLICT DO NOTHING
        """
    )


def load_iso_factor(db: duckdb.DuckDBPyConnection) -> int:
    """Insert the ISO 14083/CORSIA FUEL row, flagged unverified. Returns its key."""
    row, _ = iso_mod.load_row()
    db.execute(
        """
        INSERT INTO silver_star.dim_factor_set
            (factor_sk, standard_id, version, basis, fuel_pathway, lhv_mj_per_kg,
             ttw_co2_kg_per_unit, ttw_co2e_kg_per_unit, wtt_co2e_kg_per_unit, is_disaggregation_verified,
             rfi_co2_basis, source_doc_id, source_row_ref)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
        """,
        list(row.__dict__.values()),
    )
    return row.factor_sk


def load_glec_factors(
    db: duckdb.DuckDBPyConnection, reviewed: list[dict], source=glec_mod.GLEC_DEFAULT_PATH
) -> int:
    """Insert owner-supplied GLEC rows, always unverified, after hashing the PDF."""
    rows = glec_mod.rows_from_review(reviewed, source=source)
    for r in rows:
        db.execute(
            """
            INSERT INTO silver_star.dim_factor_set
                (factor_sk, standard_id, version, basis, distance_band, gwp_basis, fuel_pathway,
                 ttw_co2_kg_per_unit, ttw_co2e_kg_per_unit, ttw_ch4_kg_per_unit,
                 ttw_n2o_kg_per_unit, wtt_co2e_kg_per_unit, rf_co2_multiplier,
                 is_disaggregation_verified, rfi_co2_basis, source_doc_id, source_row_ref)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
            """,
            list(r.__dict__.values()),
        )
    return len(rows)
