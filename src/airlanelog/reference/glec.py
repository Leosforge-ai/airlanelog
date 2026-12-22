"""GLEC Framework v3.3 factor rows, isolated and always unverified.

The GLEC Framework is publisher copyright: AirLaneLog never republishes
its tables. This module therefore does **not** carry any GLEC numbers in
the repository. Instead it accepts a reviewer-supplied list of rows (for
example typed in from the official crosswalk PDF during review) and turns
them into ``dim_factor_set`` candidates with
``is_disaggregation_verified = FALSE`` forced, so QA gate 5 blocks the run
until an owner visually confirms every row against the PDF.

If no reviewed rows are supplied the loader returns an empty list: the
SQL parity gate treats missing GLEC evidence as a blocking failure rather
than guessing values.
"""

from __future__ import annotations

from dataclasses import dataclass

GLEC_STANDARD_ID = "GLEC_FRAMEWORK_V3_3"


@dataclass(frozen=True)
class GlecRow:
    factor_sk: int
    standard_id: str
    version: str
    basis: str
    distance_band: str | None
    gwp_basis: str | None
    fuel_pathway: str | None
    ttw_co2_kg_per_unit: float | None
    ttw_ch4_kg_per_unit: float | None
    ttw_n2o_kg_per_unit: float | None
    wtt_co2e_kg_per_unit: float | None
    rf_co2_multiplier: float | None
    is_disaggregation_verified: bool
    rfi_co2_basis: str
    source_doc_id: str
    source_row_ref: str


def rows_from_review(reviewed: list[dict], start_sk: int = 1000) -> list[GlecRow]:
    """Force every supplied GLEC row to unverified and structured.

    Each input dict must supply ``source_row_ref`` and ``basis``; a missing
    or malformed entry raises, so a partial paste cannot silently load.
    """
    out: list[GlecRow] = []
    sk = start_sk
    for entry in reviewed:
        if "source_row_ref" not in entry or "basis" not in entry:
            raise ValueError("GLEC row needs source_row_ref and basis")
        out.append(
            GlecRow(
                factor_sk=entry.get("factor_sk", sk),
                standard_id=GLEC_STANDARD_ID,
                version=entry.get("version", "v3.3"),
                basis=entry["basis"],
                distance_band=entry.get("distance_band"),
                gwp_basis=entry.get("gwp_basis"),
                fuel_pathway=entry.get("fuel_pathway"),
                ttw_co2_kg_per_unit=entry.get("ttw_co2_kg_per_unit"),
                ttw_ch4_kg_per_unit=entry.get("ttw_ch4_kg_per_unit"),
                ttw_n2o_kg_per_unit=entry.get("ttw_n2o_kg_per_unit"),
                wtt_co2e_kg_per_unit=entry.get("wtt_co2e_kg_per_unit"),
                rf_co2_multiplier=entry.get("rf_co2_multiplier"),
                # Deliberately hard-coded: never verified on load.
                is_disaggregation_verified=False,
                rfi_co2_basis=entry.get("rfi_co2_basis", "UNAVAILABLE"),
                source_doc_id=entry.get("source_doc_id", "GLEC_Framework_v3.3"),
                source_row_ref=entry["source_row_ref"],
            )
        )
        sk += 1
    return out
