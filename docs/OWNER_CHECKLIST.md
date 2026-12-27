# Owner checklist

Open items for the owner, grouped by the milestone that raised them. Items the owner has decided are removed.

No factor value appears here. Open the source, find the item, compare it with
the local database row and confirm. Until you confirm, every row below stays
`is_disaggregation_verified = FALSE` and no RF row built on it may pass gate 5.
The primary ISO 14083 / CORSIA set is the exception: the owner verified it on 2026-12-23 and its record is in the seed.

## GLEC Framework v3.3 (owner PDF, `data/reference/glec/glec-framework-2026.pdf`)

| # | Item | PDF page | Compare with | Why |
| --- | --- | --- | --- | --- |
| 1 | Default air freight intensities, Table 1, for the long-haul and short-haul bands | 94 to 95 | The gate 8 band in `03_gates.sql` | The 250 to 2,500 g CO2e/tkm band is a project interval, not a GLEC value |
| 2 | No RF multiplier given, additional high-altitude effects excluded | 35 to 36 | `rf_co2_multiplier` (1.7) | Confirms the 1.7 has no GLEC source |
| 3 | Passenger and belly allocation is mass based, 100 kg per passenger | 31, 37, 38, 131 | `dim_allocation_rule` | Confirms equal-mass defaults |
| 4 | Distance and distance adjustment factor for air | 21, 22, 94 | `distance_km` (great-circle, no uplift) | M5 applies no adjustment |
| 5 | Worked air example | 131 to 133 | Optional arithmetic cross-check | |

Then set `is_disaggregation_verified` for the confirmed GLEC row through a
reviewed change, with the page and your initials in `source_row_ref`.
Commercial release needs written permission from Smart Freight Centre (page 6).

## ISO 14083 / CORSIA constants (`seeds/iso14083_corsia.toml`)

Verified by the owner on 2026-12-23 (record in the seed, published in the disclosure block). Open and optional:
ISO 14083:2023 itself was not read. If you can open its jet kerosene row, compare it with 43.1 MJ per kg; other sources give 42.7 to 44.1, a spread of up to about 2 percent on totals.

## DESNZ 2026 workbook (`data/reference/desnz-2026-flat.xlsx`, sheet Factors by Category)

| Item | ID in the workbook |
| --- | --- |
| Aviation turbine fuel, total, CO2, CH4, N2O (per tonne, Scope 1) | `1_101_1009_15_1` to `1_101_1009_15_4` |
| Aviation turbine fuel, WTT (per tonne) | `11_101_1009_15_1` |
| Freight flights, Without RF, tonne.km: domestic, short-haul, long-haul, international | `27_317_3153_14_1`, `27_317_3155_14_1`, `27_317_3157_14_1`, `27_317_3159_14_1` |
| Freight flights WTT, same four bands | `28_913_3153_14_1`, `28_913_3155_14_1`, `28_913_3157_14_1`, `28_913_3159_14_1` |

Also decide the DESNZ distance boundary between short-haul and long-haul. It
is unverified, so UK short and long-haul freighter legs receive no fallback row.

## M5b additions

1. **Route table**: confirm CC0 and attribution wording for the VRS standing data (repository LICENSE, mirror at vrs-standing-data.adsb.lol), and that using the adsb.lol mirror file is acceptable. The mirror was not diffed against the upstream commit.
2. **Inference thresholds**: review `seeds/route_inference.toml` (cross-track 50 km and 25 km, bearing 30 degrees) and the hold-out precision (97.9 to 98.8%). Decide if the neither-end mode should stay on, since its precision rests on geometry alone and the sample favours complete tracks.
3. **Gate 2 basis**: `seeds/regions.toml` judges `OBSERVED_PLUS_INFERRED`. Switch to `OBSERVED` to ignore inference.
4. **Regions**: confirm the continent-based regions and the INTERREGIONAL and UNKNOWN buckets, and the new EU_NA region for flights between Europe and North America (same 15% limit; it opens on all five days, 6% to 12% unknown airports).
5. **Body class**: review `seeds/body_class.toml` (widebody, narrowbody, regional per type).
6. **DESNZ passenger factors** (average passenger, Without RF, per passenger.km): compare `source_row_ref` of the four PKM rows `21_316_3161_11_1`, `21_316_3163_11_1`, `21_316_3169_11_1`, `21_316_3179_11_1` and their WTT rows `22_912_3161_11_1`, `22_912_3163_11_1`, `22_912_3169_11_1`, `22_912_3179_11_1` with the workbook.
7. **Partial-track fuel**: Gold now shows `fuel_track_coverage`. Confirm that legs with an inferred or missing end belong in Gold at all (they are flagged and kept out of full-leg totals and intensities), or exclude them.
8. **NEITHER_OBSERVED mode**: `seeds/regions.toml` has `neither_counts_toward_gate`. Set it to `false` to judge regions without legs whose airport came from route and geometry alone. The report shows both.

