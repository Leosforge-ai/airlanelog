# AirLaneLog milestones

Mark a milestone done only after its checks pass and Claude approves the final branch.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| M0 Foundation | Done | Locked uv package, licence and source register, import isolation test and Ruff pass. |
| M1 Pre-Bronze filter and ingest | Done | Stream synthetic split archives without raw storage. Test every exclusion, missing fields, corrupt records, mixed ground altitude and reconciled drop counts. |
| M2 Schema and 14 QA gates | Done | Exercise all [14 gates](docs/ARCHITECTURE.md) on valid and corrupted fixtures. Verify sentinels, blank disclosure and Gold identity boundaries. |
| M3 Reference data loaders | Review pending | Verify source terms, versions, hashes, commercial type and designator lists, airport data and official factor references. |
| M4 Legs and fuel | Review pending, real gate 2 blocked | Stitch across midnight without duplicates. Test airspeed, convergence, gap handling and separate taxi fuel. |
| M5 Emissions and allocation | Planned | Verify mass balance, isolated DESNZ comparison and fallback, and combustion-only RFI. |
| M6 Three-day real run | Planned | Stream three consecutive days locally, verify the central departure day with both neighbours and pass blocking QA. |
| M7 Outputs, CLI and audit bundle | Planned | Reproduce an approved run from versioned inputs, manifests, code revision and credits. Test restatement without overwrites. |
| M8 Cloud and public site | Planned | Validate R2 access isolation, publication rights, brand availability, privacy and legal review before launch. |

M1 includes the local and HTTP reader, projected decoder, provisional
allowlists, immutable Bronze partitions, Silver identity map and CLI.
Official list verification remains in M3. The single-day check does not
replace M6.

M2 adds the DuckDB DDL, approved Gold projections, M1 manifest import
and transactional QA. Each gate has an isolated failure fixture. M3–M5
still need to supply real reference, trajectory, fuel and allocation inputs.
The M1 follow-ups move both lists into versioned files, record digests,
reject duplicate keys and recheck local bytes on rerun.

## M3 reference data

