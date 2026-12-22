"""Insert loaded reference rows into the M2 DuckDB schema.

All inserts are additive and never mutate published run rows. The ``-1``
sentinel rows created by ``sql/01_schema.sql`` are left untouched. Loading
twice is safe: dimension rows use ``INSERT ... ON CONFLICT DO NOTHING`` keyed
on the surrogate, so a rerun does not duplicate.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import duckdb
import polars as pl

from . import aircraft as aircraft_mod
from . import airports as airports_mod
from . import factor_set as factor_set_mod
from .factors import Factor


def _parquet_path(frame: pl.DataFrame) -> Path:
    """Hand a Polars frame to DuckDB as ZSTD Parquet, never Arrow/PyArrow."""
    handle, name = tempfile.mkstemp(suffix=".parquet")
    os.close(handle)
    path = Path(name)
    frame.write_parquet(path, compression="zstd")
    return path


def load_airports(db: duckdb.DuckDBPyConnection, source: Path) -> int:
    """Load OurAirports rows into ``silver_star.dim_airport``.

    The schema has no UK/EEA flag source here, so both flags stay NULL
    (unknown) rather than guessed. The geometry point is written with
    DuckDB's ``ST_Point`` when the spatial extension is available;
    otherwise the numeric columns are still loaded and the point is NULL.
    """
    points = airports_mod.load_airports(source)
    path = _parquet_path(points)
    try:
        db.execute("LOAD spatial")
        has_spatial = True
    except duckdb.Error:
        has_spatial = False
    point_expr = (
        "ST_Point(longitude_deg, latitude_deg)" if has_spatial else "NULL"
    )
    db.execute(
        f"""
        INSERT INTO silver_star.dim_airport
            (airport_sk, icao_code, iata_code, country_iso2, is_eu_eea,
             is_uk_domestic, elev_ft, geom_point)
        SELECT row_number() OVER (ORDER BY icao_code) AS airport_sk,
               icao_code, iata_code, country_iso2, NULL, NULL, elev_ft,
               {point_expr}
        FROM read_parquet(?)
        ON CONFLICT DO NOTHING
        """,
        [str(path)],
    )
    path.unlink(missing_ok=True)
    return db.execute(
        "SELECT count(*) FROM silver_star.dim_airport"
    ).fetchone()[0]


def load_factor_set(
    db: duckdb.DuckDBPyConnection,
    factors: list[Factor],
    *,
    include_freight: bool = True,
) -> int:
    """Load DESNZ fuel, WTT and freight rows into ``dim_factor_set``."""
    rows = (
        factor_set_mod.desnz_rows(factors)
        + factor_set_mod.desnz_wtt_rows(factors)
        + (factor_set_mod.defra_freight_rows(factors) if include_freight else [])
    )
    frame = pl.DataFrame([r.__dict__ for r in rows])
    path = _parquet_path(frame)
    db.execute(
        """
        INSERT INTO silver_star.dim_factor_set
            (factor_sk, standard_id, version, basis, distance_band, gwp_basis,
             fuel_pathway, lhv_mj_per_kg, ttw_co2_kg_per_unit,
             ttw_ch4_kg_per_unit, ttw_n2o_kg_per_unit, wtt_co2e_kg_per_unit,
             co2_biogenic_kg_per_unit, rf_co2_multiplier,
             is_disaggregation_verified, rfi_co2_basis, source_doc_id,
             source_row_ref, effective_from, effective_to)
        SELECT factor_sk, standard_id, version, basis, distance_band, gwp_basis,
               fuel_pathway, lhv_mj_per_kg, ttw_co2_kg_per_unit,
               ttw_ch4_kg_per_unit, ttw_n2o_kg_per_unit, wtt_co2e_kg_per_unit,
               co2_biogenic_kg_per_unit, rf_co2_multiplier,
               is_disaggregation_verified, rfi_co2_basis, source_doc_id,
               source_row_ref, effective_from, effective_to
        FROM read_parquet(?)
        ON CONFLICT DO NOTHING
        """,
        [str(path)],
    )
    path.unlink(missing_ok=True)
    return db.execute(
        "SELECT count(*) FROM silver_star.dim_factor_set WHERE standard_id = ?",
        [factor_set_mod.STANDARD_ID_DESNZ],
    ).fetchone()[0]


def registry_to_scd2(db: duckdb.DuckDBPyConnection, start_version_sk: int = 1) -> int:
    """Insert type-level aircraft rows; identifiers stay NULL (no airframe data)."""
    entries, ref = aircraft_mod.load_registry()
    rows = []
    sk = start_version_sk
    for code in sorted(entries):
        entry = entries[code]
        rows.append(
            (
                sk,
                -1,
                None,
                None,
                code,
                code if entry.seats is not None else None,
                "EXACT" if entry.seats is not None else "UNSUPPORTED",
                None,
                False,
                entry.seats,
                entry.mtow_kg,
                ref["version"],
            )
        )
        sk += 1
    frame = pl.DataFrame(
        rows,
        schema=[
            "aircraft_version_sk",
            "aircraft_sk",
            "icao24",
            "registration",
            "doc8643_typecode",
            "openap_typecode",
            "openap_match_mode",
            "airframe_role",
            "is_p2f_conversion",
            "seats_installed",
            "mtow_kg",
            "classifier_rule_ver",
        ],
        orient="row",
    )
    path = _parquet_path(frame)
    db.execute(
        """
        INSERT INTO silver_star.dim_aircraft_scd2
            (aircraft_version_sk, aircraft_sk, icao24, registration,
             doc8643_typecode, openap_typecode, openap_match_mode,
             airframe_role, is_p2f_conversion, seats_installed, mtow_kg,
             classifier_rule_ver)
        SELECT aircraft_version_sk, aircraft_sk, icao24, registration,
               doc8643_typecode, openap_typecode, openap_match_mode,
               airframe_role, is_p2f_conversion, seats_installed, mtow_kg,
               classifier_rule_ver
        FROM read_parquet(?)
        ON CONFLICT DO NOTHING
        """,
        [str(path)],
    )
    path.unlink(missing_ok=True)
    return db.execute(
        "SELECT count(*) FROM silver_star.dim_aircraft_scd2 WHERE aircraft_version_sk <> -1"
    ).fetchone()[0]
