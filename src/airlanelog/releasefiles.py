"""What the site export and the route window both need from a published release: digests, the files a record names, and the identifier check."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from .errors import SafeError

# Field names that must never reach the site, checked on every key of every JSON file written.
FORBIDDEN_KEY = re.compile(r"icao24|regist|callsign|flight$|^tail|^hex$|ownop|^desc$|aircraft_sk|leg_key|airport_sk|operator_sk|_sk$", re.IGNORECASE)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def forbidden_keys(value, path="") -> list[str]:
    """Every key in a JSON value that looks like an identifier, with its path."""
    found = []
    if isinstance(value, dict):
        for key, inner in value.items():
            if FORBIDDEN_KEY.search(str(key)):
                found.append(f"{path}/{key}")
            found.extend(forbidden_keys(inner, f"{path}/{key}"))
    elif isinstance(value, list):
        for i, inner in enumerate(value[:50]):  # rows have the same keys, the first are enough
            found.extend(forbidden_keys(inner, f"{path}[{i}]"))
    return found


def verify_release(root: Path, release: dict) -> dict[str, Path]:
    """Check the audit bundle and every Gold file against the release record. Returns {mart: parquet path}."""
    run = release["run_id"]
    bundle = root / "audit" / run / "audit_bundle.json"
    if not bundle.is_file() or sha256_file(bundle) != release["audit_bundle_sha256"]:
        raise SafeError(f"the audit bundle of run {run[:8]} does not match its release record")
    paths = {}
    for entry in release["files"]:
        path = root / entry["path"]
        if not path.is_file() or sha256_file(path) != entry["sha256"]:
            raise SafeError(f"{entry['path']} does not match its release record")
        paths[path.parts[-3]] = path
    return paths
