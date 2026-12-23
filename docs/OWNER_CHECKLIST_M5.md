# Owner checklist for M5 inputs

No factor value appears here. Open the source, find the item, compare it with
the local database row and confirm. Until you confirm, every row below stays
`is_disaggregation_verified = FALSE` and no RF row built on it may pass gate 5.

## GLEC Framework v3.3 (owner PDF, `data/reference/glec/glec-framework-2026.pdf`)

| # | Item | PDF page | Compare with | Why |
| --- | --- | --- | --- | --- |
| 1 | Jet kerosene row of the air fuel emission factors: lower heating value, TTW and WTW per MJ and per kg, non-CO2 share | 87 | Local `dim_factor_set` row with `standard_id = GLEC_FRAMEWORK_V3_3`, and `seeds/iso14083_corsia.toml` | Confirms the primary set against GLEC |
| 2 | Default air freight intensities, Table 1, for the long-haul and short-haul bands | 94 to 95 | The gate 8 band in `03_gates.sql` | The 250 to 2,500 g CO2e/tkm band is a project interval, not a GLEC value |
| 3 | No RF multiplier given, additional high-altitude effects excluded | 35 to 36 | `rf_co2_multiplier` (1.7) | Confirms the 1.7 has no GLEC source |
| 4 | Passenger and belly allocation is mass based, 100 kg per passenger | 31, 37, 38, 131 | `dim_allocation_rule` | Confirms equal-mass defaults |
| 5 | Distance and distance adjustment factor for air | 21, 22, 94 | `distance_km` (great-circle, no uplift) | M5 applies no adjustment |
| 6 | Worked air example | 131 to 133 | Optional arithmetic cross-check | |

Then set `is_disaggregation_verified` for the confirmed GLEC row through a
reviewed change, with the page and your initials in `source_row_ref`.
Commercial release needs written permission from Smart Freight Centre (page 6).

## ISO 14083 / CORSIA constants (`seeds/iso14083_corsia.toml`)

| Item | Where to confirm |
| --- | --- |
| Lower heating value of jet kerosene | ISO 14083 annex, or the ICAO CORSIA methodology document |
| Combustion CO2 per kg of jet fuel | ICAO CORSIA (the 3.16 reference) |
| Baseline life cycle value for jet fuel | ICAO "CORSIA Methodology for Calculating Actual Life Cycle Emissions Values" |

The lower heating value and the combustion factor are unverified. The baseline
was found through an ICAO methodology snippet but the document was not opened.

## DESNZ 2026 workbook (`data/reference/desnz-2026-flat.xlsx`, sheet Factors by Category)

| Item | ID in the workbook |
| --- | --- |
| Aviation turbine fuel, total, CO2, CH4, N2O (per tonne, Scope 1) | `1_101_1009_15_1` to `1_101_1009_15_4` |
| Aviation turbine fuel, WTT (per tonne) | `11_101_1009_15_1` |
| Freight flights, Without RF, tonne.km: domestic, short-haul, long-haul, international | `27_317_3153_14_1`, `27_317_3155_14_1`, `27_317_3157_14_1`, `27_317_3159_14_1` |
| Freight flights WTT, same four bands | `28_913_3153_14_1`, `28_913_3155_14_1`, `28_913_3157_14_1`, `28_913_3159_14_1` |

Also decide the DESNZ distance boundary between short-haul and long-haul. It
is unverified, so UK short and long-haul freighter legs receive no fallback row.
DESNZ passenger factors are not loaded yet.

## Decisions and inputs still needed

1. Load priors for passengers and cargo (see the source options in the M5 report). Without them every allocation row is `MISSING`, gate 3 blocks and Gold stays empty.
2. Gate 2 (45.02% unknown on the 18 December window) still blocks globally. Europe 16.75% and North America 16.05% would also block at 15%. The callsign route table decision is pending.
3. Owner review of body class assignment used in diagnostics (widebody types listed in the run script, not in the repository).

## M5b additions

1. **Route table**: confirm CC0 and attribution wording for the VRS standing data (repository LICENSE, mirror at vrs-standing-data.adsb.lol), and that using the adsb.lol mirror file is acceptable. The mirror was not diffed against the upstream commit.
2. **Inference thresholds**: review `seeds/route_inference.toml` (cross-track 50 km and 25 km, bearing 30 degrees) and the hold-out precision (97.9 to 98.8%). Decide if the neither-end mode should stay on, since its precision rests on geometry alone and the sample favours complete tracks.
3. **Gate 2 basis**: `seeds/regions.toml` judges `OBSERVED_PLUS_INFERRED`. Switch to `OBSERVED` to ignore inference.
4. **Regions**: confirm the continent-based regions and the INTERREGIONAL and UNKNOWN buckets.
5. **Body class**: review `seeds/body_class.toml` (widebody, narrowbody, regional per type).
6. **DESNZ passenger factors** (average passenger, Without RF, per passenger.km): compare `source_row_ref` of the four PKM rows `21_316_3161_11_1`, `21_316_3163_11_1`, `21_316_3169_11_1`, `21_316_3179_11_1` and their WTT rows `22_912_3161_11_1`, `22_912_3163_11_1`, `22_912_3169_11_1`, `22_912_3179_11_1` with the workbook.
7. **Load priors** are still the gate 3 blocker.
8. **Partial-track fuel**: Gold now shows `fuel_track_coverage`. Confirm that legs with an inferred or missing end belong in Gold at all (they are flagged and kept out of full-leg totals and intensities), or exclude them.
9. **NEITHER_OBSERVED mode**: `seeds/regions.toml` has `neither_counts_toward_gate`. Set it to `false` to judge regions without legs whose airport came from route and geometry alone. The report shows both.

