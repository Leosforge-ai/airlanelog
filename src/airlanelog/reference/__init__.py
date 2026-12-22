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

# Every OpenAP 2.6.2 aircraft model file, lower-cased to ICAO designators.
# OpenAP is the same tool the fuel module will use, so an allowlist that
# cannot resolve an OpenAP model would silently drop fuel support. The set
# is asserted in tests against the installed OpenAP data directory.
OPENAP_TYPES = frozenset(
    c.upper()
    for c in (
        "a19n", "a20n", "a21n", "a318", "a319", "a320", "a321", "a332",
        "a333", "a343", "a359", "a388", "b37m", "b38m", "b39m", "b3xm",
        "b734", "b737", "b738", "b739", "b744", "b748", "b752", "b763",
        "b772", "b773", "b77w", "b788", "b789", "c550", "crj9", "e145",
        "e170", "e190", "e195", "e75l", "glf6",
    )
)


def _load(path):
    raw = path.read_bytes()
    return tomllib.loads(raw.decode())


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
    missing = OPENAP_TYPES - set(codes)
    if missing:
        raise ValueError(f"OpenAP types missing from allowlist: {sorted(missing)}")
    ref = {
        "version": data["version"],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    return codes, rows, ref
