"""Curated aircraft type designators for the pre-Bronze allowlist.

The list lives in ``seeds/types.toml`` next to the M1/M2 seed. That file
feeds both the M2 trace filter (which reads ``codes``) and the M3
reference loaders (which read per-row provenance). No production maths
belongs here: this module only supplies static reference facts and the
parsing helpers the loaders and tests share.
"""

from __future__ import annotations

import tomllib
from importlib.resources import files


def load_types():
    """Return ``(codes, rows, ref)`` for the curated type list.

    ``codes`` keeps the flat tuple the M2 filter expects. ``rows`` carries
    one dict per type with at least ``code``, ``name``, ``role`` and
    ``source``, so a reviewer can see why each designator is included.
    ``ref`` is the version/digest record the run manifest stores.
    """
    import hashlib

    path = files("airlanelog").joinpath("seeds", "types.toml")
    raw = path.read_bytes()
    data = tomllib.loads(raw.decode())
    codes = tuple(data["codes"])
    rows = tuple(data["aircraft"])
    if len(set(codes)) != len(codes):
        raise ValueError("duplicate type designator")
    if len(codes) != len(rows):
        raise ValueError("type rows do not match codes")
    if {row["code"] for row in rows} != set(codes):
        raise ValueError("type rows do not cover codes")
    if any(
        row["role"] not in {"PAX", "PAX_FREIGHTER", "FREIGHTER", "REGIONAL"}
        for row in rows
    ):
        raise ValueError("non-commercial aircraft role")
    ref = {
        "version": data["version"],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    return codes, rows, ref
