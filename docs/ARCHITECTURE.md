# AirLaneLog — Technical architecture

M1 implements one-day ingestion and the initial Silver identity map.
M2 implements [the local schema](../sql/01_schema.sql),
[views](../sql/02_views.sql) and [14 gates](../sql/03_gates.sql).
M3–M5 will populate the Silver contracts. Partition keys below describe
future Hive Parquet output. M2 stores candidate rows in ordinary DuckDB
tables and leaves M1 partitions unchanged.

M1 uses a POSIX writer lock, a projected msgspec decoder for gzip-compressed
readsb JSON, and bounded Polars batches for admission and point conversion.
The initial aircraft identity is the accepted ICAO address and registration
pair. Changes to either produce a new key pending later identity reconciliation.
The JSON manifest counts one raw record per trace member, including corrupt
members, and one written record per accepted trace. The separate `kept_points`
count is the Parquet row count. The SQL manifest preserves the variable
`dropped` counters as a map. Duplicate JSON keys at any depth count as
corrupt JSON, including equivalent names written with escapes. Local
retries hash the entire concatenated stream before reusing a published day.

Current admission accepts categories A2 through A5, requires header flags
and registration, and checks every observed nonblank callsign against the
[M3 commercial lists](DATA_SOURCES.md#commercial-admission-lists). Sparse point metadata
can supply category evidence. Missing evidence, any prohibited category
or flag, or an unrecognised callsign rejects the trace. M3 matches selected passenger identities against OpenFlights, adds documented cargo operators and applies explicit exclusions last.

## 1. Local execution

1. Lock the data root and record the run ID, package version, release tag and seed digests. The caller currently selects the release.
2. Stream adsb.lol split archives in memory. Never store raw days, including temporary files, logs or dead letters. Skip heatmaps. Project only needed fields and never read or store `ownOp` or `desc`.
3. Apply the commercial allowlist before any write. Require all trace checks below, reject missing or ambiguous evidence and count each rejection once. Exclude private, GA, military, state and police traffic. Never consult an aircraft registry.
   - Valid ICAO hex without a leading `~`.
   - `(dbFlags & 15) == 0`.
   - At least one category in the header or a snapshot. All observed categories must be `A2`, `A3`, `A4` or `A5`.
   - ICAO type on a curated commercial type list.
   - Callsign prefixed by a listed airline designator. Operator eligibility remains subject to owner review.
4. Write filtered Bronze points and aggregate counters. Keep `icao24` and registration only in Silver for accepted aircraft. Assign a random positive `aircraft_sk` independent of identifiers in the Silver aircraft dimension. Check uniqueness and persist the mapping. Link filtered points by this surrogate and reuse it across runs and SCD2 versions.
5. Clean and resample with streaming Polars. Wait for D−1, D and D+1 partitions before DuckDB stitching. Keep departures on D, then estimate fuel with NumPy and OpenAP. Restatements can reuse approved fuel when only factors change.
6. A single writer refreshes dimensions, computes allocations and runs the 14 checks. Publish only approved runs through DuckDB views over immutable files. Record checksums and paths in a run manifest. Keep failed runs isolated.

## 2. Storage

Use local DuckDB and Hive-partitioned ZSTD Parquet, for example
`bronze/dt=YYYY-MM-DD/`. Separate staging, licensed inputs, Silver and
approved Gold exports. Keep reference versions and checksums where permitted,
including OurAirports (public domain) and OpenFlights (ODbL). See
[the source register](DATA_SOURCES.md) for verification status.

Cloudflare R2 is a later storage target. Iceberg/Basin Catalog, D1 and Modal
are deferred options. No cloud account is required for local work.

The measured one-day **lower bound** is 0.50 GiB Bronze, 0.36 GiB Silver
points and about 6 MB for legs plus Gold combined per day. Allow additional
space for staging, spill, reference data and retained run versions.

### Retention policy

The [DuckDB settings](../sql/01_schema.sql) in `control.retention_policy` record the periods below, and `airlanelog purge` enforces them (see the Retention paragraph of the pipeline section below).

The original defaults (Bronze, a hot buffer, Silver positions and Gold snapshots) came from the sibling project SeaLaneLog at revision `25a4066`, whose evidence is not repeated here. AirLaneLog's own decisions below replace them.

| Data | AirLaneLog setting |
| --- | --- |
| Filtered Bronze positions | A working input only (owner decision 2026-12-23): deleted as soon as the runs of the previous day, the day and the next day are verified, and never older than its configured period (7 days by default, 30 days at most). A partition dated on or before UTC today minus the period is deleted. |
| Silver cleaned positions | 7 days by default (a working input, see M7b), 90 days is the hard upper limit the configuration refuses to exceed. A missing covering Gold snapshot never defers deletion. |
| Gold records and snapshots | No fixed end (`NULL`), subject to justified removal. Seven days is the snapshot interval. |
| Blocklist removals | Monthly blocklist purge, separate from ordinary age pruning. Not built yet (owner checklist). |

**Owner decisions (2026-12-22 and 2026-12-23).** A privacy notice of at most 90 days must always be true, so deletion of Silver positions never waits for a Gold snapshot:

1. Silver positions are deleted after at most 90 days with no exception. Positions are a working input, not an archive, so the default period is 7 days and 90 stays the hard limit.
2. The Silver identity mapping (`icao24` and registration to `aircraft_sk`) is kept for as long as Gold exists, so per-aircraft aggregation stays
   possible. This is a deliberate rule. Blocklist removal still deletes a mapping on request, together with the affected derived records.
3. Bronze is a working input, not an archive: deleted once the day's readers are verified, 7 days at the latest by default, 30 days as the cap. Gold has no fixed end.

Other non-position Silver state (checkpoints) still needs a lifetime before enforcement.

## 3. Medallion + Star Schema Data Model

### Layer A — `bronze` (Immutable)
- `bronze.ingestion_manifest` imports the M1 JSON fields by name, including the ingestion `run_id`, day, source and release, stream digest and size, filter and seed provenance, hours and counters. Local paths are excluded.
- Count corrupt records without retaining their payloads.

### Layer B — `silver_stg` (Physics-Ready, Zero Carbon Math)
- **`silver_stg.track_points_clean`** (partitioned by `flight_date`): `aircraft_sk`, `ts_epoch_ms`, `lat`, `lon`, `is_on_ground`, `alt_baro_ft`, `alt_geom_ft`, `gs_kts`, `track_deg`, `vert_rate_fpm`, `tas_est_kts`, `tas_source` (`MODE_S_TAS`|`MODE_S_MACH`|`GS_ERA5_WIND`|`GS_RAW`), `wind_u_mps`, `wind_v_mps`, `flight_phase` (`TAXI_OUT`|`TAKEOFF`|`CLB`|`CRZ`|`DES`|`TAXI_IN`), `dt_s`, `src_type` (`adsb`|`mlat`|`tisb`), `nic`, `nac_p`, `sil`, `rc`, `rssi`.
- **`silver_stg.flight_legs_stitched`** (partitioned by `dep_date_utc`):
  - Assign an independent random `leg_key` per leg in Silver. Persist the unique surrogate for reuse across calculations.
  - `match_key_15m = (icao24, origin_icao, dest_icao, FLOOR(dep_ts_epoch_s / 900))` is a Silver-only candidate match for re-stitches. Reuse `leg_key` only for confirmed one-to-one matches. Flag ambiguities for review and record confirmed splits or merges as old/new surrogate pairs.
  - `flight_purpose`: `SCHEDULED_PAX_BELLY`, `DEDICATED_FREIGHTER`, `COMBI`, `FERRY_POSITIONING`, `CIRCUIT_TRAINING`, `DIVERSION`. Classify purpose after stitching and exclude non-commercial legs before Gold.
  - `dep_ts_utc`, `arr_ts_utc`, `origin_icao`, `dest_icao`, `origin_snap_dist_km`, `dest_snap_dist_km`, `track_dist_km`, `gcd_km`, `origin_region`, `dest_region`, `split_reason`, `gap_count`, `gap_durations_s`, `max_gap_s`, `completeness_score`, `quality_flags`.

M4 runs one fresh workspace per departure day. The match tuple stays
in Silver. Within-build collisions receive `AMBIGUOUS_MATCH`. No cross-build
matches are automatically confirmed. Historical restitch approval, splits
and merges are still pending. Silver stores `INTERPOLATED` for bracketed
short TAS holes. The leg-level source can be `MIXED`.

### Layer C — `silver_star` (Conformed Star Schema Before Gold)

**Dimensions:**
- Planned `dim_date` (`date_sk` INT `YYYYMMDD`, `season_iata`, `is_reporting_period_closed`).
- `dim_airport` (`airport_sk`, `-1` unknown sentinel, `icao_code`, `iata_code`, `country_iso2`, `is_eu_eea`, `is_uk_domestic`, `elev_ft`, `geom_point`).
- `dim_aircraft_type` holds unverified seat and MTOW priors keyed by type, with registry version and digest. No airframe keys belong here.
- `dim_aircraft_scd2` (`aircraft_version_sk` (unique per version), `aircraft_sk` (stable per aircraft), `-1` unknown sentinel, `icao24`, `registration`, `doc8643_typecode`, `openap_typecode`, `openap_match_mode` [`EXACT`|`SYNONYM`|`SURROGATE`|`UNSUPPORTED`], `airframe_role`, `is_p2f_conversion`, `seats_installed`, `mtow_kg`, `valid_from_utc`, `valid_to_utc`, `is_current`, `classifier_rule_ver`). Joined `as-of dep_ts_utc`.
- `dim_operator_scd2` (`operator_sk`, `-1` unknown sentinel, `icao_airline_code`, `operator_name`, `valid_from_utc`, `valid_to_utc`).
- `airport_source` records the snapshot digest, download date if known, byte count and load time. ICAO codes retain their airport keys.
  A leg reference freezes the dimension row. For new snapping runs, select coordinates from `airport_snapshot` by source digest and airport key.
- `dim_factor_set` (`factor_sk`, `standard_id`, `version`, `basis` [`FUEL`|`TKM`|`PKM`], `distance_band`, `gwp_basis` [`AR5_100`|`AR6_100`], `fuel_pathway` [`JET_A1_FOSSIL`|`SAF_HEFA`], `lhv_mj_per_kg`, `ttw_co2_kg_per_unit`, `ttw_co2e_kg_per_unit`, `ttw_ch4_co2e_kg_per_unit`, `ttw_n2o_co2e_kg_per_unit`, `wtt_source_row_ref`, `ttw_ch4_kg_per_unit`, `ttw_n2o_kg_per_unit`, `wtt_co2e_kg_per_unit`, `co2_biogenic_kg_per_unit`, `rf_co2_multiplier`, `is_disaggregation_verified`, `rfi_co2_basis` [`SOURCE_EXACT`|`STOICH_3_16_REF`|`UNAVAILABLE`], `source_doc_id`, `source_row_ref`, `effective_from`, `effective_to`).
- `dim_allocation_rule` (`alloc_rule_sk`, `rule_code` [`IATA_EQUAL_MASS`|`ICAO_PLUS_50KG_SEAT`|`FREIGHTER_100`], `pax_mass_kg`, `seat_struct_mass_kg`, `excludes_uld_tare = TRUE`).
- Planned `dim_cabin_class_multiplier` (Economy / Premium Economy / Business / First seat-area ratios; `cabin_mix_source`).
- Planned `dim_load_prior` (`load_prior_sk`, `region_pair`, `airframe_role`, `season`, `pax_load_factor_est`, `belly_cargo_tonnes_est`, `freighter_load_factor_est`, `iso14083_option`).
- Planned `dim_source_license` (`license_sk`, `license_id`, `share_alike_required`, `attribution_text`).
- `dim_run_manifest` (`run_id`, `supersedes_run_id`, `git_commit_sha`, `openap_ver`, `ingestion_id`, `leg_build_run_id`, `primary_factor_sk`, `approved_disclosure_sk DEFAULT 0`, `manifest_sha256`, `run_status`).
- **`dim_disclosure`** (append-only; **`disclosure_sk = 0 -> disclosure_value = NULL`**, `disclosure_code = 'INTENTIONALLY_BLANK'`; future legal updates append `1, 2, 3...` with `locale`, `legal_basis`, `is_normative_scope`, `effective_from_utc`, `approved_by`, `approval_ref`).

**Atomic facts and intended export partitions**
- `fact_flight_leg` (grain: `(leg_key, leg_build_run_id)`, partitioned by `dep_date_sk`).
- `fact_leg_fuel_estimate` (grain: `(leg_key, calc_run_id, fuel_model_code)`, partitioned by **`dep_date_sk`** — NOT `run_id`!; separates `trip_fuel_airborne_kg`, `taxi_lto_fuel_kg`, `fuel_kg_low/mid/high`, `mass0_converged`, `is_payload_capped`, `bad_point_pct`, `gap_interpolated_pct`, `tas_source`, `fallback_reason`, `input_payload_hash`).
- `fact_leg_emissions_allocation` (grain: `(leg_key, calc_run_id, factor_sk, alloc_rule_sk)`, partitioned by **`dep_month_sk`**; stores `seats_installed` distinct from `pax_carried`, `disclosure_sk DEFAULT 0`, `contains_odbl_derived`, `iso14083_option`, `is_normative`, plus TTW and WTT columns with and without RF. The candidate view derives no-RF WTW).
- `fact_leg_emissions_defra_cmp` (strictly isolated DESNZ 2026 v1.2 fuel parity check + distance fallback with one row per leg, calculation and basis).
- `fact_pipeline_qa` (grain: `(calc_run_id, check_name)`).

### Layer D — `gold` (Approved Single-Grain Views & Marts)

Only approved runs with 14 completed checks, no blocking failure and a
matching `current_release` pointer for the departure date can enter Gold.
The primary factor and normative rows are selected before projection.
Agent views pin one allocation rule each. The default marts use
`FREIGHTER_100` for dedicated freighters and `IATA_EQUAL_MASS` otherwise.
The monthly view separates runs and rules and divides allocated freight
emissions by freight activity. The audit view currently carries only leg,
aircraft and calculation surrogates. Publication tools and restatement
exports are planned for M7.

Use `aircraft_sk` for per-aircraft grouping. Treat `-1` as unknown, never as
one aircraft. Use `leg_key` for lineage and for restatement diffs by run,
including old/new leg surrogates for splits and merges. Apply this contract
to audit exports and agent templates too. Allowlist output fields and exclude
`icao24`, registration, `match_key_15m`, identity mappings and any encodings
or hashes that permit recovery or guess checking of aircraft identifiers.
Include metadata and file paths in this check. Public trackers can still link
stable keys, times and airports to tails. This residual risk is accepted for
airline aircraft.


- `gold.v_agent_iata_current` (`1 row = 1 approved leg`, pinned to `IATA_EQUAL_MASS`, resolves `dim_disclosure` cleanly to `NULL` for ID `0`).
- `gold.v_agent_icao_cmp` (`1 row = 1 approved leg`, pinned to `ICAO_PLUS_50KG_SEAT`).
- `gold.mart_leg_emissions_current`, `gold.mart_route_intensity_monthly`, `gold.mart_iso14083_disclosure`, `gold.mart_defra_reconciliation`, `gold.mart_audit_lineage_export`.

---

## 4. QA gates

The runner evaluates one staged calculation against its own source manifest
and leg build. It persists each gate's measurement, comparison, threshold,
severity and result before raising on a blocking failure. Warnings leave
the run eligible for separate approval. Use a new run for corrections.
Missing required measurements fail their gate. Tests supply synthetic
values for inputs awaiting M3–M5. No factor row in the tests is a source
for production calculations.

| # | Check Name | Severity | Rule / Threshold |
|---|---|---|---|
| 1 | `PK_UNIQUENESS` | `[BLOCKING]` | `0` duplicate `(leg_key, calc_run_id, fuel_model_code)` rows in `fact_leg_fuel_estimate` |
| 2 | `UNKNOWN_SENTINEL_SHARE` | `[WARN >15% BLOCK]` | Percentage of commercial airborne legs with unknown aircraft or either airport. Warn above zero through 15% inclusive, block above 15%. An empty denominator records zero. |
| 3 | `MASS_BALANCE_ALLOC` | `[BLOCKING]` | `ABS((pax + belly) - total) <= 0.01 kg` of allocated emissions on each `SCHEDULED_PAX_BELLY` or `COMBI` row, including comparison rules |
| 4 | `RFI_ISOLATION` | `[BLOCKING]` | `wtt_with_rf == wtt_no_rf` and TTW delta matches `(rf_mult - 1) * ttw_co2_kg` within `0.01` kg. Either with-RF field triggers both checks at 1.7. |
| 5 | `FACTOR_DISAGG_VERIFIED` | `[BLOCKING]` | Every proposed RF row needs verified disaggregation and a recognised combustion basis. Either missing condition blocks before approval. |
| 6 | `GLEC_VS_DESNZ_PARITY` | `[BLOCKING]` | Absolute median of signed fuel-only no-RF WTW differences in percent of the primary value, at most 1%. Use the default rule only. Missing pairs or a zero denominator block. Only a nonempty day with matching, explicitly flagged distance fallbacks on every eligible leg passes without fuel comparisons. |
| 7 | `OPENAP_CONVERGENCE` | `[WARN]` | Percentage of OPENAP rows unconverged, capped or missing flags must be below 5%. No OPENAP rows warns. |
| 8 | `INTENSITY_BAND` | `[WARN]`, `[BLOCKING]` above the share | Warns with the count of distinct primary default-rule legs with an intensity outside inclusive `250–2,500 g CO2e/tkm` (withheld legs are not counted). Legs above a plausibility limit (`25,000 g/tkm` or `2,500 g/pkm`) are withheld whole (`withheld_reason`, left out of `v_publishable`); the gate is BLOCKING when `withheld_legs > 0.1 %` of the legs that would otherwise publish, overall or in any open region with at least `min_withheld_legs_region` (3) withheld legs (`control.withheld_summary`, `max_withheld_share_pct`, measured value = the worst counted share in percent). |
| 9 | `DAY_COVERAGE_HOURS` | `[WARN]` | `coverage_hours_present < 24` in `bronze.ingestion_manifest` |
| 10 | `NON_AVIATION_EXCLUDE` | `[BLOCKING]` | `0` non-commercial or surface rows in any Gold leg output. Check candidates before publication and compare the installed Gold SQL definitions with their trusted baseline, including aliases. Reject extra Gold tables and views. Tests verify exact view projections and synthetic values. |
| 11 | `DISCLOSURE_ID0_MUST_BE_NULL` | `[BLOCKING]` | Exactly `1` row in `dim_disclosure` with `disclosure_sk = 0` AND `disclosure_value IS NULL` and code `INTENTIONALLY_BLANK` |
| 12 | `DISCLOSURE_FK_INTEGRITY` | `[BLOCKING]` | `0` null or orphan `disclosure_sk` values in `fact_leg_emissions_allocation` |
| 13 | `DISCLOSURE_DEFAULT_ZERO_GUARD` | `[BLOCKING]` | All rows use `disclosure_sk = COALESCE(dim_run_manifest.approved_disclosure_sk, 0)` |
| 14 | `PRE_BRONZE_DROP_RECONCILE` | `[BLOCKING]` | Absolute residual between raw traces and written traces plus all map counts must equal zero. Empty maps contribute zero. |

---

## 5. DuckDB connections

Callers configure memory, threads and local spill on their connection.
M2 needs no spatial extension. When M4 loads it for airport snapping,
set `geometry_always_xy = true`. Never log SQL containing credentials.


## M4 checks and publication binding

`control.fuel_qa` records gates 1, 2, 7, 9 and 14 only. Blocking failures
raise after recording diagnostics. The M4 manifest uses -1 for a pending
primary emissions factor. M5 must provide a real calculation before full QA.

Allocation `pax_kg`, `belly_kg` and `total_kg` are WTW no-RF kg CO2e.
Allocation and comparison rows identify the fuel model and low/mid/high
scenario. Comparison rows also carry the factor key and applicable distance.
Full QA saves a SHA-256 digest of ordered row hashes for source and calculation
metadata (excluding mutable approval status), legs and aircraft, candidates,
fuel, comparisons and gate results. Gold checks it at read time. Use the same
time zone for QA and publication. This detects accidental data drift under
trusted schema administration. M7 still needs immutable publication storage.


### M4 fuel lineage and regional coverage

`fact_leg_fuel_estimate` carries the OpenAP model request
(`openap_typecode`), its resolved properties, drag polar and kinematic
codes (`openap_aircraft`, `openap_drag`, `openap_wrap`) and the match mode.
An exact or synonym match describes model availability. A failed track
may still have a match. Count estimates using the numeric fuel value plus
`fuel_model_code`, `is_fallback` and `fallback_reason`. Reviewed external
mappings in `openap_surrogate` require a rationale and review reference.
The fact preserves `surrogate_review_ref`. No mappings are active by default.

`control.gate2_by_region` reports the same commercial airborne population
and unknown-key numerator as gate 2. `both_airports_pct` checks airports
alone. For diagnostics only, label each end by the continent of the nearest
medium or large OurAirports facility with an ICAO code. Use the first and
last observed position, including unknown airport endpoints. Only the
continent is returned. A leg belongs to EU, NA or another continent when
both ends have that label, EU_NA when one end is Europe and the other North America (either direction, `[[pairs]]` in `seeds/regions.toml`, judged at the same 15% as every other region),
otherwise INTERREGIONAL or UNKNOWN. These are
geographical groups, independent of EU membership. GLOBAL includes them
all. Publication still requires the unchanged global gate.


### M5 emissions and allocation

[`05_emissions.sql`](../src/airlanelog/sql/05_emissions.sql) runs once for a
staged calculation through `airlanelog.emissions.calculate`. It writes the
`mid` scenario only: one normative row per leg, rule and the primary factor,
and separate non-normative rows for DESNZ and any comparator. Allocation
adds `fuel_model_class`, `load_basis`, `load_prior_ref`, `cargo_kg`,
`distance_km`, `pax_km` and modelled intensities. `dim_allocation_load_prior`
holds reviewed priors. Gold gains `mart_leg_flags_current`, three daily
aggregates by operator, route and type, `mart_run_coverage` and the leg mart `mart_leg_route_current` for routes over several days (one row per published leg; route as ICAO airport pair with direction and a direction-free key, type, operator designator, comparable flag, fill kinds, grade; no icao24, registration or callsign). Each
carries the shares of fuel classes, assumed loads and unverified factors,
and none carries an aircraft key beyond the existing leg views.


### M5b route inference and regional gate 2

`routeinfer.apply` fills the inference columns of the build workspace before the Silver
writes, using the pinned table from `data/reference/vrs/`. `fact_flight_leg` carries the
observed keys, the inferred keys, both sources and the table digest. `v_candidate` exposes the
effective airport (observed, else inferred) together with its source, so route marts group by
the best known airport and show the inferred share. `control.leg_region`, `control.region_gate_calc`
and `control.gate2_by_region` evaluate gate 2 per region from `seeds/regions.toml`, `run_qa`
persists the result in `silver_star.fact_region_gate` (bound into the run digest), and
`v_publishable` keeps only legs whose region passed. M5 follow-ups also live here: a verified
primary factor is required for Gold, `operator_sk` comes from `silver_star.operator_key`,
`dim_aircraft_type.body_class` comes from `seeds/body_class.toml`, distance-only legs have a row in
`fact_leg_fallback_status`, and the run manifest records `glec_source_sha256` and `route_table_sha256`.


### M7 outputs, CLI and retention

**Entry point.** `airlanelog run --day D` (or `python -m airlanelog.cli run`) drives one day:
ingest D-1, D and D+1 (streamed, never stored, idempotent per day), the day workspace
(`work/<D>/workspace.duckdb`: reference loads, legs, route inference, fuel), emissions, all 14
gates, and publishing. Progress is in `work/<D>/state.json`, so a crashed run resumes after its last
finished step and a finished day does no work. A run that passed QA stops at `AWAITING_APPROVAL`.
It publishes only when called again with `--approval-ref`, which a human supplies (H-01). A run that
failed a blocking gate stays `QA_FAILED`, with an audit bundle and no Gold. `--restate` adds a new
run beside a published one, with `supersedes_run_id` in its release record, and overwrites nothing.

**Data directory layout** (mirrorable to R2 unchanged, each tree separate):

| Path | Content | Life |
| --- | --- | --- |
| `bronze/dt=D/` | filtered positions and manifest | released once the readers of the day are verified, 7 days by default, 30 at most |
| `silver/positions/flight_date=D/run-<id>-*.parquet` | cleaned positions | 7 days by default, 90 at most |
| `silver/aircraft/*.parquet` | `icao24` and registration to `aircraft_sk` | as long as Gold exists |
| `runs/<run>/` | Silver leg and fuel facts, `pipeline_manifest.json` | kept |
| `gold/<mart>/dep_date=D/run-<id>.parquet` | approved Gold, ZSTD | no fixed end |
| `gold/_releases/dep_date=D/release-<id>.json` | append-only release record | no fixed end |
| `static/dt=D/run-<id>/*.json` | website files, open regions only | no fixed end |
| `audit/<run>/` | `audit_bundle.json`, `ATTRIBUTION.md`, `SHA256SUMS` | kept |

The run id is in file names, never a partition key. A reader finds the current run of a day from
the newest release record, which names its files. Existing files are verified, never replaced.

**Static files.** `summary.json`, `operators.json`, `types.json` and `routes.json` (top 500 routes)
come from the Gold views only, so only open regions appear. They stay under 5 MB a day, keep full-leg
and observed-segment-only totals in separate fields, carry the inferred and load flags and the credit
text of every source used, and need no per-visitor database.

**Code revision.** The build records the git revision and whether the checkout was dirty in `dim_run_manifest.git_commit_sha` and `code_dirty`, and in `runs/<run>/pipeline_manifest.json` (`code`). Approval is refused unless the checkout is clean and at the revision of the build, and the run was built from a clean checkout; an unknown revision (no git checkout, or a run built before this check) is refused too. `--allow-code-mismatch` approves anyway and the accepted reasons are kept under `code_override` in the pipeline manifest, under `code.override` in the audit bundle and as `code_override` in the release record (empty lists when there was no override). Untracked files that are not ignored make a checkout dirty.

**Audit bundle.** Per run: code version and revision, Python, DuckDB and Polars versions, the digests
of the adsb.lol release and manifest of every input day, airport snapshot, route table and GLEC source,
the digest of every seed, the run manifest, any warnings of the run (`warnings`, for example `NO_LOAD_PRIORS`), all 14 gate results, the gate 2 result of every region, row
counts, the exported files with digests, the approval, and the attribution text.

**Retention of superseded runs.** Besides the date rule, `airlanelog purge` deletes the cleaned positions (`silver/positions/flight_date=*/run-<run>-*.parquet`, three dates per run) and the `work/<day>/state-<run>.json` archive of every run that a release record supersedes (`retention.superseded_runs`, read from `gold/_releases` only). It also deletes a failed or abandoned attempt (`retention.stale_runs`): a run in no release record, not the day's current `state.json`, whose archived `work/<day>/state-<run>.json` names a day whose one current published run was built after the attempt's last step (kinds `stale_positions`, `stale_state`, with its `status`). It keeps current runs, the day's current attempt, failed runs of a day with nothing published, and any run whose day or times cannot be read. A day whose records do not show exactly one current run, or whose record cannot be read, is skipped and reported. A rebuild never needs these files (it re-reads Bronze or downloads the archive named in the audit bundle). The run's own tables `runs/<run>/` (Parquet copies of its legs and fuel facts and its pipeline manifest) go with it (kinds `superseded_run_tables`, `stale_run_tables`); a failed run is also recognised from that pipeline manifest when its state archive is gone. Gold, release records, audit bundles, the tables of current, pending and unfinished runs, `silver/aircraft` and reference data are untouched. Entries have kind `superseded_positions`, `superseded_state`, `superseded_run_tables`, `stale_positions`, `stale_state` or `stale_run_tables` with `run_id` and `superseded_by` (the published run that replaced it, and the `status` of a stale run), and go to `retention_log.jsonl` like the date rule.

**Retention.** `airlanelog purge` enforces "never older than the configured period" (Bronze 7 days by default, 30 at most) and "never older than 90 days"
(Silver positions) by partition date. A partition named for a UTC date holds points from 00:00 of that date,
so at a purge on day T the partition dated T-N is already N days old and is deleted: `d <= T - N`. What
remains is younger than N days when the purge finishes, and a point can pass N days only in the gap before
the next run, so the purge must run at least daily. Gold snapshots never defer deletion. The command is a dry
run unless `--execute` (`make purge` and `make purge-execute DATA_DIR=...` are the one-command entries, scheduling is the owner's decision, see OWNER_CHECKLIST), safe to repeat, logs to `retention_log.jsonl`, and refuses a configured period above 90
(Silver) or 30 days (Bronze). A partition name with an invalid date, or a workspace that is in use, is skipped,
listed under `skipped` and makes the command exit non-zero, while everything else is still purged. It never
touches `silver/aircraft` (kept while Gold exists, deleted by a blocklist request through its own process) or Gold.

**Run without load priors.** `airlanelog run` goes on when the load priors file is missing (reviewed per-type priors may still supply loads), but warns at the start (stderr), in the result and the pipeline manifest (`warnings`) and in the audit bundle, with the code `NO_LOAD_PRIORS`; legs without a prior then have no loads and gate 3 stops publication. `airlanelog rebuild` refuses to start without the file.

**Daily operation (`daily.py`, R5).** `airlanelog daily prepare [--day D | --through D [--from D]]` plans the days (default: the newest day after the newest published day whose next-day adsb.lol archive exists; `--through` takes every day after the newest published one, in order), runs each with `pipeline.run_day` to AWAITING_APPROVAL with the standard data directory, routes and load priors, and writes `<data dir>/daily/<day>/summary.{json,md}`. Exit codes: 0 prepared, 3 archive not there yet, 4 a day failed QA (the rest of a batch is still prepared; 4 wins over 3), 5 nothing to do, 1 error. Nothing is approved and a failed day is never retried. `airlanelog daily publish --day D [D ...] --approval-ref REF` first refuses unless every day was prepared and is waiting (or published) and the checkout is clean and at the build commit (`codeversion.check_approval`, no override exists in this command), then runs: approve each day (`run_day` with the reference), route window (7 days, `allow_missing`, `replace_changed`), site data, `sitecheck` (any problem stops), purge, site build (`make site-build`), `scripts/site_deploy.sh main` (production), then the public check of `airlanelog.leosforge.xyz` against the build (`publiccheck.check_public`; a failure rolls back, see Rollback below) and the optional access check of the `pages.dev` addresses (`publiccheck.check_access`, a warning only). The steps are named approve, window, site_data, site_check, purge, build, deploy, public_check, access_check. It stops at the first failing step and names it; each step can be run again (approval, window and site data are idempotent, the purge is safe to repeat, a repeated deployment only adds one). `daily/publish_log.jsonl` records every step. `[auto_approval]` in `seeds/daily.toml` is off; with it on, both commands refuse. The window (`routewindow.build(..., allow_missing=True)`) holds the published days of the last `window_days` calendar days, lists the others with the reason from the day state (`missing_reason`) and leaves out a day built with another method than the newest; its manifest carries `start`, `missing_days`. `sitedata` writes `window.start`, `included_days`, `missing_days` and `updated_at` (the publish time of the newest run record) into `meta.json`, and `start` and `updated_at` into `index.json`; the home page and the coverage page show them. Rollback (reviewed three times): wrangler has no rollback command and its `delete` asks for confirmation, answers "no" by itself without a terminal and exits 0, so the delete needs `--force`, which also switches off Cloudflare's refusal to delete a live deployment; the code therefore acts only when every check holds, and anything unclear means nothing is redeployed or deleted. The kept build is updated automatically, never by hand: right after a public check that passed (also with warnings), `keep_good` copies `site/dist` to `<data dir>/deploy/last-good/` and writes `last-good.json` (deployment hash, time, the production it replaced); it lives with the data, so any checkout or worktree finds the same one, and it replaces a directory, a link or a file; a failure to keep it is a loud warning in the result and the log, not a rollback. A rollback needs, from the deployment list (parsed by column): the failed deployment on main with the production it replaced listed below it, and the kept build being that previous production or a newer one. A kept build OLDER than the production it would replace is never redeployed (it would bring back an older site, such as one without the contact form): nothing is deployed or deleted and the message names the previous deployment to roll back to in the dashboard. Then the kept build is deployed again, and the failed deployment is deleted only if the list shows the new one newest on main and the failed one older, never the kept build's own deployment. Success is Cloudflare's "Successfully deleted deployment <id>" for that id and the id gone from a second list.

**Public site (`site/`).** A static React app deployable later to Cloudflare Pages. `airlanelog site-data` (schema 2) exports the route window (`airlanelog route-window`), not single days. It takes the latest window end (or `--end`/`--days`), refuses several window lengths for one end, verifies the window digest and `routewindow.verify_window`, and for each day of the window takes the current release by release record (the record no other record supersedes, `routewindow.current_run`, never file time); that run must equal the run the window manifest names, and release, Gold digests and the leg mart digest are verified again. It writes JSON under `site/public/data/`: `index.json`, `meta.json` (window, kinds with their share in the window, method, uncertainty, fuel check, ocean gap, sources, attribution), `search.json` (airports and routes with enough flights), `routes/<A>-<B>.json` (one file per route, both directions), `types/` and `operators/` (an index and one file each), `days/<day>.json` (day totals and region gates). Only cells that pass display rule A (10 flights, 3 days, 2 aircraft, seed `route_window.toml`) are written, type and airline rows per distance band must pass the rule themselves, and complementary suppression of the window is kept, so no hidden cell can be computed back. There are no per-flight rows and no identifiers; the export refuses a forbidden key and the site refuses it again on load. Types that the fuel seed marks not comparable (with a plain reason, required by `fuel.py`) or with over half of their flights not comparable are listed apart, never ranked. Groups (clearly lower / about the same / clearly higher) use 15 % against the route median (`group_threshold_pct`, owner decision 2026-12-25; exactly 15 % is still about the same). Rows of `types/` and `operators/` also carry `regions` (continent of both airports, or `intercontinental`), each region cell worked out in the exporter, passing rule A itself and guarded against differencing (see METHODOLOGY, Regions); `meta.json` has `regions` with the counts. The export refuses a day whose factor set is not verified. About 2,600 files and 9 MB for six days.
The site loads nothing from another origin (`public/_headers` sets a content security policy with `default-src 'self'`), stores nothing in the browser except the theme choice (`airlanelog-theme` in localStorage, applied by `public/theme-init.js` before the first paint, changed by the switch in the header) and the visitor's statistics choice (`airlanelog-consent`, written by `public/consent.js`). Cloudflare Web Analytics (manual setup) loads only after the visitor clicks Accept in the banner; the page never carries the beacon. Every figure is drawn through one component that puts the filled-in kinds that can change it, with their share of legs, and the fuel model caveat beside it (`site/src/lib/figures.ts`). The page texts of methodology and disclosures follow docs/METHODOLOGY.md and docs/DISCLOSURES.md, and the disclosure page is generated from the disclosure block of the data.
`make site-preview` builds and serves it on 127.0.0.1:4173. What a deployment needs from Cloudflare is in OWNER_CHECKLIST.

**Deployment of the site (2026-12-24, public since 2026-12-25).** The built `site/dist` is uploaded to the Cloudflare Pages project `airlanelog` (classic Pages, production branch `main`, deployed from the machine with `wrangler pages deploy`, never `--force`). The owner removed the Cloudflare Access application from `airlanelog.leosforge.xyz`, so that address is public; `airlanelog.pages.dev` and the per-deployment addresses still ask for an Access sign-in (account team `little-sea-c448`). Order: `make site-build SITE_DATA_DIR=<data dir> VITE_ALLOW_PLACEHOLDER_OPERATOR=` (set but empty, so placeholders fail the build), then `make site-deploy` (production), which runs `airlanelog check-public` (`publiccheck.py`): the public host is fetched as a visitor, without cookies and without following redirects, and must answer 200 for the pages, the data files, an asset and the icons, carry the headers of the `/*` block of `site/public/_headers` (the CSP, referrer policy, nosniff, permissions policy), set no cookie, and serve the very bytes of `site/dist` (`index.html`, the asset, `data/index.json` with its date range and update time, meta, search, a route), waiting up to 90 s for the new build to arrive; the data it serves passed `sitecheck` in the step before. A failure there is the trigger for the rollback; a difference that is only old headers on an unchanged static file is not: after a change of `site/public/_headers`, Cloudflare's edge cache keeps serving such files (favicon, images, scripts whose bytes did not change) with the headers of their cached copy; the check fetches the same file again with a query string nobody has used (`?airlanelog-check=N`), and if that gets the right headers (right body, no cookie) the plain address is a warning, retried for the wait time in case the cache clears, never a failure and never a rollback. Wrong headers on the fresh address too, a wrong body, a cookie or a missing page stay failures. `airlanelog check-access` is the optional second check: the `pages.dev` addresses should answer 302 to `*.cloudflareaccess.com`; if one does not it is a warning, never a rollback. `make site-deploy-preview` makes a preview deployment and only runs the access check. Only Pages is touched: nothing goes to R2 (the bucket `airlanelog-gold`, EU, stays empty) and Access, DNS and the custom domain are the owner's.

**Day workspaces.** `work/<D>/workspace.duckdb` holds Silver legs, aircraft versions (with `icao24` and the
match key) and the run's tables. Cleaned positions are removed from it, and the file is rewritten (a DELETE
alone leaves the bytes in free blocks), as soon as the Parquet copy exists, so a run that waits for approval
holds no positions. As a safety net `purge` deletes the workspace file once its departure day is 90 days old
(the small `state.json` stays) and rewrites any younger workspace that still holds an expired position.
This 90-day life for workspaces is an interim rule pending owner confirmation (OWNER_CHECKLIST). `runs/<run>/`
keeps the leg and fuel facts, which carry surrogate keys only.


### M7b: positions are a working input, rebuilding, and adsb.lol availability

**Retention values.** Bronze defaults to 7 days (and is normally released earlier, see below) and may be set lower but never above 30. Silver positions default to
7 days and may be set lower but never above 90. The configuration refuses a value above either limit
(`RetentionConfig`). Why 7: a day D needs the positions of D-1, D and D+1, so its run can start only when D+1
is complete, about two days after D. The remaining five days are margin to repeat a failed or late run before its inputs
are removed. Legs, fuel, emissions, the Silver ID-link table (`silver/aircraft`) and Gold are not positions and are kept.

**Consequence for recalculation.** After 7 days the cleaned positions of a day are gone, and its Bronze is released once its
runs are verified. Recalculating an old day after a method change therefore means re-ingesting the day: Bronze if it is still
there, otherwise a new download of the same adsb.lol release, then all of Silver, fuel, emissions and QA again.
`airlanelog rebuild --day D` does that from the audit bundle of the latest published run: it re-ingests the recorded release tag
(through the recorded asset URLs), refuses the rebuild if the archive's SHA-256 differs from the original, runs the day as a new
run beside the old one (`run --restate`) and reports whether the code revision, seed files, reference files or load priors differ from
the original run. It needs the load priors file (`--load-priors`, default `data/reference/loads/load_priors.parquet`) and refuses to
start without it, so a rebuild never runs without loads. The run manifest and the audit bundle hold what a rebuild needs: release tag and asset list, SHA-256 of
every part and of the whole day, the code version, and the digests of every reference file and seed.

**adsb.lol gives no availability guarantee.** Its documentation says the data comes "with no accuracy or availability
guarantee", one person runs the project, and GitHub hosts the releases at its discretion. Observed practice: every day
since 2023-03-11 is still downloadable and nothing has been deleted, but one day has no prod release (2026-05-06), a few are
truncated (2026-05-05, 2023-03-31, 2023-04-03; 2026-05-04 has 210 of 256 trace folders), 2025-05-28 to 2025-06-10 exist only
as `-prod-0tmp`, and older assets carry no GitHub digest. No complete mirror of the original archives exists. What this means:
(1) a rebuild from a re-download can fail or return a different day, so the digest check is mandatory and a mismatch stops
the rebuild; (2) release lookup tries `-prod-0`, `-prod-0tmp` and `-staging-0` in that order and records the tag asked for, the
tag used and the fallback in the day manifest; (3) an archive below half the median of recent days, below an absolute floor or
with fewer than 256 trace folders is refused unless `--allow-partial-archive` is given, and the manifest records the check;
(4) every day manifest keeps the asset names, sizes, GitHub digest where one exists, our own SHA-256 of each part and the fetch
time, durably under `manifests/ingest/` (it outlives Bronze); (5) `airlanelog check-archives` sends one HEAD request per recorded
asset, compares content length and exits non-zero on any missing or changed asset. Run it monthly. Keeping the filtered Bronze
of every day behind a published run would remove the dependency on adsb.lol. The owner decided against it (2026-12-23): if adsb.lol removes an archive, that day cannot be rebuilt, and the published Gold and its audit bundle remain.

**The site must show what was filled in.** Owner rule: every value built on filled-in information is disclaimed. A future site has to
render the `fill_kinds` flags (leg level), the `pct_fill_*` columns (aggregates), the `disclosure` block of each static file
(plain-language text and share of legs per kind), and the fuel quality grade and uncertainty band, next to the value they qualify, not
on a separate page. The text lives in `airlanelog.disclosure` and [DISCLOSURES](DISCLOSURES.md). `disclosure.verify_gold` refuses to export a
Gold view that shows a derived value without its flag, and the static builder refuses rows without them.


### M8a: dropping Bronze

The owner decided not to keep our own copy of the filtered flight data. The adsb.lol archive is the raw record, and the only thing we keep
of an ingestion is its fingerprint manifest (tag, asset names and sizes, digests, our SHA-256 of every part, fetch time) under `manifests/ingest/`
and in the audit bundle. The filtered Bronze of a day exists to feed the stitch, so it is read by the runs of the day before, the day and the day after.
`pipeline.release_bronze` deletes the Bronze of day X as soon as the runs of X-1, X and X+1 all passed their blocking gates (state `QA_PASSED`).
A run that failed, or a neighbour that was never run, keeps the Bronze until the period (default 7 days, hard limit 30) removes it, so a failed run can be
repeated. The shortest safe lifetime is therefore three runs after ingestion, and 7 days is the backstop. A run that needs a Bronze day that is gone
fetches the archive again and checks its digest against the manifest.

**Accepted consequence.** If adsb.lol removes or changes an archive, that day cannot be rebuilt (`rebuild` refuses a changed digest and a missing
release stops the re-ingest). Published Gold, its release record and its audit bundle stay, and so do the manifests that say what the input was.


### M8a: layered load priors

`airlanelog build-priors` turns the pinned open files (`data/reference/loads`, listed with digests in `seeds/load_sources.toml`) into one ZSTD Parquet file of
priors, `dim_allocation_load_prior_v2` (one row per measure, grain and key, with source, licence, reference period, sample size and file digest). A sampled load cell that is too thin (under 50 departures) or implausibly low (passenger load factor under 30% with under 200 departures) is skipped in `06_load_priors.sql` (`lp_cand`, `lp_best`, `lp_skipped`; `[cell_rule]` in `seeds/load_sources.toml`) and the next layer applies; `fact_leg_load_prior.cell_skipped_reason` and `cell_skipped_note` say what was skipped, `LOAD_CELL_SKIPPED` is the fill kind, and the note is appended to the allocation row's `load_source`. `airlanelog run --load-priors`
loads it into the day workspace and the run manifest records its SHA-256. `loadpriors.resolve` (`sql/06_load_priors.sql`) then writes `fact_leg_load_prior`, one row per leg with the
winning layer of each measure (passenger load factor, seats, belly cargo, freighter payload), and `05_emissions.sql` reads only that table. The older
`dim_allocation_load_prior` stays as layer 0 for reviewed or observed priors. Allocation rows, Gold flag views and the disclosure blocks carry `load_grain`, `load_source`,
`load_ref_period` and `load_sample_departures`; legs on a class, national or DESNZ default are `DEFAULT_LOAD`, legs on a manufacturer seat prior of the registry (`TYPE_SEAT_PRIOR`, step 2 of the seat order; from the first day prepared after 2027-01-01 is merged) are `ASSUMED_SEATS`. The Gold sidecars and static files
list the sources used (BTS, Eurostat, Statistics Canada) with their credit text. Gate 3 passes when every leg has a prior at some layer.

**Route window (`routewindow.py`, `airlanelog route-window --end D --days N`).** Reads `mart_leg_route_current` of N consecutive published days and writes `gold/mart_route_window/end=D/window=N/mart_route_window.parquet` and `manifest.json` (never changed once written). Each day comes from exactly one run: the release record no other record of that day supersedes; no record, or more than one, is refused with the day and run ids named, and so is a day published without the leg mart. All runs must have the same method: the method digests of the method seeds (`seeds/route_window.toml`; `seedmethod.py`: the seed is parsed, the keys that only explain, `reason` and `evidence`, are dropped and the rest is hashed in a canonical form, so a changed wording, a comment or the order of lines is not a change of method while any number, list or other key is), the load priors file, the route table and the code version in their audit bundles; bundles written before this carry only the byte digest of each seed and are read through `seeds/seed_digest_history.toml` (every version of every seed in git, made by `scripts/seed_digest_history.py`; a digest not in the table stays as it is and mismatches); a difference refuses the window and names the seed or input. Cells are a route (direction kept, a direction-free `route_key`), a route by aircraft type and a route by operator. Per cell: flights, days, distinct aircraft (counted, never listed), total CO2e of every flight, and, from the comparable fully observed flights only, the median and quartiles of CO2e per flight and of g per passenger-km and per tonne-km, the median method band, the share of each fill kind, the share of partial and of not comparable flights. The display rule (at least 10 flights, 3 days and 2 aircraft, `seeds/route_window.toml`) suppresses a cell from the file and counts it in the manifest by level and by reason; comparison columns are empty unless the comparable flights alone meet it. `verify_window` refuses a file with an identifier column, a cell under the rule or a day with two runs, and `verify_gold` refuses an identifier column in any Gold view.

