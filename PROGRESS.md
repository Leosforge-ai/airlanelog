# AirLaneLog milestones

Mark a milestone done only after its checks pass and Claude approves the final branch.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| M0 Foundation | Done | Locked uv package, licence and source register, import isolation test and Ruff pass. |
| M1 Pre-Bronze filter and ingest | Done | Stream synthetic split archives without raw storage. Test every exclusion, missing fields, corrupt records, mixed ground altitude and reconciled drop counts. |
| M2 Schema and 14 QA gates | Done | Exercise all [14 gates](docs/ARCHITECTURE.md) on valid and corrupted fixtures. Verify sentinels, blank disclosure and Gold identity boundaries. |
| M3 Reference data loaders | Done, merged | Verify source terms, versions, hashes, commercial type and designator lists, airport data and official factor references. |
| M4 Legs and fuel | Done, merged | Stitch across midnight without duplicates. Test airspeed, convergence, gap handling and separate taxi fuel. |
| M5 Emissions and allocation | Done, merged (moved from Codex to Claude Sonnet by the owner's decision on 2026-12-22) | Verify mass balance, isolated DESNZ comparison and fallback, and combustion-only RFI. |
| M6 Three-day real run | Covered by the reviewed 18 December reruns (M4, M5, M5b) and the M7 command-line run. Since M8a gate 3 passes and a run stops at AWAITING_APPROVAL, waiting for the owner. | Stream three consecutive days locally, verify the central departure day with both neighbours and pass blocking QA. |
| M7 Outputs, CLI and audit bundle | Done, merged (M7b disclosure and fuel uncertainty and M8a load priors followed) | Reproduce an approved run from versioned inputs, manifests, code revision and credits. Test restatement without overwrites. |
| M7b Disclosure, retention and fuel uncertainty | Done, merged | Flag every filled-in value, measure the fuel uncertainty, keep positions 7 days, check adsb.lol archives. |
| M8a Layered load priors and working-input Bronze | Done, merged | Resolve passenger and cargo loads in layers with provenance, drop Bronze after use, withhold intensities without a transport distance. |
| M8 Cloud and public site | The site is built and previewed locally (`site/`, branch feat/site, see below); cloud, access wall and launch are planned | Validate R2 access isolation, publication rights, brand availability, privacy and legal review before launch. |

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
  flags false. The MTOW priors are from the FAA Aircraft Characteristics Database (no seat priors ship since 2027-01; the earlier OpenAP extraction was removed).
- DESNZ 2026 supplies one per-kg FUEL row with verified combustion CO2
  and separate WTT, plus four no-RF freight TKM totals with unavailable
  RF basis. GWP basis stays NULL pending verification.
- GLEC data remains absent pending official PDF review. Gate 5 protects
  RF eligibility. Gate 6 still uses synthetic parity evidence.

Owner review of operator coverage, airport membership flags and source
terms remains outstanding. The complete reference downloads are optional
local tests. Never reuse output admitted by superseded rules.

## Retention follow-up for M7 and M8

`control.retention_policy` holds the [policy](docs/ARCHITECTURE.md#retention-policy)
with the owner decisions of 2026-12-22. Filtered Bronze partitions have a
30-day period. Silver positions are hard-deleted after 90 days with no
exception for a missing Gold snapshot. The Silver identity mapping is kept
while Gold exists and blocklist removal still deletes it on request. Gold has
no fixed end. The optional hot buffer threshold is 48 hours, Gold snapshots
are weekly and the blocklist purge is monthly. No job runs yet. Lifetimes of
other non-position Silver state remain to be defined before enforcement.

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

## M4 re-review on the December 17–19 window

For departures on 2026-12-18, the revised builder retained 39,746 legs
on 11,584 aircraft with 14,608,974 Silver points. It bridged 11,444
intervals longer than 45 minutes on 8,631 legs. It never extrapolated
an endpoint. The 15 km radius and global gate thresholds are unchanged.

All percentages use the legs in that row. Exact and synonym columns
require both airports and a numeric estimate. No calibrated fallback
was available. The final column includes both known airports but no
numeric estimate.

| Scope | Legs | Both airports | Both + exact | Both + synonym | Both + fuel | Both awaiting fallback (count) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Global | 39,746 | 54.94% | 26.09% | 22.07% | 48.16% | 2,692 |
| Europe | 8,123 | 83.18% | 48.57% | 23.87% | 72.44% | 873 |
| North America | 10,031 | 83.95% | 35.32% | 37.97% | 73.29% | 1,069 |
| Europe or North America, including crossings | 18,797 | 83.68% | 41.11% | 31.70% | 72.80% | 2,044 |

OpenAP returned 32,925 estimates (82.84%), including 17,844 exact and
15,081 built-in synonym matches. The 6,821 pending fallbacks comprised
3,517 incomplete tracks, 3,113 unavailable models and 191 model-domain
failures. The OD cache, external substitutions and approved load priors
were empty. Diagnostic quantities remain unsuitable for publication.

- Gate 1 passed with zero duplicates.
- Gate 2 **blocked** at 45.06% unknown (17,911 legs), above 15%.
- Gate 7 warned at 13.63% (4,489 estimates unconverged or capped), above
  the required rate below 5%. Among the 19,143 legs with both airports
  and fuel, 16,037 (40.35% of all legs) converged without a payload cap.
- Gate 9 passed with 24 hours. Gate 14 passed with zero discrepancy.
  Emissions and publication gates await M5. Run status was `QA_FAILED`.
  Gold stayed empty. Temporary inputs and outputs were removed.

The review's 58.8% endpoint and 51.1% joint estimates merged adjacent
high-altitude fragments using an upper speed bound. That heuristic still
flags 4,843 boundaries here, including 4,043 below 150 km/h. Slow returns,
changed callsigns and excessive total duration can indicate separate
flights. The revised checks keep these boundaries when continuity fails.
Using the review's class lists, narrowbody legs per active aircraft-day
fell from 4.53 to 3.90 and widebody from 4.07 to 2.08. Endpoint inference
and reporting scope remain owner decisions.

## M5 emissions diagnostic run (18 December window)

Build on 2026-12-17 to 19 Bronze, central day 2026-12-18, 39,821 legs,
`make test` 113 passed. Primary factor ISO 14083/CORSIA (unverified, not
GLEC-verified), DESNZ as the isolated comparator. The run ended `QA_FAILED`
and nothing was published.

| Gate | Result |
| --- | --- |
| 1, 4, 5, 10 to 14 | passed |
| 2 | **blocked**, 45.02% unknown (Europe 16.75%, North America 16.05%) |
| 3 | **blocked**, 125,168 rows have no load prior, so pax and belly are NULL |
| 6 | passed, DESNZ parity 0.111% |
| 7 | passed, 0.38% unconverged or capped (was 13.63%) |
| 8 | passed, no freight activity without loads |
| 9 | 24 hours |

32,971 legs have a fuel number: 17,862 exact and 15,109 synonym OpenAP
matches. 6,850 legs are distance fallbacks without a number and have no
emissions (no passenger distance factors, no load priors). The 32,971
legs with fuel total 1,331.5 kt WTW no-RF on 347.1 kt of fuel. Per-passenger-km and per-tonne-km
intensities stay NULL until load priors exist. A GLEC-style WTW on the same fuel
differs by 0.1%. See [the owner checklist](docs/OWNER_CHECKLIST.md).

## M5b follow-ups, route inference and regional gate 2 (18 December window)

Reviewer follow-ups done: a verified primary factor is required in `v_publishable`,
GLEC rows carry `ttw_co2e` and a factor without both CO2e parts fails closed, the GLEC
digest is in the run manifest, body class is the tracked seed `body_class.toml`, `operator_sk`
is a function of the designator, DESNZ average-passenger factors load as PKM and feed a
passenger distance fallback, and every distance-only leg has a recorded reason in
`fact_leg_fallback_status`.

Review of M5b (changes requested, now fixed): every leg-level and agent Gold view carries
`origin_source`, `dest_source` and `fuel_track_coverage`, the aggregates keep full-leg and
observed-segment-only totals in separate columns, and intensities use full legs only.
Gate 2 reports the share that rests on the NEITHER_OBSERVED mode and
`neither_counts_toward_gate` in `seeds/regions.toml` can exclude it.

**Correction of the earlier figures.** The first M5b table (Oceania 12.65% open, Europe
8.63%, North America 8.37%) and the reviewer's rerun (15.46%, 8.31%, 8.11%) disagreed because of a
defect in `routeinfer.apply`: it matched inferred airports to `work` rows by the `leg` counter,
which restarts in every shard, so inferences landed on unrelated legs and the results depended on
the random aircraft keys that decide shard layout. That inflated the inferred legs (9,388 then)
and made every run different. Updates now use `leg_key`, a test covers three rows with the same
`leg`, and two builds from commit `9b643df` give identical results. The hold-out precision was not
affected. It does not use the update.

Route inference (owner decision, CC0 VRS table, digest `8d1d7db4...`). Hold-out on 21,890 legs with
both airports observed (20,541 with a route; the callsign alone gives the exact pair on 80.0%):
precision 98.4% (origin observed), 98.8% (destination observed), 97.9% (neither observed), coverage
78 to 81% of tested legs. The sample favours complete tracks. The reviewer's leakage test (tracks
truncated 150 km from the hidden airport) gave 97.7 to 98.9% precision with coverage of 16 to 57%.

Run from the final code (39,821 legs): airports were inferred on 5,316 legs (2,659 origin-observed
mode, 2,182 destination-observed, 475 neither-observed), 4,561 of which have a fuel number covering
the observed segment only. Gate 2 unknown share per region:

| Region | Legs | Observed | + inferred | + inferred without NEITHER | Legs on NEITHER | Result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Europe | 8,183 | 16.75% | 9.79% | 9.85% | 5 | open |
| North America | 10,034 | 16.05% | 10.14% | 10.24% | 10 | open |
| Oceania | 498 | 33.13% | 17.27% | 17.27% | 0 | blocked |
| Interregional | 5,153 | 41.94% | 25.44% | 25.75% | 16 | blocked |
| Asia | 14,194 | 79.10% | 60.34% | 62.84% | 356 | blocked |
| South America | 1,495 | 77.99% | 44.68% | 49.16% | 67 | blocked |
| Africa | 264 | 85.98% | 62.50% | 70.45% | 21 | blocked |
| Global | 39,821 | 45.02% | 31.67% | 32.86% | 475 | not used |

No region opens only because of the NEITHER mode. The run-level gate 2 measured 9.98% over the open
regions (WARNING). Gate 3 still blocks the run (no load priors, 125,168 rows MISSING), so Gold is
empty and the status is `QA_FAILED`. Gates 1, 4 to 6 and 8 to 14 passed, gate 7 0.38%, gate 9 24 hours.
With loads, Gold would hold Europe 6,379 legs and North America 7,896 legs with fuel and both
airports (observed plus inferred), against 5,915 and 7,354 observed only.

## M7 outputs, CLI, audit bundle and retention (18 December window)

`airlanelog run --day D` runs a day end to end, `airlanelog purge` deletes expired partitions (see
[ARCHITECTURE](docs/ARCHITECTURE.md#m7-outputs-cli-and-retention)). `make test` 160 passed. The real
18 December run through the command ended `QA_FAILED` as before (gate 2 measured 9.98% over open regions,
a warning, gate 3 blocking for lack of load priors), wrote its audit bundle with the pinned digests
(three adsb.lol days, airports, DESNZ, VRS, GLEC PDF) and no Gold or static files. A second call did no work and
returned the same run. The publish path (approval, Gold Parquet, static files, release record,
restatement) is proven with synthetic fixtures only. Sources: 3 days streamed, then removed.

**Storage footprint of Silver positions** (reproducible with `python -m airlanelog.footprint variant|compare|encode`, tested on synthetic data). One day (partition 2026-12-18) holds 14,088,699 points in 336.3 MB
(0.313 GiB, 23.9 bytes a point), so 90 days is 28.2 GiB. By column: longitude 27.5%, latitude 24.1%,
timestamp 12.4%, `dt_s` 7.5%, TAS 7.4%, ground speed 7.2%, track 5.5%, barometric altitude 4.2%,
vertical rate 3.3%. All other columns are under 0.5%, and ten are entirely empty (about 4 KB each).
By phase: descent 34% of points, cruise 29%, climb 29%, taxi 8%. Cruise is already one point per 30 s,
climb, descent and taxi one per 5 s, so thinning cruise reaches only 29% of the points. Default unchanged.

| Option | Points | Size, 18 Dec | 90 days | Fuel per leg against full rate (matched legs, both ends within 5 min) | Legs, airports and gates |
| --- | ---: | ---: | ---: | --- | --- |
| Baseline (cruise 30 s) | 14.09 M | 336 MB | 28.2 GiB | none | 39,821 legs, gate 2 9.98%, gate 7 0.38% |
| Cruise 60 s | 12.41 M (-12%) | 299 MB (-11%) | 25.1 GiB | median 0.00%, P5 -0.48%, P95 +0.31%, total -0.008%. 3.7% of legs move over 1%, 0.37% over 5% | 39,803 legs, 10 of 32,599 matched legs change airport, gate 2 9.96%, gate 7 0.39% |
| Cruise 120 s | 11.54 M (-18%) | 280 MB (-17%) | 23.4 GiB | median -0.01%, P5 -1.09%, P95 +0.54%, total -0.04%. 7.8% over 1%, 0.72% over 5% | 39,769 legs, 55 airport changes, gate 2 9.95%, gate 7 0.39% |
| Cruise 60 s above 10,000 ft, 5 s below | 12.66 M (-10%) | 305 MB (-9%) | 25.6 GiB | median 0.00%, P5 -0.45%, P95 +0.36%, total -0.001%. 3.8% over 1%, 0.40% over 5% | 39,807 legs, 12 airport changes, gate 2 9.96%, gate 7 0.38% |
| Encoding only: sort by aircraft and time, latitude and longitude as integer microdegrees (0.1 m), delta encoding (Parquet V2), ZSTD level 9, all-empty columns dropped | 14.09 M | 250 MB (-26%) | 21.0 GiB | none expected (coordinates move at most 0.06 m), not rerun | none expected |
| Encoding plus integer altitude, speeds, track and rate | 14.09 M | 219 MB (-35%) | 18.4 GiB | not measured: rounding to whole units can move TAS by 0.5 kt | not measured |
| Cruise 60 s plus encoding only | 12.41 M | 226 MB (-33%) | 18.9 GiB | as cruise 60 s | as cruise 60 s |
| Cruise 60 s plus integer encoding | 12.41 M | 199 MB (-41%) | 16.7 GiB | as cruise 60 s, rounding not measured | as cruise 60 s |

Fuel differences are percent changes of `fuel_kg_mid` for legs matched by aircraft with departure and arrival within 5 min
(32,599, 32,420 and 32,569 of 32,971). The 99.9th percentile of the absolute change is 13.5% (60 s) and 25.5% (120 s),
the maximum 121%, so a few legs react strongly. Gate 7 and the open regions (EU, NA open, OC blocked) do not change.
Sorting alone saves nothing (336.2 MB), Parquet V2 delta encoding about 2%, ZSTD level 9 another 1%, and dropping the empty
columns 0.1%. The saving comes from storing coordinates as integers. The largest untested lever is the 5 s rate in climb and descent
(63% of points), which the owner asked to keep. `dt_s` (7.5%) is derivable from the timestamps and could be dropped.

**M7 review fixes.** The retention boundary is now `d <= today - N`, so no Bronze partition is 30 days old and no
Silver position partition 90 days old after a purge. The purge also covers day workspaces (positions are dropped and the
file rewritten right after the Parquet copy, so even an approval-pending run holds none; old workspace files are deleted).
Approving a run twice with the same reference is a no-op, so publishing resumes after a crash. A partial run is never
published. A malformed partition name is skipped and reported, with a non-zero exit. The CLI prints only the exception
type for unexpected errors.

## M7b disclosure, retention and fuel uncertainty

Review of M7 closed in e44b860. This branch adds: atomic compaction swap; Silver positions default 7 days (90 hard limit, Bronze 30 as
a config value); `airlanelog rebuild --day D`; adsb.lol archive handling (per-asset manifest with our SHA-256 and the GitHub digest,
fallback prod-0, prod-0tmp, staging-0, refusal of short or incomplete archives, `check-archives`); the disclosure registry with
`fill_kinds`, `pct_fill_*`, per-file disclosure blocks and a check that blocks unflagged Gold views; and the fuel uncertainty
measurements with a per-leg band and grade. `make test` 204 passed.

Measured on 18 December (32,971 OpenAP legs): load envelope low -10.1%, high +2.9% median; exact model swapped for a neighbouring
model 14.1% typical (-29% to +42% by pair); ground speed for airspeed about 11% if used everywhere (a linear extrapolation from 44 legs); 10, 20, 40% of cruise
bridged 0.20, 0.56, 2.8% (E3 is now deterministic; M7b figures were 0.18, 0.56, 2.9% from an unordered sample); first 100 km of the track missing -24.6%, last 100 km -8.1%. Not validated against measured fuel.
Details: [METHODOLOGY](docs/METHODOLOGY.md#uncertainty-and-accuracy-of-the-fuel-estimate-m7b), [DISCLOSURES](docs/DISCLOSURES.md).

## M8a layered load priors and dropping Bronze

Branch m8a/load-priors. Bronze is a working input: it is deleted once the runs of D-1, D and D+1 have passed QA (default 7-day backstop, 30 days
the hard limit the configuration refuses to exceed). If adsb.lol removes an archive, that day cannot be rebuilt; published Gold and the audit bundle
remain. Loads come from a layered table (BTS T-100 carrier × route × type, Eurostat route, carrier × type, Statistics Canada country, type over all
carriers, body class × distance band, DESNZ haul average as last resort), resolved once per leg with grain, source, reference period and
departures, and carried into every allocation row, Gold view and static record. Default-grain loads are labelled "default load". Seats come from T-100
where a cell exists, then OpenAP's seat figure (`ASSUMED_SEATS`), then the body-class average from T-100. Japan MLIT is not included (file not obtainable).

Real run, 18 December (run d1f199ac, the priors file was rebuilt twice during this work, the audit bundle holds the final hash):
status **AWAITING_APPROVAL** (not approved). Gate 3 passes (0 rows; it was 125,168 before the priors, then 3,274, 166 and 2 while two defects were
found: a body-class seat figure was missing, T-100 cells without passengers acted as 0% load factor, and a load factor below one passenger rounded
to zero). Gate 2 stays a WARNING, open for EU (9.79%) and NA (10.14%) only. Gate 8 WARNING: 1,450 legs outside 250–2,500 g/tkm, mostly legs on a
default belly cargo of a few kilograms (1,203 of the 1,355 allocation rows outside the band use the class × distance cargo default); thresholds unchanged. Gates 6, 7, 9 pass.

Coverage by load layer, passenger-side legs of the primary factor set (EU 6,815, NA 7,824 allocation rows):
EU: route (Eurostat) 70.4% (of which 68.6% with default belly cargo), class × distance default 28.6%, carrier × type 1.0%.
NA: carrier × route × type 63.5%, carrier × type 16.3%, class × distance default 19.9%, country 0.2%.

Fuel mass in the solver still uses 80% load, not the resolved load factor.

## M8a review fixes, crosswalk and intensity

The review of 8fd8447 asked for changes; two blocking findings and the non-blocking items are closed on the same branch (commits 5a341ed, 75807c3).

**B1, crosswalk.** All 60 rows were checked against the raw T-100 file (departures, seats per departure, top carriers; recorded as `evidence` per row).
Code 699 is labelled A321neo XLR by BTS but is the A321ceo (578,000 departures a year, 190 seats, AA DL B6 F9 NK) and now maps to A321; A21N rests on code 721 (205 seats).
Code 748 (only Porter, 132 seats) maps to E295 on that evidence, owner to confirm. Code 655 stays MD82 with a note that MD83 and MD88 have no cell. CRJ550 (161,000 departures, 50 seats) and the Dornier 328 have no allowlisted designator and are listed as unmapped.
The build now fails when a code with at least 1,000 departures and 30 or more seats (or a 4,000 lb freighter payload) is neither mapped nor listed (`loadpriors.crosswalk_gaps`, tested). No other row contradicted its traffic.

**B2, intensity.** The reviewer was right: the explosion comes from the distance, not from the cargo (intensity is total fuel over transport mass times distance). Rules in `seeds/intensity.toml`:
no intensity and no tonne-km or passenger-km for `SAME_AIRPORT`, `BELOW_MIN_DISTANCE` (under 50 km) and `NOT_POINT_TO_POINT` (track over twice the straight line); no leg-level intensity for `OBSERVED_SEGMENT_ONLY`. The reason is stored (`intensity_null_reason`) and shown in Gold.
Kilograms stay in every total. Gate 8 counts only legs with an intensity, warns outside 250 to 2,500 g/tkm and (until 2026-12-24, replaced by the withheld-leg rule below) turned BLOCKING above 25,000 g/tkm or 2,500 g/pkm; `verify_gold` refuses an exported view with a value above the limits or an intensity without its reason.
The first rerun showed the guard working: one leg on a T-100 cell with a 0.05% load factor (a cargo or positioning cell) gave 5,570 g/pkm for one passenger. T-100 cells under a 5% yearly load factor (22 cells) are no longer passenger priors and the layer errors were remeasured.

**Same-airport legs are a leg-builder symptom.** 541 of 39,821 commercial legs on 18 December start and end at the same airport. 286 last under a minute with a median straight-line distance of 1.5 km, a flickering ground flag or altitude reading that splits one movement into airborne blips,
and 88 last 20 minutes or more (training, air returns, holds). Their fuel is 0.29% of the day's fuel, almost all of it in the long ones. Decision: they stay in totals (the long ones are real fuel, the blips add about 40 tonnes of modelled taxi and take-off fuel in 347,000 tonnes) and show no intensity.
Recommendation to the owner: a minimum airborne duration or distance in `tracks.summarize`, in its own milestone because it changes leg counts and gate 2.

**Seats.** A US type average used for a flight with no US end is now an `ASSUMED_SEATS` flag with its own error (14.7% measured against foreign operators that fly to the US; European short-haul cabins are not measured). 5,953 of 6,815 EU legs are in this case.

**Rerun of 18 December** (run c47682b7, priors 1bfd2e34…): AWAITING_APPROVAL, not approved. Gate 3 passes; gate 2 WARNING 9.98% (open: EU 9.79%, NA 10.14%); gate 8 WARNING 485 legs with an intensity outside the band (418 of them under 900 km, median 285 km, short legs where take-off and landing fuel dominates); gates 6, 7, 9 pass.
Load layers, allocation rows: EU (6,815) route 70.4%, class and distance default 28.6%, carrier and type 1.0%. NA (7,824) carrier, route and type 67.7%, carrier and type 17.2%, class default 14.9%, country 0.1%.
Intensity per tonne-km, legs with a value (EU 5,287 of 6,815, NA 4,837 of 7,824): EU 1st, 5th, 50th, 95th, 99th percentile 467, 553, 1,110, 2,111, 2,989 (97.6% in the band, maximum 5,129); NA 525, 668, 1,165, 2,446, 3,177 (95.5%, maximum 5,582).
Per passenger-km (EU 5,355, NA 6,386 legs): EU 47, 55, 111, 211, 299 g (maximum 513); NA 50, 63, 120, 256, 361 g (maximum 735).
Without an intensity (EU, NA): observed segment only 1,085 and 1,314, same airport 302 and 28, under 50 km 65 and 86, not point to point 8 and 10. 18 December is a weak day (about 25 million points against 40 million on its neighbours).

## Same-airport legs and the route calibration clean-up (fix/same-airport-legs)

The 541 same-airport legs of 18 December were blips of the ground flag (254 of the 286 under a minute never rose 1,000 ft above their airport), altitude spikes and some real circuits. The leg builder now debounces the ground flag (60 s), requires a leg to climb 1,000 ft over its airport,
and drops a same-airport flight under 60 s in the air; genuine same-airport flights stay legs with the quality flag `SAME_AIRPORT`. Rules and numbers in [METHODOLOGY](docs/METHODOLOGY.md#leg-boundaries-and-ground-flag-flicker). `python -m airlanelog.routeinfer calibrate` now removes the run's fact Parquet and Silver positions it created.

18 December, before (main b7753d4, run a3c7bb12) and after (run 831e7c4f), same Bronze:
legs 39,821 to 39,512; same-airport legs 541 to 233 (under 1 minute 286 to 0, 1 to 5 minutes 44 to 34, 5 to 20 minutes 123 to 111, over 20 minutes 88 to 88);
gate 2 EU 9.79% to 10.04%, NA 10.14% to 10.17% (both open), global 9.98% to 10.11% (removed legs had known airports, so the unknown share rises slightly); gate 7 0.379% to 0.381%; gate 8 warning 485 to 484 legs.
Fuel 347,122 t to 347,684 t (+561.6 t): -31.7 t of fuel of 310 removed legs, +37.0 t one new leg, +564.9 t for 29 flights that had no OpenAP estimate before (MODEL_DOMAIN fallbacks 189 to 130), -8.6 t on the 32,738 matched legs. By region EU 25,281 t to 25,273 t, NA 48,568 t to 48,809 t.
Allocation, primary factor set: EU 6,815 to 6,643 legs, 90,277 t to 90,178 t WTW; NA 7,824 to 7,820 legs, 138,549 t to 138,775 t. Intensities hardly move: per tonne-km EU median 1,110 and 95th percentile 2,111 g (97.7% in the band), NA 1,166 and 2,446 (95.5%); per passenger-km EU 111 and 211, NA 120 and 256.

## Code revision in the run manifest (fix/manifest-git-commit)

`dim_run_manifest.git_commit_sha` was never filled. The build now records the revision and a `code_dirty` flag (new column) from `airlanelog.codeversion`, the pipeline manifest keeps them under `code`, and approval through `airlanelog run --approval-ref` or `rebuild` is refused when the current checkout is dirty, differs from the build, or either revision is unknown. `--allow-code-mismatch` overrides and records the accepted reasons (`code_override`). The audit bundle and the rebuild comparison use the same function. A run built before this change has no recorded revision and needs the override to be approved.

## Verification of the ISO 14083 / CORSIA factor set (feat/factor-verification)

The owner verified the primary factor set on 2026-12-23: the lower heating value of 43.1 MJ per kg against his copy of GLEC Framework v3.3 (printed page 87, jet kerosene row: "row matches, keep 43.1"), the combustion CO2 of 3.16 kg per kg and the baseline life cycle value of 89 g CO2e per MJ against ICAO sources (evidence report of the same day).
The record sits in `seeds/iso14083_corsia.toml` as structured data (who, when, per constant the value checked, method, sources with document, edition and page or section, caveats) and `iso14083.load_row` sets `is_disaggregation_verified` only when it is complete and matches the constants in use. It is copied into the audit bundle and the disclosure block of every published file.
This ends the empty Gold of run a8be8715: `gold.v_publishable` requires a verified primary factor. The 18 December day still has to be rebuilt as a restated run and approved again. Caveats published with the record: ISO 14083:2023 not read, other sources give 42.7 to 44.1 MJ per kg (up to about 2 percent on totals), the text of Annex 16 Volume IV not opened. The radiative-forcing columns of this set stay empty (no basis).


## Rebuild with load priors (fix/rebuild-load-priors)

`airlanelog rebuild` did not pass the load priors file to the pipeline, so a rebuild would have run every allocation without loads. It now takes `--load-priors` (default `data/reference/loads/load_priors.parquet`), refuses to start when the file is missing (before anything is ingested), passes it to the new run, and its difference report says whether the priors changed against the original run (`load_priors`, by SHA-256 against `inputs.load_priors_sha256` of the audit bundle). Tests cover the missing file from Python and from the command line (nothing is built), an unchanged file and a changed file.

## Follow-ups from the reviews (feat/followups)

1. **Fuel at the leg's load factor.** The solver still runs an empty, a default (80% of payload capacity, `fuel.DEFAULT_LOAD_FRACTION`) and a full aircraft. After the loads are resolved, a leg with a passenger load factor gets its middle fuel from the quadratic through the three runs (`fact_leg_fuel_load`, within 0.03% of solving again, checked on five types), the others keep the declared 80%. `DEFAULT_MASS` stays on both (review fix: the payload at a load factor is still an assumed mass), `fuel_load_source` tells them apart.
   Measured on 18 December in a scratch dir (same Bronze, main before and after): 31,072 of 32,768 legs (94.8%) have a resolved load factor (median 0.78, 5th to 95th percentile 0.69 to 0.90); leg fuel changes by a median of -0.14% (5th to 95th percentile -1.9% to +1.6%); emissions of the open legs +0.12% in total (1,333,680 t to 1,335,330 t), Europe +0.41% (96,942 t to 97,341 t), North America +0.14% (187,225 t to 187,479 t);
   per passenger-km medians EU 111.2 to 111.8 g, NA 120.3 to 119.9 g, per tonne-km EU 1,123 to 1,129 g, NA 1,174 to 1,172 g; gate 6 unchanged (0.111%), quality grades unchanged, median fuel uncertainty unchanged (11.04%).
2. **Spoofed or jammed positions** (the UUEE same-airport legs): a steady 54 kt at a median 8,000 ft with positions inside 3 km of the airport. General rule in `fuel.py`: readings under 80 kt more than 3,000 ft above a nearby airport (sea level away from airports, review fix: the sea-level version flagged take-off rolls at Denver and Sofia) are invalid; above 5% of a leg the leg has no fuel estimate (`IMPLAUSIBLE_SPEED`). 253 legs on 18 December (256 before the review fix) (see METHODOLOGY for the effect). Options not taken: dropping the legs from Silver, or estimating them from the last reliable position.
3. **Override in the audit bundle and the release record.** `code.override` in the bundle and `code_override` in the release record carry the reasons of a `--allow-code-mismatch` approval, empty otherwise.
4. **Purge entry.** `make purge` (dry run) and `make purge-execute DATA_DIR=...`, tested on synthetic partitions; nothing is scheduled, the owner checklist has cron and systemd examples for the owner to decide.
5. **Run without load priors.** `NO_LOAD_PRIORS` warning on stderr at the start, in the result, the pipeline manifest and the audit bundle (`warnings`).

## The public site, built locally (feat/site)

Owner decision of 2026-12-23: build the site locally and say what is needed from Cloudflare. `site/` is a static React 19, Vite 7, Tailwind 4 and TypeScript app (the stack of SeaLaneLog, system fonts only) that reads only the published files: `airlanelog site-data` (`sitedata.py`) verifies the release record, the Gold Parquet digests and the audit bundle of every published day and writes plain JSON under `site/public/data/`.
Nothing but Gold and the static files goes in, and an identifier-like key refuses the export. Per-flight rows carry the figures (CO2e rounded to two significant digits) and flags, no airport, airline, aircraft, flight number or time of day (review fix: with exact figures to 0.1 kg, unique for 98% of the legs, and the hour, 231 airports and 39 routes with a single flight could be matched to a row and then to a timetable; the hour is now only summed over all flights). The export refuses a day with an unverified factor set.
Pages: home, data (routes, airports, airlines, aircraft types, anonymous single flights), analysis (dashboards, coverage of the regions with the legs needed to open each closed one, why there is no forecast), methodology, disclosures (generated from the disclosure block of the data, with the verification record of the emission factors), sources and credits, Impressum and privacy notice (German binding, English version).
Every figure goes through `<Figure>`, which puts the kinds of filled-in values that can change it, with their share of legs, and the fuel model caveat next to it. Okabe and Ito palette with patterns and direct labels, contrast tested. No cookies, no browser storage, no external request, no analytics.
Preview: `make site-preview SITE_DATA_DIR=data/candidate-2026-12-18`, then http://127.0.0.1:4173. `make test` also runs the site tests and the type check (27 node tests, 9 Python tests of the export). The live aircraft map is a marked placeholder: it needs the provider's permission and a privacy review. The operator details of the Impressum are read from the untracked `site/.env.production.local` (as on SeaLaneLog).

### First upload of the site, behind the access wall (2026-12-24)

The site of the published run 7c4b0f59 (18 December, private Gold) is live on Cloudflare Pages, project `airlanelog`, with the real Impressum values (checked on the built page: name with the accent, c/o, street, city). Before production a preview branch `wall-check` was deployed and every address answered 302 to `little-sea-c448.cloudflareaccess.com` for the page, `/impressum`, `/data/index.json` and an asset; production (`main`) was then deployed and `0e008000.airlanelog.pages.dev` and `airlanelog.pages.dev` answered the same. `airlanelog.leosforge.xyz` does not resolve yet. `scripts/site_deploy.sh` and `scripts/site_wall_check.sh` (`make site-deploy-preview`, `make site-deploy`, `make site-wall-check HOSTS=...`) repeat this and fail when an address serves content. Nothing was uploaded to R2.
What Cloudflare must provide is in `docs/OWNER_CHECKLIST.md` and in the owner's local notes (not in git).

### Days 20 to 22 December published locally, and the outlier rule (2026-12-24)

Batch 19 to 23 December: 20 December (run 3d5f4be2), 21 December (fecf459b) and 22 December (e95eb92d) were approved by the owner (`owner-2026-12-24-item-129-batch-20-22`) at code revision 51f2c5e and are published locally in `data/candidate-2026-12-18` (Gold 28,889, 28,190 and 28,371 legs; static and audit bundles written; no identifier column in Gold; 18 December unchanged). Nothing was uploaded. 19 December (5c7788e3) failed gate 8 on one leg at 2,547 g/pkm (limit 2,500); 23 December cannot run until the 24 December archive exists.

Owner decision of 2026-12-24 on the rule (branch `feat/gate8-outlier-withhold`, not merged): the hard limits and the band are unchanged. A leg above a limit is withheld whole (`withheld_reason = INTENSITY_OVER_LIMIT` in Silver, left out of `v_publishable`, so out of every Gold view, static file and total), counted in the disclosure block and the audit bundle (`withheld`), and gate 8 is BLOCKING only when the withheld legs exceed 0.1 percent (`max_withheld_share_pct`) of the legs that would otherwise publish, overall or in any open region that has at least 3 withheld legs (`min_withheld_legs_region`, review fix: without it one leg in a region under 1,000 legs blocked the day) (`control.withheld_summary`). A leg counts as over a limit under either allocation method shown in Gold (review fix: an outlier of the ICAO comparison rows alone would otherwise have stopped the export after approval). `verify_gold` refuses a Gold view that contains a withheld leg. Tests: one leg in 30,000 passes, 1 in 1,000 passes and 2 in 1,000 blocks, one or two legs in a small open region pass and three block, an outlier under the comparison allocation only is withheld, a closed region is not counted, a withheld leg is absent from Gold and counted, a leaked row is caught. Merged after review; 19 December rerun afterwards.

### 19 December published locally, and the load-cell fallback (2026-12-24)

Owner approval of 2026-12-24 (`owner-2026-12-24-item-129-19-december`): run 1b9b2ab5 (19 December, code 0f5eb6c, one leg withheld) is PUBLISHED locally in `data/candidate-2026-12-18` with 29,965 legs in Gold (12 files, digests match the release record, no identifier columns, the withheld leg in no Gold view or static file and counted in the disclosure and the audit bundle); 18, 20, 21 and 22 December are unchanged. Nothing was uploaded and the site was not rebuilt.

Branch `feat/load-cell-fallback` (not merged): a sampled load cell that is thin (under 50 departures) or implausibly low (passenger load factor under 30% with under 200 departures) is set aside and the next layer applies (`06_load_priors.sql`, `[cell_rule]`); the leg records the skipped cell (`cell_skipped_reason`, `cell_skipped_note`, `LOAD_CELL_SKIPPED`, a note in `load_source`), and the disclosure block and the audit bundle carry the rule and the count (`load_cell_rule`). The thresholds are measured in METHODOLOGY (split-half stability of T-100 cells by size, the effect of nine candidate rules on 19 to 22 December). Why the build keeps its separate 5% floor is explained there. No published day was rerun or restated. The new kind is 14th and last, so bit positions of published days do not move; the site registry lacks it (owner checklist).

### R0b: why the new-engine types came out too low, and the fix (2026-12-24)

Branch `fix/new-engine-fuel-models` (not merged). Cause found and measured: OpenAP's generic fuel-flow curve scaled by the engine's take-off fuel flow (types without a fitted curve), plus the A21N's borrowed A20N drag polar, make the A321neo burn 38% less than the A321 (reported by US airlines: 14% to 18%) and the A320neo 43% less; the same scaling puts the 777, 787-9, 767 and 757 25% to 47% too high. Yardstick: BTS Form 41 Schedules P-5.1 and P-5.2 (fuel issued and airborne hours per carrier and type). 737 and A320 families are within 8%.
Fix: A21N on the A321 model times 0.84 (cited), scale factors 0.68 to 0.85 for B772, B77W, B752, B763 and B789, `NOT_COMPARABLE` flag with 15% to 50% uncertainty for types that could not be validated (A20N, A19N, B77L, A359, A333, B744, B748, CRJ9, CRJ2, turboprops on a jet model and others), new kinds `FUEL_CALIBRATED` and `NOT_COMPARABLE`. On the five days the neo-to-classic gap per route goes from -43% to -18% (A320) and from -40% to -17% (A321); the published open-region totals change by +0.1% only. Tests per corrected type against its yardstick. The five days should be restated after review (owner checklist). No day was rerun or restated.

### Cruise-only calibration (fix/cruise-only-calibration, 2026-12-25)

The fuel calibration of R0b scaled the whole airborne flight by one factor per type, which over-corrected short widebody flights (a 777-200 of 800 km by 33% instead of 24%). OpenAP's own fitted curves show the generic curve is right at climb thrust and 31% to 38% too high at cruise thrust, 60% to 70% at descent thrust, so the worker now scales the fuel flow of cruise and descent only (vertical speed not above 300 ft/min), inside the mass iteration; climb and taxi are untouched. The five factors were re-derived against the same BTS Form 41 yardstick (B772 0.67, B77W 0.71, B752 0.77, B763 0.83, B789 0.83); the A321neo sibling model keeps its whole-flight ratio. The factors come from US airlines' reports. Tests: where the scale acts (climb and taxi unchanged), short flights corrected less than long ones, held-out carriers. No day was rerun; all days are run again after review and merge.

### Europe to North America as its own gate region (feat/region-eu-na, 2026-12-25; stacked on fix/cruise-only-calibration)

Legs between Europe and North America are the region `EU_NA` for gate 2, same 15% limit (they were INTERREGIONAL, which never opens). On 18 to 22 December it opens every day (6.1% to 11.5% unknown airports, 643 to 1,200 legs a day); the EU and NA figures do not change. Each such leg carries `ocean_gap_share_pct` (distance with no positions received over the track distance; median 54%), Gold and the static files show it with the new fill kind `OCEAN_GAP`, and the fuel band widens with it (extrapolated beyond the measured 40%). Above 80% the leg is marked not comparable. Tests: region assignment both directions, the gate at exactly 15% and above, the share on a real leg build with and without a gap, disclosure counts. No day was rerun.

### Routes over several days (feat/route-window, 2026-12-25; stacked on feat/region-eu-na)

New Gold mart `mart_leg_route_current` (one row per published leg: route as ICAO pair with direction and a direction-free key, type, operator designator, comparable flag, fill kinds, grade, CO2e and intensities; no identifier) and the command `airlanelog route-window --end D --days N` (`routewindow.py`, `seeds/route_window.toml`). A window takes each day from exactly one current run, refuses a missing day, two current runs, a day published without the leg mart and runs built with different methods, and writes route, route-by-type and route-by-operator cells with flights, days, distinct aircraft, totals, medians and spreads of CO2e per flight and per passenger- and tonne-km, fill kind shares and partial share. Display rule A (10 flights, 3 days, 2 aircraft) is data in the seed; cells under it are left out of the file and counted in the manifest; `verify_window` and an identifier check in `verify_gold` refuse leaks. On the five published days (scratch): 3,580 routes, 2,415 route-by-type and 3,422 route-by-operator cells shown in a 5-day window. No site work, no day run.


### Route comparison site (feat/route-comparison-site, 2026-12-25; not merged)

Six re-run days approved and published locally (18 to 23 Dec, owner decision of 2026-12-25). Route window `end=2026-12-23/window=6`: 4,610 route, 2,404 route-by-type and 3,267 route-by-airline cells shown. `site-data` schema 2 exports the window (release picked by release record, never file time), no per-flight rows. New site: start with route search, route pages, type and airline overviews and pages, coverage page. Tests: exporter (suppression, no identifiers, release by record), site (search, route page, not-comparable handling, figure registry with LOAD_CELL_SKIPPED, FUEL_CALIBRATED, NOT_COMPARABLE, OCEAN_GAP).

Review and merge (2026-12-25): the airline type mix leaked counts of small groups (now types meeting the full rule, no counts); `airlanelog.sitecheck` added and clean on the real export; German privacy text and the no-figure message fixed; groups, bands and the unranking rule measured (OWNER_CHECKLIST, route comparison site, items 6 to 9).

### Groups at 15 % (feat/groups-15, 2026-12-25; not merged)

Owner decision: `group_threshold_pct` 25 % to 15 % (seed, site texts, docs, tests). The boundary is exact: 85 of 100 gave -15.000000000000002 and counted as lower, so the difference is rounded before the comparison. Window of 18 to 23 December: types 1,729 same / 190 lower / 207 higher (were 1,976 / 34 / 116), airlines 2,572 / 93 / 98 (were 2,667 / 28 / 68). 199 route files changed, only in `group`; `sitecheck` 0 problems.

### First changes after the owner's reading of the live site (fix/site-owner-review-1, 2026-12-25; not merged)

Route search matched any text containing the typed letters ("FRA" inside "San Francisco"): exact codes now win, other matches need the start of a word. Region filter (continent of both airports, or intercontinental) on the type and airline pages, worked out per region in the exporter with rule A and a differencing guard (`sitedata.region_cells`, `sitecheck`); window: Europe 9 types / 28 airlines, North America 16 / 21, Intercontinental 5 / 7 (all: 20 / 50). Credits shown once (sources page, same text as the attribution of the files, Form 41 added). English Impressum refers to the German one for the address.

### Leosforge "Cut" identity (feat/leosforge-identity, 2026-12-25; not merged)

Tokens, fonts, logo, favicons, manifest and social image from the brand kit; palette.ts and its tests follow tokens.css; DESIGN.md points at the kit. Open: "AirLaneLog" (logo) against "AirLaneLog" (texts); one-line fix needed in the kit's tokens.css comment.

### Names (fix/airlanelog-name, 2026-12-25; not merged)

Owner decision: AirLaneLog and SeaLaneLog everywhere. Redrawn logo lockups, favicon, social image and manifest from the kit (leosforge-brand 3a27250) in place; comments, docs, meta tags and tests use the spelling, and a test fails if the old one returns. Internal names stay lower case `airlanelog`.

### R5 daily operation (feat/daily-operation, 2026-12-25; not merged)

`airlanelog daily prepare` and `daily publish` (src/airlanelog/daily.py, seeds/daily.toml). Prepare: plan the days, run to AWAITING_APPROVAL, morning summary (JSON and Markdown, comparison with the previous day and the 7-day median, flags in words, QA failure named by gate), distinct exit codes. Publish: preflight, approval with one reference, 7-day rolling window with gaps (`allow_missing`, `replace_changed`, a day built with another method left out), site data, site check, purge, build, preview then production deploy with wall check and rollback. Auto approval off in the seed. Site: date range, last updated and the missing days with reasons on the home and coverage pages. Window length 7: METHODOLOGY. Not run: the backlog from 24 December (needs merged main).

### Public site and theme switch (feat/public-and-theme-toggle, 2026-12-25; pull request)

The owner made airlanelog.leosforge.xyz public. Deploys are now judged by `airlanelog check-public` (200 for pages and data, the headers of `_headers`, no cookie, the bytes of the build just made, data date shown; waits for the new build) and roll back when it fails; `check-access` warns if the pages.dev addresses stop asking for a sign-in. Publish steps: approve, window, site_data, site_check, purge, build, deploy, public_check, access_check (the preview step and the wall check are gone). Theme: System / Light / Dark in the header, localStorage `airlanelog-theme` only, applied before the first paint by `public/theme-init.js`, named in the privacy notice (German and English). "Private preview" texts removed; the legal pages keep the AI-drafted note.

### Method digest of the seeds (fix/method-digest-text-only, 2026-12-26)

`airlanelog.seedmethod`: the method digest of a seed ignores explanation keys (`reason`, `evidence`), comments and layout; the audit bundle records `seed_method_digests`; older bundles are read through `seeds/seed_digest_history.toml` (made from git by `scripts/seed_digest_history.py`). Days 18 to 24 December match again. An empty window stops the site export with a clear message.

### Search and sharing (seo/visibility-quick-wins, 2026-12-27; pull request)

Build step `seo-pages` (site/seo-build.ts, titles and descriptions in site/src/seo.ts): one HTML file per static page with its own title, description, canonical, og:url and Twitter tags; `app.html` is the shell for `/route/*`, `/type/*` and `/airline/*` (public/_redirects rewrites only those); the contact answers and `404.html` are noindex without canonical. The catch-all `/* /index.html 200` is gone, so unknown paths and missing data files answer 404. `sitemap.xml` is written by the build: the 10 static pages plus every route, type and airline with a data file. The start page carries JSON-LD: WebSite, Dataset (no licence named; coverage dates and regions from the data) and Leosforge as publisher; no personal data. The footer links to www.leosforge.xyz. `airlanelog check-public` compares each page with its own file and expects 404 for an unknown path. Tests: site/tests/seo.test.mjs, tests/test_publiccheck.py.

### Kept build, stale headers, rollback guard (fix/kept-build-and-stale-headers, 2026-12-27; pull request)

After the 25 December publish: the kept build is written automatically after a passed public check to `<data dir>/deploy/last-good`; old headers on unchanged static files (edge cache) are a warning, found with a cache-busting query string and retried, never a rollback; the rollback refuses a kept build older than the production it would replace and names the dashboard target.