## M7 additions

1. **Approval reference**: `airlanelog run --approval-ref` publishes a run that passed QA. Decide what an approval reference must be (ticket id, signed note) and who may supply it.
2. **Purge schedule**: the job is manual (`airlanelog purge --execute`). Decide where it runs on a schedule, and when the first execution is allowed.
3. **Blocklist removal**: the identity-mapping deletion on request is not built. It needs its own process and an owner decision on what else it removes (derived Gold rows keep their `aircraft_sk`).
4. **Static files**: confirm the fields in `static/dt=D/run-<id>/` may be public, in particular airline codes, route rows and the `OBSERVED_SEGMENT_ONLY` totals.
5. **R2 layout**: confirm `gold/`, `static/` and `audit/` keys as the later mirror layout.
6. **Storage options**: choose among the positions footprint variants in PROGRESS.md. The default is unchanged.
7. **Workspace retention**: day workspaces keep Silver legs and aircraft versions (including `icao24` and the match key). Interim rule: no positions after the build, workspace file deleted after 90 days. Confirm or shorten (for example delete right after publishing).
8. **Purge frequency**: run `airlanelog purge --execute` at least once a day, because a point can exceed its limit by the time between runs.

## M7b additions

1. **Silver position period**: default 7 days (a day needs D-1, D and D+1 and a run starts about two days after D, five days of margin). Confirm or change. 90 stays the refused-above limit.
2. **Rebuilding an old day** now means re-ingest from Bronze (30 days) or a fresh adsb.lol download, then everything again. Confirm this is acceptable, and whether Bronze should be kept for days behind a published run, given adsb.lol promises no availability.
3. **Disclosure texts**: review the plain-language text per kind in `airlanelog.disclosure` and `docs/DISCLOSURES.md`, to be shown by the site next to each value.
4. **Fuel uncertainty**: confirm the band definition (envelope, root-sum-square of four components, independence assumed), the grade rules, and the load-factor sigma of 10 points (an assumption).
5. **Model error**: the OpenAP model's own error is unknown. A validation needs measured fuel of known flights from an operator or a regulator. Decide whether to pursue it.
6. **Wind**: ground speed is used for about 81% of points. Wind data (for example ERA5, terms not yet read) would remove this error source.
7. **Thin measurements**: the airspeed effect rests on 44 legs and the model swap on 14 pairs of one day (regional on a single pair). Repeat on more days before relying on the numbers.

## M8a additions

1. **Bronze is gone after use**: the filtered copy of a day is deleted when the runs of the day before, the day and the day after passed their gates (7 days at the latest, 30 the cap). If adsb.lol removes an archive, that day cannot be rebuilt. Published Gold and its audit bundle stay.
2. **Load layers**: confirm the layer order (the research table order: carrier x route x type, route, carrier x type, country, type or class default, DESNZ). The owner message listed carrier x type second, the research table puts route before it.
3. **Defaults**: legs on a class, national or DESNZ average are labelled default loads. Decide whether the site may show per-passenger and per-tonne-km figures for them, or only totals.
4. **Seats**: OpenAP's maximum overstates seats by about 19% against T-100, so passenger counts without a reported seat figure are high. Decide whether to correct by the measured bias instead of only flagging it.
5. **Japan MLIT**: the file could not be fetched (the e-Stat id from the research no longer resolves, the listing is JavaScript, the API needs an application id). Supply the Table 3 workbook or an application id to add it. Brazil ANAC licence, Colombia (CC BY-SA), UK CAA (no resale) and ICAO/IATA stay out.
6. **Crosswalk review**: `seeds/bts_aircraft_types.toml` (60 BTS codes) and the rule that an IATA carrier code needs exactly one allowlisted operator.
7. **Eurostat window**: 2024 is the latest complete year the tables offer, 12 to 24 months old. T-100 is about 3 months old.
8. **Fuel mass**: the fuel solver still assumes 80% load. Feeding the resolved load factor back into the fuel mass is possible but not done.

## M8a review fixes

1. **Crosswalk evidence**: the 60 BTS rows now carry the traffic behind them. Confirm the two evidence-based mappings: code 699 to A321 (BTS label says A321neo XLR, the traffic is the ceo) and code 748 to E295 (only Porter, 132 seats, so the E195-E2). The first-generation E195 and the MD83 and MD88 have no T-100 cell.
2. **Same-airport legs**: about 540 of 40,000 legs on 18 December start and end at the same airport, most of them seconds long. They look like a leg-builder artefact (a ground flag that flickers). Their fuel stays in the totals and they carry no intensity. Decide whether the builder should drop airborne blips under a minimum duration, which changes leg counts and gate 2.
3. **Intensity rules and limits**: confirm 50 km, a track of twice the straight line, and the export limits of 25,000 g/tkm and 2,500 g/pkm (`seeds/intensity.toml`). Gate 8 now blocks above the limits.
4. **Seat uncertainty outside the US**: the type average is measured against foreign operators that fly to the US only (14.7%). European short-haul cabins are not measured.
