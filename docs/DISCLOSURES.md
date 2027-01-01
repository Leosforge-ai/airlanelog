# Disclosures: what is filled in, how it is flagged and how accurate it is

Owner rule (2026-12-23): whenever missing information is filled in, say so in the documentation and next to the
value in the site. The list below is the single registry (`airlanelog.disclosure.KINDS`). A leg carries its kinds in
`fill_kinds`, an aggregate carries the share of its legs per kind in `pct_fill_<code>`, and every Gold sidecar and
static file carries a `disclosure` block with the plain-language text and the count of legs per kind. A check
(`disclosure.verify_gold`) refuses to export a Gold view that shows a derived value without its flag.

All accuracy figures are **measurements on one day (2026-12-18, 39,821 legs)** of the changes a filling causes, produced by
`python -m airlanelog.uncertainty` (see METHODOLOGY, uncertainty and accuracy). None of them is a validation against
measured fuel, because no measured fuel from operators is available.

| Code | How the value is produced | Flag | Measured effect of the filling (2026-12-18) |
| --- | --- | --- | --- |
| `INFERRED_AIRPORT` | An airport not seen on the ground is taken from the CC0 VRS callsign route table, only if the route is unique for the callsign and the observed track agrees with its great circle and heading (`routeinfer`). | `origin_source` or `dest_source` = `CALLSIGN_ROUTE_TABLE`, `fill_kinds`, `pct_fill_inferred_airport` | Hold-out on 20,541 legs with both airports observed: precision 98.4% (origin observed), 98.8% (destination observed), 97.9% (neither observed). A separate reviewer test with truncated tracks gave 97.7 to 98.9%. The sample favours complete tracks, so precision on the legs that really lack an airport is not known. |
| `PARTIAL_TRACK` | Fuel is computed only for the observed track. The unseen climb or descent stays missing, nothing is extrapolated. | `fuel_track_coverage` = `OBSERVED_SEGMENT_ONLY`, `fill_kinds`, `legs_observed_segment_only`, `fuel_partial_shortfall_pct` | Fuel is too low. Removing the first N km of complete tracks lowers the leg's fuel by a median of 9.8% (25 km), 15.6% (50), 24.6% (100), 32.5% (200), 37.7% (400) and 41.0% (800); removing the last N km by 2.8%, 4.8%, 8.1%, 11.8%, 19.2% and 28.3% (about 600 legs each, test E4). In the real day the missing part has a median of 90 km (start) and 98 km (end), a quarter of the legs miss more than about 350 km. `fuel_partial_shortfall_pct` is this table at the leg's own missing distance. It is shown, not added. |
| `SYNONYM_MODEL` | OpenAP has no model for the type and uses the property, drag or kinematic model of a similar type it chooses itself. | `fuel_model_class` = `SYNONYM`, `fill_kinds`, `pct_fuel_synonym` | Swapping the exact model of a type for a neighbouring type's model (14 of the 22 configured pairs had legs with an exact model, 2,082 legs, test E1) changes a leg's fuel by 14.1% typically (68th percentile of the absolute change; 14.6% narrowbody, 28.0% widebody, 11.3% regional) and by between -29% and +42% in single pairs, because the substitute carries its own mass. A good pair (A332 and A333) differs by 1 to 2%. The real synonyms of OpenAP may be closer or farther than these pairs. |
| `SURROGATE_MODEL` | A substitute type reviewed by the project: the A320, A321 and A319 model with a cited ratio for the A320neo, A321neo and A319neo (`seeds/fuel_models.toml`). | `fuel_model_class` = `SURROGATE` | As for synonyms. |
| `DISTANCE_FALLBACK` | No fuel number. Emissions come from a published DESNZ factor per tonne-km or passenger-km. | `fuel_model_class` = `FALLBACK`, `is_fallback_distance` | Not measured. The factors are national averages. |
| `INTERPOLATED_GAP` | Unobserved stretches longer than 300 s are bridged on a great circle in level flight. | `gap_interpolated_pct`, `fill_kinds`, `pct_fill_interpolated_gap` | Removing a cruise stretch from complete legs and bridging it changes fuel by 0.20% (10% of the leg), 0.56% (20%) and 2.8% (40%), as 68th percentile of the absolute change, 90th percentile 0.8%, 1.9% and 7.4% (1,200 legs, test E3). The test removes only cruise, not climb or descent. |
| `REPAIRED_POINTS` | Up to 5% invalid speed, altitude or rate readings per leg are interpolated from neighbours. | `bad_point_pct`, `fill_kinds` | Not measured separately. |
| `GROUND_SPEED_AS_AIRSPEED` | When the aircraft broadcasts no airspeed, ground speed is used. The model has no wind. | `tas_source` (`GS_RAW` or `MIXED`), `fill_kinds` | The median leg has broadcast airspeed on only 19% of its points (quartiles 2% and 23%), so about 81% of the points use ground speed. Replacing the airspeed by ground speed on the 44 legs with at least half observed airspeed changes fuel by 5.8% (68th percentile, 12.6% at the 90th), a **linear extrapolation (an assumption, not a measurement)** gives about 11% if all points were replaced. That sample is thin: short flights only. |
| `DEFAULT_MASS` | Take-off mass is not known. The payload is assumed: the flight's modelled passenger load factor applied to the payload capacity where one exists (`fuel_load_source` = `RESOLVED_LOAD_FACTOR`, `fuel_load_fraction`), otherwise OpenAP's default of 80% of capacity. No reserve fuel is added, and an empty and a full aircraft give the low and high estimate. | `load_prior_ref` = `OPENAP_DIAGNOSTIC`, `fuel_load_source`, `fill_kinds`, `wtw_low_kg`, `wtw_high_kg` | The low estimate is a median 10.1% below the mid (5th to 95th percentile 2.2% to 18.1%), the high 2.9% above (0.6% to 5.2%). Half of the envelope width has a median of 6.5% (widebody 2.7%, narrowbody 7.4%). A load factor 10 points off the assumed 80% moves fuel by about 1.3% (assumption of the 10 points, derived from the envelope). |
| `UNCONVERGED_OR_CAPPED` | The mass iteration did not settle, or reached the maximum take-off mass. | `mass0_converged`, `is_payload_capped`, `fill_kinds` | 0.38% of fuel estimates. |
| `ASSUMED_SEATS` | The seat count is not a reported figure for the operator and type: the manufacturer's typical seating for the type from the type registry (`seat_basis` = `TYPE_SEAT_PRIOR`, from the first day prepared after 2027-01-01 is merged; runs published before used `OPENAP_MAX`), the T-100 average of a type over all carriers applied to a flight with no US end (`BTS_T100:TYPE_ALL_CARRIERS_NON_US`), or the average of a body class and distance band (`BTS_T100:CLASS_DISTANCE_DEFAULT`). | `seat_basis`, `fill_kinds`, `pct_fill_assumed_seats` | Against T-100 seats per departure the manufacturer's typical seating (8 types that have both) differs by 22.0% (68th percentile of the absolute difference; weighted mean -3.2%, median +5.7%). The former type maximum (from OpenAP, 29 types) was 19.3% too high on average (68th percentile 52.5%). The type average over other carriers differs from one US carrier's own figure by 12.8% (68th percentile), from foreign operators that fly to the US by 14.7%, and the class average from a carrier cell by 14.0%. Cabins of operators that never fly to the US, such as European short-haul airlines, were not measured and may differ more. |
| `DEFAULT_LOAD` | No published load for this operator and route. The passenger load factor or cargo comes from an average by body class and distance band, from a national figure, or from the DESNZ haul average. | `is_default_load`, `load_grain`, `load_source`, `load_ref_period`, `fill_kinds`, `pct_fill_default_load` | Against the finest cells the class average misses the passenger load factor by 7.8 points (68th percentile), the DESNZ short-haul average by 9.0 points. Cargo per departure misses by 78 kg (68th percentile) when the median cell carries 6 kg. |
| `MODELLED_LOAD` | Passenger and cargo numbers are priors from open statistics, never measurements of this flight. | `load_basis` = `PRIOR`, `load_grain`, `load_source`, `load_ref_period`, `load_sample_departures`, `pct_load_assumed`, `intensity_*_modelled` | Month-to-month spread inside a carrier, route and type cell is 6.2 points (68th percentile), a route's other carriers miss by 6.5, a carrier and type without the cell by 8.1 (T-100, October 2025 to September 2026, 20 or more departures per cell). |
| `LOAD_CELL_SKIPPED` | The load figure of this operator and route came from too few flights (under 50 departures) or its passenger load factor was implausibly low (under 30% with under 200 departures behind it), so the next broader average was used. | `load_source` names the skipped cell and the reason, `load_grain` the layer used, `fill_kinds` | The figure falls back to the same carrier and type (or the route, or the class default) and carries that layer's measured error. |
| `FUEL_CALIBRATED` | The fuel model of this aircraft type was compared with the fuel US airlines report per flight hour (BTS Form 41) and found too high or too low. The fuel flow in cruise and descent (not climb, not taxi) is multiplied by the ratio found (cruise-only scaling, `fuel_scale` is the factor), or the model of a reviewed sibling type times a cited ratio is used (the A320 family neos, whole flight). **The ratios come from US airlines' reports (BTS Form 41) and are assumed to hold for other airlines.** | `fe_fuel_scale`, `fill_kinds`, `fuel_models` in the disclosure block and the audit bundle | Unscaled, the A321neo was 20% too low and the 777, 767, 757 and 787-9 18% to 47% too high against the yardstick. The spread between airlines (5% to 14%) is added to the uncertainty of each flight of the type; a short flight is corrected less than a long one because the climb is not scaled. |
| `NOT_COMPARABLE` | The fuel model of this aircraft type could not be validated (one airline only, or no figures) or is the model of another aircraft (a turboprop on a jet model), or more than 80 percent of the distance of a flight between Europe and North America was filled in (`ocean_gap_share_pct`, limit in `seeds/regions.toml`). The flights count in totals with a wider uncertainty, and must be kept out of comparisons and rankings of types. | `fe_fuel_comparable`, `fill_kinds`, `pct_fill_not_comparable` per type | Where a single airline or only freighter airlines allowed a check, the model was 10% to 47% off; the uncertainty is 15% to 50%. |
| `OCEAN_GAP` | On a flight between Europe and North America part of the distance had no positions received (mostly the ocean) and was filled in on a great circle at the speeds before and after it, without wind or the real routing. The share is given per flight (`ocean_gap_share_pct`, 0 when positions came all the way, empty on flights that are not between the two continents). | `ocean_gap_share_pct`, `fill_kinds`, `pct_fill_ocean_gap`, `ocean_gap` in the disclosure block | Median 54% of the distance on 4,217 flights of 18 to 22 December, 95th percentile 79%; within the same type and airports the fuel per kilometre does not depend on the share. The error is 2.8% at 40% removed; beyond, (share/40)^2.3 times that (5.7% at 54%, 13.7% at 80%, `gap_extrapolation_exponent`), which covers a review measurement of longer removals (9.1% at 70% on legs over 800 km, 1.4% at 70% and 4.6% at 80% on legs over 3,300 km). |


