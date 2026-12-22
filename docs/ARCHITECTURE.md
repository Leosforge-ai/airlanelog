# AirLaneLog — Technical Architecture

## 1. End-to-End Execution DAG (Two Waves + One Writer)

Splitting parallel day processing into **Wave A** and **Wave B** separated by **Barrier A** removes cross-midnight backfill race conditions; funneling all Basin Catalog Iceberg commits through **Phase C (single writer)** removes optimistic-concurrency write conflicts.

```text
[Phase 0: Lock & Plan] (Coordinator | CONTROL_RW)
  |-- UUIDv7 run_id, lock (date_set, stage, git_sha), check PREFERRED_RELEASES.txt
  |-- Fast Path (--recalc-only) -------------------------------+
  v                                                            |
[Wave A: Stream Ingest & Polars Clean] (Parallel/day | R2_STAGE_ONLY)
  |-- Stream .tar.aa/.tar.ab -> in-RAM Pre-Bronze GDPR filter -> Zstd Parquet
  |-- Polars clean, 'ground' cast, Mode-S/ERA5 TAS, phase tags, 5s/30s resample
  v                                                            |
[Barrier A: Neighbor Check] (Coordinator | R2_READ + CONTROL_RW)
  |-- Verify clean/dt=D-1, dt=D, dt=D+1 exist (else DEFERRED_MISSING_NEIGHBOR)
  v                                                            |
[Wave B: Stitch Legs & OpenAP Physics] (Parallel/day | R2_STAGE_ONLY)
  |-- DuckDB [D-1, D, D+1] stitch, airport snap, flight_purpose, leg_key, match_key_15m
  |-- OpenAP 2.6.2 flat NumPy fixed-point mass solver + LTO/taxi -> staged Parquet
  v                                                            v
[Phase C: Single-Writer Commit & QA] (ONE Coordinator | BASIN_COMMIT_WRITER + CONTROL_RW)
  |-- Step 2: SCD2 ref refresh (if SHA-256 changed)
  |-- Step 6: GLEC v3.3 primary SQL + isolated DESNZ 2026 v1.2 cmp/fallback SQL
  |-- Step 7: Sequential append-only Iceberg commits (1 table at a time)
  |-- Step 8: 14 QA checks -> APPROVED (or QA_FAILED hold) + restatement diff + snapshot_id
  v
[Gold Single-Grain Views] (BASIN_AGENT_RO)    [Phase D: Weekly Hygiene] (BASIN_MAINT)
  |-- v_agent_iata_current, v_agent_icao_cmp    |-- Compact to 256 MB Parquet
  |-- Parameterized templates -> agent_query_log |-- Expire unpinned silver_stg snapshots
                                                 |-- Retain pinned gold closes (10 yrs)
```

---

## 2. Storage & Jurisdiction Isolation (Cloudflare R2 + Basin Catalog + D1)

| Prefix / Resource | Contents | License / PII Class | Jurisdiction / Retention |
|---|---|---|---|
| `r2://airlanelog-bronze-odbl/dt=YYYY-MM-DD/` | Parsed commercial-only `adsb.lol` Zstd Parquet (skip `heatmap/`) | `ODbL-1.0`, **zero-PII** | Standard R2; **30–60 day lifecycle expiry** after `silver_stg` passes QA (ahead of Jan 1, 2027 `$0.0185/GB-mo` R2 Standard rate for new accounts / Mar 15, 2027 PAYG) |
| `r2://airlanelog-ref-public/{source}/dt=YYYY-MM-DD/` | OpenSky CSV, OurAirports CSV, DESNZ 2026 v1.2 XLSX, GLEC v3.3 PDF/crosswalk, `PREFERRED_RELEASES.txt` + `.sha256` | `OGL-UK-3.0` / Public ref, **zero-PII** | Immutable versioned snapshots |
| `r2://airlanelog-stage/run_id=<id>/...` | Wave A & Wave B immutable staged Parquet partitions | Temporary stage, **zero-PII** | Short lifecycle expiry (e.g., 7–14 days) after commit |
| `r2://airlanelog-private/` | Reserved for future Option A carrier/shipper manifests | Confidential, **potential PII** | **MUST use `--jurisdiction eu`** (`.eu.` S3 endpoint) at creation time |
| `r2://airlanelog-gold-archive/close=FYXXXX-QX/` | Detached quarterly/annual audit bundles (`MANIFEST.sha256`, Parquet marts, `snapshot_id` list, attribution notices) | Approved audit record | **10-year retention** (GoBD § 147(3) AO alignment) |
| **Cloudflare Basin Catalog** | Apache Iceberg REST (`bronze`, `silver_stg`, `silver_star`, `gold`) | **Zero-PII strictly** | No `eu` jurisdiction yet; compact to **256 MB** files (64–512 MB range); Iceberg v2 initially |
| **Cloudflare D1** `airlanelog-control` | Locks, `pipeline_runs`, QA summaries, `agent_query_log`, `roster_execution_log` | Operational metadata (pseudonymous user IDs) | **MUST use `--jurisdiction=eu`** at creation time; 10 GB max, 30-day Time Travel |

