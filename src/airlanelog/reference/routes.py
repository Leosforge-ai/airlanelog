"""CC0 VRS standing-data callsign routes: a hash-pinned offline reference.

Never fetched at run time. The caller supplies the local file, which must match
the digest pinned in ``seeds/route_inference.toml``. Routes are directional
airport sequences keyed by callsign.
"""

from __future__ import annotations

import gzip
import hashlib
import tomllib
from importlib.resources import files
from pathlib import Path


def load_params() -> dict:
    raw = files("airlanelog").joinpath("seeds", "route_inference.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    data["ref"] = {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}
    return data


def load_routes(path: Path | str, expected_sha256: str | None = None) -> tuple[dict, str]:
    """Return ({callsign: [ICAO, ...]}, file sha256). Raise on mismatch or ambiguity."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"route table not found: {path}")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != (expected_sha256 or load_params()["table"]["sha256"]):
        raise ValueError("route table does not match the pinned SHA-256")
    text = gzip.decompress(raw).decode("utf-8-sig") if raw[:2] == b"\x1f\x8b" else raw.decode("utf-8-sig")
    lines = text.splitlines()
    if [h.strip() for h in lines[0].split(",")] != ["Callsign", "Code", "Number", "AirlineCode", "AirportCodes"]:
        raise ValueError("unexpected route table header")
    routes: dict[str, list[str]] = {}
    ambiguous: set[str] = set()
    for line in lines[1:]:
        cells = line.split(",")
        if len(cells) != 5 or not cells[0]:
            continue
        seq = [a for a in cells[4].strip().split("-") if a]
        if len(seq) < 2 or any(len(a) != 4 for a in seq):
            continue
        call = cells[0].strip().upper()
        if call in routes and routes[call] != seq:
            ambiguous.add(call)
        routes[call] = seq
    # A callsign with two different sequences is ambiguous: never use it.
    for call in ambiguous:
        del routes[call]
    return routes, digest