## Verification of the emission factors

The primary factor set (ISO 14083 / CORSIA jet kerosene, `seeds/iso14083_corsia.toml`) is verified only through a complete record: who verified it and when,
and for each constant its value, the method and the source with document, edition and page or section. Gold shows nothing for an unverified set. The record is published in
`factor_verification` of every disclosure block and in the audit bundle. On 2026-12-23 the owner verified the set, and the published caveats are:
ISO 14083:2023 was not read (paywalled); the lower heating value of 43.1 MJ per kg rests on GLEC Framework v3.3 (printed page 87) and the owner's check, while other
sources give 42.7 to 44.1 MJ per kg, which moves totals by up to about 2 percent; the ICAO Annex 16 Volume IV text itself was not opened.

## Quality grade and uncertainty band

Each leg carries `fuel_quality_grade` (A to D), `fuel_rel_uncertainty_pct`, `wtw_low_kg` and `wtw_high_kg`.

- **Grade.** A: nothing beyond the assumed mass and load was filled in. B: a similar model, a bridged gap of up to 20% or repaired readings.
  C: part of the flight was not seen (inferred airport), or more than 20% bridged. D: a distance factor, or a mass estimate that did not settle.
  Ground speed as airspeed is flagged on almost every leg and does not set the grade. The grade names what was filled in. It is not an accuracy.