## M7 additions

1. **Approval reference**: `airlanelog run --approval-ref` publishes a run that passed QA. Decide what an approval reference must be (ticket id, signed note) and who may supply it.
2. **Blocklist removal**: the identity-mapping deletion on request is not built. It needs its own process and an owner decision on what else it removes (derived Gold rows keep their `aircraft_sk`).
3. **Static files**: confirm the fields in `static/dt=D/run-<id>/` may be public, in particular airline codes, route rows and the `OBSERVED_SEGMENT_ONLY` totals.
4. **R2 layout**: confirm `gold/`, `static/` and `audit/` keys as the later mirror layout.
5. **Storage options**: choose among the positions footprint variants in PROGRESS.md. The default is unchanged.
6. **Workspace retention**: day workspaces keep Silver legs and aircraft versions (including `icao24` and the match key). Interim rule: no positions after the build, workspace file deleted after 90 days. Confirm or shorten (for example delete right after publishing).

## M7b additions

1. **Disclosure texts**: review the plain-language text per kind in `airlanelog.disclosure` and `docs/DISCLOSURES.md`, to be shown by the site next to each value.
2. **Fuel uncertainty**: confirm the band definition (envelope, root-sum-square of four components, independence assumed), the grade rules, and the load-factor sigma of 10 points (an assumption).
3. **Model error**: the OpenAP model's error per flight is unknown. R0b (below) compared the types with what US airlines report per flight hour: 737 and A320 families within 8%, a dozen types 10% to 47% off. A validation of single flights needs measured fuel of known flights from an operator or a regulator. Decide whether to pursue it.
4. **Wind**: ground speed is used for about 81% of points. Wind data (for example ERA5, terms not yet read) would remove this error source.
5. **Thin measurements**: the airspeed effect rests on 44 legs and the model swap on 14 pairs of one day (regional on a single pair). Repeat on more days before relying on the numbers.

## M8a additions

1. **Load layers**: confirm the layer order (the research table order: carrier x route x type, route, carrier x type, country, type or class default, DESNZ). The owner message listed carrier x type second, the research table puts route before it.
2. **Defaults**: legs on a class, national or DESNZ average are labelled default loads. Decide whether the site may show per-passenger and per-tonne-km figures for them, or only totals.
3. **Seats**: OpenAP's maximum overstates seats by about 19% against T-100, so passenger counts without a reported seat figure are high. Decide whether to correct by the measured bias instead of only flagging it.
4. **Japan MLIT**: the file could not be fetched (the e-Stat id from the research no longer resolves, the listing is JavaScript, the API needs an application id). Supply the Table 3 workbook or an application id to add it. Brazil ANAC licence, Colombia (CC BY-SA), UK CAA (no resale) and ICAO/IATA stay out.
5. **Crosswalk review**: `seeds/bts_aircraft_types.toml` (60 BTS codes) and the rule that an IATA carrier code needs exactly one allowlisted operator.
6. **Eurostat window**: 2024 is the latest complete year the tables offer, 12 to 24 months old. T-100 is about 3 months old.

## M8a review fixes

1. **Crosswalk evidence**: the 60 BTS rows now carry the traffic behind them. Confirm the two evidence-based mappings: code 699 to A321 (BTS label says A321neo XLR, the traffic is the ceo) and code 748 to E295 (only Porter, 132 seats, so the E195-E2). The first-generation E195 and the MD83 and MD88 have no T-100 cell.
2. **Same-airport legs**: confirm the leg-builder rules that replaced the 541 same-airport legs of 18 December (ground-flag debounce of 60 s, a flight must climb 1,000 ft over its airport, a same-airport flight needs 60 s in the air; `tracks.py`, METHODOLOGY). What remains of 233 are real flights of 1 to 5 minutes or longer.
3. **Intensity rules and limits**: confirm 50 km, a track of twice the straight line, and the export limits of 25,000 g/tkm and 2,500 g/pkm (`seeds/intensity.toml`). A leg above a limit is withheld whole and counted; the day is blocked only above 1 in 1,000 (owner decision of 2026-12-24, branch feat/gate8-outlier-withhold, see below).
4. **Seat uncertainty outside the US**: the type average is measured against foreign operators that fly to the US only (14.7%). European short-haul cabins are not measured.

## The public site (feat/site)

