# AirLaneLog — Team, Runtime & Cross-Vendor AI Roster

This roster maps **every role** across humans, deterministic compute workers, and Orca.dev AI coding/review roles—including exact **tables owned/read**, **stack**, **infrastructure**, **vendor**, **model slot**, **cross-vendor fallback**, and **mandatory cross-vendor reviewer**.

---

## 1. Non-Negotiable Vendor Independence & Fallback Rules

1. **Always add a fallback from a different vendor.** Every AI role specifies a `Primary Vendor / Model` and a `Fallback Vendor / Model` where **`fallback_vendor != primary_vendor`**.
   - *Why?* (a) Prevents vendor outages, API rate limits, or sudden model deprecations from blocking Orca.dev delivery; (b) avoids repeating the same training-data blind spots during difficult SQL, physics, or compliance work; (c) keeps prompts, tests, and schemas portable with reduced single-vendor lock-in.
2. **Reviewer must always come from a different vendor than the implementer.**
   - **`reviewer_vendor != active_implementer_vendor`** is a hard PR gate.
   - If the implementer **fails over** to its fallback vendor during a task, Orca.dev must **dynamically rotate the reviewer** to a vendor distinct from the *actual* vendor that produced the patch.
3. **OpenRouter independence rule.** OpenRouter is a **routing gateway**, not a base model vendor.
   - Routing `anthropic/*` through OpenRouter still counts as vendor **`Anthropic`** (NOT independent from `Claude`).
   - Routing `openai/*` through OpenRouter still counts as vendor **`OpenAI`** (NOT independent from `Codex`).
   - When using **OpenRouter** as a distinct third vendor, pin a **non-Anthropic, non-OpenAI model vendor** (for example: Google Gemini, DeepSeek, Mistral, Qwen, or Meta Llama—exact active slug configured at runtime in `orca.env`).
4. **No AI vendor performs production math.** Model vendors write/review code, docs, and SQL or read approved `gold.v_agent_*` summaries. Runtime emissions numbers are computed solely by deterministic workers (`Polars` / `DuckDB` / `OpenAP`).
5. **Runtime model slugs live in config, not hardcoded guesses.** Pin exact current API model IDs in Orca.dev environment variables (`CLAUDE_MODEL_ID`, `CODEX_MODEL_ID`, `OPENROUTER_MODEL_ID`) and log actual `(implementer_vendor, implementer_model, used_fallback, reviewer_vendor, reviewer_model)` on every PR and in `airlanelog-control.roster_execution_log`.

---

## 2. Orca.dev Build & Review Roster (AI Roles)

*Notation:* **`OpenRouter-3P`** = OpenRouter routing strictly to a verified **non-Anthropic, non-OpenAI** vendor (`OR_VENDOR` pinned in `orca.env`, e.g., Google / DeepSeek / Mistral / Qwen / Llama).

