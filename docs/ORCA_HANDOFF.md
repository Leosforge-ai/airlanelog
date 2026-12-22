# AirLaneLog — Orca.dev Handoff & Cross-Vendor Configuration

## 1. Environment Variables Template (`orca.env` — DO NOT Commit Secrets)

Configure **three distinct base model vendors** so every role has a cross-vendor fallback and every PR receives a cross-vendor review:

```bash
# Vendor 1: Anthropic (Claude)
ANTHROPIC_API_KEY=<set-in-secret-store>
CLAUDE_MODEL_ID=<pin-current-anthropic-coding-reasoning-slug>

# Vendor 2: OpenAI (Codex)
OPENAI_API_KEY=<set-in-secret-store>
CODEX_MODEL_ID=<pin-current-openai-codex-slug>

# Vendor 3: OpenRouter routed strictly to a NON-Anthropic, NON-OpenAI vendor
OPENROUTER_API_KEY=<set-in-secret-store>
OPENROUTER_BASE_VENDOR=<e.g. google | deepseek | mistral | qwen | meta>
OPENROUTER_MODEL_ID=<pin-exact-non-anthropic-non-openai-openrouter-slug>

# Enforce cross-vendor guardrails in Orca.dev runner
REQUIRE_CROSS_VENDOR_FALLBACK=true
REQUIRE_CROSS_VENDOR_REVIEW=true
FORBID_OPENROUTER_SAME_BASE_VENDOR=true
```

---

## 2. First Prompt to Paste Into Orca.dev

```text
Read README.md, PROGRESS.md, ROSTER.md, AGENTS.md, docs/ARCHITECTURE.md,
docs/METHODOLOGY.md, and docs/COMPLIANCE_GERMANY.md in full before editing.

Follow ROSTER.md strictly:
- Use the assigned Primary Vendor/Model per Role ID.
- Always configure a fallback from a DIFFERENT base model vendor.
- Route review to a DIFFERENT base model vendor than the actual implementer
  (remember OpenRouter anthropic/* counts as Anthropic and openai/* counts as OpenAI).
- Append the 5-line Role-ID / Implementer / Fallback-Configured / Reviewer /
  Deterministic-Tests-Passed trailer to every PR.

Start with Milestone 1 from PROGRESS.md:
1. pyproject.toml (pinned Python 3.11+, duckdb==2.0.1, polars, pyarrow, numpy, openap==2.6.2)
2. sql/01_bronze_ddl.sql through sql/05_qa_gates.sql (including pre-Bronze counters,
   dim_disclosure seeded with 0 -> NULL, -1 sentinels, and all 14 QA checks)
3. Synthetic readsb JSON.gz fixture + pytest suite verifying pre-Bronze GDPR exclusion,
   mixed 'ground' altitude casting, midnight stitching, and QA gate blocking behavior.

Do NOT invent unverified GLEC v3.3 sub-decimals or live model IDs.
Update PROGRESS.md checkboxes as each item passes tests and cross-vendor review.
```

---

## 3. Pre-Merge Check for Every PR

- [ ] No LLM performs production math (`Polars` / `DuckDB` / `OpenAP` only).
- [ ] `reviewer_vendor != active_implementer_vendor` (verified against base vendor, not gateway).
- [ ] `fallback_vendor != primary_vendor`.
- [ ] `pytest` passes offline; SQL/Iceberg changes avoid partitioned `DELETE` and DuckDB `2.0.1` `MERGE` regressions.
- [ ] Pre-Bronze GDPR exclusion tests confirm zero private/military/PIA/LADD/surface records touch Bronze Parquet or DLQ.
- [ ] `dim_disclosure` `disclosure_sk = 0` remains `NULL`.