1. **Impressum values**: the name, c/o, street and city come from `site/.env.production.local` (`VITE_OPERATOR_NAME`, `_CARE_OF`, `_STREET`, `_CITY`), as on SeaLaneLog, so they are not in git. I did not read that file. Without them the build fails (a local preview shows marked placeholders).
2. **Privacy notice**: updated on 2026-12-25 for the public site (Cloudflare Pages as processor, no login, `CF_Authorization` named only for the `pages.dev` addresses, the stored theme setting in German and English). It is still a draft drafted with AI support, not reviewed by you or by counsel: check the removal address and the statement that requests are handled by hand.
3. **Per-flight rows on the site**: removed on 2026-12-25 (feat/route-comparison-site). The site shows only cells that pass display rule A, no single flights and no hour sums.
4. **AI label**: the footer and the privacy notice say the texts were drafted with AI assistance and are not yet reviewed. Review them and change the line.
5. **Credit text in the published files**: the attribution of the factor set in the file of 2026-12-18 still says it is not yet verified (older than the verification). The site explains this next to the list. A restated run would carry the new text.
6. **What is live**: since 2026-12-25 `airlanelog.leosforge.xyz` is public (you removed its Access application); `airlanelog.pages.dev` and the deployment addresses still ask for a sign-in. Every publish now checks the public site as a visitor sees it and only warns if a `pages.dev` address stops asking for a sign-in. Still yours: the R2 upload (nothing uploaded, tokens not created) and the legal review.
7. **Live aircraft map**: a marked placeholder only, it needs the provider's permission and its own privacy review.

## Scheduling the purge (decision for the owner, nothing is installed)

Nothing runs the purge today. `make purge` shows what it would delete (a dry run) and `make purge-execute` deletes expired Bronze and Silver position partitions and expired day workspaces, logs to `<DATA_DIR>/retention_log.jsonl` and is safe to repeat. `DATA_DIR` defaults to `data`.
It has to run at least once a day, because a point can exceed its limit by the time between runs (Bronze and positions 7 days by default), and it exits non-zero when a partition had to be skipped. Decide where it runs and when the first execution is allowed. Two ways, as examples only:

```text
# cron (crontab -e), every day at 03:17 local time
17 3 * * * cd /home/leo/lharaujo/airlanelog && make purge-execute DATA_DIR=data >> data/purge.log 2>&1

# systemd user timer: ~/.config/systemd/user/airlanelog-purge.service
[Service]
Type=oneshot
WorkingDirectory=/home/leo/lharaujo/airlanelog
ExecStart=/usr/bin/make purge-execute DATA_DIR=data
# ~/.config/systemd/user/airlanelog-purge.timer
[Timer]
OnCalendar=*-*-* 03:17:00
Persistent=true
[Install]
WantedBy=timers.target
```

Run `make purge` by hand first and check the list. A published run needs no positions or Bronze, but a day that is still waiting for approval keeps both until its neighbours are verified or the limit passes.

## Withheld legs and the outlier rule (feat/gate8-outlier-withhold, 2026-12-24)

1. **The rule as built**: a leg above 25,000 g/tkm or 2,500 g/pkm is withheld whole (no figure of it anywhere in Gold or the static files, kilograms included, so totals and intensities cover the same legs) and counted in the disclosure block and the audit bundle. The day is blocked when more than 0.1 percent (1 in 1,000) of the legs that would otherwise publish are withheld, overall or in any open region. A single open region counts only once it has at least 3 withheld legs (`min_withheld_legs_region` in `seeds/intensity.toml`): one or two legs in a small region (Oceania has 400 to 900 a day) never block a day, three or more above 0.1 percent of one region do, so a cluster cannot hide there. The regional part and the minimum of 3 were added in review and are not in your wording. A leg is withheld when its intensity is above a limit under either allocation method shown in Gold. Confirm.
2. **Low-count load cells (built on feat/load-cell-fallback)**: a load cell with under 50 departures, or a passenger load factor under 30% with under 200 departures, is set aside and the next broader layer applies (the 19 December E175 now gets 77.7% instead of 5.8%). Measured on T-100 and on 19 to 22 December in METHODOLOGY (about 1.4% to 1.8% of the flights of the open regions move; totals change by under 0.01%, the per-passenger figures of those flights change). Genuinely low, well-sampled cells (200 or more departures) are kept. Confirm the three numbers (`[cell_rule]` in `seeds/load_sources.toml`). The five published days keep the figures they were published with; a restatement would change the flights moved. The site registry of filled-in kinds (`site/src/lib/figures.ts`, `effects.ts`) does not list the new kind `LOAD_CELL_SKIPPED` yet: add it when the site is reworked, before a day with the new kind is shown.

## New-engine fuel models (fix/new-engine-fuel-models, R0b, 2026-12-24)

