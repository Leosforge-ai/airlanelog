# Data sources and attribution

M1 streams adsb.lol tracks. M3 loads the reference data below. Licence
summaries, retrieval details and credits are recorded per source. Before
use, re-check the exact release and terms, record the version, retrieval
date and checksum, and keep credits visible with exports and published
data. Refer public ODbL database releases to H-01 for share-alike review.

## M3 reference sources (retrieved 2026-12-22)

Downloads live under `data/reference/` (gitignored). Only small excerpts
are committed, under `tests/fixtures/`.

### OurAirports

- URL: <https://davidmegginson.github.io/ourairports-data/airports.csv>
  (redirect of <https://ourairports.com/data/>).
- Licence: public domain. No mandatory credit; we credit OurAirports.
- SHA-256: `8de02b2b84e2188775173fc6b12e6efcc0a9f0266101df4171c5a2078d452f96`.
- Size: 12,791,881 bytes, 86,593 lines.
- Loaded: 10,793 airports with a valid four-character ICAO code, projected
  to `silver_star.dim_airport` (icao, iata, country, elevation, point) plus
  the `-1` sentinel. Existing codes keep their keys across refreshes.
  `silver_star.airport_source` records SHA-256, bytes, acquisition date
  and load time. The recorded snapshot has a known date. Supply
  `downloaded_on` for another file or its acquisition date remains NULL.
  A leg reference freezes the corresponding dimension row. Each download
  keeps its own coordinates in `silver_star.airport_snapshot`, keyed by
  source digest and airport key. Use that snapshot for new snapping runs.
  Coordinates are retained even without the optional spatial extension.
  `is_eu_eea` and `is_uk_domestic` stay NULL until the
  owner supplies the membership lists.

### OpenFlights airlines.dat

- URL: <https://raw.githubusercontent.com/jpatokal/openflights/master/data/airlines.dat>.
- Licence: ODbL-1.0. Credit: "Airline designators from OpenFlights,
  licensed under ODbL-1.0." Kept in [NOTICE](../NOTICE).
- SHA-256: `39be1a432e8b04ebc12860c29281c974a9cb52169c82b2456a835d66ab1548a1`.
- Size: 396,896 bytes, 6,162 lines.
- An active flag and a three-letter ICAO code are only the first screen.
  Require an exact code and operator name from the selected 135 passenger
  airlines in [passenger_operators.toml](../src/airlanelog/seeds/passenger_operators.toml).
  New or reassigned names fail closed. These are candidate scheduled or
  charter airlines, pending owner review. An FAA assignment cannot establish
  ongoing service or the purpose of an individual flight.
- [cargo_operators.toml](../src/airlanelog/seeds/cargo_operators.toml) adds
  nine freighter operators independently of unreliable OpenFlights flags.
  Each entry links both the [FAA three-letter identifier directory](https://www.faa.gov/air_traffic/publications/atpubs/cnt_html/chap3_section_3.html)
  and a carrier or airport source for cargo service, checked 2026-12-22.
  This includes [Cargolux Italia](https://www.cargolux-italia.com/) (ICV),
  [ASL Airlines Belgium](https://aslaviationholdings.com/companies/asl-airlines-belgium/) (TAY)
  and [DHL Air UK](https://www.dhl.com/content/dam/dhl/local/gb/core/documents/pdf/gb-dhl-express-gb-gender-pay-gap-report-2023.pdf#page=4) (DHK).
  A cargo operator may also fly passenger charters. Do not assign a leg
  purpose solely from this list.
- [M4 supplement](../src/airlanelog/seeds/supplement.toml) restores 22 passenger
  and eight cargo prefixes. Each row cites its identifier source, the FAA
  directory above or [Singapore IMDA for SQC](https://www.imda.gov.sg/-/media/imda/files/inner/archive/news-and-events/news_and_events_level2/20110524144938/annexb.pdf).
  The SQC evidence is historical. It does not confirm current independent
  operations. MSC is Air Cairo, a passenger airline. Neither is globally denied.
- Apply [54 explicit exclusions](../src/airlanelog/seeds/designator_exclusions.toml)
  last, including to manual additions. Each has a reason and source.
  Military, state, VIP, business, fractional, ambulance, helicopter, air taxi,
  training, virtual and defunct or ambiguous operators are out of scope.
  Any other operator lacking positive selection is excluded too.
- To reproduce [designators.toml](../src/airlanelog/seeds/designators.toml),
  run this check in the repository after obtaining the recorded download.

```python
from pathlib import Path
from airlanelog.reference.airlines import build_openflights_list

snapshot = Path("data/reference/airlines.dat")
built = build_openflights_list(snapshot)
assert built["blob"] == Path("src/airlanelog/seeds/designators.toml").read_bytes()
```

### DESNZ / DEFRA 2026 conversion factors

- URL: <https://www.gov.uk/government/publications/greenhouse-gas-reporting-conversion-factors-2026>,
  flat-format file
  `ghg-conversion-factors-2026-flat-format-revised.xlsx`
  (`https://assets.publishing.service.gov.uk/media/6a6c9748862aaf18d9c62ac9/ghg-conversion-factors-2026-flat-format-revised.xlsx`).
- Licence: OGL-UK-3.0. Credit: "Contains public sector information licensed
  under the Open Government Licence v3.0."
- SHA-256: `a9a455ab396dae226d510c7be6233748416d490c41a5d20f3dc7a0c45feecd5e`.
- Size: 515,426 bytes.
- Parser: verbatim, keeping the source `ID` cell as `source_row_ref`; tested
  against the hand-made excerpt [tests/fixtures/desnz_flat_excerpt.xlsx](../tests/fixtures/desnz_flat_excerpt.xlsx).
- Units: the file publishes each factor with a `UOM` (tonnes, litres, kWh)
  and a `GHG/Unit` gas split. The loader normalises the Scope-1 aviation
  turbine fuel per-`tonnes` cells to a **per-kg FUEL** basis (value / 1000).
  Per-litre and per-kWh cells are excluded. The mapper checks the
  workbook IDs and values for total, CO2, CH4, N2O and WTT before emitting
  a single FUEL row. Its CO2-only combustion value is the sole RF basis.
  The analytical multiplier comes from project methodology. The Scope 3
  WTT cell has its own source reference on that row.
- The total and CH4/N2O contributions are **CO2 equivalents**. Preserve them
  in `ttw_co2e_kg_per_unit`, `ttw_ch4_co2e_kg_per_unit` and
  `ttw_n2o_co2e_kg_per_unit`. Raw CH4/N2O mass and unverified GWP basis
  remain NULL. The total already includes those contributions.
- The parser retains both freight variants. The dimension loads only
  `Without RF` totals by tonne.km band, including matching WTT when present.
  All four official TKM rows have no combustion split, verification or RF
  multiplier. The fixture lacks freight WTT and leaves it NULL.
  Use these rows only as distance fallbacks. Gate 6 compares fuel only.
- Tests use the excerpt and optionally all 7,035 parsed rows from the
  official workbook in `data/reference/desnz-2026-flat.xlsx`.

### GLEC Framework v3.3

Metadata and hashes only. No GLEC table value is copied into any tracked
file. Cite page numbers instead.

- Smart Freight Centre, "Global Logistics Emissions Council Framework for
  Logistics Emissions Accounting and Reporting", v3.3 edition, revised and
  updated (October 2026), SFC-GUID-001 v3.3, ISBN 978-90-833629-0-8. No day
  is printed.
- Companion: Smart Freight Centre, "Crosswalk: GLEC Framework",
  SFC-PRO-004-2 v5, Edition 5, dated 26-11-2026. It describes changes and
  contains no factor values. It is version evidence only.
- Received from the owner on 2026-12-22. Stored only in
  `data/reference/glec/`, which is gitignored. Never committed, published or
  uploaded.
- Reuse terms (Framework page 6): reproduction for educational or
  non-profit purposes with acknowledgement. No resale or other commercial
  use without prior written permission from Smart Freight Centre. A
  commercial release of AirLaneLog output that relies on GLEC needs that
  written permission first.
- Pinned SHA-256:
  - `glec-framework-2026.pdf`: `1127a4db7c5820e3cda6ae2360c8ca5e426e7358594dcae54b90d9695ab483af`
  - `glec-framework-2026.md` (local conversion): `d62ce2d83f168db6513f3fe5e57bc59326553624049f2c53c5c65638c2e5801a`
  - `sfc-pro-004-2-v05-crosswalk-glec-framework.pdf`: `bbaf7e768646136dbffbb38d8e1ad9587cfcd55f720295610ba9f515222b54f4`
  - `sfc-pro-004-2-v05-crosswalk-glec-framework.md`: `8f65d5e2bc4d990ed3c0500a63e3f6c6eac705f854417f9b033ea6ede5b716e1`
- Relevant pages: air fuel factors 87, default air intensities 94-95,
  radiative forcing 35-36, allocation 31 and 37-38, distance factor 21-22,
  worked air example 131-133. The verification source is the Framework PDF,
  not the crosswalk.
- GLEC gives no radiative-forcing multiplier (pages 35-36). The 1.7 RFI
  multiplier is an analytical project choice and cannot be sourced from GLEC.
- `airlanelog.reference.glec` hashes the PDF before building any row and
  raises on a missing file or mismatch. The digest is stored in
  `source_doc_id` as `GLEC_Framework_v3.3@sha256:<digest>` and in the run
  manifest. Every row is forced to `is_disaggregation_verified = FALSE`
  until the owner confirms it against the PDF.

### VRS standing-data callsign routes

- Source: Virtual Radar Server standing data, github.com/vradarserver/standing-data
  (routes), licence **CC0-1.0** (repository LICENSE file). Used offline through the
  consolidated mirror `https://vrs-standing-data.adsb.lol/routes.csv.gz`, which
  republishes the same data. Credit as courtesy: "Route data: VRS standing-data
  (CC0), via vrs-standing-data.adsb.lol".
- Retrieved 2026-12-22, 4,578,766 bytes, SHA-256
  `8d1d7db40bc76a4e0a23da0adaf0945949ba108f53acd6f0c2b12b92d9b3c577`, 632,087 rows
  (callsign, airline code, flight number, ICAO airport sequence). Upstream HEAD at
  retrieval was commit `e59d77b2f62b65ff9a1fd4698d57d05900569e49`. The mirror was
  not diffed against that commit, so the file hash is the only pin.
- Stored only in `data/reference/vrs/` (gitignored). `airlanelog.reference.routes`
  refuses any file with another hash, and drops callsigns that carry two different
  sequences. The table has no validity dates, and callsigns are reused across seasons.
- Use: consistency-checked **inferred** endpoints only, never observed data, see
  [METHODOLOGY](METHODOLOGY.md#route-inference-m5b). Status: reference, accepted by the owner
  on 2026-12-22. Listed in the run manifest by digest.

### Load priors: BTS T-100, Eurostat, Statistics Canada, DESNZ Table 36

Used only for the layered passenger-load and cargo priors (owner decision 2026-12-23, design in the load-source research). Each file was
downloaded once on 2026-12-23 by `python -m airlanelog.reference.loadfetch`, is pinned by SHA-256 in `seeds/load_sources.toml`, lives in
`data/reference/loads/` (gitignored, 6 MB of zips and 45 MB of unpacked CSV) and is refused by `airlanelog build-priors` if the digest differs.
The priors file derived from them (`load_priors.parquet`) is small, deterministic and carries the digest in its manifest and in every run manifest.

| Source | What it gives | Reference period | Licence and credit |
| --- | --- | --- | --- |
| US DOT BTS T-100 Segment (All Carriers) | Seats per departure, passenger load factor, belly cargo and freighter payload by carrier, route and type, then carrier and type, type, and a body-class by distance default | October 2025 to September 2026 (two yearly downloads, window applied), both directions pooled, cells of at least 20 departures | US government work, no restriction (usa.gov/government-works). Credit: "Source: U.S. Department of Transportation, Bureau of Transportation Statistics, T-100 Segment (All Carriers), October 2025 to September 2026." BTS web-policy pages answered 403, so the licence rests on the BTS data catalogue entry and the usa.gov page. Foreign carriers appear only on segments that touch the US. |
| US DOT BTS Form 41 Schedules P-5.2 and P-5.1 (TranStats tables FMK and FMJ) | Fuel issued (gallons) and airborne hours per carrier and aircraft type, used only as a yardstick for the type-level fuel model (R0b), not published as data | 2025 quarter 4 to 2026 quarter 3, downloaded 2026-12-24 (not stored in the repository; the derived ratios are in `seeds/fuel_models.toml`) | US government work, no restriction (usa.gov/government-works). Credit: "Source: U.S. Department of Transportation, Bureau of Transportation Statistics, Form 41 Schedules P-5.1 and P-5.2, 2025 quarter 4 to 2026 quarter 3." Field definitions are in the TranStats download dictionary of each table (Z9210, Z6500). Fuel issued exceeds fuel burned in flight. |
| Eurostat avia_par_xx (33 reporting countries) | Route passenger load factor, passengers on board over seats, pooled over months and both directions | January to December 2024, the latest complete year the tables offer | CC BY 4.0 (Eurostat copyright notice). Credit: "Source: Eurostat, avia_par_<country> tables (extracted 2026-12-23), modified by AirLaneLog (aggregated to load factors). Eurostat has no responsibility for this use." avia_par_ba (candidate state, reuse exception) and avia_par_uk (ends 2019) are not used. No operator, no aircraft type, no seat split of cargo. |
| Statistics Canada table 23-10-0079-01 | National passenger load factor of major Canadian airlines (passenger-km over seat-km) | October 2025 to September 2026 | Statistics Canada Open Licence. Credit: "Adapted from Statistics Canada, Operating and financial statistics for major Canadian airlines, monthly (Table 23-10-0079-01), September 2026. This does not constitute an endorsement by Statistics Canada of this product." |
| DESNZ 2026 GHG conversion factors methodology paper, Table 36 | Last-resort average load factors 74.9% domestic, 83.3% short-haul, 81.3% long-haul | CAA statistics for 2023 | OGL-UK-3.0. Credit: "Contains public sector information licensed under the Open Government Licence v3.0. DESNZ GHG Conversion Factors 2026 methodology paper, Table 36 (page 96)." Page 93 gives the crude 3,700 km rule between short and long haul. The current DESNZ rule is region based and needs UK context. Domestic means one country here, UK only for DESNZ. |

Crosswalks (reviewed seeds): `seeds/bts_aircraft_types.toml` maps 60 BTS aircraft codes to Doc 8643 designators on the commercial allowlist
(source of codes and names: BTS lookup L_AIRCRAFT_TYPE, SHA-256 `4fdb4909c671582f0267a730b7a486cab218d2405076d95c344e4d4b2f77d4c4`).
Each row records the departures, seats per departure and top carriers behind it, and a code whose traffic contradicts its BTS label is mapped on the traffic (699 is labelled A321neo XLR and is the A321ceo).
Large codes that are deliberately not mapped are listed in the same seed under `[[unmapped]]` with a reason.
BTS IATA carrier codes map to ICAO designators through OpenFlights, only where exactly one allowlisted operator carries the IATA code. Airports map by OurAirports IATA code.
**Not included:** Japan MLIT domestic routes (the e-Stat file id of the research no longer resolves, the listing is JavaScript and its API needs an application id),
Brazil ANAC (licence unverified), Colombia Aerocivil (CC BY-SA), UK CAA (no resale), ICAO and IATA publications (non-commercial terms), Australia BITRE and India DGCA (not verified).

## Commercial admission lists

The [m3-2 types and m4-1 operators](../src/airlanelog/seeds/) cover 97 aircraft types and
174 airline prefixes. These are deliberately conservative and pending
owner review. Every observed callsign must qualify. Neither a type nor
a prefix alone proves commercial operation. Restart after versioned changes.
The manifest records both exact digests. A day admitted by different
rules cannot be reused.

Aircraft codes were checked against the fixed-wing entries in
[FAA JO 7360.1K](https://www.faa.gov/documentLibrary/media/Order/FAA_Order_JO_7360.1K_Aircraft_Type_Designators.pdf)
on 2026-12-22. Roles are provisional. The list includes MD82, MD83, MD88,
B732 and B462. It excludes business jets regardless of fuel-model support,
the destroyed A225, ambiguous military transports and uncertain variants.
Small-aircraft exclusions are conservative screening decisions.

| Code | Reason to exclude |
| --- | --- |
| C208 | Mixed private and utility use, even though some carry freight. |
| DHC6 | Mixed bush, utility and non-airline charter operations. |
| B190 | Corporate, private and commuter use overlap. |
| SW4 | Mixed executive and feeder operations. |
| E110 | Civil commuter and military or utility variants overlap. |

`dim_aircraft_type` holds one prior per type. The sole unknown aircraft
row remains in `dim_aircraft_scd2`. OpenAP matching belongs to M4 after
admission. ICAO Doc 8643 and configuration-specific seat counts remain
unverified.

**Type registry (since 2027-01).** `seeds/aircraft_registry.toml` holds 33 MTOW
priors from the FAA Aircraft Characteristics Database (US government
publication, `ACD_Data` sheet, column `MTOW_lb`, file modified 2025-01-03),
converted at 0.45359237 kg per lb and rounded to whole kilograms. The ACD
lists one value per ICAO designator and names the manufacturer manual as its
origin. It has no seat column. Seat priors come from the manufacturers (below).
The MTOW prior does not enter the emissions calculation. Earlier versions of the
registry (until 2026-12) held seat and MTOW values transcribed from OpenAP
2.6.2 data; nothing from OpenAP is in the registry now, and runs published
before then carry the seat basis `OPENAP_MAX`.

### Manufacturer seat priors (step 2 of the seat rule)

Seat order: (1) BTS T-100 seats observed for the type, (2) the manufacturer's typical seating for the type (`seat_basis` = `TYPE_SEAT_PRIOR`), (3) the T-100
class and distance default. Rule of step 2: the manufacturer's own published typical seating for the standard cabin of the type, typical two-class for mainline
jets and typical single-class for regional jets and turboprops where that is how the manufacturer publishes it, the three-class total where only that is
published (747-400, 747-8), never the maximum certified or exit-limit figure. Each value is in `seeds/aircraft_registry.toml` with its document, section and URL
(accessed 2027-01-01): Airbus Aircraft Characteristics (A318, A330), Boeing Airplane Characteristics for Airport Planning (737, 747, 757, 767, 777), Embraer E-Jets E2
Airport Planning Manual (E190-E2) and E195 specification sheet (single-class layout; the sheet is no longer on Embraer's site, read from the Internet Archive snapshot of 2025-07-07, SHA-256 in the seed), ATR 72-500 and 72-600 specification documents. Only the seat count, a fact, is taken; no text or figure is copied. Types without a
figure (SU95, and every type not listed) stay on step 3. Dedicated freighters take no seat prior.
**Note of 2027-01-01:** step 2 applies from the first day prepared after this change is merged. Days already published keep the seat count and the
seat basis they were published with.

## Inputs and references

| Source | Used for | Licence | Required credit (provisional) | Retrieval | Status |
| --- | --- | --- | --- | --- | --- |
| [adsb.lol globe_history](https://github.com/adsblol/globe_history_2026) | Primary commercial tracks | [ODbL-1.0](https://opendatacommons.org/licenses/odbl/1-0/) | Flight tracks derived from adsb.lol, licensed under ODbL-1.0. | Stream the specified split tar release over HTTPS or read existing local parts in order. Never store raw days. | M1 reader, terms unverified |
| [OpenAP 2.6.2](https://pypi.org/project/openap/2.6.2/) | Fuel flow (dependency, not bundled) | Code LGPL-3.0, data folder GPL-3.0 | OpenAP 2.6.2. Preserve upstream copyright and licence notices. | Install from PyPI via uv. Import only in the isolated fuel worker. Do not vendor model files. See the H-02 note on existing numeric priors. | Locked, terms unverified |
| [DESNZ / DEFRA conversion factors](https://www.gov.uk/government/collections/government-conversion-factors-for-company-reporting) | Isolated fallback and comparison | OGL-UK-3.0 | Contains public sector information licensed under the Open Government Licence v3.0. | 2026 flat-format XLSX downloaded and parsed; see [M3 sources](#desnz--defra-2026-conversion-factors). | M3 parser, terms unverified |
| [GLEC Framework](https://www.smartfreightcentre.org/) | Methodology reference | Publisher copyright, cite only | Smart Freight Centre, GLEC Framework v3.3, relevant section. | Loader hash-checks the owner's PDF and accepts reviewed rows only, all forced unverified. Never republish tables. Commercial use needs written SFC permission. | Reference, unverified |
| ISO 14083 | Boundaries and factor constants | Copyrighted standard | DIN EN ISO 14083:2024-06, applicable clause. | Consult authorised copy at a DIN Normen-Infopoint. | Reference, unverified |
| ICAO CORSIA and ISO 14083 | Primary fuel constants (`seeds/iso14083_corsia.toml`) | ICAO publication terms pending | ICAO, CORSIA, document title and edition. | Owner-verified on 2026-12-23 with a structured record in the seed: 3.16 kg/kg against ICAO CORSIA leaflets 9 and 3 and UK SI 2021/534 art. 28(5)(a); 89 g CO2e/MJ against ICAO document 07 (7th ed., Nov 2025) and the ICAO LCA supporting document v9; 43.1 MJ/kg by the owner against GLEC v3.3 printed page 87 (ISO 14083:2023 not read, other sources 42.7 to 44.1). Separate from GLEC. | Verified by the owner, caveats in the disclosure block |
| [OurAirports](https://ourairports.com/data/) | Airport coordinates and codes | Public domain | No mandatory credit expected. Credit OurAirports. | airports.csv downloaded and loaded; see [M3 sources](#ourairports). | M3 loader, public domain |
| [OpenFlights](https://openflights.org/data.php) | Airline designators for callsign allowlist | ODbL-1.0 | Airline designators from OpenFlights, licensed under ODbL-1.0. | airlines.dat downloaded and filtered; see [M3 sources](#openflights-airlinesdat). | M3 loader, ODbL-1.0 |
| [ERA5](https://cds.climate.copernicus.eu/) | Optional wind correction | CC BY 4.0 expected for current CDS releases, pending dataset-specific verification | Copernicus Climate Change Service, ERA5. Confirm year and disclaimer. | At M3 check the exact Copernicus Climate Data Store release, licence and attribution before requesting hourly winds. | Optional, unverified |

## Classification and allocation references

Document each selected edition, rights and field provenance. Leave unsupported
values unknown and block calculations that require missing inputs.

| Source | Used for | Licence | Required credit (provisional) | Retrieval | Status |
| --- | --- | --- | --- | --- | --- |
| ICAO Doc 8643, Aircraft Type Designators | Validate `doc8643_typecode` | ICAO terms pending | ICAO, Doc 8643, edition. | Consult official type designator directory. | Unverified |
| Project commercial type list | Pre-Bronze type allowlist | Project rules, upstream rights pending | AirLaneLog, list version and supporting sources. | Manually review Doc 8643 types against manufacturer aircraft specifications and documented airline fleet use. Record evidence per inclusion. | M3 selection, owner review pending |
| [FAA Aircraft Characteristics Database](https://www.faa.gov/airports/engineering/aircraft_char_database) | `mtow_kg` priors of the type registry | US government publication | FAA, Aircraft Characteristics Database. | File `aircraft_data.xlsx` (modified 2025-01-03) read as data, kept out of git. | Used, unverified |
| Manufacturer aircraft specifications | Check commercial type and `mtow_kg` by variant | Manufacturer terms pending | Manufacturer, model, document revision and page. | Consult official planning manuals and compare with OpenAP aircraft parameters in the fuel module. | Unverified |
| Airline fleet publications and seat maps | Validate commercial use, `seats_installed` and cabin mix | Airline terms pending | Airline, aircraft configuration, publication date. | Consult operator fleet pages and configuration charts. Require a verified configuration match for installed seats. | Unverified |
| IATA RP 1726 and RP 1678 | Passenger and freight allocation references | IATA copyright, access terms pending | IATA, recommended practice number and edition. | Consult authorised editions and check applicable sections. | Unverified |
| ICAO ICEC published methodology | Furnishings correction reference only | ICAO publication terms pending | ICAO Carbon Emissions Calculator Methodology, verified edition and section. | Consult official method document, candidate version 13.1. Exclude API and outputs. | Unverified |

## Validation benchmarks

| Source | Used for | Licence | Required credit (provisional) | Retrieval | Status |
| --- | --- | --- | --- | --- | --- |
| EASA Flight Emissions Label | Compare route estimates | EASA reuse terms pending | EASA, Flight Emissions Label, reporting period. | Obtain label CSV from EASA. | Unverified |
| EU ETS per-operator totals | Compare annual totals within matching coverage | EU registry reuse terms pending | European Commission, EU ETS verified aviation emissions, reporting year. | Download annual verified emissions report from the Union Registry. | Unverified |
| EEA EMEP/EEA guidebook calculators | Check model estimates by type and distance | CC BY 4.0 | EEA, EMEP/EEA air pollutant emission inventory guidebook, aviation calculator, edition, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Identify changes. | Obtain aviation calculator workbooks from the guidebook annexes. | Unverified |
| ICAO Aircraft Engine Emissions Databank | Check idle flow for taxi fuel | Databank reuse terms pending | ICAO Aircraft Engine Emissions Databank, release and engine entry. | Obtain release spreadsheet from EASA. | Unverified |

## Not used

These exclusions apply even to fallbacks. No retrieval or attribution is planned.

| Source | Reason for exclusion |
| --- | --- |
| OpenSky aircraft database | Aircraft registry enrichment is unnecessary for trace-based screening and introduces privacy and reuse concerns. |
| tar1090-db as a separate source | Trace fields already supply the screening inputs. Avoid extra identity enrichment. |
| EUROCONTROL SET | Licence forbids comparisons between aircraft types or operators. |
| ICAO ICEC API | Non-commercial use only, with no storing or publishing results. |
| EEA/EMEP LTO emissions calculator (Annex X, 2023) | Opened for validation and rejected: every sheet is marked "©EUROCONTROL 2023. All rights reserved" and forbids use for comparative analysis of fuel efficiency or emissions across aircraft models. The downloaded copy was deleted. |
| EUROCONTROL ADRR | Restricted research access and reuse conditions do not fit reproducible public outputs. |
| EUROCONTROL AEM / IMPACT / BADA | Access and redistribution rights have not been established for this project. |
