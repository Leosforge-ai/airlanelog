# AirLaneLog (`airlanelog`)

**AirLaneLog** is an auditable, zero-PII commercial aviation movement and emissions pipeline—the aviation sibling to `sealanelog`. It turns open ADS-B flight tracks into physics-based fuel burn estimates and **passenger, belly freight, and dedicated cargo** GHG emissions aligned with **GLEC Framework v3.3** and **DIN EN ISO 14083:2024-06**.

> **Wording Note (German UWG / EmpCo):** Say *"calculated using GLEC Framework v3.3 and aligned with DIN EN ISO 14083 methodology."* Do not label outputs as *"DIN EN ISO 14083 certified"*, *"carbon-neutral"*, or *"green flight"* based on offsets.

> **Name & Trademark Check Pending:** Before publishing a public repository or brand, run live availability checks for `airlanelog` on GitHub, PyPI, `.com`/`.dev`/`.org`/`.de` (DENIC), TMview (DPMA/EUIPO/UKIPO Nice Classes **9, 39, 42**), and German unregistered trade names (§ 5 MarkenG).

---

## Core Design Principles

1. **Deterministic math only — AI agents do not calculate.** Every physics step, unit conversion, allocation split, and QA assertion runs in **Polars**, **DuckDB 2.0.1 LTS**, **NumPy**, and **OpenAP 2.6.2**. AI agents (via Orca.dev) write code, review PRs across vendors, and read single-grain approved `gold` views.
2. **Pre-Bronze GDPR Data Minimization (Germany-first).** Private/GA aircraft, military, state/police, PIA/LADD, rotorcraft, UAVs, and airport surface vehicles are dropped **in-RAM before writing Bronze Parquet**. Only aggregate integer drop counters are logged.
3. **Medallion + SCD2 Star Schema before Gold.** Strict append-only Apache Iceberg tables (`bronze` -> `silver_stg` -> `silver_star` -> `gold`).
4. **Isolated Primary vs. Fallback Factors.** **GLEC v3.3 / ISO 14083 + CORSIA** (`89.0 g CO2e/MJ`, `43.1 MJ/kg`) is primary; **UK DESNZ / DEFRA 2026 v1.2** lives in a separate comparison/fallback table. **RFI (`1.7x`)** applies strictly to verified combustion CO2 only (never CH4, N2O, or WTT) and stays non-normative.
5. **Blank-by-Default `dim_disclosure`.** `silver_star.dim_disclosure` seeds `disclosure_sk = 0 -> NULL` (`INTENTIONALLY_BLANK`). Future disclosures append `1, 2, 3...` without fact-table schema changes or overwriting historical closes.
6. **Cross-Vendor Orca.dev Roster.** Every AI role uses a primary vendor/model (`Claude` / `Anthropic`, `Codex` / `OpenAI`, or a third distinct vendor via `OpenRouter`), carries a **fallback from a different vendor**, and requires a **reviewer from a different vendor than the implementer**.

---

## Stack & Infrastructure Overview

