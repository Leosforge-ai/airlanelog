"""Map parsed DESNZ rows and GLEC placeholder rows into ``dim_factor_set``.

The DuckDB schema stores TTW and WTT factors per *unit* where the unit is
the factor-set ``basis`` (FUEL means per kg of fuel). The DESNZ flat file
publishes aviation turbine fuel per ``tonnes``, ``litres`` and ``kWh``, so
this mapper states the conversion explicitly instead of hiding it:

* ``basis = 'FUEL'`` rows are normalised to **kg of fuel**. A per-tonne
  value is divided by 1000; a per-litre value is *not* converted (the
  owner must supply the fuel density before a per-litre basis is used), so
  per-litre and per-kWh rows are skipped by default and recorded as
  available-but-unused in the data-source register.
* TKM / PKM rows keep the published per-tonne-km / per-passenger-km value.

GLEC and other methodology rows never copy a table into the repo. Only
rows the docs permit are loaded, always with
``is_disaggregation_verified = FALSE`` until an owner checks them against
the official PDF.
"""

from __future__ import annotations

from dataclasses import dataclass

from .factors import Factor

STANDARD_ID_DESNZ = "DESNZ_DEFRA_2026"
DESNZ_VERSION = "2026-flat-revised"
DESNZ_DOC_ID = "ghg-conversion-factors-2026-flat-format-revised"


@dataclass(frozen=True)
class FactorRow:
    factor_sk: int
    standard_id: str
    version: str
    basis: str
    distance_band: str | None
    gwp_basis: str | None
    fuel_pathway: str | None
    lhv_mj_per_kg: float | None
    ttw_co2_kg_per_unit: float | None
    ttw_ch4_kg_per_unit: float | None
    ttw_n2o_kg_per_unit: float | None
    wtt_co2e_kg_per_unit: float | None
    co2_biogenic_kg_per_unit: float | None
    rf_co2_multiplier: float | None
    is_disaggregation_verified: bool
    rfi_co2_basis: str
    source_doc_id: str
    source_row_ref: str
    effective_from: str | None = None
    effective_to: str | None = None


def _aviation_turbine_fuel_rows(factors: list[Factor]) -> dict:
    """Group the 20 aviation-turbine-fuel cells by UOM and gas."""
    grouped: dict[str, dict[str, Factor]] = {}
    for f in factors:
        if f.level3.lower() != "aviation turbine fuel":
            continue
        if f.scope != "Scope 1":
            # Scope 3 WTT is handled separately below.
            continue
        bucket = grouped.setdefault(f.uom, {})
        bucket[f.ghg_unit] = f
    return grouped


def desnz_rows(factors: list[Factor], start_sk: int = 1) -> list[FactorRow]:
    """Build FUEL-basis factor rows from the verified Scope-1 turbine cells.

    Only the per-``tonnes`` UOM is normalised to kg. Per-litre and per-kWh
    rows are intentionally not emitted; they are listed in the data-source
    register as present in the source but unused pending an owner decision.
    """
    rows: list[FactorRow] = []
    sk = start_sk
    grouped = _aviation_turbine_fuel_rows(factors)
    tonnes = grouped.get("tonnes")
    if not tonnes:
        return rows
    co2 = tonnes.get("kg CO2e of CO2 per unit")
    ch4 = tonnes.get("kg CO2e of CH4 per unit")
    n2o = tonnes.get("kg CO2e of N2O per unit")

    def per_kg(cell: Factor | None) -> tuple[float | None, str | None]:
        if cell is None:
            return None, None
        return cell.factor_2026 / 1000.0, cell.source_row_ref

    ttw_co2, ref_co2 = per_kg(co2)
    ttw_ch4, _ = per_kg(ch4)
    ttw_n2o, _ = per_kg(n2o)
    if ttw_co2 is None:
        return rows
    rows.append(
        FactorRow(
            factor_sk=sk,
            standard_id=STANDARD_ID_DESNZ,
            version=DESNZ_VERSION,
            basis="FUEL",
            distance_band=None,
            gwp_basis="AR5_100",
            fuel_pathway="JET_A1_FOSSIL",
            lhv_mj_per_kg=None,
            ttw_co2_kg_per_unit=ttw_co2,
            ttw_ch4_kg_per_unit=ttw_ch4,
            ttw_n2o_kg_per_unit=ttw_n2o,
            wtt_co2e_kg_per_unit=None,
            co2_biogenic_kg_per_unit=None,
            rf_co2_multiplier=None,
            is_disaggregation_verified=True,
            rfi_co2_basis="SOURCE_EXACT",
            source_doc_id=DESNZ_DOC_ID,
            source_row_ref=ref_co2 or "",
        )
    )
    return rows


def desnz_wtt_rows(factors: list[Factor], start_sk: int = 100) -> list[FactorRow]:
    """WTT (well-to-tank) aviation turbine fuel row, Scope 3, per tonnes."""
    rows: list[FactorRow] = []
    for f in factors:
        if (
            f.scope == "Scope 3"
            and f.level3.lower() == "aviation turbine fuel"
            and f.uom == "tonnes"
            and f.ghg_unit == "kg CO2e"
        ):
            rows.append(
                FactorRow(
                    factor_sk=start_sk,
                    standard_id=STANDARD_ID_DESNZ,
                    version=DESNZ_VERSION,
                    basis="FUEL",
                    distance_band=None,
                    gwp_basis="AR5_100",
                    fuel_pathway="JET_A1_FOSSIL",
                    lhv_mj_per_kg=None,
                    ttw_co2_kg_per_unit=None,
                    ttw_ch4_kg_per_unit=None,
                    ttw_n2o_kg_per_unit=None,
                    wtt_co2e_kg_per_unit=f.factor_2026 / 1000.0,
                    co2_biogenic_kg_per_unit=None,
                    rf_co2_multiplier=None,
                    is_disaggregation_verified=True,
                    rfi_co2_basis="UNAVAILABLE",
                    source_doc_id=DESNZ_DOC_ID,
                    source_row_ref=f.source_row_ref,
                )
            )
    return rows


def defra_freight_rows(factors: list[Factor], start_sk: int = 200) -> list[FactorRow]:
    """Freight-flight TKM rows (without RF) for the parity comparison table."""
    rows: list[FactorRow] = []
    sk = start_sk
    for f in factors:
        if f.level2.lower() != "freight flights":
            continue
        if f.uom != "tonne.km" or f.ghg_unit != "kg CO2e":
            continue
        band = f.level3 or None
        rows.append(
            FactorRow(
                factor_sk=sk,
                standard_id=STANDARD_ID_DESNZ,
                version=DESNZ_VERSION,
                basis="TKM",
                distance_band=band,
                gwp_basis="AR5_100",
                fuel_pathway="JET_A1_FOSSIL",
                lhv_mj_per_kg=None,
                ttw_co2_kg_per_unit=f.factor_2026,
                ttw_ch4_kg_per_unit=None,
                ttw_n2o_kg_per_unit=None,
                wtt_co2e_kg_per_unit=None,
                co2_biogenic_kg_per_unit=None,
                rf_co2_multiplier=None,
                is_disaggregation_verified=True,
                rfi_co2_basis="SOURCE_EXACT",
                source_doc_id=DESNZ_DOC_ID,
                source_row_ref=f.source_row_ref,
            )
        )
        sk += 1
    return rows