| Role ID | Role Name | Tables Owned / Touched (DDL, Transforms & Tests) | Stack | Infrastructure | Primary Vendor & Model Slot | Cross-Vendor Fallback (Different Vendor) | Mandatory Reviewer (Different Vendor from Implementer) | If Implementer Uses Fallback -> Rotate Reviewer To |
|---|---|---|---|---|---|---|---|---|
| **R-01** | **Lead Architect & Schema Designer** | `bronze.*`, `silver_stg.*`, `silver_star.dim_*`, `silver_star.fact_*`, `gold.*`, `dim_disclosure` | SQL (DuckDB `2.0.1 LTS`), Iceberg DDL, Markdown | Local repo, Orca.dev sandbox, GitHub PRs | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`, flagship reasoning tier) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`, coding/architecture tier) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` (non-OpenAI, non-Anthropic) |
| **R-02** | **Ingestion & Pre-Bronze Privacy Engineer** | `r2://airlanelog-bronze-odbl/`, `bronze.ingestion_manifest`, `bronze.dead_letter_records`, `silver_stg.track_points_clean` | Python 3.11+, **Polars** (`LazyFrame` + streaming), `tarfile`, `httpx`, PyArrow | Local NVMe + **Modal** Wave A (`eu-west`), **R2** (`R2_STAGE_ONLY`) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`, coding agent tier) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` |
| **R-03** | **Flight Leg & Geospatial Engineer** | `silver_stg.flight_legs_stitched`, `silver_star.dim_airport`, `silver_star.dim_aircraft_scd2`, `silver_star.dim_operator_scd2`, `silver_star.fact_flight_leg` | **DuckDB `2.0.1 LTS`** SQL (`ST_Distance_Sphere`, `geometry_always_xy`), Python 3.11+ | Local DuckDB + **Modal** Wave B (`eu-west`), **R2** stage | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) *(or Anthropic if Codex unavailable)* |
| **R-04** | **Physics & Fuel Modeling Engineer** | `silver_star.fact_leg_fuel_estimate`, `silver_star.dim_load_prior` | Python 3.11+, **NumPy** (`np.add.reduceat`), **OpenAP `2.6.2`**, Polars Arrow handoff | Local CPU + **Modal** Wave B (`eu-west`), persistent Modal Volume `/cache/ref` | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) |
| **R-05** | **Emissions Factors & Allocation SQL Engineer** | `silver_star.dim_factor_set`, `dim_allocation_rule`, `dim_cabin_class_multiplier`, `dim_disclosure`, `fact_leg_emissions_allocation`, `fact_leg_emissions_defra_cmp` | **DuckDB `2.0.1 LTS`** SQL, Python + `openpyxl` (DESNZ XLSX parser) | Local DuckDB + **Modal** Phase C single writer (`BASIN_COMMIT_WRITER`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` *(distinct from both)* |
| **R-06** | **QA Gate, Test Fixture & Audit Engineer** | `silver_star.fact_pipeline_qa`, `silver_star.dim_run_manifest`, `gold.mart_audit_lineage_export`, `tests/*` | **DuckDB** SQL (14 QA checks), `pytest`, Polars, SHA-256 fixtures | Local CI runner + GitHub Actions / Orca.dev | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` (distinct 3rd vendor) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) |
| **R-07** | **Cloud Infra, Modal & Security Engineer** | `airlanelog-control` (D1/SQLite), `d1.agent_query_log`, `d1.roster_execution_log`, R2 lifecycle & Basin compaction config | **Modal SDK**, Wrangler CLI, Python, YAML/TOML, IAM/Token scoping | **Cloudflare** (R2, Basin Catalog, D1 `--jurisdiction=eu`), **Modal** (`eu-west`) | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` |
| **R-08** | **Compliance, Licensing & Docs Reviewer** | `docs/COMPLIANCE_GERMANY.md`, `Verfahrensdokumentation`, Art. 30 record, `dim_source_license`, `dim_disclosure` policies | Markdown, GDPR/BDSG, GoBD, UWG/EmpCo, DIN EN ISO 14083, ODbL/OGL rules | Docs-only PR workflow (no prod data credentials) | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) *(plus Human Legal sign-off pre-launch)* | **OpenAI** — `Codex` (`$CODEX_MODEL_ID`) |

---

## 3. Deterministic Runtime Execution Roster (Zero LLM Math)

These components actually run in production and compute all numbers. **No LLM vendor/model sits in the calculation path.**

| Runtime ID | Component / Worker | Tables Written | Stack | Infrastructure | Credential Scope | Vendor / Model |
|---|---|---|---|---|---|---|
| **W-01** | **Phase 0 / Barrier A Coordinator** | `airlanelog-control.pipeline_runs` | Python 3.11+, SQLite / D1 HTTP API | Local CLI or Modal Coordinator (`eu-west`) | `CONTROL_RW` + `R2_READ` | None (Deterministic Python) |
| **W-02** | **Wave A Worker** (`ingest_adsb` + `clean_tracks`) | `r2://airlanelog-bronze-odbl/dt=D`, `r2://airlanelog-stage/<run>/clean/dt=D`, DLQ Parquet, manifest draft | Python 3.11+, Polars, PyArrow, `tarfile` | Local CPU or **Modal** `.map()` (`eu-west`, sync, `< 2 MiB` payload) | `R2_STAGE_ONLY` *(no Basin write token)* | None (Deterministic Python/Polars) |
| **W-03** | **Wave B Worker** (`stitch_legs` + `fuel_openap`) | `r2://airlanelog-stage/<run>/legs/dt=D`, `r2://airlanelog-stage/<run>/fuel/dt=D` | DuckDB `2.0.1 LTS`, Polars, NumPy, **OpenAP `2.6.2`** | Local CPU or **Modal** `.map()` (`eu-west`) + `/cache/ref` Volume | `R2_STAGE_ONLY` | None (Deterministic DuckDB/OpenAP) |
| **W-04** | **Phase C Single-Writer Committer** (`emissions_sql` + `qa_commit`) | All **Basin Catalog Iceberg** tables (`bronze`, `silver_stg`, `silver_star`, `gold`) + `airlanelog-control` status flip | **DuckDB `2.0.1 LTS`** SQL, PyArrow, `openpyxl` | **One** coordinator instance (Modal `eu-west` or Local) | `BASIN_COMMIT_WRITER` + `CONTROL_RW` | None (Deterministic SQL) |
| **W-05** | **Phase D Weekly Hygiene Worker** | Basin Iceberg compaction (`256 MB`), unpinned `silver_stg` snapshot expiry, `r2://airlanelog-gold-archive/` check | Basin Catalog REST API, R2 Lifecycle | Scheduled weekly cron (Modal) | `BASIN_MAINT` | None (Deterministic Infra) |

---

## 4. Runtime Read-Only Query Agents (Strict Non-Calculation)

| Agent ID | Purpose | Tables Read (ONLY) | Stack | Infrastructure | Primary Vendor & Model | Cross-Vendor Fallback | Mandatory Reviewer (Audit Sample) |
|---|---|---|---|---|---|---|---|
| **A-01** | **Reporting & QA Narrative Agent** | `gold.v_agent_iata_current`, `gold.v_agent_icao_cmp`, `silver_star.fact_pipeline_qa`, `airlanelog-control.agent_query_log` (append-only) | Parameterized SQL API wrapper (`route_monthly_summary`, `lineage_for_leg`, `qa_status_for_run`, `defra_variance_top_n`) | **Basin SQL** or read-only DuckDB; `BASIN_AGENT_RO` token | **Anthropic** — `Claude` (`$CLAUDE_MODEL_ID`) | **OpenAI** — `Codex` / API (`$CODEX_MODEL_ID`) | **OpenRouter-3P** — `$OPENROUTER_MODEL_ID` *(checks narrative cites `run_id`, `snapshot_id`, no unverified math)* |

---

## 5. Human Governance Roles

| Human ID | Role | Authority / Sign-Off Scope | Tools / Tables Approved |
|---|---|---|---|
| **H-01** | **Project Owner / Maintainer** | Approves architecture changes, brand/trademark checks, `factor_set` verification (`is_disaggregation_verified = TRUE`), `dim_disclosure` IDs (`1, 2, 3...`), and period-close archives | `dim_factor_set`, `dim_disclosure`, `dim_run_manifest`, `r2://airlanelog-gold-archive/` |
| **H-02** | **German Legal / Datenschutzbeauftragter (Pre-Launch)** | External review only (no daily ops): verifies GDPR/BDSG (§ 38 DPO threshold), Art. 30 record, Cloudflare DPA v6.4 & Modal DPA, UWG/EmpCo wording, ODbL-1.0 public derivative-DB boundary, Impressum (§ 5 DDG) | `docs/COMPLIANCE_GERMANY.md`, `Verfahrensdokumentation`, public UI/export templates |

---

## 6. Cross-Vendor Pairing Verification Matrix

Use this quick lookup before merging any PR in Orca.dev:

| Active Implementer Vendor | Allowed Reviewer Vendors | Blocked Reviewer Vendors |
|---|---|---|
| `Anthropic` (`Claude`) | `OpenAI` (`Codex`), `OpenRouter-3P` (non-Anthropic, non-OpenAI) | `Anthropic`, `OpenRouter -> anthropic/*` |
| `OpenAI` (`Codex`) | `Anthropic` (`Claude`), `OpenRouter-3P` (non-Anthropic, non-OpenAI) | `OpenAI`, `OpenRouter -> openai/*` |
| `OpenRouter-3P` (e.g., Google / DeepSeek / Mistral / Qwen / Llama) | `Anthropic` (`Claude`), `OpenAI` (`Codex`), or a **different** 3P vendor on OpenRouter | Same base model vendor (`OR_VENDOR`) |

Every PR description must include this 5-line trailer:
```text
Role-ID: R-0X
Implementer: <vendor> / <model_id> (fallback_used: true|false)
Fallback-Configured: <different_vendor> / <model_id>
Reviewer: <different_vendor> / <model_id>
Deterministic-Tests-Passed: pytest=<pass/fail> qa_gates=<14/14|n/a>
```
