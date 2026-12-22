"""Reviewed body class (narrowbody, widebody, regional) per ICAO type designator."""

from __future__ import annotations

import hashlib
import tomllib
from importlib.resources import files

from .aircraft import load_types

CLASSES = ("NARROWBODY", "WIDEBODY", "REGIONAL")


def load_body_classes() -> tuple[dict[str, str], dict]:
    raw = files("airlanelog").joinpath("seeds", "body_class.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    out: dict[str, str] = {}
    for row in data["types"]:
        if row["code"] in out:
            raise ValueError(f"duplicate body class for {row['code']}")
        if row["body_class"] not in CLASSES:
            raise ValueError(f"unknown body class for {row['code']}")
        out[row["code"]] = row["body_class"]
    codes, _rows, _ref = load_types()
    if set(out) != set(codes):
        raise ValueError("body classes and the type allowlist differ")
    return out, {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}