1. **The cause of "the neo burns 40% less".** OpenAP gives most types (all neos, MAX, most widebodies) one generic fuel-flow curve scaled by the engine's take-off fuel flow, which credits geared turbofans with twice their cruise advantage and overstates old large engines. Details and the 20-type table in METHODOLOGY ("Fuel model against published fuel statistics") and in /tmp/airlanelog_r0b_fuel_models.md.
2. **Yardstick**: US Form 41 fuel per airborne hour by carrier and type (BTS tables FMK and FMJ). It is fleet level, US only, and fuel issued exceeds fuel burned; factors are taken relative to the carrier's well-modelled reference types. Confirm this is an acceptable yardstick for correcting totals, or supply measured fuel of known flights.
3. **Corrections applied** (`seeds/fuel_models.toml`): A321neo on the A321 model times 0.84 (whole flight); cruise-only factors (cruise and descent fuel flow, not climb or taxi, re-derived 2026-12-25 on the same yardstick) B772 0.67, B77W 0.71, B752 0.77, B763 0.83, B789 0.83, B77L 0.71. Check the five factors and their evidence; they are cited ratios, not tuned.
4. **Marked not comparable** (still in totals, 15% to 50% uncertainty, `NOT_COMPARABLE`): A320neo and A319neo (A21N ratio borrowed; Spirit's own A320neo/A320 ratio of 0.86, a carrier not used for it, agrees), B77L, A359, A333, B744, B748, CRJ9, CRJ2, and the types on another aircraft's model (AT72, AT75, AT76, MD11, SU95, A306, A310, B762, B733, B735, E290). Confirm, or find a yardstick (airline figures, a regulator, a paper) that allows a correction. The 737 MAX, A319, A320, A321, 737NG and E175 were left alone.
5. **The five published days should be restated after merge** (`--restate`, new run beside each, owner approval each): the published totals of the open regions change by only +0.1% (-0.7% to +0.7% per day) because the neo increase and widebody decrease cancel, but the Gold of the types and routes involved (27% of legs) changes by 15% to 47% and the type table of the site is wrong for them. Nothing is public. The site registry now lists `FUEL_CALIBRATED` and `NOT_COMPARABLE` beside every fuel figure (review), but the type table and the top-types chart still rank not-comparable types: they must read `pct_fill_not_comparable` and keep such types out before a restated day goes on the site.
6. **Credit**: the BTS Form 41 credit line is in `attribution.toml` and appears in every audit bundle.

## Europe to North America, ocean gap share (feat/region-eu-na, 2026-12-25)

1. **EU_NA is a gate region of its own** (same 15% limit). It opens on all five days (643 to 1,200 legs a day, 6% to 12% unknown airports). EU and NA are unchanged; INTERREGIONAL gets worse (26% to 29%) and stays closed. Confirm.
2. **Every transatlantic leg carries `ocean_gap_share_pct`** (median 54%) and the fill kind `OCEAN_GAP`; its error beyond 40% follows (share/40)^2.3, which the review's measurement of longer removed stretches (to 80%) supports (seed `gap_extrapolation_exponent`). Confirm.
3. **My decision: above 80% filled in the leg is marked not comparable** (3.6% of the transatlantic legs; grade stays C, as the existing rule gives it to every transatlantic flight). The data cannot show bias (the model fills alike), so the limit is a judgement. Confirm 80%, or give another limit (`[ocean_gap]` in `seeds/regions.toml`).

## Route windows (feat/route-window, 2026-12-25)

1. **Display rule A in a seed** (`seeds/route_window.toml`): 10 flights, 3 days, 2 aircraft, for every cell (route, route by type, route by operator). On the five published days (scratch) a 5-day window shows 3,580 routes, 2,415 route-by-type and 3,422 route-by-operator cells and suppresses 12,046, 29,191 and 17,874. Confirm the numbers, or say whether a route (not a type or operator) should need fewer aircraft.
1b. **Complementary suppression** (review): a suppressed type or operator cell can no longer be computed back from its route minus the shown siblings; the remainder must meet the rule itself, else a further sibling is suppressed (`complementary` in the manifest). Overlapping windows (for example 3 and 5 days ending the same day) can still be differenced against each other: publish one window length per end day, or accept it.
2. **What counts as one method**: the digests of the fuel, load, intensity, region, route-inference, type and body-class seeds, the load priors file, the route table and the code version. A window refuses runs that differ in any of them. The code version is the package version (`0.1.0`), which is not bumped per commit, so a method change made only in code (no seed change) would not be caught: bump the version with any such change, or decide to compare commits. Confirm the list (`method_seeds`, `method_inputs`).
3. **Operator** is the ICAO designator of the callsign prefix; the contract for what may appear next to a route and an aircraft type on the site is yours to confirm. The mart has no aircraft key in the window output, only counts.
4. **The five published days predate the leg mart**: a window over them is refused until they are run again with this code (the whole point of the restatement after the three changes).
5. **Not built (as asked):** no site work, no site-data export of the window, no groups or "about the same" labels, no confidence interval of the median (plan R3 mentions the order-statistic interval; it is not stored yet).


## Route comparison site (feat/route-comparison-site, 2026-12-25; merged after review, not deployed)

1. **Published locally (owner decision 2026-12-25, `owner-2026-12-25-item-129-six-days`)**: runs 047ceecf (18 Dec), 9b68a7d9 (19), c1d74667 (20), be41c888 (21), 941b4eb0 (22), f76046c4 (23), each superseding the earlier run of its day. Nothing was uploaded. The route window of the six days (`end=2026-12-23/window=6`) is the only window length exported.
2. **What the site shows**: a start page with route search; a page per route (CO2e per passenger, aircraft types as the headline comparison in three groups, airlines second, "operated by"); type and airline overviews (only comparable types ranked, the others listed apart with a reason); a data quality and coverage page; method, disclosures, sources, Impressum and privacy notice.
3. **Choices I made, please confirm**: groups use 15 % against the route median (`group_threshold_pct`, decided by the owner on 2026-12-25, first built at 25 %); distance bands short under 1,500 km, medium to 4,000 km, long above (`band_limits_km`); a type is not ranked when its seed says not comparable or over half of its flights are not comparable (`type_comparable_min_share_pct`); airline names come from OpenFlights `airlines.dat`, airport names from OurAirports.
4. **Removed**: the per-flight table, hour sums, the analysis and data pages, the live map placeholder. The Datenschutz and compliance texts were changed to match; counsel should still read them.
5. **Still open**: the purge was listed, not run (see "Purge of superseded runs", which also deletes the `state-<oldrun>.json` files). Impressum values come from `site/.env.production.local`, not read. The AI-drafted marker stays until you have reviewed the texts.
6. **Review (2026-12-25)**: an airline's aircraft-type list gave flights per type with only the 10-flight check (LOT's E75L: 33 flights by one aircraft); it now names only types that meet the whole display rule, without counts. `python -m airlanelog.sitecheck DATA_DIR SITE_DATA` checks an export independently against Gold (identifiers, rule A on every cell, counts, route-minus-shown remainders, type mixes): 0 problems on the window of 18 to 23 December. Five routes were recomputed from Gold and match.
7. **Groups at 15 % (decided 2026-12-25, feat/groups-15)**: you chose 15 %. A type or airline is clearly lower or higher when it is more than 15 % from the route median, exactly 15 % is about the same. At 25 % the window had 1,976 of 2,126 type comparisons "about the same", 34 lower and 116 higher; at 15 % it has 1,729 same, 190 lower and 207 higher. For airlines: 2,667 / 28 / 68 at 25 %, 2,572 / 93 / 98 at 15 %. The A321neo, 737 MAX 8 and 737 MAX 9 now show as lower in 163 of the 190 lower comparisons (A321neo 31, 737 MAX 8 104, MAX 9 28).
8. **Routes without a figure**: 659 of 4,610 directions (346 of 2,488 routes in both directions) show no comparison: a median of 12 flights of which 5 are comparable and fully observed. The page says how many of its flights are comparable and what is needed.
9. **Uncertainty of calibrated synonym types**: the 777-200 and 767-300 run on OpenAP synonyms, so their band adds the 28 % synonym error to the calibration spread (±31 % on a transatlantic 777-200 against ±14 % for the 777-300ER). Conservative, partly double counted; decide whether a calibrated type should drop the synonym term.

