# AirLaneLog — Germany & EU Compliance Guide

> **Disclaimer:** Engineering and compliance architecture guidance, not formal German legal advice (*Rechtsberatung*). Obtain review from a German *Fachanwalt* / *Datenschutzbeauftragter* before external launch.

---

## 1. GDPR & German BDSG (Pre-Bronze Zero-PII Architecture)

### Pre-Bronze controls

Follow the [trace filter and identity rules](ARCHITECTURE.md#1-local-execution).
Reject uncertain records in memory. Retain only aggregate drop counts for
rejected traffic and reconcile them at gate 14. Restrict Silver access. Keep the identity mapping and `match_key_15m`
there. Only independent surrogates may identify aircraft and legs in Gold
and audit exports. Stable `aircraft_sk` values with times and airports can
still be matched to tail numbers through public trackers. The project
accepts this residual linkage risk for airline aircraft.

### Layer retention and removal

[Retention settings and sibling sources](ARCHITECTURE.md#retention-policy)
define a Bronze period (7 days by default, 30 days at most, a configuration value, released earlier once the readers of a day are verified), a Silver position
period (7 days by default, 90 days at most, refused above) and no fixed end for Gold records and snapshots, subject to justified
removal. Never retain raw archives. A future hot buffer would have a 48-hour
threshold and require a successful flush. Monthly blocklist removal is
separate from time-based pruning. M2 configures these values only.

Owner decisions of 2026-12-22 and 2026-12-23. Silver positions are working input,
not an archive: they are deleted after 7 days by default and never kept longer than
90 days, with no exception for a missing Gold snapshot, so the privacy
statement of at most 90 days holds without qualification. The Silver
identity mapping (`icao24` and registration to the aircraft surrogate key)
is kept as long as Gold exists. This is a deliberate rule that preserves
per-aircraft aggregation, and it is disclosed in the privacy notice. A
blocklist removal request still deletes the mapping. Any removal process
must address derived records and snapshots under the approved publication
and privacy controls. Do not treat accounting records as a layer-wide
retention rule. No purge job runs yet.

### Residency and processor review

Local storage comes first. Before adopting R2 or any optional service, review
EU residency, processor agreements, retention, access and the Art. 30 record.
Check DPO requirements with counsel. The legal references below are planning
notes pending verification against current official texts.

### The public site

The site shows estimates by route, aircraft type and airline over several days, and day totals per region. A cell is shown only with at least 10 flights on 3 days by 2 different aircraft, and a cell whose remainder would let a hidden cell be worked out is held back too. There are no single flights, no aircraft or leg keys, no flight numbers and no times of day. It sets no cookies, loads nothing from third parties and has no analytics; the only thing it stores in the browser is the reader's theme choice (light or dark) in localStorage, named in the privacy notice. Its Impressum takes the operator details from the build environment
(`site/.env.production.local`, not in git) and its privacy notice follows the retention periods in `retention.py` (tests compare them). Both are drafts, marked as drafted with AI support and not yet reviewed, until counsel has seen them. The site is public (2026-12-25): Cloudflare Pages is named as processor; Cloudflare Access (with the `CF_Authorization` cookie) is named only for the `pages.dev` addresses the operator signs in to.

## 2. Blank-by-Default `dim_disclosure` Policy

- `silver_star.dim_disclosure` seeds **`disclosure_sk = 0` -> `disclosure_value = NULL` (`INTENTIONALLY_BLANK`)**.
- Standard runs set `approved_disclosure_sk = 0` (verified by QA Gates #11–#13).
- **Mandatory transparency note** (published in `Verfahrensdokumentation`, export manifests, and methodology sheets): state explicitly that (a) the trace filter excludes private/GA, military, state, police, PIA/LADD and surface traffic before Bronze for GDPR Art. 25 data minimization with aggregate counts reconciled in `bronze.ingestion_manifest`. Flight purpose is determined after stitching and non-commercial legs are excluded before Gold. State that (b) row-level `disclosure` is intentionally kept blank (`disclosure_sk = 0`) by default while normative boundaries, licenses, and methodology disclosures live at the run/report level unless an approved override ID (`1, 2, 3...`) is enabled.

---

## 3. German & EU Sustainability, Audit & AI Laws

| Law / Standard | Status (Dec 2026) | AirLaneLog Control |
|---|---|---|
| **DIN EN ISO 14083:2024-06** | Active German DIN standard | Reference alongside **GLEC v3.3**; do not claim "certified". |
| **UWG + EmpCo** *(Dir. (EU) 2024/825)* | **In force since Sept 27, 2026** (no grace period) | Ban *"carbon-neutral"* / *"climate-neutral"* offset claims (UWG Annex item 4c) and vague *"green flight"* labels. Always show system boundary (WTW/TTW) and comparison method. |
| **CountEmissions EU** *(Reg. (EU) 2026/1030)* | Entered force Jun 1, 2026; applies **Dec 2, 2030** | `is_eu_eea` airport flags, Option A/B/C/D tags, non-normative RFI separation. SMEs exempt from mandatory third-party verification unless offering an approved external tool. |
| **CSRD Omnibus I** *(Dir. (EU) 2026/470)* & **Revised ESRS** *(Reg. (EU) 2026/1563)* | Revised ESRS starts **Jan 1, 2027**; DE bill deadline **Mar 19, 2027** | Limited assurance baseline; keep methodology changelog, population completeness, and restatement diffs by run and `leg_key` (old/new surrogates for splits and merges). |
| **GoBD** *(§§ 145–147 AO, §§ 238 ff. HGB)* | Active | Append-only `run_id` immutability, written **Verfahrensdokumentation**, **8-yr** billing-linked / **10-yr** annual-account archive retention, **Z3 machine-readable export** (CSV/Parquet + schema). |
| **EU ETS Non-CO2 MRV** *(Reg. (EU) 2024/2493)* | Active (NEATS.v3) | **NEATS** is the sole approved regulatory operator tool; label AirLaneLog's `1.7x` RF column strictly as analytical. |
| **EU AI Act** | Art. 4 (Feb 2025) & Art. 50 (**Aug 2, 2026**) active; Annex III pushed to **Dec 2, 2027** | Maintain Art. 4 AI Literacy policy & tool inventory (including Orca.dev vendors); label AI-generated public text (Art. 50); keep `agent_query_log` pseudonymous with retention limit. |
| **§ 5 TDDDG / § 5 DDG** | Active | No radio receiver operated when downloading `adsb.lol`. Any public DE website/API needs **Impressum** (§ 5 DDG) + **Datenschutzerklärung**. |

---

## 4. Data and software licences

Follow [DATA_SOURCES.md](DATA_SOURCES.md). Preserve `contains_odbl_derived`
and obtain a share-alike review before any public database release.

## 5. Free Standards Verification (Germany Normen-Infopoint Checklist)

Before external launch, visit a German **DIN Normen-Infopoint** (university/technical library, free read-only kiosk) to verify:
1. Air freight TOC/TCE definitions & hub/ground-handling boundary clauses.
2. Equal-mass passenger/belly allocation vs. furnishings wording.
3. Exact mandatory disclosure items & Clause 7.2 Option A/B/C/D labeling.
4. Non-CO2 / RFI reporting separation rules & SAF chain-of-custody clauses.
5. Informative **Annex S** differences vs. legacy EN 16258 (for German clients migrating old reports).