- **Envelope.** `wtw_low_kg` and `wtw_high_kg` scale the leg's emissions by the fuel of an empty and a full aircraft. They bound the unknown payload and are not a confidence interval.
- **Relative uncertainty.** The root of the sum of squares of four components: the load factor (10 points, an assumption), a similar model
  (14.1%, 14.6%, 28.0% or 11.3% by body class), ground speed (11% for ground speed only, 9% for mixed legs, both extrapolated from 44 legs) and bridged gaps (0.20%, 0.56% or 2.8% at 10, 20 or 40%).
  **The independence of the components is an assumption.** It does not contain the error of the OpenAP model itself,
  which has not been checked against measured fuel, nor the shortfall of a partial track.
- **Aggregates.** Envelope sums use full legs only and add linearly, because the same assumed load applies to all legs of a type (a shared error). The
  relative uncertainty is not aggregated, and grade shares are given instead. Never treat the leg bands as independent errors that shrink with the number of legs.

## When a flight has no per-passenger or per-tonne figure

The per-flight intensity divides fuel by passengers or tonnes times a distance. Total fuel contains a fixed share for take-off, landing and taxi, so when the distance is
close to zero the ratio explodes (values of millions of grams per tonne-km were seen on 18 December). A flight therefore shows no intensity, and `intensity_null_reason` says why,
when it has no transport distance (rules and numbers in `seeds/intensity.toml`, also in the `intensity_rules` of each file's disclosure block):

| Reason | Rule |
| --- | --- |
| `SAME_AIRPORT` | origin and destination are the same airport (training and pattern flights, air returns, a flight split by a gap, a flickering ground flag) |
| `BELOW_MIN_DISTANCE` | first to last airborne position under 50 km |
| `NOT_POINT_TO_POINT` | the track is more than twice the straight line (holds, air returns, circuits ending at a nearby airport) |
| `OBSERVED_SEGMENT_ONLY` | an airport of the flight was not observed, so only the observed part has a distance |

For the first three the transport work (tonne-km, passenger-km) is also empty, so no route or operator total divides by such a flight. For `OBSERVED_SEGMENT_ONLY` the work is kept,
since the route aggregates already keep partial flights apart from fully observed ones. **The fuel and the kilograms of CO2e of these flights stay in every kilogram total**: they are real fuel
(or, for a flicker of seconds, a few kilograms of modelled taxi fuel). Gate 8 (`INTENSITY_BAND`) counts only flights that have an intensity: outside 250 to 2,500 g per tonne-km is a warning.

**Flights withheld for an implausible intensity.** A flight whose per-tonne-km intensity is above 25,000 g or whose per-passenger-km intensity is above 2,500 g (the plausibility limits of `seeds/intensity.toml`, unchanged)
has a wrong fuel estimate, load or distance, and nobody can say which. It is **withheld whole**: no row of it is in any Gold view, static file or total (not its kilograms either, because a total that contains a flight whose
intensity is left out would not match the intensities beside it). In Silver every row of the flight carries `withheld_reason = INTENSITY_OVER_LIMIT`, so it can be audited. The disclosure block of every static file has
`withheld` (`legs_considered`, `legs_withheld`, per region), the audit bundle has the same under `withheld`, and the intensity text says so. These flights are not an `intensity_null_reason`: they are absent, not shown without an intensity.
The day is **not published** (gate 8 BLOCKING) when the withheld flights are more than 1 in 1,000 (0.1 percent, `max_withheld_share_pct`) of the flights that would otherwise be published, counted overall and in each open region
separately (the flights in a closed region are not published and not counted), so a small region cannot hide a cluster; a single region counts only with at least 3 withheld flights (`min_withheld_legs_region`), so one or two flights in a small region do not stop a day. Exactly 1 in 1,000 passes. The Gold check (`verify_gold`) refuses to export a view that shows an intensity above a limit,
an intensity without `intensity_null_reason`, or any flight that was withheld.
Flickers of the ground flag no longer create same-airport legs, see [METHODOLOGY](METHODOLOGY.md#leg-boundaries-and-ground-flag-flicker). A same-airport leg that remains is a flight (training, air return, diversion back) and carries the quality flag `SAME_AIRPORT` in Silver.

## Rebuilding and the raw data

The filtered copy of the flight data (Bronze) is a working input and is deleted after the runs that read it are verified. The adsb.lol archive is the
raw record, and what AirLaneLog keeps of it is a fingerprint manifest. A published figure can therefore be recalculated only while adsb.lol still serves the
same archive. If adsb.lol removes or changes it, that day cannot be rebuilt. The published Gold, its release record and its audit bundle remain.

## Where a passenger or cargo number comes from

Passenger load factor, seats per departure and cargo are resolved per leg in this order. The first layer with data wins and layers are never mixed
for one measure. Each leg and each Gold record carries the layer (`load_grain`, `cargo_grain` in Silver), the source, the reference period and the number of departures behind it.

| Layer | Source | Grain | Reference period | Disclosure |
| --- | --- | --- | --- | --- |
| 0 | A reviewed or observed prior supplied by the owner | type | as stated | `MODELLED_LOAD` (or observed) |
| 1 | BTS T-100 | operator, airport pair (both directions) and type | October 2025 to September 2026 | `MODELLED_LOAD` |
| 3 | Eurostat avia_par | airport pair, all carriers | calendar 2024 | `MODELLED_LOAD` |
| 4 | BTS T-100 | operator and type | October 2025 to September 2026 | `MODELLED_LOAD` |
| 5 | Statistics Canada | Canada domestic, national | October 2025 to September 2026 | `MODELLED_LOAD` |
| 6 | BTS T-100 (pooled, all carriers) | type for seats and freighter payload, body class and distance band otherwise | October 2025 to September 2026 | `DEFAULT_LOAD` |
| 7 | DESNZ Table 36 | domestic, short-haul, long-haul | CAA statistics 2023 | `DEFAULT_LOAD` |

Japan MLIT domestic routes are not included yet (the file could not be fetched), nor Brazil ANAC, Colombia Aerocivil or UK CAA (see DATA_SOURCES).
Seats come from T-100 where a layer has them and otherwise from the T-100 body-class and distance average (`ASSUMED_SEATS`; runs before 2027-01 used an OpenAP type maximum first). Gate 3 passes when every leg has a prior at some layer.
A US type average used for a flight with no US end is an assumed seat count (`ASSUMED_SEATS`, `BTS_T100:TYPE_ALL_CARRIERS_NON_US`), because cabin layouts differ between regions.
A Gold record from layer 6 or 7 is a default load, and the site must say so next to every per-passenger and per-tonne-kilometre figure.

**Load cells set aside (`LOAD_CELL_SKIPPED`).** A load cell of layer 1, 3 or 4 (never the reviewed priors, the national average, the class defaults or the DESNZ average, so a flight always ends on a figure)
is not used when it is **thin** (fewer than 50 departures, for the passenger load factor, belly cargo and freighter payload; seats are physical and are not set aside) or, for the passenger load factor, **implausibly low**
(under 30% with fewer than 200 departures behind it). The next layer applies, and `load_source` on the flight reads, for example,
`BTS_T100_SEGMENT [narrower cell skipped: PAX_LF CARRIER_ROUTE_TYPE THIN (22 departures, 0.058)]`. The numbers are in `seeds/load_sources.toml`, `[cell_rule]`, and are repeated in the disclosure block (`load_cell_rule`: the thresholds,
the number of published flights affected and the count by reason) and in the audit bundle. A low load factor from a cell with 200 or more departures is kept: it is real service, such as essential air service or a positioning programme,
and averaging it away would hide it. This rule does not remove those flights: only a different, broader, average takes the place of the cell.
`intensity_pkm_rel_uncertainty_pct` and `intensity_tkm_rel_uncertainty_pct` add the load layer's measured error to the fuel band (independence assumed).

## Route windows

A route cell combines several published days (`airlanelog route-window`). It is shown only with at least 10 flights on 3 days by 2 different aircraft; smaller cells are suppressed and counted. Each day comes from one approved run, and a window is refused when its runs were built with different methods. Totals use every flight of the cell; medians and spreads use only flights that are comparable (`NOT_COMPARABLE` types and flights are left out) and fully observed (partial flights are left out), and are empty when those flights alone do not meet the rule.
Every cell carries the share of each fill kind, the share of partial and not comparable flights, and the median method band, which does not shrink with the number of flights. Per-passenger and per-tonne figures are modelled from load priors. Airline codes are the ICAO designators of the callsign prefix, not necessarily the airline that sold the seat. Counts of distinct aircraft never list the aircraft.