## Purge of superseded runs (fix/purge-superseded, 2026-12-25; merged after review and executed)

1. **New rule**: `airlanelog purge` also deletes the cleaned positions and `work/<day>/state-<run>.json` of runs that a release record supersedes, as soon as the superseding run is published. Kept: current runs, runs without a release record (pending, QA_FAILED, unfinished) and superseded runs whose successor is not published. Never touched: Gold, release records, audit bundles, `runs/`, `silver/aircraft`, reference data. It is part of the same `make purge` / `make purge-execute`, no new switch.
2. **Dry run on `data/candidate-2026-12-18`**: 12 position files (2.37 GB) of the superseded runs 1b9b2ab5, 3d5f4be2, 7c4b0f59, e95eb92d and fecf459b, plus 7 small state files. Nothing was deleted.
3. **Failed attempts (review extension, owner rule on stale data)**: a QA_FAILED or abandoned attempt whose archived state names a day with a published run built after it is stale and goes too (for example 5c7788e3 of 19 December, 579 MB). A failed run of a day with nothing published, and the day's current attempt, stay until the date rule.
4. **Privacy notice** (English and German) now says that the positions of a replaced run are deleted once the new run is published. Counsel should read it with the rest.
5. **`runs/<run>/` of replaced and failed runs** (owner rule on stale data, no objection when told, 2026-12-25): deleted by the same rule (kinds `superseded_run_tables`, `stale_run_tables`); a failed run is recognised from its pipeline manifest when its state archive is gone. The six current runs keep theirs; audit bundles and release records stay. Reviewed independently and merged (2026-12-25): a run whose manifest is missing, unreadable or names another run is kept, as is any run that is a day's current attempt, a pending run built after the published run, or one whose times are unknown; symlinked or stray entries in `runs/` are never followed. It ran once on `data/candidate-2026-12-18` (8 folders, 40.7 MB, logged in `retention_log.jsonl`). A run whose manifest cannot be read is reported under `skipped`, which makes `make purge` exit non-zero while the rest still runs.

