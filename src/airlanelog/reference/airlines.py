"""Fail-closed commercial callsign admission from pinned operator identities."""

import csv
import hashlib
import io
import json
import re
import tomllib
from dataclasses import asdict, dataclass
from importlib.resources import files
from pathlib import Path

ICAO_PATTERN = re.compile(r"[A-Z]{3}")
SEED_VERSION = "m4-1"


@dataclass(frozen=True)
class Designator:
    code: str
    name: str
    country: str
    source: str


def _seed(name):
    return tomllib.loads(
        files("airlanelog")
        .joinpath("seeds", name + ".toml")
        .read_text(encoding="utf-8")
    )


def exclusions() -> set[str]:
    rows = _seed("designator_exclusions")["exclusions"]
    if not all(
        r["reason"] and r["source"] and ICAO_PATTERN.fullmatch(r["code"]) for r in rows
    ):
        raise ValueError("invalid designator exclusion")
    return {r["code"] for r in rows}


def load_openflights(raw: bytes) -> list[Designator]:
    """Only approved passenger code/name pairs can survive the active-code filter."""
    wanted = _seed("passenger_operators")["operators"]
    out = {}
    for row in csv.reader(io.StringIO(raw.decode("utf-8"))):
        if len(row) != 8 or row[7].strip() != "Y":
            continue
        code, name = row[4].strip(), row[1].strip()
        if ICAO_PATTERN.fullmatch(code) and wanted.get(code) == name:
            out[code] = Designator(
                code, name, row[6].strip(), "OpenFlights / passenger_operators.toml"
            )
    return list(out.values())


def load_curated() -> list[Designator]:
    operators = []
    for r in _seed("cargo_operators")["airlines"]:
        if not (
            ICAO_PATTERN.fullmatch(r["code"])
            and r["source"]
            and r["cargo_source"]
            and r["checked"]
            and r["reason"]
        ):
            raise ValueError("incomplete cargo evidence")
        operators.append(
            Designator(r["code"], r["name"], r["country"], "cargo_operators.toml")
        )
    return operators


def supplement() -> list[Designator]:
    return [
        Designator(r["code"], r["name"], r["country"], r["source"])
        for r in _seed("supplement")["airlines"]
    ]


def merge(*lists: list[Designator]) -> list[Designator]:
    """Apply the deny list last, even to manually supplied additions."""
    merged = {d.code: d for group in lists for d in group}
    return [merged[k] for k in sorted(merged.keys() - exclusions())]


def load_allowlist() -> tuple[tuple[str, ...], dict]:
    raw = files("airlanelog").joinpath("seeds", "designators.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    codes = tuple(data["codes"])
    approved = _seed("passenger_operators")["operators"] | {
        d.code: d.name for d in load_curated() + supplement()
    }
    if not codes or len(set(codes)) != len(codes) or set(codes) & exclusions():
        raise ValueError("empty, duplicate or excluded airline designator")
    if [r["code"] for r in data["airlines"]] != list(codes) or any(
        approved.get(r["code"]) != r["name"] for r in data["airlines"]
    ):
        raise ValueError("unreviewed operator identity")
    return codes, {
        "version": data["version"],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def build_openflights_list(source: Path) -> dict:
    """Return deterministic TOML bytes from a local OpenFlights snapshot and packaged decisions."""
    raw = Path(source).read_bytes()
    merged = merge(load_openflights(raw), load_curated(), supplement())
    lines = [
        f'version = "{SEED_VERSION}"',
        'source = "OpenFlights (ODbL-1.0), passenger and cargo selections minus exclusions. Owner review pending."',
        f'openflights_sha256 = "{hashlib.sha256(raw).hexdigest()}"',
        "codes = " + json.dumps([d.code for d in merged]),
    ]
    for item in merged:
        lines.extend(["", "[[airlines]]"])
        lines.extend(
            f"{k} = {json.dumps(v, ensure_ascii=False)}"
            for k, v in asdict(item).items()
        )
    blob = ("\n".join(lines) + "\n").encode()
    return {
        "version": SEED_VERSION,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "blob": blob,
    }