| Layer | Selection | Role | Key Constraints / Notes |
|---|---|---|---|
| **Heavy Compute** | Local machine (dev/single day) + **Modal** (cron & parallel backfill) | Streaming tar ingest, Polars cleaning, DuckDB leg stitching, OpenAP physics | No MotherDuck; no Cloudflare Containers. Modal pinned to `eu-west`, synchronous calls only, payloads `< 2 MiB` (URIs + `run_id` only). |
| **Data Engines** | **Python 3.11+**, **Polars**, **DuckDB `2.0.1 LTS`**, **PyArrow**, **NumPy**, **OpenAP `2.6.2`** | Polars for JSON/gzip & resampling; DuckDB for Iceberg, geospatial, SCD2, SQL emissions & QA; OpenAP for vectorized fuel flow | Zero-copy Arrow handoffs; no Pandas `.df()` object copies. |
| **Object Storage** | **Cloudflare R2** | Isolated prefixes: `airlanelog-bronze-odbl`, `airlanelog-ref-public`, `airlanelog-private` (`--jurisdiction eu`), `airlanelog-stage`, `airlanelog-gold-archive` | Raw Bronze lifecycle expiry 30–60 days (ahead of Jan 1, 2027 `$0.0185/GB-mo` R2 Standard rate for new accounts / Mar 15, 2027 PAYG). Gold close bundles retained **10 years** (GoBD). |
| **Lakehouse Catalog** | **Cloudflare Basin Catalog** (Apache Iceberg REST) | ACID metadata, compaction (`256 MB` target), snapshot history | No `eu` jurisdiction yet — keep strictly **zero-PII commercial telemetry**. Append-only partitions (`dep_date_sk` / `dep_month_sk`); avoid `DELETE` on partitioned Iceberg tables. |
| **Control Plane DB** | **Cloudflare D1** (`--jurisdiction=eu`, prod) / **SQLite** (local dev) | `airlanelog-control`: locks, `run_id` state machine, QA summaries, `agent_query_log`, `roster_execution_log` | Immutable `eu` jurisdiction set at creation. Hard cap 10 GB/DB, 30 s max query, 30-day Time Travel. |
| **Lightweight Read SQL** | **Basin SQL** + Local DuckDB | Read-only BI/API over `gold.v_agent_*` | Basin SQL: `$2.50/TB` compressed scanned (10 GB/mo included, 10 MB query min). |
| **Scheduler** | **Pick one:** Modal `Cron("30 3 * * *")` (default) | Daily `03:30 UTC` run targeting `UTC today - 2 days` (`D+1` finalized) | Never split retry state across two schedulers. |
| **Data Sources** | **adsb.lol** (`globe_history_2026`, `ODbL-1.0`), **OurAirports**, **OpenSky Aircraft CSV**, **DESNZ 2026 v1.2 XLSX** (`OGL-UK-3.0`), **GLEC v3.3 PDF/crosswalk**, **EUROCONTROL SET 2026 (v5.16)** | Open flight tracks, airport/aircraft metadata, emissions factors, fallback fuel curves | Skip OpenFlights (static ~2014 CSVs), paid ICAO ICEC API, and OpenSky free REST API for commercial builds. |

---

## Repository Layout

```text
airlanelog/
├── pyproject.toml                   # Pinned Python 3.11+, duckdb==2.0.1, polars, pyarrow, numpy, openap==2.6.2
├── README.md                        # Project overview & quickstart (this file)
├── PROGRESS.md                      # Milestones 1-5 & acceptance gates
├── ROSTER.md                        # Table, stack, infra, vendor, model, fallback & cross-vendor review matrix
├── AGENTS.md                        # Hard operational guardrails for Orca.dev & runtime agents
├── docs/
│   ├── ARCHITECTURE.md              # Two-wave DAG, Iceberg schemas, DDL blueprint, 14 QA gates
│   ├── METHODOLOGY.md               # OpenAP fixed-point solver, GLEC/DESNZ factors, RFI & allocation math
│   ├── COMPLIANCE_GERMANY.md        # GDPR/BDSG, pre-Bronze filter, GoBD, UWG/EmpCo, CountEmissions EU, AI Act
│   └── ORCA_HANDOFF.md              # Orca.dev launch checklist, vendor env template & starter prompt
├── sql/
│   ├── 01_bronze_ddl.sql
│   ├── 02_silver_stg_ddl.sql
│   ├── 03_silver_star_ddl.sql       # SCD2 dims (-1 sentinels), dim_disclosure (ID 0 NULL), atomic facts
│   ├── 04_gold_views.sql            # Single-grain v_agent_* views & compliance marts
│   └── 05_qa_gates.sql              # 14 blocking/warning QA checks
├── src/airlanelog/
│   ├── config.py                    # LOCAL | R2_BASIN switch, vendor config loader
│   ├── catalog.py                   # Scoped DuckDB connection factory (escaped secrets, memory caps)
│   ├── control.py                   # SQLite (dev) / D1 (prod) locks & run_id manifest
│   ├── ingest_adsb.py               # Stream split tars + in-RAM pre-Bronze GDPR filter -> Zstd Parquet
│   ├── ref_loader.py                # Hash-checked DESNZ 2026 XLSX, GLEC v3.3 verified stub, OpenSky CSV
│   ├── clean_tracks.py              # Polars LazyFrame cleaning, 'ground' cast, Mode-S/ERA5 TAS, resample
│   ├── stitch_legs.py               # DuckDB [D-1, D, D+1] stitch, airport snap, flight_purpose, leg_key
│   ├── fuel_openap.py               # Flat batch-vectorized OpenAP 2.6.2 fixed-point mass solver + LTO/taxi
│   ├── emissions_sql.py             # GLEC primary + isolated DESNZ 2026 comparison/fallback
│   ├── qa_commit.py                 # Single-writer Basin Catalog Iceberg commit + QA gate + promote
│   └── cli.py                       # python -m airlanelog.cli run-day | backfill | recalc-only
├── modal_app.py                     # Thin Wave A -> Barrier A -> Wave B -> Phase C wrapper
├── tests/                           # Synthetic readsb JSON.gz fixture & QA invariant tests
└── data/                            # Git-ignored local scratch (bronze/, stage/, local_dev.duckdb, control.db)
```

