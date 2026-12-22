"""DESNZ 2026 no-RF factors. Gas contributions in the workbook are CO2e."""

from dataclasses import dataclass

from .factors import Factor

STANDARD_ID_DESNZ = "DESNZ_DEFRA_2026"
DESNZ_VERSION = "2026-flat-revised"
DESNZ_DOC_ID = "ghg-conversion-factors-2026-flat-format-revised"


@dataclass(frozen=True)
class FactorRow:
    factor_sk: int
    basis: str
    source_row_ref: str
    ttw_co2e_kg_per_unit: float
    wtt_co2e_kg_per_unit: float | None
    wtt_source_row_ref: str | None
    distance_band: str | None = None
    ttw_co2_kg_per_unit: float | None = None
    ttw_ch4_co2e_kg_per_unit: float | None = None
    ttw_n2o_co2e_kg_per_unit: float | None = None
    rf_co2_multiplier: float | None = None
    is_disaggregation_verified: bool = False
    rfi_co2_basis: str = "UNAVAILABLE"
    gwp_basis: str | None = None
    standard_id: str = STANDARD_ID_DESNZ
    version: str = DESNZ_VERSION
    source_doc_id: str = DESNZ_DOC_ID


# Source ID and unscaled cell value checked against the revised workbook.
# Do not confer verification on a different revision or an incomplete split.
_FUEL = {
    "kg CO2e": ("1_101_1009_15_1", 3178.3652),
    "kg CO2e of CO2 per unit": ("1_101_1009_15_2", 3149.67),
    "kg CO2e of CH4 per unit": ("1_101_1009_15_3", 2.1952),
    "kg CO2e of N2O per unit": ("1_101_1009_15_4", 26.5),
    "WTT": ("11_101_1009_15_1", 661.79468),
}


def desnz_rows(factors: list[Factor], start_sk: int = 1) -> list[FactorRow]:
    """One FUEL key carries Scope 1 and upstream Scope 3 per kg of fuel."""
    cells = {}
    for f in factors:
        if f.level3 != "Aviation turbine fuel" or f.uom != "tonnes" or f.column_text:
            continue
        if (f.scope, f.level1) == ("Scope 1", "Fuels"):
            key = f.ghg_unit
        elif (f.scope, f.level1, f.ghg_unit) == ("Scope 3", "WTT- fuels", "kg CO2e"):
            key = "WTT"
        else:
            continue
        if key in cells:
            raise ValueError("duplicate turbine cell")
        cells[key] = (f.source_row_ref, f.factor_2026)
    if not cells:
        return []
    if cells != _FUEL:
        raise ValueError("incomplete or changed turbine cells require verification")

    def per_kg(gas):
        return cells[gas][1] / 1000

    return [
        FactorRow(
            factor_sk=start_sk,
            basis="FUEL",
            source_row_ref=cells["kg CO2e of CO2 per unit"][0],
            wtt_source_row_ref=cells["WTT"][0],
            ttw_co2e_kg_per_unit=per_kg("kg CO2e"),
            ttw_co2_kg_per_unit=per_kg("kg CO2e of CO2 per unit"),
            ttw_ch4_co2e_kg_per_unit=per_kg("kg CO2e of CH4 per unit"),
            ttw_n2o_co2e_kg_per_unit=per_kg("kg CO2e of N2O per unit"),
            wtt_co2e_kg_per_unit=per_kg("WTT"),
            is_disaggregation_verified=True,
            rfi_co2_basis="SOURCE_EXACT",
            rf_co2_multiplier=1.7,
        )
    ]


_BANDS = (
    "Domestic, to/from UK",
    "Short-haul, to/from UK",
    "Long-haul, to/from UK",
    "International, to/from non-UK",
)


def defra_freight_rows(factors: list[Factor], start_sk: int = 200) -> list[FactorRow]:
    """One aggregate CO2e fallback per band. No gas mass or RF eligibility."""
    cells = {}
    for f in factors:
        if (f.scope, f.column_text, f.uom, f.ghg_unit) != (
            "Scope 3",
            "Without RF",
            "tonne.km",
            "kg CO2e",
        ):
            continue
        if f.level2 not in ("Freight flights", "WTT- freight flights"):
            continue
        key = (f.level2, f.level3)
        if key in cells or f.level3 not in _BANDS:
            raise ValueError("ambiguous freight band")
        cells[key] = f
    rows = []
    for index, band in enumerate(_BANDS):
        ttw = cells.get(("Freight flights", band))
        if ttw is None:
            continue
        wtt = cells.get(("WTT- freight flights", band))
        rows.append(
            FactorRow(
                factor_sk=start_sk + index,
                basis="TKM",
                distance_band=band,
                source_row_ref=ttw.source_row_ref,
                ttw_co2e_kg_per_unit=ttw.factor_2026,
                wtt_co2e_kg_per_unit=wtt.factor_2026 if wtt else None,
                wtt_source_row_ref=wtt.source_row_ref if wtt else None,
            )
        )
    return rows


def defra_passenger_rows(factors: list[Factor], start_sk: int = 210) -> list[FactorRow]:
    """Average-passenger Without-RF totals per passenger.km, one per UK band.

    Same rules as freight: an aggregate CO2e total with no gas split, no
    verification and no RF eligibility. The business-travel flights rows hold
    the Scope 3 totals and the WTT flights rows hold the upstream part.
    """
    cells = {}
    for f in factors:
        if (f.column_text, f.uom, f.ghg_unit, f.level4) != (
            "Without RF",
            "passenger.km",
            "kg CO2e",
            "Average passenger",
        ):
            continue
        if (f.level1, f.level2) not in (
            ("Business travel- air", "Flights"),
            ("WTT- business travel- air", "WTT- flights"),
        ):
            continue
        key = (f.level1, f.level3)
        if key in cells or f.level3 not in _BANDS:
            raise ValueError("ambiguous passenger band")
        cells[key] = f
    rows = []
    for index, band in enumerate(_BANDS):
        ttw = cells.get(("Business travel- air", band))
        if ttw is None:
            continue
        wtt = cells.get(("WTT- business travel- air", band))
        rows.append(
            FactorRow(
                factor_sk=start_sk + index,
                basis="PKM",
                distance_band=band,
                source_row_ref=ttw.source_row_ref,
                ttw_co2e_kg_per_unit=ttw.factor_2026,
                wtt_co2e_kg_per_unit=wtt.factor_2026 if wtt else None,
                wtt_source_row_ref=wtt.source_row_ref if wtt else None,
            )
        )
    return rows