*Note:* Direct external R2 egress (e.g., to local DuckDB or Modal) is `$0`, which is why dropping Cloudflare Containers (which bill Container-to-R2 egress and cap disk at 20 GB) keeps architecture simpler and cheaper.

---

## 3. Medallion + Star Schema Data Model

### Layer A — `bronze` (Immutable)
- **`bronze.ingestion_manifest`**: `ingestion_id`, `run_id`, `source_name`, `source_uri`, `release_tag` (e.g., `v2026.12.12-planes-readsb-prod-0`), `file_sha256`, `byte_size`, `coverage_hours_present`, `license_id`, `pre_bronze_filter_ver`, `raw_stream_records_total`, `bronze_written_records`, `dropped_non_icao_count`, `dropped_mil_state_count`, `dropped_pia_ladd_count`, `dropped_surface_ga_count`, `dropped_unmatched_allowlist_count`, `dropped_corrupt_json_count`, `fetched_at_utc`.
- **`bronze.dead_letter_records`**: Corrupt commercial JSON records only (zero excluded private/military/PIA/LADD tail numbers or coordinates).

### Layer B — `silver_stg` (Physics-Ready, Zero Carbon Math)
- **`silver_stg.track_points_clean`** (partitioned by `flight_date`): `icao24`, `ts_epoch_ms`, `lat`, `lon`, `is_on_ground`, `alt_baro_ft`, `alt_geom_ft`, `gs_kts`, `track_deg`, `vert_rate_fpm`, `tas_est_kts`, `tas_source` (`MODE_S_TAS`|`MODE_S_MACH`|`GS_ERA5_WIND`|`GS_RAW`), `wind_u_mps`, `wind_v_mps`, `flight_phase` (`TAXI_OUT`|`TAKEOFF`|`CLB`|`CRZ`|`DES`|`TAXI_IN`), `dt_s`, `src_type` (`adsb`|`mlat`|`tisb`), `nic`, `nac_p`, `sil`, `rc`, `rssi`.
- **`silver_stg.flight_legs_stitched`** (partitioned by `dep_date_utc`):
  - `leg_key = SHA256(icao24 || '|' || CAST(dep_ts_epoch_s AS VARCHAR) || '|' || COALESCE(origin_icao, 'UNK'))`
  - `match_key_15m = (icao24, origin_icao, dest_icao, FLOOR(dep_ts_epoch_s / 900))` (for restatement diffs across re-stitches)
  - `flight_purpose`: `SCHEDULED_PAX_BELLY`, `DEDICATED_FREIGHTER`, `COMBI`, `FERRY_POSITIONING`, `CIRCUIT_TRAINING`, `DIVERSION` (non-commercial purposes blocked pre-Bronze).
  - `dep_ts_utc`, `arr_ts_utc`, `origin_icao`, `dest_icao`, `origin_snap_dist_km`, `dest_snap_dist_km`, `track_dist_km`, `gcd_km`, `gap_count`, `max_gap_s`, `completeness_score`, `quality_flags`.

### Layer C — `silver_star` (Conformed Star Schema Before Gold)

