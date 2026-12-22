# AirLaneLog milestones

Mark a milestone done only after its checks pass and Claude approves the final branch.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| M0 Foundation | Done | Locked uv package, licence and source register, import isolation test and Ruff pass. |
| M1 Pre-Bronze filter and ingest | Done | Stream synthetic split archives without raw storage. Test every exclusion, missing fields, corrupt records, mixed ground altitude and reconciled drop counts. |
| M2 Schema and 14 QA gates | Review pending | Exercise all [14 gates](docs/ARCHITECTURE.md) on valid and corrupted fixtures. Verify sentinels, blank disclosure and Gold identity boundaries. |
| M3 Reference data loaders | Review pending | Verify source terms, versions, hashes, commercial type and designator lists, airport data and official factor references. |
| M4 Legs and fuel | Planned | Stitch across midnight without duplicates. Test airspeed, convergence, gap handling and separate taxi fuel. |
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
- The curated type list grows from 23 to 149 designators and covers every
  OpenAP 2.6.2 model. ICAO Doc 8643 was not consulted.
- The callsign allowlist grows from 12 to 1,049 ICAO designators filtered
  from OpenFlights (ODbL) plus 33 reviewed cargo operators.
- The DESNZ/DEFRA 2026 flat XLSX is parsed verbatim with a
  `source_row_ref` per factor; Scope-1 turbine fuel is normalised to a
  per-kg FUEL basis. Per-litre and per-kWh rows are present but not loaded.
- GLEC rows load only from an owner-reviewed list and are always flagged
  `is_disaggregation_verified = FALSE`.

**Unverified / open.** The DESNZ factor set contains no WTT combustion
split and no RF multiplier (the SQL gate still expects a verified basis
where a factor carries one). GLEC has no verified rows yet, so gate 15's
parity evidence is still synthetic in tests. The licence wording for each
source is recorded but has not been checked against the official terms by
H-02. The EEA/UK airport flags and the OpenFlights passenger/cargo split
need owner decisions.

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
the same hash and counters at `a4cd5c8`. The M2 changes have only been
tested on synthetic inputs.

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

## Sizing spike

The measured one-day storage lower bound is 0.50 GiB Bronze, 0.36 GiB Silver
points and about 6 MB for legs plus Gold combined per day. Recheck at M6.
Iceberg/Basin Catalog, D1 and Modal remain deferred options.
