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

import hashlib
from dataclasses import dataclass
from pathlib import Path

GLEC_STANDARD_ID = "GLEC_FRAMEWORK_V3_3"
# Pinned owner-supplied copies, received 2026-12-22 (docs/DATA_SOURCES.md).
GLEC_PDF_SHA256 = "1127a4db7c5820e3cda6ae2360c8ca5e426e7358594dcae54b90d9695ab483af"
# Version evidence only. The crosswalk contains no factor values.
GLEC_CROSSWALK_SHA256 = (
    "bbaf7e768646136dbffbb38d8e1ad9587cfcd55f720295610ba9f515222b54f4"
)
GLEC_DEFAULT_PATH = Path("data/reference/glec/glec-framework-2026.pdf")


def verify_glec_source(path: Path | str = GLEC_DEFAULT_PATH) -> str:
    """Hash the owner's Framework PDF. Raise if it is missing or differs."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"GLEC Framework PDF not found: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != GLEC_PDF_SHA256:
        raise ValueError("GLEC Framework PDF does not match the pinned SHA-256")
    return digest.hexdigest()


def source_doc_id(digest: str) -> str:
    return f"GLEC_Framework_v3.3@sha256:{digest}"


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
    ttw_co2e_kg_per_unit: float | None
    ttw_ch4_kg_per_unit: float | None
    ttw_n2o_kg_per_unit: float | None
    wtt_co2e_kg_per_unit: float | None
    rf_co2_multiplier: float | None
    is_disaggregation_verified: bool
    rfi_co2_basis: str
    source_doc_id: str
    source_row_ref: str


def rows_from_review(
    reviewed: list[dict], start_sk: int = 1000, source: Path | str = GLEC_DEFAULT_PATH
) -> list[GlecRow]:
    """Force every supplied GLEC row to unverified and structured.

    The pinned PDF is verified first, so no row exists without its source.
    Each input dict must supply ``source_row_ref`` and ``basis``; a missing
    or malformed entry raises, so a partial paste cannot silently load.
    """
    digest = verify_glec_source(source)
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
                ttw_co2e_kg_per_unit=entry.get("ttw_co2e_kg_per_unit"),
                ttw_ch4_kg_per_unit=entry.get("ttw_ch4_kg_per_unit"),
                ttw_n2o_kg_per_unit=entry.get("ttw_n2o_kg_per_unit"),
                wtt_co2e_kg_per_unit=entry.get("wtt_co2e_kg_per_unit"),
                rf_co2_multiplier=entry.get("rf_co2_multiplier"),
                # Deliberately hard-coded: never verified on load.
                is_disaggregation_verified=False,
                rfi_co2_basis=entry.get("rfi_co2_basis", "UNAVAILABLE"),
                source_doc_id=source_doc_id(digest),
                source_row_ref=entry["source_row_ref"],
            )
        )
        sk += 1
    return out
