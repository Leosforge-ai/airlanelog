"""ISO 14083 / CORSIA jet kerosene constants as a factor set separate from GLEC.

Combustion CO2 comes from the CORSIA fuel CO2 factor (kg CO2 per kg fuel). The upstream part is the CORSIA baseline
life cycle value for jet fuel (g CO2e per MJ) times the lower heating value, minus that combustion CO2, derived here
and never typed in. Values live in ``seeds/iso14083_corsia.toml`` together with their verification record.

``is_disaggregation_verified`` is TRUE only when that record is complete (see ``verification``). The row carries no
radiative-forcing basis (``rfi_co2_basis = 'UNAVAILABLE'``), so its RF columns stay empty even when verified.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from datetime import date
from importlib.resources import files

STANDARD_ID_ISO = "ISO14083_CORSIA"
ISO_FACTOR_SK = 2000
CONSTANTS = ("lhv_mj_per_kg", "ttw_co2_kg_per_kg", "wtw_g_co2e_per_mj")


@dataclass(frozen=True)
class IsoRow:
    factor_sk: int
    standard_id: str
    version: str
    basis: str
    fuel_pathway: str
    lhv_mj_per_kg: float
    ttw_co2_kg_per_unit: float
    ttw_co2e_kg_per_unit: float
    wtt_co2e_kg_per_unit: float
    is_disaggregation_verified: bool
    rfi_co2_basis: str
    source_doc_id: str
    source_row_ref: str


def _seed_bytes() -> bytes:
    return files("airlanelog").joinpath("seeds", "iso14083_corsia.toml").read_bytes()


def verification(data: dict) -> dict:
    """Evaluate the verification record of a parsed seed. ``status`` is VERIFIED only when ``problems`` is empty.

    Complete means: who verified and a valid ISO date; for each of the three constants exactly one entry whose value
    equals the constant in use, with a method, a unit and at least one source that names document, edition and locator.
    """
    fuel, record = data["jet_kerosene"], data.get("verification") or {}
    problems = []
    who, when = str(record.get("verified_by") or "").strip(), str(record.get("verified_on") or "").strip()
    if not who:
        problems.append("no verified_by")
    try:
        date.fromisoformat(when)
    except ValueError:
        problems.append("no valid verified_on date")
    entries = record.get("constant") or []
    out = []
    for name in CONSTANTS:
        found = [e for e in entries if e.get("name") == name]
        if len(found) != 1:
            problems.append(f"{name}: {len(found)} verification entries, expected one")
            continue
        entry = found[0]
        if entry.get("value") is None or float(entry["value"]) != float(fuel[name]):
            problems.append(f"{name}: the verified value differs from the value in use")
        for key in ("method", "unit"):
            if not str(entry.get(key) or "").strip():
                problems.append(f"{name}: no {key}")
        sources = entry.get("source") or []
        if not sources:
            problems.append(f"{name}: no source")
        for i, s in enumerate(sources, 1):
            missing = [k for k in ("document", "edition", "locator") if not str(s.get(k) or "").strip()]
            if missing:
                problems.append(f"{name}: source {i} has no {', '.join(missing)}")
        out.append(
            {
                "name": name,
                "value": fuel[name],
                "unit": entry.get("unit"),
                "method": entry.get("method"),
                "sources": [{k: s.get(k) for k in ("document", "edition", "locator")} for s in sources],
                "caveat": entry.get("caveat"),
            }
        )
    extra = sorted({e.get("name") for e in entries} - set(CONSTANTS))
    if extra:
        problems.append(f"entries for unknown constants: {', '.join(map(str, extra))}")
    return {"status": "VERIFIED" if not problems else "UNVERIFIED", "verified_by": who or None, "verified_on": when or None, "constants": out, "problems": problems}


def verification_record(raw: bytes | None = None) -> dict:
    """The verification record as published in the disclosure block and the audit bundle, with the seed digest."""
    raw = raw if raw is not None else _seed_bytes()
    return {**verification(tomllib.loads(raw.decode())), "seed_version": tomllib.loads(raw.decode())["version"], "seed_sha256": hashlib.sha256(raw).hexdigest()}


def load_row(raw: bytes | None = None) -> tuple[IsoRow, dict]:
    raw = raw if raw is not None else _seed_bytes()
    data = tomllib.loads(raw.decode())
    fuel = data["jet_kerosene"]
    lhv = float(fuel["lhv_mj_per_kg"])
    ttw = float(fuel["ttw_co2_kg_per_kg"])
    wtw = float(fuel["wtw_g_co2e_per_mj"]) * lhv / 1000
    if not (lhv > 0 and 0 < ttw < wtw):
        raise ValueError("inconsistent ISO 14083/CORSIA constants")
    checked = verification(data)
    ref = {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest(), "verification": checked["status"], "problems": checked["problems"]}
    row = IsoRow(
        factor_sk=ISO_FACTOR_SK,
        standard_id=STANDARD_ID_ISO,
        version=data["version"],
        basis="FUEL",
        fuel_pathway="JET_A1_FOSSIL",
        lhv_mj_per_kg=lhv,
        ttw_co2_kg_per_unit=ttw,
        # CO2 only. CH4 and N2O are not part of this constant set.
        ttw_co2e_kg_per_unit=ttw,
        wtt_co2e_kg_per_unit=wtw - ttw,
        is_disaggregation_verified=checked["status"] == "VERIFIED",
        rfi_co2_basis="UNAVAILABLE",
        source_doc_id=f"iso14083_corsia.toml@sha256:{ref['sha256']}",
        source_row_ref=fuel["source_ref"],
    )
    return row, ref
