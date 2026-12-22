# AirLaneLog — Germany & EU Compliance Guide

> **Disclaimer:** Engineering and compliance architecture guidance, not formal German legal advice (*Rechtsberatung*). Obtain review from a German *Fachanwalt* / *Datenschutzbeauftragter* before external launch.

---

## 1. GDPR & German BDSG (Pre-Bronze Zero-PII Architecture)

### In-RAM Pre-Bronze Exclusion Gate (`ingest_adsb.py`)
Private/GA tails tied to identifiable owners can constitute personal data under GDPR + BDSG. AirLaneLog eliminates them **in-RAM before writing Bronze Parquet**:
1. **Hard Deny:** Drop `hex` starting with `~`; drop `(dbFlags & 15) != 0` (`1` military, `2` interesting/state/police, `4` PIA, `8` LADD); drop emitter categories `A1`, `A6`, `A7`, `B0–B7`, `C0–C3`.
2. **Default-Deny Commercial Allowlist:** Keep only rows matching the verified commercial airliner/freighter `icao24` registry OR verified 3-letter ICAO commercial operator prefix + commercial type.
3. **Zero-PII Audit Trail:** Record **aggregate integer drop counts only** (`dropped_mil_state_count`, `dropped_pia_ladd_count`, `dropped_surface_ga_count`, `dropped_unmatched_allowlist_count`, `dropped_non_icao_count`, `dropped_corrupt_json_count`) in `bronze.ingestion_manifest`, reconciled against `raw_stream_records_total` (QA Gate #14).

### Residency & Processor Controls
| Component | EU Residency Rule | Required Setup |
|---|---|---|
| **Cloudflare R2** | `--jurisdiction eu` supported (immutable at creation) | Use `--jurisdiction eu` for `airlanelog-private` (any future EU manifests/PII). |
| **Cloudflare D1** | `--jurisdiction=eu` supported (immutable at creation) | Create `airlanelog-control` with `--jurisdiction=eu`. |
| **Cloudflare Basin Catalog** | **No `eu` jurisdiction yet** | Keep strictly **zero-PII commercial telemetry**. |
| **Modal** | Async & `> 2 MiB` sync payloads spill to US storage | Pin `eu-west`; **synchronous calls only**; pass tiny R2 URIs + `run_id` (`< 2 MiB`); never log personal fields. |
| **DPAs & Art. 30** | Required for IP logs, accounts, future manifests | List **Cloudflare Customer DPA v6.4** (EU-US DPF + SCCs) and **Modal DPA** (EU SCCs) in the Art. 30 Processing Record (*Verzeichnis von Verarbeitungstätigkeiten*). Appoint a DPO (**§ 38 BDSG**) once **20+ people** continuously process personal data automatically. |

---

## 2. Blank-by-Default `dim_disclosure` Policy

- `silver_star.dim_disclosure` seeds **`disclosure_sk = 0` -> `disclosure_value = NULL` (`INTENTIONALLY_BLANK`)**.
- Standard runs set `approved_disclosure_sk = 0` (verified by QA Gates #11–#13).
- **Mandatory transparency note** (published in `Verfahrensdokumentation`, export manifests, and methodology sheets): state explicitly that (a) non-commercial/private/military/PIA/LADD/surface traffic is excluded pre-Bronze for GDPR Art. 25 data minimization with aggregate counts reconciled in `bronze.ingestion_manifest`, and (b) row-level `disclosure` is intentionally kept blank (`disclosure_sk = 0`) by default while normative boundaries, licenses, and methodology disclosures live at the run/report level unless an approved override ID (`1, 2, 3...`) is enabled.

---

## 3. German & EU Sustainability, Audit & AI Laws

| Law / Standard | Status (Dec 2026) | AirLaneLog Control |
|---|---|---|
| **DIN EN ISO 14083:2024-06** | Active German DIN standard | Reference alongside **GLEC v3.3**; do not claim "certified". |
| **UWG + EmpCo** *(Dir. (EU) 2024/825)* | **In force since Sept 27, 2026** (no grace period) | Ban *"carbon-neutral"* / *"climate-neutral"* offset claims (UWG Annex item 4c) and vague *"green flight"* labels. Always show system boundary (WTW/TTW) and comparison method. |
| **CountEmissions EU** *(Reg. (EU) 2026/1030)* | Entered force Jun 1, 2026; applies **Dec 2, 2030** | `is_eu_eea` airport flags, Option A/B/C/D tags, non-normative RFI separation. SMEs exempt from mandatory third-party verification unless offering an approved external tool. |
| **CSRD Omnibus I** *(Dir. (EU) 2026/470)* & **Revised ESRS** *(Reg. (EU) 2026/1563)* | Revised ESRS starts **Jan 1, 2027**; DE bill deadline **Mar 19, 2027** | Limited assurance baseline; keep methodology changelog, population completeness, and restatement diffs (`match_key_15m`). |
| **GoBD** *(§§ 145–147 AO, §§ 238 ff. HGB)* | Active | Append-only `run_id` immutability, written **Verfahrensdokumentation**, **8-yr** billing-linked / **10-yr** annual-account archive retention, **Z3 machine-readable export** (CSV/Parquet + schema). |
| **EU ETS Non-CO2 MRV** *(Reg. (EU) 2024/2493)* | Active (NEATS.v3) | **NEATS** is the sole approved regulatory operator tool; label AirLaneLog's `1.7x` RF column strictly as analytical. |
| **EU AI Act** | Art. 4 (Feb 2025) & Art. 50 (**Aug 2, 2026**) active; Annex III pushed to **Dec 2, 2027** | Maintain Art. 4 AI Literacy policy & tool inventory (including Orca.dev vendors); label AI-generated public text (Art. 50); keep `agent_query_log` pseudonymous with retention limit. |
| **§ 5 TDDDG / § 5 DDG** | Active | No radio receiver operated when downloading `adsb.lol`. Any public DE website/API needs **Impressum** (§ 5 DDG) + **Datenschutzerklärung**. |

---

## 4. Data & Software License Guardrails

- **adsb.lol (`ODbL-1.0`):** Commercial use allowed; keep isolated in `r2://airlanelog-bronze-odbl/` and propagate `contains_odbl_derived`. Check attribution + share-alike obligations before exposing public Derivative Databases.
- **DESNZ / DEFRA 2026 (`OGL-UK-3.0`):** Commercial reuse allowed with required attribution (*"Contains public sector information licensed under the Open Government Licence v3.0."*) and no implied endorsement.
- **OpenAP (`LGPL v3` library; datasets noted as `GPL`):** Check legal obligations before bundling/redistributing inside shipped client software.
- **OpenSky free REST API / `adsb.fi`:** Non-commercial only — excluded from commercial pipelines.

---

## 5. Free Standards Verification (Germany Normen-Infopoint Checklist)

You do **not** need to buy `DIN EN ISO 14083:2024-06` (EUR 248.22 net / EUR 265.60 incl. VAT at DIN Media) to build Milestones 1–5. Build from free **GLEC v3.3**, **UBA/DSLV Leitfaden zur ISO 14083**, and **CLECAT Guide**. Before external launch, visit a German **DIN Normen-Infopoint** (university/technical library, free read-only kiosk) to verify:
1. Air freight TOC/TCE definitions & hub/ground-handling boundary clauses.
2. Equal-mass passenger/belly allocation vs. furnishings wording.
3. Exact mandatory disclosure items & Clause 7.2 Option A/B/C/D labeling.
4. Non-CO2 / RFI reporting separation rules & SAF chain-of-custody clauses.
5. Informative **Annex S** differences vs. legacy EN 16258 (for German clients migrating old reports).
