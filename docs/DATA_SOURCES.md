# Data sources and attribution

M1 streams adsb.lol tracks. The reference loaders are still planned. All licence
summaries, retrieval details and proposed credits below are **unverified**
against official documents, including the exclusion reasons. Before use,
check the exact release and terms, record the version, retrieval date and
checksum, and replace provisional credits with the required wording. Keep
credits visible with exports and published data. Refer public ODbL database
releases to H-01 for share-alike review.

## M1 seed lists

[Packaged TOML files](../src/airlanelog/seeds/) contain the versioned `seed-1`
lists. Both are manually selected subsets of the local sizing spike
(`9814452`, `spike/ingest.py`, `TYPES_TEXT` and `OPS_TEXT`). The 23 types
cover selected Airbus and Boeing airliners and freighter variants plus
MD11. The 12 airline prefixes cover selected passenger and cargo operators
including cargo operators FedEx and UPS. A type alone cannot establish commercial use.

These seeds were reviewed against the spike code only. No OpenFlights
extract or official ICAO directory was imported or verified. The original
upstream provenance of the spike lists remains unverified. Missing entries
produce deliberate false negatives. M3 must verify the types, operators,
licensing and attribution before expanding coverage. Update the source, codes and version in each changed TOML file and restart the process. Each new manifest records both versions and SHA-256 digests of the exact file bytes. The filter version tracks code changes separately.

## Inputs and references

| Source | Used for | Licence | Required credit (provisional) | Retrieval | Status |
| --- | --- | --- | --- | --- | --- |
| [adsb.lol globe_history](https://github.com/adsblol/globe_history_2026) | Primary commercial tracks | [ODbL-1.0](https://opendatacommons.org/licenses/odbl/1-0/) | Flight tracks derived from adsb.lol, licensed under ODbL-1.0. | Stream the specified split tar release over HTTPS or read existing local parts in order. Never store raw days. | M1 reader, terms unverified |
| [OpenAP 2.6.2](https://pypi.org/project/openap/2.6.2/) | Fuel flow | Code LGPL-3.0, data folder GPL-3.0 | OpenAP 2.6.2. Preserve upstream copyright and licence notices. | Install from PyPI via uv. Import only in the future fuel module. Never copy upstream code or data into the repository. | Locked, terms unverified |
| [DESNZ / DEFRA conversion factors](https://www.gov.uk/government/collections/government-conversion-factors-for-company-reporting) | Isolated fallback and comparison | OGL-UK-3.0 | Contains public sector information licensed under the Open Government Licence v3.0. | Download annual flat-format XLSX from GOV.UK and verify revision and row references. | Planned, unverified |
| [GLEC Framework](https://www.smartfreightcentre.org/) | Methodology reference | Publisher copyright, cite only | Smart Freight Centre, GLEC Framework v3.3, relevant section. | Consult official PDF and crosswalk visually. Never republish tables. | Reference, unverified |
| ISO 14083 | Boundaries and factor constants | Copyrighted standard | DIN EN ISO 14083:2024-06, applicable clause. | Consult authorised copy at a DIN Normen-Infopoint. | Reference, unverified |
| ICAO CORSIA | Fuel constants | ICAO publication terms pending | ICAO, CORSIA, document title and edition. | Consult ICAO baseline fuel lifecycle documents and verify units. | Reference, unverified |
| [OurAirports](https://ourairports.com/data/) | Airport coordinates and codes | Public domain | No mandatory credit expected. Credit OurAirports. | Download airports.csv. | Planned, unverified |
| [OpenFlights](https://openflights.org/data.php) | Airline designators for callsign allowlist | ODbL-1.0 | Airline designators from OpenFlights, licensed under ODbL-1.0. | Download airlines.dat and validate ICAO designators before use. | Planned, unverified |
| [ERA5](https://cds.climate.copernicus.eu/) | Optional wind correction | CC BY 4.0 expected for current CDS releases, pending dataset-specific verification | Copernicus Climate Change Service, ERA5. Confirm year and disclaimer. | At M3 check the exact Copernicus Climate Data Store release, licence and attribution before requesting hourly winds. | Optional, unverified |

## Classification and allocation references

These are candidates. At M3 document each selected edition, rights and
field provenance. Leave unsupported values unknown and block calculations
that require missing inputs.

| Source | Used for | Licence | Required credit (provisional) | Retrieval | Status |
| --- | --- | --- | --- | --- | --- |
| ICAO Doc 8643, Aircraft Type Designators | Validate `doc8643_typecode` | ICAO terms pending | ICAO, Doc 8643, edition. | Consult official type designator directory. | Unverified |
| Project commercial type list | Pre-Bronze type allowlist | Project rules, upstream rights pending | AirLaneLog, list version and supporting sources. | Manually review Doc 8643 types against manufacturer aircraft specifications and documented airline fleet use. Record evidence per inclusion. | M1 seed, unverified |
| Manufacturer aircraft specifications | Check commercial type and `mtow_kg` by variant | Manufacturer terms pending | Manufacturer, model, document revision and page. | Consult official planning manuals and compare with OpenAP aircraft parameters in the fuel module. | Unverified |
| Airline fleet publications and seat maps | Validate commercial use, `seats_installed` and cabin mix | Airline terms pending | Airline, aircraft configuration, publication date. | Consult operator fleet pages and configuration charts. Require a verified configuration match for installed seats. | Unverified |
| Airline traffic reports and official aviation statistics | Passenger and cargo priors in `dim_load_prior` | Report-specific terms pending | Publisher, report, period and table. | Review aggregate traffic and capacity releases for matching routes, seasons and aircraft roles. | Selection pending, unverified |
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
| EUROCONTROL ADRR | Restricted research access and reuse conditions do not fit reproducible public outputs. |
| EUROCONTROL AEM / IMPACT / BADA | Access and redistribution rights have not been established for this project. |