**Dimensions:**
- `dim_date` (`date_sk` INT `YYYYMMDD`, `season_iata`, `is_reporting_period_closed`).
- `dim_airport` (`airport_sk`, `-1` unknown sentinel, `icao_code`, `iata_code`, `country_iso2`, `is_eu_eea`, `is_uk_domestic`, `elev_ft`, `geom_point`).
- `dim_aircraft_scd2` (`aircraft_sk`, `-1` unknown sentinel, `icao24`, `registration`, `doc8643_typecode`, `openap_typecode`, `openap_match_mode` [`EXACT`|`SURROGATE`|`UNSUPPORTED`], `airframe_role`, `is_p2f_conversion`, `seats_installed`, `mtow_kg`, `valid_from_utc`, `valid_to_utc`, `is_current`, `classifier_rule_ver`). Joined `as-of dep_ts_utc`.
- `dim_operator_scd2` (`operator_sk`, `-1` unknown sentinel, `icao_airline_code`, `operator_name`, `callsign_prefixes`, `is_cargo_only_carrier`, `valid_from_utc`, `valid_to_utc`).
- `dim_factor_set` (`factor_sk`, `standard_id`, `version`, `basis` [`FUEL`|`TKM`|`PKM`], `distance_band`, `gwp_basis` [`AR5_100`|`AR6_100`], `fuel_pathway` [`JET_A1_FOSSIL`|`SAF_HEFA`], `lhv_mj_per_kg`, `ttw_co2_kg_per_unit`, `ttw_ch4_kg_per_unit`, `ttw_n2o_kg_per_unit`, `wtt_co2e_kg_per_unit`, `co2_biogenic_kg_per_unit`, `rf_co2_multiplier`, `is_disaggregation_verified`, `rfi_co2_basis` [`SOURCE_EXACT`|`STOICH_3_16_REF`|`UNAVAILABLE`], `source_doc_id`, `source_row_ref`, `effective_from`, `effective_to`).
- `dim_allocation_rule` (`alloc_rule_sk`, `rule_code` [`IATA_EQUAL_MASS`|`ICAO_PLUS_50KG_SEAT`|`FREIGHTER_100`], `pax_mass_kg`, `seat_struct_mass_kg`, `excludes_uld_tare = TRUE`).
- `dim_cabin_class_multiplier` (Economy / Premium Economy / Business / First seat-area ratios; `cabin_mix_source`).
- `dim_load_prior` (`load_prior_sk`, `region_pair`, `airframe_role`, `season`, `pax_load_factor_est`, `belly_cargo_tonnes_est`, `freighter_load_factor_est`, `iso14083_option`).
- `dim_source_license` (`license_sk`, `license_id`, `share_alike_required`, `attribution_text`).
- `dim_run_manifest` (`run_id`, `supersedes_run_id`, `git_commit_sha`, `openap_ver`, `factor_set_primary`, `approved_disclosure_sk DEFAULT 0`, `iceberg_snapshot_id`, `run_status`, `is_current_release`, `assumptions_json`).
- **`dim_disclosure`** (append-only; **`disclosure_sk = 0 -> disclosure_value = NULL`**, `disclosure_code = 'INTENTIONALLY_BLANK'`; future legal updates append `1, 2, 3...` with `locale`, `legal_basis`, `is_normative_scope`, `effective_from_utc`, `approved_by`, `approval_ref`).

**Atomic Facts:**
- `fact_flight_leg` (grain: `(leg_key, leg_build_run_id)`, partitioned by `dep_date_sk`).
- `fact_leg_fuel_estimate` (grain: `(leg_key, calc_run_id, fuel_model_code)`, partitioned by **`dep_date_sk`** — NOT `run_id`!; separates `trip_fuel_airborne_kg`, `taxi_lto_fuel_kg`, `fuel_kg_low/mid/high`, `mass0_converged`, `is_payload_capped`, `gap_interpolated_pct`, `tas_source`, `fallback_reason`, `input_payload_hash`).
- `fact_leg_emissions_allocation` (grain: `(leg_key, calc_run_id, factor_sk, alloc_rule_sk)`, partitioned by **`dep_month_sk`**; stores `seats_installed` distinct from `pax_carried`, `disclosure_sk DEFAULT 0`, `saf_cert_id`, `contains_odbl_derived`, `iso14083_option`, `is_normative`, plus TTW/WTT/WTW no-RF and separate with-RF columns).
- `fact_leg_emissions_defra_cmp` (strictly isolated DESNZ 2026 v1.2 fuel parity check + distance fallback + `delta_wtw_no_rf_pct_vs_glec`).
- `fact_pipeline_qa` (grain: `(calc_run_id, check_name)`).

