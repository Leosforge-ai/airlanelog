"""The digest of a seed file that counts for "was this built with the same method".

The audit bundle of a run records the digest of every seed file. That digest is of the bytes, so adding an explanation to a seed (a `reason` or `evidence`
text, a comment, a different line order) changed it, and a window then refused to put days built before and after the edit together although no figure could
differ. The method digest here is of what the file *means*: the TOML is parsed, the keys that only explain (``TEXT_KEYS``) are dropped, and the rest is hashed in
one canonical form (sorted keys, no comments, no layout). A number, a list, a switch or any other key changes it; a comment, a reordered line or the wording of an
explanation does not.

Bundles written from now on carry both digests (``seed_digests`` of the bytes, as before, and ``seed_method_digests``). Bundles written before that carry only the
byte digest; ``seed_digest_history.toml`` maps every version of every seed that ever was in git to its method digest (made by scripts/seed_digest_history.py), so
an older run is compared by what its seeds meant. A byte digest that is not in the table stays what it was and mismatches, which is the safe direction.

A key may be added to ``TEXT_KEYS`` only if no code reads its value to compute anything: it explains, and fuel.py and disclosure.py only copy it into texts.
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from importlib.resources import files

# Keys of the seeds that explain and never decide. `reason`: why a type is not comparable. `evidence`: the check behind a calibration scale (fuel.py requires it to
# be there and non-empty, disclosure.py prints it).
TEXT_KEYS = frozenset({"reason", "evidence"})


def _strip(value):
    if isinstance(value, dict):
        # a text key is dropped only when its value is a string: a table, a list or a number under that name is data and counts
        return {k: _strip(v) for k, v in value.items() if not (k in TEXT_KEYS and isinstance(v, str))}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _tagged(value):
    """TOML dates and times, tagged with their type so that a date and a string that looks like it are not the same thing."""
    return {f"${type(value).__name__}": value.isoformat()}


def method_digest(text: str) -> str:
    """SHA-256 of the canonical form of a seed's TOML text without its text-only keys."""
    canonical = json.dumps(_strip(tomllib.loads(text)), sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=_tagged)
    return hashlib.sha256(canonical.encode()).hexdigest()


def current_method_digests() -> dict[str, str]:
    seeds = files("airlanelog").joinpath("seeds")
    return {p.name: method_digest(p.read_text()) for p in sorted(seeds.iterdir(), key=lambda p: p.name) if p.name.endswith(".toml") and p.name != HISTORY}


HISTORY = "seed_digest_history.toml"


def history() -> dict[str, dict[str, str]]:
    """{seed file: {sha256 of the bytes of a version: its method digest}} for every version in git up to the day this was introduced."""
    return tomllib.loads(files("airlanelog").joinpath("seeds", HISTORY).read_text()).get("versions", {})


def method_digests_of(bundle_inputs: dict, names: list[str]) -> dict[str, str]:
    """The method digest of each named seed as a run used it: from the bundle when it has them, else looked up from the byte digest it recorded."""
    recorded = bundle_inputs.get("seed_method_digests")
    if recorded and all(n in recorded for n in names):
        return {n: recorded[n] for n in names}
    table = history()
    return {n: table.get(n, {}).get(bundle_inputs["seed_digests"][n], bundle_inputs["seed_digests"][n]) for n in names}
