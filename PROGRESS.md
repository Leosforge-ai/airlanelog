# AirLaneLog — Progress & Milestone Tracker

Status legend (colorblind-safe text badges): `[TODO]` | `[IN_PROGRESS]` | `[BLOCKED]` | `[REVIEW]` | `[DONE]`

> **Orca.dev Rule:** Update this file on every milestone PR. No milestone flips to `[DONE]` without passing local verification **and** receiving approval from a **reviewer on a different vendor than the implementer** (see `ROSTER.md`).

---

## Pre-Build Hygiene (Owner: Human Lead)

- `[TODO]` Run live availability checks for **`airlanelog`**: GitHub org/repo, PyPI, `.com`/`.dev`/`.org`/`.de` (DENIC), TMview (DPMA/EUIPO/UKIPO Nice Classes 9, 39, 42), and § 5 MarkenG quoted search.
- `[TODO]` Download free reference docs locally (EUR 0): **GLEC Framework v3.3** + `SFC-PRO-004-2 v05 Crosswalk GLEC Framework.pdf`, **UBA/DSLV Leitfaden zur ISO 14083** (DE), **CLECAT Guide to ISO 14083** (EN), and **DESNZ 2026 v1.2** (`ghg-conversion-factors-2026-flat-format-revised.xlsx`).
- `[TODO]` Configure Orca.dev vendor secrets and pin exact model slugs for **Claude (Anthropic)**, **Codex (OpenAI)**, and **OpenRouter (third non-Anthropic/non-OpenAI vendor)** in local/CI env (see `docs/ORCA_HANDOFF.md`).

---

## Milestone 1 — Offline Fixture, Medallion DDL & 14 QA Gates

**Goal:** Prove the full local DuckDB `2.0.1 LTS` star schema, `dim_disclosure` (`0 -> NULL`), pre-Bronze GDPR filter, and 14 QA gates offline on a synthetic fixture.

- `[TODO]` Create `pyproject.toml` pinning Python 3.11+, `duckdb==2.0.1`, `polars`, `pyarrow`, `numpy`, `openap==2.6.2`, `httpx`, `openpyxl`, `pytest`.
- `[TODO]` Write `sql/01_bronze_ddl.sql` (`ingestion_manifest` with pre-Bronze aggregate drop counters, `dead_letter_records`).
- `[TODO]` Write `sql/02_silver_stg_ddl.sql` (`track_points_clean`, `flight_legs_stitched` with `leg_key`, `match_key_15m`, `flight_purpose`).
- `[TODO]` Write `sql/03_silver_star_ddl.sql` (SCD2 dims with `-1` sentinels, `dim_disclosure` seeded with `0 -> NULL`, `dim_factor_set` with `gwp_basis`, `fuel_pathway`, `is_disaggregation_verified`, `rfi_co2_basis`, `dim_cabin_class_multiplier`, `dim_allocation_rule`, `fact_flight_leg`, `fact_leg_fuel_estimate` partitioned by `dep_date_sk`, `fact_leg_emissions_allocation` partitioned by `dep_month_sk`, `fact_leg_emissions_defra_cmp`, `fact_pipeline_qa`).
- `[TODO]` Write `sql/04_gold_views.sql` (`v_agent_iata_current`, `v_agent_icao_cmp`, `mart_leg_emissions_current`, `mart_route_intensity_monthly`, `mart_iso14083_disclosure`, `mart_defra_reconciliation`, `mart_audit_lineage_export`).
- `[TODO]` Write `sql/05_qa_gates.sql` covering all **14 checks** (10 core + 3 `dim_disclosure` + `PRE_BRONZE_DROP_RECONCILE`).
- `[TODO]` Build synthetic `readsb` JSON.gz fixture covering: `"ground"` string in `alt_baro`, `~` non-ICAO hex, `dbFlags` bits `1`/`2`/`4`/`8`, emitter categories `A1`/`A6`/`A7`/`B*`/`C*`, unmatched private jet, Mode-S `tas`/`mach`/`oat`, valid commercial midnight crossing, and corrupt JSON line.
- `[TODO]` Write `src/airlanelog/config.py`, `src/airlanelog/catalog.py` (escaped secrets, memory/thread caps), `src/airlanelog/control.py` (SQLite + D1 stub), and unit tests.

**Exit Gate M1:** `pytest` passes 100%; synthetic test verifies zero excluded aircraft reach Bronze Parquet; `raw_stream_records_total == kept + sum(dropped_*)`; all 14 QA checks execute and block on deliberately corrupted test cases; cross-vendor review approved.

---

## Milestone 2 — Verified Emissions Factor Ingestion

**Goal:** Load official factors verbatim with provenance IDs—zero illustrative or hardcoded unverified gas splits in production.

- `[TODO]` Write `src/airlanelog/ref_loader.py` parsing `ghg-conversion-factors-2026-flat-format-revised.xlsx` verbatim into `dim_factor_set` (all Domestic, Short-haul, Long-haul, International fuel & distance rows, preserving `source_row_ref` such as `1_101_1009_15_1` and `11_101_1009_15_1`, `gwp_basis = 'AR5_100'`).
- `[TODO]` Hash and archive OurAirports CSV, OpenSky aircraft CSV (for static lookup only; confirm commercial redistribution rights before external shipping), and cargo-operator prefix/P2F seed rules.
- `[TODO]` Visually verify GLEC Framework v3.3 Jet Kerosene row inside `SFC-PRO-004-2 v05 Crosswalk GLEC Framework.pdf` (LHV, TTW, WTT, WTW, CO2 vs CH4/N2O disaggregation) before setting `is_disaggregation_verified = TRUE`.
- `[TODO]` Populate `dim_cabin_class_multiplier` and `dim_load_prior` with explicit source notes and `iso14083_option`.

