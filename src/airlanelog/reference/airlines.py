"""Airline designator loaders for the pre-Bronze callsign allowlist.

Two sources feed the list:

* OpenFlights ``airlines.dat`` (ODbL-1.0). We keep only airlines marked
  active whose ICAO designator is three upper-case letters. The file
  carries no reliable passenger/cargo flag, so the filter is "active and
  has a valid ICAO designator"; a documented name pattern is recorded but
  not used to drop rows, because cargo carriers are wanted too.
* A small reviewed list of cargo and freighter-conversion operators that
  OpenFlights either omits or marks inactive, held in
  ``seeds/designators.toml`` next to the M2 seed.

The loader writes a replaceable allowlist file (TOML) so a new OpenFlights
extract can be swapped in without code changes, and it returns the same
version/sha256 record shape the M2 run manifest stores.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import tomllib
from dataclasses import dataclass
from importlib.resources import files

ICAO_PATTERN = re.compile(r"[A-Z]{3}")
SEED_VERSION = "m3-1"
# OpenFlights columns: Airline ID, Name, Alias, IATA, ICAO, Callsign, Country, Active.
OPENFLIGHTS_COLUMNS = 8


@dataclass(frozen=True)
class Designator:
    code: str
    name: str
    country: str
    source: str


def load_openflights(raw: bytes) -> list[Designator]:
    """Filter airlines.dat to active airlines with a valid ICAO designator."""
    text = raw.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    out: dict[str, Designator] = {}
    for row in reader:
        if len(row) < OPENFLIGHTS_COLUMNS:
            continue
        _airline_id, name, _alias, _iata, icao, _callsign, country, active = row[:8]
        if active.strip().upper() != "Y":
            continue
        code = (icao or "").strip().upper()
        if not ICAO_PATTERN.fullmatch(code):
            continue
        if code in out:
            continue
        out[code] = Designator(code, name.strip(), country.strip(), "OpenFlights")
    return list(out.values())


def load_curated() -> list[Designator]:
    """Reviewed cargo and freighter-conversion operators kept in the repo."""
    raw = files("airlanelog").joinpath("seeds", "cargo_operators.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    return [
        Designator(r["code"].upper(), r["name"], r.get("country", ""), r.get("source", "curated"))
        for r in data["airlines"]
    ]


def load_allowlist() -> tuple[tuple[str, ...], dict]:
    """Read the replaceable allowlist file the M2 filter consumes."""
    raw = files("airlanelog").joinpath("seeds", "designators.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    codes = tuple(data["codes"])
    if len(set(codes)) != len(codes):
        raise ValueError("duplicate airline designator")
    return codes, {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}


def merge(*lists: list[Designator]) -> list[Designator]:
    """Union by code, OpenFlights first, curated entries fill gaps."""
    merged: dict[str, Designator] = {}
    for group in lists:
        for item in group:
            merged.setdefault(item.code, item)
    return [merged[code] for code in sorted(merged)]


def build_openflights_list(dest) -> dict:
    """Write a replaceable allowlist TOML from a local airlines.dat and return its ref."""
    from pathlib import Path

    path = Path(dest)
    merged = merge(load_openflights(path.read_bytes()), load_curated())
    lines = [
        f'version = "{SEED_VERSION}"',
        (
            'source = "OpenFlights airlines.dat (ODbL-1.0) active ICAO designators '
            'plus a reviewed cargo/freighter-conversion list. See '
            'docs/DATA_SOURCES.md."'
        ),
        "codes = [{}]".format(", ".join(f'"{d.code}"' for d in merged)),
        "",
    ]
    for d in merged:
        lines.append("[[airlines]]")
        lines.append(f'code = "{d.code}"')
        lines.append('name = "{}"'.format(d.name.replace('"', '\\"')))
        lines.append('country = "{}"'.format(d.country.replace('"', '\\"')))
        lines.append('source = "{}"'.format(d.source.replace('"', '\\"')))
        lines.append("")
    blob = "\n".join(lines).encode()
    return {"version": SEED_VERSION, "sha256": hashlib.sha256(blob).hexdigest(), "blob": blob}
