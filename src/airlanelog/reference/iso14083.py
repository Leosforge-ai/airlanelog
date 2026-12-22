"""ISO 14083 / CORSIA jet kerosene constants as a factor set separate from GLEC.

Combustion CO2 comes from the CORSIA fuel CO2 factor (kg CO2 per kg fuel). The
upstream part is the CORSIA baseline life cycle value for jet fuel (g CO2e per MJ)
times the lower heating value, minus that combustion CO2. Values live in ``seeds/iso14083_corsia.toml`` with their provenance. They are
loaded with ``is_disaggregation_verified = FALSE``: not GLEC-verified and not
yet visually checked against the ISO publication, so gate 5 keeps them out of
any radiative-forcing row. The upstream kg per kg is derived here, never typed in.
"""

from __future__ import annotations

import hashlib
import tomllib
from dataclasses import dataclass
from importlib.resources import files

STANDARD_ID_ISO = "ISO14083_CORSIA"
ISO_FACTOR_SK = 2000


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


def load_row() -> tuple[IsoRow, dict]:
    raw = files("airlanelog").joinpath("seeds", "iso14083_corsia.toml").read_bytes()
    data = tomllib.loads(raw.decode())
    fuel = data["jet_kerosene"]
    lhv = float(fuel["lhv_mj_per_kg"])
    ttw = float(fuel["ttw_co2_kg_per_kg"])
    wtw = float(fuel["wtw_g_co2e_per_mj"]) * lhv / 1000
    if not (lhv > 0 and 0 < ttw < wtw):
        raise ValueError("inconsistent ISO 14083/CORSIA constants")
    ref = {"version": data["version"], "sha256": hashlib.sha256(raw).hexdigest()}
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
        # Never verified on load, whatever the file says.
        is_disaggregation_verified=False,
        rfi_co2_basis="UNAVAILABLE",
        source_doc_id=f"iso14083_corsia.toml@sha256:{ref['sha256']}",
        source_row_ref=fuel["source_ref"],
    )
    return row, ref
