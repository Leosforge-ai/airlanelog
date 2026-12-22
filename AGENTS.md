# AirLaneLog — Agent Operating Contract (`AGENTS.md`)

Read this file in full before editing code, running queries, or reviewing PRs in **AirLaneLog** (Orca.dev or runtime agents).

---

## 1. Hard Prohibitions (All Agents)

1. **Agents do NOT perform production calculations.** Do not multiply fuel burn by emission factors, estimate missing distances, invent pax/cargo loads, or compute RFI deltas inside LLM context. Write deterministic SQL/Python that computes them, or query pre-computed `gold.v_agent_*` rows.
2. **Never fabricate identifiers or unverified numbers.** Do not invent model IDs, OpenRouter slugs, emissions factor sub-decimals, `source_row_ref` IDs, or ICAO codes. Leave unverified rows flagged (`is_disaggregation_verified = FALSE`) and halt until checked against official PDF/XLSX sources.
3. **Zero PII past the Pre-Bronze gate.** Never write private/GA aircraft, military, state/police, `dbFlags & 15 != 0`, `~` hex, `A1`/`A6`/`A7`/`B*`/`C*`, or non-allowlisted tails to Bronze Parquet, DLQ, logs, or tests using real personal tails.
4. **Never mutate published Iceberg tables.** Do not emit `DELETE` on partitioned Basin Catalog Iceberg tables, do not run DuckDB `2.0.1` `MERGE` / `UPDATE ... FROM` patterns on Iceberg, and never overwrite approved `run_id` rows or `dim_disclosure` rows (`disclosure_sk = 0` must remain `NULL`).
5. **Never stack conflicting grains or double-count.** Runtime agents only query single-grain views (`gold.v_agent_iata_current`, `gold.v_agent_icao_cmp`). Never `SUM()` across multiple `run_id`s, both allocation methods, or normative + RFI rows together.
6. **Never use banned German UWG / EmpCo wording.** Do not write *"carbon-neutral"*, *"climate-neutral"*, *"green flight"*, or *"DIN EN ISO 14083 certified"* in code comments, UI templates, or generated disclosures.

---

## 2. Cross-Vendor Execution & Review Contract (Orca.dev)

1. **Mandatory cross-vendor fallback:** Every task role defined in `ROSTER.md` must configure a fallback from a **different base model vendor** (`fallback_vendor != primary_vendor`).
2. **Mandatory cross-vendor review:** A PR **cannot** be merged until reviewed by an agent from a **different base model vendor than the actual implementer** (`reviewer_vendor != active_implementer_vendor`).
3. **OpenRouter rule:** Routing `anthropic/*` through OpenRouter counts as **`Anthropic`**; routing `openai/*` counts as **`OpenAI`**. Only non-Anthropic, non-OpenAI providers count as a distinct third vendor (`OpenRouter-3P`).
4. **Fallback rotation:** If the implementer fails over to its fallback vendor mid-task, Orca.dev must automatically switch the reviewer so vendor independence still holds.
5. **Required PR trailer:** Include `Role-ID`, `Implementer`, `Fallback-Configured`, `Reviewer`, and `Deterministic-Tests-Passed` (exact format in `ROSTER.md` Section 6).

---

## 3. Technical Coding Standards

- **DuckDB vs. Polars split:** Use **Polars** (`LazyFrame` + streaming) for nested `readsb` JSON/gzip parsing, `"ground"` casting, pre-Bronze filtering, dedup, resampling, and wind interpolation. Use **DuckDB `2.0.1 LTS`** for Iceberg I/O, geospatial snapping (`geometry_always_xy = true`), SCD2 `as-of dep_ts_utc` joins, emissions SQL, and QA gates. Pass buffers via Apache Arrow—never Pandas `.df()` object conversions or CSV staging.
- **No raw credential interpolation in logged SQL:** Escape secrets cleanly via `src/airlanelog/catalog.py`; never print tokens, API keys, or customer fields to `stdout`/`stderr`.
- **Least-privilege credentials:** Wave A/B workers receive `R2_STAGE_ONLY` (never `BASIN_COMMIT_WRITER`). Only Phase C receives `BASIN_COMMIT_WRITER`. Runtime agents receive `BASIN_AGENT_RO` only.
- **Modal rules:** Pin `eu-west`; synchronous calls only; pass URIs + `run_id` strictly `< 2 MiB` (never dataframes).
- **Iceberg partitioning:** Partition `fact_leg_fuel_estimate` by `dep_date_sk` and `fact_leg_emissions_allocation` by `dep_month_sk`. Never partition by high-cardinality `run_id` (keep `run_id` as a sorted column).
- **Sentinel keys:** Always use `-1` for unknown aircraft/airport/operator rows (no silent inner-join drops). Reserve `0` on `dim_disclosure` strictly for `INTENTIONALLY_BLANK` (`disclosure_value IS NULL`).
- **RFI isolation:** Multiply **only verified combustion CO2** (`ttw_co2_kg_per_unit`) by `rf_co2_multiplier` (`1.7`)—never `CH4`, `N2O`, or `WTT`.
- **DESNZ distance fallback:** Never stack ICAO `+50/+100/+125 km` detour uplift on top of DESNZ `tkm`/`pkm` factors.
- **Scope-clean OpenAP:** Run the flat sorted NumPy fixed-point `mass0` solver (`np.add.reduceat`, cached `FuelFlow`, midpoint lagged burn, cruise gap bridging for `dt_s > 300`). Store `trip_fuel_airborne_kg` and `taxi_lto_fuel_kg` separately.

---

## 4. Runtime Agent Query Interface

When operating as `A-01` (Reporting & QA Narrative Agent):
- Call only parameterized templates: `route_monthly_summary`, `lineage_for_leg`, `qa_status_for_run`, `defra_variance_top_n`.
- Return/cite `calc_run_id`, `iceberg_snapshot_id`, `factor_set_primary`, and required `ODbL-1.0` / `OGL-UK-3.0` notices.
- Log `(template_id, params_hash, calc_run_id, iceberg_snapshot_id, pseudonymous_user_id)` in `airlanelog-control.agent_query_log`.
- Label any AI-assisted public text clearly per **EU AI Act Art. 50**.

---

## 5. Escalation Triggers (Stop & Ask Human `H-01`)

Stop and ask before proceeding if:
- A GLEC v3.3 factor row cannot be verified visually from the official crosswalk PDF.
- A QA check marked `[BLOCKING]` fails and fixing it requires changing a threshold or schema contract.
- Any task asks to retain private/GA/military tail identifiers past the pre-Bronze gate.
- Any task proposes writing a non-zero `disclosure_sk` into production runs without `approval_ref`.
- An external request implies exposing an `ODbL-1.0` Derivative Database publicly (legal share-alike check needed).
