"""OurAirports loader for ``silver_star.dim_airport`` (public domain).

Parses a downloaded ``airports.csv`` with Polars and projects only the
columns the schema needs. Airports without a valid four-letter ICAO code
are dropped at load time: the reference dimension is used for snapping
commercial legs, which always carry ICAO ident pairs. No proprietary
registry and no per-airframe data is read.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import polars as pl

ICAO_CODE = re.compile(r"[A-Z0-9]{4}")

# OurAirports columns we read. Keep the projection explicit so a schema
# change upstream fails loudly instead of silently shifting columns.
REQUIRED = (
    "ident",
    "type",
    "name",
    "latitude_deg",
    "longitude_deg",
    "elevation_ft",
    "iso_country",
    "icao_code",
    "iata_code",
)


def _read_csv(source: bytes | Path) -> pl.DataFrame:
    if isinstance(source, Path):
        scan = pl.scan_csv(source, infer_schema_length=0)
    else:
        scan = pl.scan_csv(source, infer_schema_length=0)
    frame = scan.select(REQUIRED).collect()
    missing = [c for c in REQUIRED if c not in frame.columns]
    if missing:
        raise ValueError(f"airports.csv missing columns: {missing}")
    return frame


def load_airports(source: bytes | Path) -> pl.DataFrame:
    """Return a typed frame of airports keyed by ICAO code.

    Columns: ``icao_code``, ``iata_code``, ``country_iso2``, ``elev_ft``,
    ``latitude_deg``, ``longitude_deg``. Rows without a valid ICAO code
    are dropped. One row per ICAO code (the first clean entry wins).
    """
    frame = _read_csv(source)
    return (
        frame.lazy()
        .with_columns(
            pl.col("icao_code").str.to_uppercase().str.strip_chars().alias("icao_code"),
            pl.col("iata_code").str.to_uppercase().str.strip_chars().alias("iata_code"),
            pl.col("iso_country").str.to_uppercase().str.strip_chars().alias("country_iso2"),
            pl.col("elevation_ft").cast(pl.Float64, strict=False).alias("elev_ft"),
            pl.col("latitude_deg").cast(pl.Float64, strict=False).alias("latitude_deg"),
            pl.col("longitude_deg").cast(pl.Float64, strict=False).alias("longitude_deg"),
        )
        .filter(pl.col("icao_code").str.contains(r"^[A-Z0-9]{4}$"))
        .unique(subset=["icao_code"], keep="first", maintain_order=True)
        .select(
            "icao_code",
            "iata_code",
            "country_iso2",
            "elev_ft",
            "latitude_deg",
            "longitude_deg",
        )
        .collect()
    )


def reference_for(path: Path) -> dict:
    """SHA-256 and size record for the downloaded file bytes."""
    blob = path.read_bytes()
    return {"sha256": hashlib.sha256(blob).hexdigest(), "byte_size": len(blob)}


def rows_for_dimension(points: pl.DataFrame, start_sk: int = 1):
    """Yield ``(airport_sk, icao, iata, country, is_eu_eea, is_uk, elev, geom)``.

    ``is_eu_eea`` and ``is_uk_domestic`` are left ``None`` (unknown) here:
    the EEA/UK membership list is an owner decision recorded in the M3
    data-source register, not inferred from ISO codes inside this loader.
    """
    sk = start_sk
    for row in points.iter_rows(named=True):
        yield (
            sk,
            row["icao_code"],
            row["iata_code"] or None,
            row["country_iso2"] or None,
            None,
            None,
            row["elev_ft"],
            row["latitude_deg"],
            row["longitude_deg"],
        )
        sk += 1