M3 replaces the provisional seeds and adds the reference loaders. Retrieved
2026-12-22; hashes in [the source register](docs/DATA_SOURCES.md#m3-reference-sources-retrieved-2026-12-22).

- OurAirports `airports.csv` (public domain) loads into
  `silver_star.dim_airport` with the `-1` sentinel. `is_eu_eea` and
  `is_uk_domestic` stay NULL pending the owner's membership lists.
- Admission requires a commercial aircraft type and an eligible operator.
  The revised lists have 97 airliner, regional and freighter types, 135
  selected passenger operators, nine documented cargo operators and 56
  explicit exclusions. OpenAP coverage is independent of admission.
- Type-level priors live in `dim_aircraft_type` with both verification
  flags false. H-02 must review the numeric OpenAP extraction.
- DESNZ 2026 supplies one per-kg FUEL row with verified combustion CO2
  and separate WTT, plus four no-RF freight TKM totals with unavailable
  RF basis. GWP basis stays NULL pending verification.
- GLEC data remains absent pending official PDF review. Gate 5 protects
  RF eligibility. Gate 6 still uses synthetic parity evidence.

Owner review of operator coverage, airport membership flags and source
terms remains outstanding. The complete reference downloads are optional
local tests. Never reuse output admitted by superseded rules.

## Retention follow-up for M7 and M8

M2 records the [Sealanelog policy](docs/ARCHITECTURE.md#retention-policy)
in `control.retention_policy`. Filtered Bronze partitions have a 30-day
period, cleaned Silver points 90 days, and Gold no fixed end subject to
removal. The optional hot buffer threshold is 48 hours. Gold snapshots
are weekly and the blocklist purge is monthly. No job runs yet. Before
enforcement the owner must resolve the Silver snapshot guard versus the
privacy notice's hard cap and define non-position Silver lifetimes.

## M1 stream check

The CLI implementation at `bf69605` streamed the adsb.lol release
`v2026.12.18-planes-readsb-prod-0` (ODbL-1.0). Its 2,999,751,680 bytes
matched the sizing spike SHA-256
`a1785d5f5a7ff052b160f47aa75ffb064d349ac0a0fd440b9530096fd81e5c7e`.
Aggregate Parquet counts matched the manifest before the output was removed.
This check predates the final tar end-marker and numeric range guards,
Silver staging change and package version bump. The M1 reviewer confirmed
the same hash and counters at `a4cd5c8`. M3 repeated ingestion after the M2 changes.

| First matching rule or result | Spike | M1 seed-1 |
| --- | ---: | ---: |
| Raw traces | 63,689 | 63,689 |
| Non-ICAO | 7,197 | 7,197 |
| Flags | 5,946 | 5,946 |
| Category | 25,545 | 28,720 |
| Type | 7,070 | 8,204 |
| Missing metadata | 0 | 0 |
| Callsign | 2,030 | 1,442 |
| Airline prefix | 3,638 | 9,814 |
| Kept traces | 12,263 | 2,366 |
| Kept points | 27,275,036 | 7,376,856 |

M1 kept 2,366 distinct aircraft with points in all 24 UTC hours. Its
category check requires positive evidence and both seed lists are narrower.
First-match counting means earlier exclusions change later rule totals.
M1 reported no corrupt trace members.

## M3 stream check

The corrected m3-2 lists ran against the same adsb.lol release
`v2026.12.18-planes-readsb-prod-0` (ODbL-1.0) and SHA-256 as M1.
Counts use the first matching exclusion, so changing the type list also
changes the population reaching the callsign and designator checks.

| Rule or result | Review at ca440a4 | Corrected |
| --- | ---: | ---: |
| Raw traces | 63,689 | 63,689 |
| Non-ICAO | 7,197 | 7,197 |
| Flags | 5,946 | 5,946 |
| Category | 28,720 | 28,720 |
| Type | 2,654 | 4,879 |
| Callsign | 2,694 | 1,615 |
| Airline prefix | 3,551 | 4,433 |
| Kept aircraft | 12,927 | 10,899 |
| Kept points | 27,180,893 | 24,093,564 |

All 10,899 retained traces were checked in memory against the 33 removed
business jet types, five ambiguous turboprops, selected military or state
type indicators, header and snapshot exclusion bits, and all observed
callsign prefixes against selected and excluded operators. Zero matched
business, state or military indicators, down from 292 known business jets.
This screen cannot identify a private or state mission using ordinary
airliner equipment and commercial callsigns. The narrower selection also
excludes legitimate services. Stored points and distinct aircraft matched
the manifest across 24 UTC hours, with zero suspect keys on a second
type and operator scan. Temporary run output was removed.

## Sizing spike

The measured one-day storage lower bound is 0.50 GiB Bronze, 0.36 GiB Silver
points and about 6 MB for legs plus Gold combined per day. Recheck at M6.
Iceberg/Basin Catalog, D1 and Modal remain deferred options.

## M4 diagnostic run

The 2026-12-18 prod-0 release matched the M1 SHA-256. With 174 prefixes,
11,761 aircraft passed (previously 10,899), yielding 25,370,283 Bronze
points and 15,164,038 Silver points. Of 63,689 traces, first-match drops
were 7,197 non-ICAO, 5,946 flags, 28,720 category, 4,879 type, 1,615
callsign and 3,571 prefix. The in-memory flag check and a separate Parquet
scan across 171 observed prefixes and 67 types found zero business,
military or state indicators. They cannot establish actual mission purpose.

The one-day build found 53,456 legs. Open edges affected 4,507 (3,318
start, 1,189 end). These are possible truncations. Only adjacent days
can confirm them. OpenAP produced 15,597 diagnostic estimates (29.18%).
The other 37,859 (70.82%) need fallback inputs. There were 15,746 without
an exact model, 22,045 incomplete tracks and 68 model-domain failures.

**Gate 2 blocked** with 35,355 legs (66.14%) missing at least one airport
against the 15% threshold. Both endpoints were unknown on 12,854 legs.
Gates 1 and 14 had zero discrepancies, gate 7 measured 3.52% capped or
unconverged and gate 9 saw 24 hours. All four passed. The run was marked
`QA_FAILED`, Gold stayed empty and temporary outputs were removed.
Investigate fragment coverage and endpoint evidence before publication.