---

## Quickstart Commands

```bash
# 1. Offline local dev against synthetic fixture & local_dev.duckdb
STORAGE_MODE=LOCAL CONTROL_MODE=SQLITE \
  python -m airlanelog.cli run-day --date 2026-12-12 --sample-limit 5000

# 2. Local execution against production R2 + Basin Catalog + D1
STORAGE_MODE=R2_BASIN CONTROL_MODE=D1 \
  python -m airlanelog.cli run-day --date 2026-12-12

# 3. Parallel backfill on Modal (Wave A -> Barrier A -> Wave B -> Phase C single writer)
modal run modal_app.py::backfill --dates-csv 2026-12-01,2026-12-02,2026-12-03

# 4. Factor / classifier / disclosure bump (skip Waves A & B, reuse cached fuel physics)
STORAGE_MODE=R2_BASIN CONTROL_MODE=D1 \
  python -m airlanelog.cli recalc-only --date-from 2026-12-01 --date-to 2026-12-03 --factor-set GLEC_V3_3
```

---

## Documentation Index

- [`PROGRESS.md`](PROGRESS.md) — Milestone 1–5 checklist with blocking exit criteria.
- [`ROSTER.md`](ROSTER.md) — **Role-by-role ownership matrix** mapping **tables**, **stack**, **infrastructure**, **vendor**, **model**, **cross-vendor fallback**, and **cross-vendor reviewer**.
- [`AGENTS.md`](AGENTS.md) — Non-negotiable engineering, GDPR, SQL, Iceberg, and cross-vendor rules for Orca.dev.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — Two-wave DAG, storage prefix isolation, schemas, and all 14 QA gates.
- [`docs/METHODOLOGY.md`](docs/METHODOLOGY.md) — OpenAP physics, GLEC v3.3 / ISO 14083 + DESNZ 2026 v1.2 factors, RFI isolation, allocation formulas, and benchmark bands.
- [`docs/COMPLIANCE_GERMANY.md`](docs/COMPLIANCE_GERMANY.md) — GDPR/BDSG, pre-Bronze minimization, GoBD, UWG/EmpCo, CountEmissions EU, CSRD Omnibus I, EU AI Act, and Normen-Infopoint checklist.
- [`docs/ORCA_HANDOFF.md`](docs/ORCA_HANDOFF.md) — Orca.dev handoff guide, cross-vendor environment template, and first prompt.

---

## Required Third-Party Attributions

- **adsb.lol:** Derived movement telemetry licensed under **ODbL-1.0** (`https://opendatacommons.org/licenses/odbl/1-0/`). Check share-alike requirements before publicly distributing Derivative Databases.
- **DESNZ / DEFRA 2026 v1.2:** *"Contains public sector information licensed under the Open Government Licence v3.0."* (No wording implying official UK government endorsement.)
- **GLEC Framework v3.3 / DIN EN ISO 14083:** Methodology aligned with published Smart Freight Centre GLEC Framework v3.3 and DIN EN ISO 14083:2024-06 principles.