## First changes after reading the live site (fix/site-owner-review-1, 2026-12-25; not merged, not deployed)

1. **Route search**: it listed unrelated routes because it matched any text that contained the typed letters ("FRA" is inside "San Francisco"). An exact airport code now finds that airport only; a city, or the start of a word of the airport name, still works; a fragment inside a word does not.
2. **Region filter** on the type and airline overviews and pages: All regions, the continents that have figures, and Intercontinental. Computed per region in the exporter, rule A on every cell, plus a guard against computing a hidden region as the global figure minus the shown ones. Oceania is not offered today because no Oceania flight cell passes the rule. A region is the continent of both airports; check that this is the grouping you want (a Turkey, Russia or Egypt route follows OurAirports' continent).
3. **Credits**: one list only, the sources page, with the same words as the attribution of the published files; the second list is gone, and the US DOT Form 41 source (used for the fuel check) was added to the register.
4. **Impressum**: the English version refers to the German one for name, address and email. The English privacy notice still names the controller with address; say if that should refer to the Impressum too.

## Leosforge "Cut" identity (feat/leosforge-identity, 2026-12-25; not merged, not deployed)

1. **Applied from the kit**: colours (light and dark, project gold), fonts (Host Grotesk for headings, Atkinson Hyperlegible Next for text), the AirLaneLog logo (block with the climbing cut), favicons and app icons, web manifest, social preview with og/twitter tags pointing at the site's own `https://airlanelog.leosforge.xyz/social-preview.png`. The old logo, the old favicon and every old palette value are gone. Details: site/DESIGN.md.
2. **Name spelling (decided 2026-12-25)**: AirLaneLog and SeaLaneLog everywhere. The kit's logo files, favicon, social image and manifest were redrawn with that spelling and are in place (fix/airlanelog-name); page texts, titles, meta tags, Impressum and privacy notice already used it. Internal names (package, command, file and folder names, the `data-project` value) stay lower case `airlanelog`.
3. **Kit comment bug**: fixed in the kit (its `tokens.css` header comment no longer contains a star-slash), so the site's copy is the kit file as it is.
4. **Social image**: the Open Graph image is an absolute URL on this site (`https://airlanelog.leosforge.xyz/social-preview.png`); the site is public now, so link previews can show it (not checked from outside).
5. **Tests**: the palette test now reads `tokens.css`, checks every shipped colour (also the accents of the four other Leosforge projects), WCAG AA, and the colour-vision simulation; the group colours of the site were not changed.

## Daily operation (feat/daily-operation, 2026-12-25; not merged)

1. **Commands**: `make daily-prepare [DAY=D | THROUGH=D]` and `make daily-publish DAYS="D1 D2" REF=...` (README, "Daily operation"). Exit codes of prepare: 3 archive not there yet, 4 a day failed QA, 5 nothing to do. Publish needs the clean checkout at the build commit, `site/node_modules`, the untracked operator values and a wrangler login, and stops at the first failing step.
2. **Window length 7 days** (seed `window_days`), reasons and the evidence in METHODOLOGY. Longer shows more routes (10 days about +38 %, 14 days about +62 %) at the price of older and more mixed data; changing it is one number in the seed. Say if you want another length.
3. **Overlapping windows**: only one window is built and shown at a time. Cloudflare Pages keeps every earlier deployment reachable at its own address (behind Access today, and the public address always serves the newest).
4. **Rollback of a failed deployment** (review, then a second review): wrangler has no rollback command and Cloudflare will not delete the live production deployment unless told to force it. Wrangler's delete asks for confirmation and, without a terminal, answers no by itself and still exits 0, so the code uses `--force` and replaces Cloudflare's refusal with its own checks: it deletes only when the deployment list (read by column) shows the failed deployment on the same branch and older than the redeployed kept build, the kept build is the newest on main, and the failed id is not the kept build's own deployment; a failed preview is deleted only when the list says Preview. Success means Cloudflare's own message for that id and the id gone from a second list. After every successful publish the deployed build is kept in `site/dist-last-good` (gitignored, with its deployment hash); without it nothing on main is deleted and the message says to use the dashboard. Exercised for real on a preview branch twice (see /tmp/airlanelog_daily_review.md and /tmp/airlanelog_rollback_review.md); the production path was never run against a real failure.
5. **Automatic approval stays off**: `[auto_approval]` in `seeds/daily.toml`; the summary says whether a day *would* qualify, nothing acts on it, and `enabled = true` makes both commands refuse. Switching it on needs your decision and a reviewed change.
6. **Days that never get approved** are left out of the window and listed with the reason on the coverage page; the next days are not held back. A gap older than the newest published day is not picked again by the default `prepare`.
7. **Disk, steady state** (measured on 25 Dec): one flight-date partition of positions is about 0.55 GB (three runs' files); with the 7-day rule 7 partitions are about 3.9 GB. Bronze is about 0.8 GB a day and goes once the day and its two neighbours passed QA (normally 2 days, about 1.6 GB; up to 5.6 GB if days stay unfinished for the whole 7 days). Day workspaces about 0.1 GB each for 7 days. So about 6 GB of working data plus a peak of about 2 GB while a day runs; Gold, run tables, static and audit grow by about 27 MB a day (about 10 GB a year). 42 GB are free now.
8. **Backlog**: from 24 December onward the days are not prepared on this branch (approval needs merged main). After the merge: `make daily-prepare THROUGH=<newest day with archive>`, read the summaries, then one `make daily-publish`.

## Public site and theme switch (feat/public-and-theme-toggle, 2026-12-25; pull request, not merged)

1. **Deploy check, public now**: `daily publish` and `make site-deploy` no longer expect a 302 to Cloudflare Access. After the production deploy they run `airlanelog check-public` on airlanelog.leosforge.xyz: the pages, data files, an asset and the icons answer 200, the headers of `site/public/_headers` (CSP and the others) are there, no `Set-Cookie`, and the bytes are the build just made (so an old deployment or a cache is not taken for the new one), with the data date and update time printed. It waits up to 90 s for the new build to arrive. A failure rolls the deployment back (kept build, `--force` delete only after the list check, see the rollback item above). The sitecheck on the exported data runs before the deploy, and the deployed data file must equal that export.
2. **Access check kept, optional**: `airlanelog check-access` warns (never rolls back) if `airlanelog.pages.dev` or a deployment address answers without a sign-in. The preview step of publish is gone (a preview cannot show the public site); `make site-deploy-preview` still makes one by hand.
3. **Theme switch**: System / Light / Dark in the header on every screen size, remembered in localStorage under `airlanelog-theme` (nothing for System), applied by `public/theme-init.js` before the first paint, no cookie. The privacy notice names it in both languages (the legal basis I gave is § 25 Abs. 2 Nr. 2 TDDDG, a function the reader asks for: please have it confirmed).
4. **Search engines** (changed 2026-12-25, owner decision on the Orca item): the `noindex` meta tag is gone, `robots.txt` allows crawling (only `/api/` is disallowed) and names `sitemap.xml`; every page names its own canonical address (set by the page script, because the host serves one `index.html` for every path); the 404 page and the contact form's answer pages are `noindex`. Deploy only once the contact form works (next section).
5. **Texts**: "private preview" is gone from the home page and footer; the legal pages keep the note that they were drafted with AI support and are not reviewed.

## Cloudflare bot-detection script on the public site (review, 2026-12-25)

1. **Found on the first real public check**: the zone of leosforge.xyz appends a Cloudflare bot-detection script (`/cdn-cgi/challenge-platform/...`, `window.__CF$cv$params`, Bot Fight Mode or JavaScript detections) to every HTML answer of airlanelog.leosforge.xyz, just before `</body>`, with a new ray id each time. The site's CSP (`script-src 'self'`) blocks it, so it does nothing but leave a console error, and it made the byte comparison of the public check fail; the check rolled the deploy back as designed.
2. **Change** (branch fix/public-check-cf-injection, tightened in review): the public check removes Cloudflare's script before comparing an HTML page, and only if it is the complete literal text of the script seen on 2026-12-25 (only the ray id, which must be the same in both places, and the base64 token may differ), a single copy, directly before the final `</body></html>`. A lookalike with other code, a changed template, another path, a second copy or another place is not recognised and fails like any other difference. If Cloudflare changes its script the check fails (safe) and `_CF_PIECES` in `publiccheck.py` has to be updated from a real answer. The ignored script is reported as a note in the result. Checked against the live site: all pages match.
3. **Your decision**: leave the zone setting (the script stays blocked by the CSP) or switch JavaScript detections off for this hostname in Cloudflare. No Cloudflare setting was changed in review.

## Contact form and Cloudflare Web Analytics (2026-12-25)

What changed (branch feat/contact-form-and-indexing): a contact page `/contact`, a Pages function `site/public/_worker.js` that receives the form at `/api/contact`, privacy texts (German and English), the CSP, and the public check ignores Cloudflare's bot-detection script. Web Analytics runs only with consent (banner, `site/public/consent.js`). Details: `docs/CONTACT_FORM.md`.

**Do before the deploy (nothing here needs a token in chat):**
1. Cloudflare dashboard, My Profile, API Tokens: create a token only for AirLaneLog with the Email Sending permission (Edit), restricted to the account. Do not reuse SeaLaneLog's or Faretakt's.
2. Turnstile: nothing to do. The existing widget `sealanelog-form` is reused (decision 2026-12-25); its secret is already in the Pages project and the public site key is in `site/.env.production.local`.
3. Pages project `airlanelog`, Settings, Variables and secrets, Production: add `AIRLANELOG_EMAIL_API_KEY` as an encrypted (secret) variable (the token of step 1). `AIRLANELOG_TURNSTILE_SECRET_KEY` and `EMAIL_ACCOUNT_ID` are already set.
4. `contact-form.leosforge.xyz` is already onboarded for Email Sending (sender `noreply@contact-form.leosforge.xyz`, shared by all Leosforge contact forms); make sure `contact@leosforge.xyz` receives (apex mail is being repaired separately). Switch Email preview off (the privacy text says the content is not kept).
5. Put the public key in `site/.env.production.local` as `VITE_TURNSTILE_SITE_KEY=...` (never in git). Without it the page shows only the email address.
6. Web Analytics with **manual setup**, never automatic (owner decision 2026-12-25: nothing is measured before the visitor accepts the banner). Cloudflare dashboard, Analytics & Logs, Web Analytics, add the site `airlanelog.leosforge.xyz` and choose the JS snippet (manual) option; copy the public token (32 hex characters; it is not a secret, it is in the page source of every beacon). Done 2026-12-26: the site exists (manual setup) and its public token is the production default in `site/vite.config.ts`; `VITE_CF_BEACON_TOKEN` overrides it. The automatic setup of the Pages project must stay off, because it injects the beacon into every page before the banner can run; if it is on, `airlanelog check-public` fails with "carries the Web Analytics beacon".
7. After the deploy: send one test message through the form and check that it arrives; then the sitemap may be submitted to the search consoles.

A rollback to `site/dist-last-good` brings back an older build without the function and the contact page; the form is then simply off.

## Method digest of the seeds (fix/method-digest-text-only, 2026-12-26)

1. **What changed**: a seed's digest for "same method" is now of its parsed content without the explanation keys (`reason`, `evidence`), so a text-only edit no longer splits a window (the 20 `reason` lines of 25 December had made the window to 24 December hold one day). Runs from now on record both digests in their audit bundle; older bundles are read through `seeds/seed_digest_history.toml`. A new text-only key may only be added to `seedmethod.TEXT_KEYS` if no code reads its value for a result.
2. **Empty window**: the site export now stops with a clear message instead of a database error, and keeps the previous site.
3. **24 December**: approved earlier (owner-item129-e2019); the method change is approved by your answer B (owner-item129-e2035).

## Search and sharing (seo/visibility-quick-wins, 2026-12-27; pull request, not merged)

1. After the deploy: `curl -sI https://airlanelog.leosforge.xyz/no-such-page` answers 404; `/sitemap.xml` lists the pages and the routes, types and airlines of the published data; `/types` has its own title in the page source. `make site-deploy` checks the 404 itself.
2. Search Console: the Domain property `leosforge.xyz` (one TXT record on `leosforge.xyz`, see the Faretakt owner steps) covers this subdomain; submit `https://airlanelog.leosforge.xyz/sitemap.xml` there. Bing Webmaster Tools: "Import from Google Search Console".
3. Check the Dataset with the Rich Results Test (https://search.google.com/test/rich-results) on the start page; Google Dataset Search picks it up after indexing.

## After the 25 December publish (fix/kept-build-and-stale-headers, 2026-12-27; pull request, not merged)

1. **The kept build is updated automatically** after every deploy that passed the public check (also with warnings), never by hand: it is now stored with the data (`<data dir>/deploy/last-good/` and `last-good.json`), not in a checkout, so a worktree or another checkout finds the same one. Failing to keep it is a loud warning in the result and the log (`kept_build_updated: false`), not a rollback. The first publish after this change writes the first kept build there; until then a rollback finds none and says to use the dashboard.
2. **Old headers on unchanged files are a warning**: after the 25 December deploy (new `_headers`), favicon, share image and `theme-init.js` kept their old headers in Cloudflare's edge cache, and the check rolled the deploy back. The check now looks at the same file with a fresh query string; if that gets the right headers it reports a warning and waits (up to the check's wait time) for the cache to clear, and does not roll back. A cache purge for the hostname in the dashboard clears it at once.
3. **The rollback never redeploys an older build than the live one**: it needs the kept build to be the production deployment the failed one replaced, or newer; otherwise it changes nothing and names that previous deployment for a rollback in the dashboard (Deployments, Rollback to this deployment). On 25 December the kept build was two releases old and the automatic rollback briefly put the older site (without the contact form) live.