**Exit Gate M2:** `FACTOR_DISAGG_VERIFIED` passes; `GLEC_VS_DESNZ_PARITY` fuel-based no-RF WTW delta stays within `+/- 1.0%` on test legs; cross-vendor review approved.

---

## Milestone 3 — 3-Day Local End-to-End Run (Wave A -> Barrier A -> Wave B -> Phase C)

**Goal:** Validate real `adsb.lol` split-tar streaming, cross-midnight stitching, and OpenAP physics locally before spending cloud credits.

- `[TODO]` Write `src/airlanelog/ingest_adsb.py` (reads `PREFERRED_RELEASES.txt`, verifies `.tar.aa`/`.tar.ab` byte size vs trailing 14-day median, streams via `tarfile(..., mode='r|*')`, runs in-RAM pre-Bronze GDPR filter, writes Zstd Parquet + SHA-256 + `coverage_hours_present`).
- `[TODO]` Write `src/airlanelog/clean_tracks.py` (Polars `LazyFrame` + streaming, explicit `"ground"` cast, Mode-S `tas`/`mach`/`oat` extraction, optional ERA5 `u`/`v` wind conversion `m/s -> kts`, kinematic jump filter, `adsb > mlat > tisb` dedup, phase tags, 5 s climb/descent & 30 s cruise resampling).
- `[TODO]` Write `src/airlanelog/stitch_legs.py` (DuckDB `[D-1, D, D+1]` union, airport snap via `ST_Distance_Sphere`, ground/gap splitting + oceanic exception up to 240 min, keep only `dep_ts_utc` on day `D`, `leg_key`, `match_key_15m`, `flight_purpose`).
- `[TODO]` Write `src/airlanelog/fuel_openap.py` (flat sorted NumPy batch solver with `np.add.reduceat`, cached `FuelFlow`, distance-aware fixed-point `mass0` solver with midpoint lagged burn, cruise gap bridging for `dt_s > 300`, separate `taxi_lto_fuel_kg`, low/mid/high payload runs).
- `[TODO]` Write `src/airlanelog/emissions_sql.py` + `src/airlanelog/qa_commit.py` + `src/airlanelog/cli.py`.
- `[TODO]` Run 3 consecutive `adsb.lol` days locally; inspect `mass0_converged`, `is_payload_capped`, `gap_interpolated_pct`, and route intensities against GLEC bands (`608–1,516` freighter; `936–1,239 g CO2e/tkm` belly).

**Exit Gate M3:** Overnight widebody legs stitch intact with zero day-boundary duplicates; all blocking QA gates pass; cross-vendor review approved.

---

## Milestone 4 — Cloudflare R2, Basin Catalog & D1 Provisioning

**Goal:** Stand up isolated, Germany-compliant cloud storage and least-privilege credentials.

- `[TODO]` Create R2 buckets/prefixes: `airlanelog-bronze-odbl` (30–60 day lifecycle rule ahead of Jan 1, 2027 pricing), `airlanelog-ref-public`, `airlanelog-stage`, `airlanelog-gold-archive` (**10-year** retention), and `airlanelog-private` with **`--jurisdiction eu`**.
- `[TODO]` Create **Cloudflare D1** `airlanelog-control` with **`--jurisdiction=eu`** (immutable at creation).
- `[TODO]` Configure **Cloudflare Basin Catalog** (Apache Iceberg REST, compaction target `256 MB`, snapshot expiration excluding pinned `gold` closes); verify strictly zero PII enters Basin Catalog.
- `[TODO]` Mint scoped secrets: `R2_STAGE_ONLY`, `BASIN_COMMIT_WRITER`, `BASIN_AGENT_RO`, `BASIN_MAINT`, `CONTROL_RW`.
- `[TODO]` Verify read-only connectivity from local DuckDB to `gold.v_agent_iata_current` and verify `BASIN_AGENT_RO` cannot write to any table or read `bronze`/`silver_star`.

**Exit Gate M4:** Least-privilege negative test confirms agent token fails on writes and non-gold reads; EU jurisdiction confirmed on D1 & `airlanelog-private`; cross-vendor review approved.

---

## Milestone 5 — Modal Parallel Backfill, Fast Path & Dry Audit

**Goal:** Prove production operations, restatement diffing, and GoBD/ISO 14083 audit export.

- `[TODO]` Write `modal_app.py` (strict `eu-west` pinning, synchronous `.remote()`/`.map()` calls, `< 2 MiB` URI-only payloads, persistent Volume for reference cache, Wave A -> Barrier A -> Wave B -> Phase C single-writer, daily `Cron("30 3 * * *")`).
- `[TODO]` Run 7-day parallel backfill on Modal; verify zero Iceberg commit conflicts and clean D1 state transitions.
- `[TODO]` Run `--recalc-only` with a test factor version (and test appending `disclosure_sk = 1` in dev) to confirm restatement diffing via `match_key_15m` without modifying approved prior runs.
- `[TODO]` Export one dry-run close bundle to `r2://airlanelog-gold-archive/close=DRYRUN/` containing exported Parquet marts, `MANIFEST.sha256`, Iceberg `snapshot_id` list, `git_commit_sha`, `openap_ver`, `factor_sk` mapping, and `ODbL-1.0` / `OGL-UK-3.0` notices.
- `[TODO]` Complete **Verfahrensdokumentation**, **Art. 30 Processing Record** (Cloudflare DPA v6.4 + Modal DPA), **Art. 4 AI Tool Inventory**, and **Normen-Infopoint** library check (EUR 0) before any public launch.

**Exit Gate M5:** Clean dry-run audit bundle reproduces historical numbers deterministically from recorded `snapshot_id` + `MANIFEST.sha256`; cross-vendor review approved.
