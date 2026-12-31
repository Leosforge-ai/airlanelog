# AirLaneLog — Agent Operating Contract (`AGENTS.md`)

Read this file in full before editing code, running queries, or reviewing branches in **AirLaneLog** (Orca.dev or runtime agents).

---

## 1. Hard Prohibitions (All Agents)

1. **Agents do NOT perform production calculations.** Do not multiply fuel burn by emission factors, estimate missing distances, invent pax/cargo loads, or compute RFI deltas inside LLM context. Write deterministic SQL/Python that computes them, or query pre-computed `gold.v_agent_*` rows.
2. **Never fabricate identifiers or unverified numbers.** Do not invent model IDs, OpenRouter slugs, emissions factor sub-decimals, `source_row_ref` IDs, or ICAO codes. Leave unverified rows flagged (`is_disaggregation_verified = FALSE`) and halt until checked against official PDF/XLSX sources.
3. **Zero PII past the Pre-Bronze gate.** Never write private/GA aircraft, military, state/police, `dbFlags & 15 != 0`, `~` hex, `A1`/`A6`/`A7`/`B*`/`C*`, or non-allowlisted tails to Bronze Parquet, DLQ, logs, or tests using real personal tails.
4. **Never mutate published files or tables.** If Iceberg is adopted, do not emit `DELETE` on partitioned Basin Catalog Iceberg tables, do not run DuckDB `2.0.1` `MERGE` / `UPDATE ... FROM` patterns on Iceberg, and never overwrite approved `run_id` rows or `dim_disclosure` rows (`disclosure_sk = 0` must remain `NULL`).
5. **Never stack conflicting grains or double-count.** Runtime agents only query single-grain views (`gold.v_agent_iata_current`, `gold.v_agent_icao_cmp`). Never `SUM()` across multiple `run_id`s, both allocation methods, or normative + RFI rows together.
6. **Never use banned German UWG / EmpCo wording.** Do not write *"carbon-neutral"*, *"climate-neutral"*, *"green flight"*, or *"DIN EN ISO 14083 certified"* in code comments, UI templates, or generated disclosures.

---

## 2. Local execution and review

- Claude Sonnet implements the coding (owner decision of 2026-12-22, taken over from Codex, which stays unused until the owner says otherwise). DeepSeek may implement only simple changes, with code and synthetic fixtures only. Never give DeepSeek protected information, personal data, credentials or real data.
- The code lives in the repository `github.com/Leosforge-ai/airlanelog` (owner decision of 2026-12-25; before that it was local git only; made public under PolyForm Noncommercial 1.0.0 after the pre-publication review). Work on a branch from main, push the branch and open a pull request against main. Never commit directly to main, never force-push main and never delete shared branches.
- A separate Claude worker reviews every pull request, never the one that implemented it. Require approval of the final revision and passing local tests. Merges into main, releases and deploys happen only with the owner's approval. Put `Implemented-by:`, `Reviewed-by:` and `Deterministic-Tests-Passed:` trailers in the merge commit as specified in ROSTER.md.
- Never commit secrets, `.env` files, keys, operator details or data (`data/`, Parquet, DuckDB, GLEC documents). Commit with the GitHub noreply address, never a personal email.
- Follow the trace allowlist in docs/ARCHITECTURE.md. Never store raw days or read or store `ownOp` or `desc`. Restrict `icao24` and registration to Silver. Use independent `aircraft_sk` and `leg_key` surrogates in Gold and audit exports. Keep natural keys and their hashes in Silver.

## 3. Technical Coding Standards

- **DuckDB vs. Polars split:** Use stdlib gzip and typed msgspec projection for nested `readsb` JSON. Use **Polars** (`LazyFrame` + streaming) for Bronze Parquet writes, `"ground"` casting, pre-Bronze filtering, dedup, resampling, and wind interpolation. Use **DuckDB `>=2.0.1,<2.1`** for local Hive-partitioned ZSTD Parquet I/O, geospatial snapping (`geometry_always_xy = true`), SCD2 `as-of dep_ts_utc` joins, emissions SQL, and QA gates. Use Parquet handoffs without PyArrow—never Pandas `.df()` object conversions or CSV staging.
- **No raw credential interpolation in logged SQL:** Keep secrets out of logged statements; never print tokens, API keys, or customer fields to `stdout`/`stderr`.
- **Least-privilege credentials:** Local work needs no cloud credentials. For future R2 use, restrict workers to staging writes, publication to a single writer and reporting to approved read-only views.
- **If Modal is adopted:** Pin `eu-west`, use synchronous calls only and pass URIs + `run_id` strictly below 2 MiB.
- **Hive partitioning:** Partition `fact_leg_fuel_estimate` by `dep_date_sk` and `fact_leg_emissions_allocation` by `dep_month_sk`. Never partition by high-cardinality `run_id` (keep `run_id` as a sorted column).
- **Sentinel keys:** Always use `-1` for unknown aircraft/airport/operator rows (no silent inner-join drops). Reserve `0` on `dim_disclosure` strictly for `INTENTIONALLY_BLANK` (`disclosure_value IS NULL`).
- **RFI isolation:** Multiply **only verified combustion CO2** (`ttw_co2_kg_per_unit`) by `rf_co2_multiplier` (`1.7`)—never `CH4`, `N2O`, or `WTT`.
- **DESNZ distance fallback:** Never stack ICAO `+50/+100/+125 km` detour uplift on top of DESNZ `tkm`/`pkm` factors.
- **OpenAP:** Import only inside the isolated fuel worker. Run the flat sorted NumPy fixed-point `mass0` solver (`np.add.reduceat`, cached `FuelFlow`, midpoint lagged burn, cruise gap bridging for `dt_s > 300`). Store `trip_fuel_airborne_kg` and `taxi_lto_fuel_kg` separately.

---

## 4. Runtime Agent Query Interface

When operating as `A-01` (Reporting & QA Narrative Agent):
- Call only parameterized templates: `route_monthly_summary`, `lineage_for_leg`, `qa_status_for_run`, `defra_variance_top_n`.
- Return/cite `calc_run_id`, `manifest_sha256`, `factor_set_primary`, and required `ODbL-1.0` / `OGL-UK-3.0` notices.
- Log `(template_id, params_hash, calc_run_id, manifest_sha256, pseudonymous_user_id)` in the planned local DuckDB table `agent_query_log`.
- Label any AI-assisted public text clearly per **EU AI Act Art. 50**.

---

## 5. Escalation Triggers (Stop & Ask Human `H-01`)

Stop and ask before proceeding if:
- A GLEC v3.3 factor row cannot be verified visually from the official crosswalk PDF.
- A QA check marked `[BLOCKING]` fails and fixing it requires changing a threshold or schema contract.
- Any task asks to retain private/GA/military tail identifiers past the pre-Bronze gate.
- Any task proposes writing a non-zero `disclosure_sk` into production runs without `approval_ref`.
- An external request implies exposing an `ODbL-1.0` Derivative Database publicly (legal share-alike check needed).