### Layer D — `gold` (Approved Single-Grain Views & Marts)
- `gold.v_agent_iata_current` (`1 row = 1 approved leg`, pinned to `IATA_EQUAL_MASS`, resolves `dim_disclosure` cleanly to `NULL` for ID `0`).
- `gold.v_agent_icao_cmp` (`1 row = 1 approved leg`, pinned to `ICAO_PLUS_50KG_SEAT`).
- `gold.mart_leg_emissions_current`, `gold.mart_route_intensity_monthly`, `gold.mart_iso14083_disclosure`, `gold.mart_defra_reconciliation`, `gold.mart_audit_lineage_export`.

---

## 4. All 14 Automated QA Gates (`sql/05_qa_gates.sql`)

| # | Check Name | Severity | Rule / Threshold |
|---|---|---|---|
| 1 | `PK_UNIQUENESS` | `[BLOCKING]` | `0` duplicate `(leg_key, calc_run_id)` rows in `fact_leg_fuel_estimate` |
| 2 | `UNKNOWN_SENTINEL_SHARE` | `[WARN >15% BLOCK]` | Share of commercial legs hitting `aircraft_sk = -1` or `airport_sk = -1` |
| 3 | `MASS_BALANCE_ALLOC` | `[BLOCKING]` | `ABS((pax + belly) - total) <= 0.01 kg` on `PAX_BELLY` legs |
| 4 | `RFI_ISOLATION` | `[BLOCKING]` | `wtt_with_rf == wtt_no_rf` and TTW delta matches `(rf_mult - 1) * ttw_co2_kg` within `0.01` |
| 5 | `FACTOR_DISAGG_VERIFIED` | `[BLOCKING]` | `0` approved RF rows where `is_disaggregation_verified = FALSE` and `rfi_co2_basis = 'UNAVAILABLE'` |
| 6 | `GLEC_VS_DESNZ_PARITY` | `[BLOCKING]` | Median fuel-based no-RF WTW delta within `+/- 1.0%` |
| 7 | `OPENAP_CONVERGENCE` | `[WARN]` | Share with `mass0_converged = FALSE` or `is_payload_capped = TRUE` (target `< 5%`) |
| 8 | `INTENSITY_BAND` | `[WARN]` | Flag legs outside `250–2,500 g CO2e/tkm` for review queue |
| 9 | `DAY_COVERAGE_HOURS` | `[WARN]` | `coverage_hours_present < 24` in `bronze.ingestion_manifest` |
| 10 | `NON_AVIATION_EXCLUDE` | `[BLOCKING]` | `0` non-commercial / surface rows in `gold.v_agent_iata_current` |
| 11 | `DISCLOSURE_ID0_MUST_BE_NULL` | `[BLOCKING]` | Exactly `1` row in `dim_disclosure` with `disclosure_sk = 0` AND `disclosure_value IS NULL` |
| 12 | `DISCLOSURE_FK_INTEGRITY` | `[BLOCKING]` | `0` null or orphan `disclosure_sk` values in `fact_leg_emissions_allocation` |
| 13 | `DISCLOSURE_DEFAULT_ZERO_GUARD` | `[BLOCKING]` | All rows use `disclosure_sk = COALESCE(dim_run_manifest.approved_disclosure_sk, 0)` |
| 14 | `PRE_BRONZE_DROP_RECONCILE` | `[BLOCKING]` | `raw_stream_records_total == bronze_written_records + SUM(dropped_*_count)` |

---

## 5. DuckDB Safe Connection & `dim_disclosure` Seed Reference

- **Memory/Security rules in `catalog.py`:** Escape tokens with `val.replace("'", "''")`, never log SQL containing credentials, set `geometry_always_xy = true`, cap `memory_limit` and `threads`, set `temp_directory` for spill safety.
- **Iceberg mutation rule:** Never `DELETE` on partitioned Basin Catalog Iceberg tables; avoid DuckDB `2.0.1` `MERGE` / `UPDATE ... FROM` regression patterns. Use strictly append-only partitions + `run_id` promotion via `gold.v_agent_*`.
- **Modal safety:** Strict `eu-west` pinning, synchronous `.remote()`/`.map()`, `< 2 MiB` URI-only payloads.
