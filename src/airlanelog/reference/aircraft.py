"""Aircraft type registry for the aircraft dimension, at type level only.

This carries no owner fields and no per-airframe data. For each curated
ICAO type designator it records a seat count and an MTOW prior where a
public source exists; otherwise the value is ``NULL`` and the row is
flagged ``seat_prior_verified = FALSE`` / ``mtow_prior_verified = FALSE``.

The priors committed in ``seeds/aircraft_registry.toml`` were taken from
the OpenAP 2.6.2 aircraft parameter files (LGPL-3.0 code / GPL-3.0 data,
used here as a read-only reference) and cross-checked against manufacturer
type characteristics. Never the OpenSky database and never tar1090-db.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from importlib.resources import files

from . import load_types


@dataclass(frozen=True)
class TypeRegistryEntry:
    code: str
    seats: int | None
    mtow_kg: float | None
    seat_source: str
    mtow_source: str
    seat_verified: bool
    mtow_verified: bool


def load_registry() -> tuple[dict[str, TypeRegistryEntry], dict]:
    """Return the registry keyed by ICAO type, plus the version/digest ref."""
    raw = files("airlanelog").joinpath("seeds", "aircraft_registry.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    entries: dict[str, TypeRegistryEntry] = {}
    for row in data["types"]:
        code = row["code"].upper()
        if code in entries:
            raise ValueError(f"duplicate registry type {code}")
        entries[code] = TypeRegistryEntry(
            code=code,
            seats=row.get("seats"),
            mtow_kg=row.get("mtow_kg"),
            seat_source=row.get("seat_source", ""),
            mtow_source=row.get("mtow_source", ""),
            seat_verified=bool(row.get("seat_verified", False)),
            mtow_verified=bool(row.get("mtow_verified", False)),
        )
    ref = {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}
    return entries, ref


def validate_coverage() -> None:
    """Every allowlisted type must have a registry row (possibly all-NULL)."""
    codes, _rows, _ref = load_types()
    registry, _ = load_registry()
    missing = set(codes) - set(registry)
    if missing:
        raise ValueError(f"registry missing allowlisted types: {sorted(missing)}")
