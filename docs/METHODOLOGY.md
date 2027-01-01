# AirLaneLog — Emissions & Physics Methodology

Proposed methodology. Source values, versions and interpretations remain unverified unless this document says otherwise (the ISO 14083 / CORSIA constants are owner-verified, see "Factor sets"). Target alignment with **GLEC Framework v3.3** (October 2026) and **DIN EN ISO 14083:2024-06**, using **UK DESNZ / DEFRA 2026 v1.2** strictly in an isolated comparison/fallback table.

---

## 1. Movement Reconstruction & Signal Cleaning (`adsb.lol`)

- **Source:** `adsblol/globe_history_2026` (stream only, never store raw days, split tar: `.tar.aa`, `.tar.ab` — read `PREFERRED_RELEASES.txt`, verify byte size vs trailing 14-day median, stream via `tarfile(..., mode='r|*')`). Skip `heatmap/`.
- **Mixed-type `alt_baro` safety:** Explicitly cast `alt_baro_raw: String` -> `is_on_ground = (alt_baro_raw == "ground")`, `alt_baro_ft = cast(Float64, strict=False)`.
- **Deduplication & resampling:** Prefer `adsb > mlat > tisb`; drop kinematic speed jumps (`> 700 kts` implied between adjacent pings); resample `CLB`/`DES` (`|vs| > 250 fpm`) to **5 s** and `CRZ` to **30 s**.
- **Airspeed (`TAS`) priority:**
  1. Observed Mode-S EHS `tas` / `mach` / `oat` (`MODE_S_TAS` / `MODE_S_MACH`).
  2. Optional ERA5 hourly `u`/`v` wind correction on priority routes (`GS_ERA5_WIND`):
     - `u_kts = 1.943844 * u_mps`, `v_kts = 1.943844 * v_mps`
     - `v_gx = gs * sin(trk)`, `v_gy = gs * cos(trk)`
     - `tas_kts = sqrt((v_gx - u_kts)^2 + (v_gy - v_kts)^2)`
  3. Raw `gs` fallback (`GS_RAW`).
- **Midnight stitching:** Union `[D-1, D, D+1]`; split on ground/airport proximity (`< 1,000 ft` within `15 km` for `> 10 min`) or discontinuous flight evidence across gaps (rules below); keep only legs where `dep_ts_utc` falls on day `D`.

---

After stitching, classify flight purpose and exclude non-commercial legs
from Gold. Resolve re-stitches in Silver only. Use independent `leg_key`
surrogates for lineage and restatements and stable `aircraft_sk` surrogates
for aircraft totals. Keep identifiers, natural keys and their hashes out
of Gold and audit exports. Public tracker linkage remains possible.

## 2. Fuel Burn Estimation (`OpenAP 2.6.2` + Fallbacks)

- **Primary (Trajectory-based):** Flat batch-vectorized NumPy solver grouped by `openap_typecode` using `np.add.reduceat` and cached `FuelFlow` models (`@lru_cache`). Check model support in M4 after commercial admission. Model availability cannot admit an aircraft.
- **Distance-aware fixed-point `mass0` solver (replaces unrealistic fixed MTOW fractions):**
  - `base_mass = oew + est_payload_kg + reserve_fuel_kg` (run separately for `low` / `mid` / `high` payload priors from `dim_load_prior`).
  - Seed `mass0 = clip(base_mass + 0.25 * max(0, mtow - base_mass), oew, mtow)`.
  - Iterate up to 3 passes (`tol_kg = 25.0`): compute `ff_a`, derive leg-local exclusive prefix burn with **half-step midpoint lag**, recompute `ff_b` at `mass_mid`, integrate `trip_fuel_airborne_kg`, update `target_mass0 = base_mass + new_trip_fuel`, flag `is_payload_capped = (target_mass0 > mtow)` and `mass0_converged`.
- **Gap handling:** Use integration steps of at most 120 seconds. For continuous airborne gaps `dt_s > 300`, insert synthetic great-circle cruise waypoints at interpolated FL/TAS with `vs = 0` and record `gap_interpolated_pct`.
- **Taxi / LTO separation:** Track `taxi_lto_fuel_kg` separately from `trip_fuel_airborne_kg` (observed surface duration capped realistically or ICAO default LTO taxi times with OpenAP idle thrust).
- **Fallbacks (when OpenAP unsupported or track missing):**
  1. Calibrated OD x typecode median surrogate cache (P10/P50/P90).
  2. **DESNZ 2026 v1.2** distance-based fallback (`fact_leg_emissions_defra_cmp` only — **do NOT add ICAO detour uplift**, already baked in).

---

## 3. Jet Kerosene Fuel-to-Emissions Factors

Consult GLEC v3.3 as a methodology reference only. Verify ISO 14083 and
CORSIA constants against official publications and DESNZ comparison rows
against the revised workbook. Record units, provenance and gas boundaries.
Keep `is_disaggregation_verified = FALSE` until the verification is recorded
(see the factor sets below).
Apply the analytical 1.7 multiplier only to verified combustion CO2.
GLEC v3.3 gives no RF multiplier (pages 35 to 36), so the 1.7 is a project
choice with no GLEC source, never labelled as GLEC.
Leave CH4, N2O and WTT unchanged and keep normative results separate.
The revised DESNZ workbook supplies aggregate CO2e and separate gas
contributions in CO2e units. Use only its fuel combustion CO2 cell for RF.
Freight TKM fallbacks use the published no-RF totals without a second
gas sum, RF multiplier or detour uplift.

## 4. Payload & Cabin Allocation Formulas

Every leg is flagged with its **ISO 14083 Clause 7.2 option** (`A` primary carrier fuel, `B` OpenAP trajectory model, `C` default/fallback, `D` operator-supplied intensity). Marginal "free ride" belly accounting is rejected. **Exclude ULD/pallet tare weight** from `M_cargo+mail`.

### Option A — Equal-Mass (`IATA RP 1726 / RP 1678`, GLEC v3)
- `M_total = (N_pax * 100) + M_cargo+mail`
- `s_belly = M_cargo+mail / M_total`, `s_pax = 1 - s_belly`

### Option B — Furnishings correction

Cite only the published ICAO ICEC methodology (candidate version 13.1,
pending verification). Never call the ICEC API or use its outputs.

- `M_total = (N_pax * 100) + (N_seats_installed * 50) + M_cargo+mail`
- `s_belly = M_cargo+mail / M_total`
- Store `seats_installed` separately from `pax_carried`. Distribute `s_pax` across cabins via `dim_cabin_class_multiplier`.

### Option C — Dedicated Freighter (`IATA RP 1678`)
- `100%` of emissions belong to `M_cargo+mail`: `EF_leg (kg CO2e/kg) = (fuel_kg * EF_fuel) / M_cargo+mail`.

---

## 5. Validation

Compare like-for-like coverage, years and emission boundaries using the
[validation benchmarks](DATA_SOURCES.md#validation-benchmarks). Cite GLEC
methodology without reproducing its tables.

## M4 implementation choices and limits

### Time and geometry

Use UTC buckets and the first observed point in each, retaining both sides
of phase transitions. Ground uses 5 s. Preserve sparse gaps rather than
manufacturing a regular observation series. Reject jumps against the last
accepted point. Interpolate missing TAS only between valid observations
within 120 s in the same airborne block. ERA5 is optional and absent.

Split a sustained stop at its time midpoint. Ground evidence alone suffices.
Otherwise require altitude below 1,000 ft above the nearest airport and a
spherical distance at most 15 km. Use that same inclusive radius to snap
each endpoint, breaking ties by ICAO. An unknown endpoint keeps -1.
Aircraft or type changes end a segment. For gaps longer than 45 minutes,
test flight continuity directly. Both observations must be airborne, at
least 1,000 ft barometric altitude and outside the stop condition. Reject
conflicting observed callsigns. A missing callsign across a UTC boundary
is inconclusive. Since Bronze can forward-fill a stale callsign, compare
the preceding value both with the resumed value and with the last
nonempty value in the first five minutes after coverage returns.
Use great-circle displacement divided by elapsed time.
For the turboprops in `tracks.TURBOPROPS`, accept 100–750 km/h for up to
8 hours. For jets, accept 150–1,150 km/h for up to 18 hours. These broad
diagnostic limits allow long oceanic sectors and reject near-stationary
returns. They are provisional, especially for strong winds and detours.
Retain both sides of long gaps for this check instead of discarding the
first new observation as a spike. No caller-supplied oceanic mask is needed.
If several individually credible bridges produce a chain longer than the
same duration envelope measured from first to last airborne observation,
undo the long bridge with the lowest implied speed and check each side
again. Flag the split as `CHAIN_DURATION`. Never split an uninterrupted
sequence on this test. Extremely long services may still be fragmented.

Record each separation above 300 s within a leg in `gap_durations_s`,
`gap_count` and the `GAP_BRIDGED` flag. `max_gap_s` is the maximum sample
interval. `split_reason` explains the start of the segment. Airport dwell
uses barometric altitude minus field elevation without QNH correction.
Do not extrapolate climb or descent to an airport. Endpoint inference
and reporting scope await owner decisions. The global 15% gate stands.

A single day cannot prove truncation. Mark an open edge when the airborne segment lacks a ground endpoint and starts or
ends within 45 minutes of the missing partition.

Require two airborne observations. Departure and arrival are the first
and last such timestamps. Track distance sums airborne arcs and GCD uses
their endpoints on a 6,371 km sphere. Purpose is provisional. Use cargo
type evidence, supplemented by operator evidence for convertible types.
Other candidates default to passenger service. This does not verify ferry,
diversion, charter or individual payload status. Review before M5 allocation.

### Fuel and allocation

Use OpenAP 2.6.2 with built-in synonyms enabled. EXACT means that
properties, drag and kinematics each use the requested type. SYNONYM means
at least one is substituted by OpenAP. These matches say nothing about
the accuracy of a proxy, particularly when engine classes differ. Only
after built-in resolution fails may a reviewed SURROGATE mapping be tried.
Otherwise the mode is UNSUPPORTED.

Measure `bad_point_pct` over resampled airborne pings before short-hole
repair. Count a point once if altitude or TAS is nonfinite, TAS is
nonpositive or rate is nonfinite after the missing-rate default of zero.
The denominator includes the invalid pings. At most 5% may be repaired.
Linearly interpolate each affected channel by time within that leg and
hold the closest usable sample at an open edge. Never change coordinates
or timestamps. Above 5%, use INCOMPLETE_TRACK. `gap_interpolated_pct`
measures elapsed time covered by long bridges or touching repaired pings,
counting each interval once.

Subdivide airborne intervals into equal steps of at most 120 s, interpolating midpoint TAS and altitude. For gaps above
300 s generate great-circle midpoints, assume level flight, and record
the percentage of elapsed airborne time bridged. Coordinates are transient.
The flow model uses flight conditions only. Surface fuel uses observed
ground-to-ground seconds capped at 120 s per interval and 1,200 s per leg,
times the model's idle flow and engine count. These caps are provisional.
Absent surface time contributes zero observed seconds. Airborne climb and
approach remain in trip burn. Scenario totals include taxi once.

Use reviewed type-level low/mid/high payload masses and reserve from
`silver_star.dim_load_prior` when supplied. Without them the diagnostic
envelope uses OpenAP 2.6.2 mass.from_range's payload capacity floored at
zero, its default 0.8 load fraction and 0/1 bounds, with zero added reserve.
It is unsuitable for reporting. No passengers or cargo counts are inferred.
Convergence and cap flags describe the middle scenario.

A calibrated `silver_star.fuel_surrogate` supplies OD/type trip quantiles
and separate taxi fuel for fallbacks. Without calibration, `DISTANCE`
reserves the leg for M5 DESNZ comparison with NULL fuel quantities.
Incomplete inputs and nonfinite model outputs also take this path.
No emissions are computed here. Future `pax_kg`, `belly_kg`, `total_kg`
all measure WTW kg CO2e excluding RF. They represent the passenger share,
cargo share and combined amount under the same allocation rule.


## M5 implementation choices and limits

**Factor sets.** The primary set is ISO 14083/CORSIA jet kerosene constants
(`seeds/iso14083_corsia.toml`): lower heating value, the CORSIA combustion
CO2 factor and the CORSIA baseline life cycle value. Upstream kg per kg is
derived, not typed. The set covers CO2 only and carries no radiative-forcing basis
(`rfi_co2_basis = UNAVAILABLE`), so its RF columns stay empty. It is **not** GLEC-verified. GLEC rows load only through
`verify_glec_source`, stay unverified until the owner checks them against the PDF, and never replace the primary set silently. DESNZ is a separate comparator.

**Verification of the primary set (owner, 2026-12-23).** The seed holds a structured record (`[verification]` in
`seeds/iso14083_corsia.toml`): who and when, and for each of the three constants the value as checked, the method, the
sources (document, edition, page or section) and the caveats. `iso14083.load_row` sets `is_disaggregation_verified` only when the
record is complete and every checked value equals the value in use; a missing or partial record, or a changed constant, leaves the
set unverified and Gold stays empty (`gold.v_publishable` requires a verified primary factor). The record is copied into the audit bundle
(`inputs.factor_verification`) and into the disclosure block of every published file (`factor_verification`). What was checked:
the combustion CO2 of 3.16 kg per kg fuel against ICAO CORSIA leaflets 9 and 3 and UK SI 2021/534 article 28(5)(a); the baseline life
cycle value of 89 g CO2e per MJ against ICAO document 07 (7th edition, November 2025, pages 3 and 34) and the ICAO life cycle assessment
supporting document (version 9, section 1.4.5); the lower heating value of 43.1 MJ per kg by the owner against the owner's copy of GLEC Framework v3.3,
printed page 87, the jet kerosene row. Caveats, as published: ISO 14083:2023 itself was not read (paywalled); no ICAO document gives a fossil
jet heating value and other sources give 42.7 to 44.1 MJ per kg (IPCC 2006 44.1, DESNZ 2026 43.905, ICAO's own split implies 42.7), which moves
well-to-wake emissions by -0.9 to +2.3 percent and the upstream part by -5 to +13 percent, up to about 2 percent on totals; the text of
ICAO Annex 16 Volume IV, which the ICAO sources repeat, was not opened; the upstream part is the remainder after the combustion CO2 and differs by
about 6 percent from ICAO's split of the 89 without changing the total. GLEC values are cited by page only and are not copied into the repository.

**Scenario.** Allocation uses the `mid` fuel scenario (trip plus taxi). Low
and high stay in the fuel fact. This keeps one comparison row per leg and
prevents a leg from being counted three times in Gold.

**Allocation.** `total_kg` is the leg's WTW no-RF amount. `belly_kg =
total_kg x cargo / mass`, `pax_kg = total_kg - belly_kg`, so they balance
exactly. Equal mass counts 100 kg per passenger and the cargo. The ICAO
rule adds 50 kg for each installed seat to the denominator and gives it to
the passenger side. Dedicated freighters put 100% on cargo. Seats come from
the type registry prior. Passengers are `round(load factor x seats)`. Cargo
and load factor come from `dim_allocation_load_prior`, which holds reviewed
priors with a source, or observed values. No prior means `load_basis =
MISSING`, NULL splits and NULL intensities, never zero, and gate 3 blocks the
run. Freight activity uses the great-circle distance without a detour
uplift or distance adjustment factor (GLEC pages 21 to 22 and 94 are not
applied). Intensities are labelled modelled in Gold.

**RF.** Only rows whose factor is verified and carries a combustion CO2
mass receive with-RF columns, by `ttw_with_rf = ttw_no_rf + 0.7 x ttw_co2`.
WTT and CH4/N2O are unchanged. Non-RF columns are never overwritten.

**Distance fallback.** Where no fuel number exists (`DISTANCE`), only
dedicated freighters with a cargo prior get a DESNZ tonne.km row, for the
domestic and non-UK bands. Those rows use the published total as is, are
non-normative, are stored beside the comparison and never reach Gold's
primary views. UK short-haul and long-haul bands lack a verified
boundary, and DESNZ passenger factors are not loaded, so those legs get no
emissions row and are counted as missing in `gold.mart_run_coverage`.

**Fuel class.** `EXACT`, `SYNONYM` and `SURROGATE` describe the OpenAP
match. Calibrated medians and distance rows are `FALLBACK`.


## Route inference (M5b)

The owner decided to use the CC0 VRS callsign route table for missing airports. It
is a hash-pinned offline reference ([source register](DATA_SOURCES.md#vrs-standing-data-callsign-routes))
and it only ever produces **inferred** endpoints.

**Columns.** `origin_icao` and `origin_airport_sk` always mean the observed snap and are
never overwritten. An inferred airport is stored in `origin_icao_inferred` and
`origin_airport_inferred_sk` (and the same for the destination). `origin_source` and
`dest_source` say `OBSERVED_SNAP` or `CALLSIGN_ROUTE_TABLE`. Silver keeps the match
evidence as JSON (route, segment, rule, cross-track distances, bearing difference, along-track
positions). The table digest is on every inferred leg and in the run manifest
(`route_table_sha256`). Callsigns are not stored.

**Acceptance.** A route must be the only sequence for its callsign (callsigns with two
different sequences are dropped). The mode follows what is observed:

- `ORIGIN_OBSERVED` or `DEST_OBSERVED`: the observed airport must appear in the route and
  pins the segment. An airport that occurs twice in a sequence is rejected as ambiguous.
- `NEITHER_OBSERVED`: every segment of a multi-stop sequence is tested and the leg is
  accepted only if exactly one segment fits (`MULTI_STOP_AMBIGUOUS` otherwise).
- In every mode the first and last airborne positions must lie within a cross-track
  distance of the segment's great circle, inside the segment (50 km margin), and the
  displacement bearing must match the route bearing. Legs with under 100 km displacement
  have no usable heading and are rejected.

**Measured precision.** Hold out the airports of legs where both ends are observed, infer
them and compare, on the 2026-12-18 window (21,890 such legs, 20,541 with a table route).
Callsign alone gives the exact observed pair on 16,432 (80.0%, against 48% on the earlier
sample, which had many fragmented legs). With the geometry checks, over a grid of
cross-track 25 to 500 km and bearing 10 to 60 degrees, precision stayed between 95% and 99%
while coverage rose from 78% to 84% (reproduce the grid with `python -m airlanelog.routeinfer calibrate --data-dir <data dir with the Bronze of the day and its neighbours> --day 2026-12-18 --routes <routes.csv.gz>`: it rebuilds the day in a scratch workspace, because callsigns are not stored in Silver, runs `routeinfer.calibrate` and deletes the workspace). The chosen settings are in `seeds/route_inference.toml`:
cross-track 50 km and 30 degrees for one observed end (precision 98.4% origin, 98.8%
destination), 25 km and 30 degrees for neither end (97.9%). The sample favours complete
tracks. Legs whose airport is missing start or end mid-flight, so the precision there may be
lower and is unmeasured. The measurement is rerun and stored in
`control.route_inference_eval` on every build.

**Fuel and Gold flags.** An inferred endpoint creates no fuel. The estimate covers the observed
airborne track only, and the unseen climb or descent **stays missing**, with no extrapolation and no
flagged fallback number. Every leg-level Gold view (`v_agent_iata_current`, `v_agent_icao_cmp`,
`mart_leg_emissions_current`, `mart_iso14083_disclosure`, `mart_defra_reconciliation`,
`mart_audit_lineage_export` and `mart_leg_flags_current`) carries `origin_source`, `dest_source`
(`OBSERVED_SNAP`, `CALLSIGN_ROUTE_TABLE` or `NONE`) and `fuel_track_coverage`. `FULL_LEG` means both
ends are observed snaps. Anything else, inferred or missing, is `OBSERVED_SEGMENT_ONLY`, and its
total understates the leg. The airport keys in these views are the effective airport (observed,
else inferred); the source columns say which. The daily operator, route and type aggregates never
add the two kinds together: `wtw_full_leg_kg` sums full legs, `wtw_observed_segment_only_kg` sums the
rest, and `legs_observed_segment_only` counts them. Intensities (`mart_route_intensity_monthly` and the
type mart) use full legs only. DESNZ distance fallbacks use observed endpoints only.

**Region assignment.** The region of a leg is not taken from its airports. Each end is labelled by
the continent of the nearest medium or large OurAirports facility to the first or last observed
position (`regions.classify`), then mapped through `seeds/regions.toml`. A leg truncated by the edge of
coverage is therefore labelled by where coverage stopped, so a long-haul leg that is only seen inside
Europe counts as a European leg. This cannot open a region by itself, because such a leg still counts as
unknown unless an airport is observed or inferred, but it does count in the denominator.

**Gate 2 per region.** The 15% threshold is unchanged and judged per region. `control.gate2_by_region`
reports three shares: observed only, observed plus inferred, and observed plus inferred without the
`NEITHER_OBSERVED` mode (airport from route and geometry alone, with no observed end), plus the number
of legs that rest on that mode. The seed names the judged basis (`gate_basis`) and whether the neither
mode counts toward it (`neither_counts_toward_gate`). The run-level gate 2 measures the legs of open
regions, or all legs if none is open, so it blocks only when no region passes. Results are stored per
run in `silver_star.fact_region_gate` and Gold publishes only legs of regions that passed.


## Uncertainty and accuracy of the fuel estimate (M7b)

Everything below is measured on one day (2026-12-18, 39,821 legs, 32,971 with an OpenAP estimate) by `python -m airlanelog.uncertainty`,
or is a labelled assumption. The per-kind table is in [DISCLOSURES](DISCLOSURES.md). **There is no measured fuel of single flights, so the method has not been validated flight by flight. Since R0b (below) it has been compared, type by type,
with the fuel that US airlines report per flight hour; against it the models of the 737 and A320 families are within 8%, and a dozen types were found 10% to 47% off.**

### Sources of error in the method as implemented

| Source | What the code does | Evidence |
| --- | --- | --- |
| The fuel model | OpenAP 2.6.2 fuel flow from thrust (drag polar and kinematics), coefficients from the ICAO engine emissions databank at four power points. | The authors validated the model on flight-recorder data of one aircraft (a TU Delft Cessna Citation II) and against BADA with an A320 (Sun, Hoekstra and Ellerbroek, Aerospace 2020, 7(8), 104, sections 7.2 and 7.3). The text says only that OpenAP is "slightly better than BADA" and gives no percentage in the readable text (the error distributions are in an image). No published error for airliners is known to us. A third-party tutorial shows single-flight differences of 5 to 20% (traffic library tutorial, not verified here). |
| Exact or synonym model | A type without an exact model uses the model OpenAP assigns, with the substitute's mass. | Measured (E1): a neighbouring type's model changes fuel by 14.1% typically, -29% to +42% in single pairs (14 of 22 configured pairs had exact-model legs; the regional figure rests on one pair). |
| Unknown take-off mass | Low, mid and high scenarios use payloads of 0, 80 and 100% of capacity, zero reserve fuel, no passenger or cargo data. | Measured (E0): low -10.1% and high +2.9% median against mid; envelope half width 6.5%. Reserve fuel is not modelled, so the mass is too low. The size of that effect is not measured. |
| No wind | Zero wind and ISA are assumed (OpenAP paper, sections 4 and 5.1). The airspeed is the broadcast TAS, or Mach with temperature, or else ground speed. | Median 19% of a leg's points have a broadcast airspeed. Measured (E2, 44 legs): ground speed in place of airspeed changes fuel by 5.8% typically on legs with half observed points. The 11% for ground speed everywhere is a linear extrapolation of that figure. |
| Interpolated gaps | Gaps over 300 s are bridged on a great circle in level flight. | Measured (E3): 0.20% at 10% of the leg, 0.56% at 20%, 2.8% at 40% (deterministic sample, identical on repeated runs), cruise only. |
| Missing taxi, climb or descent | Taxi is the observed ground time (capped at 120 s per interval and 1,200 s per leg) times the idle flow. A leg with an inferred airport has no fuel for the unseen part. | Measured (E4): missing climb costs a median 9.8% (25 km) to 41.0% (800 km), missing descent 2.8% to 28.3%. The cap on taxi time is not measured. |
| Engine variant | One engine type per OpenAP aircraft. | Not measured. |
| Capped or unconverged iteration | The mass iteration is flagged when it does not converge or hits the maximum mass. | 0.38% of estimates (gate 7). |
| Altitude and speed readings | Barometric altitude is not corrected for pressure, readings are resampled and repaired up to 5% of points. | Not measured separately. |

### Per-leg band and aggregation

The band and grade are defined in [DISCLOSURES](DISCLOSURES.md#quality-grade-and-uncertainty-band) and parameterised by
`seeds/fuel_uncertainty.toml`. Envelope sums over legs are linear because the load assumption is shared. The relative uncertainty
is not aggregated. If components were independent across legs, the relative error of a total would shrink with the square root of the
number of legs. The shared parts (model, mass assumption, wind) do not shrink, so no such reduction is claimed.

### Accuracy against independent references

| Reference | Result |
| --- | --- |
| DESNZ 2026 factors against the primary ISO 14083/CORSIA constants | Median difference 0.111% (gate 6). This compares two emission factors per kg of fuel. It says nothing about fuel burn. |
| EEA/EMEP LTO calculator workbook (EEA download, 2023) | Opened to check its terms: every sheet carries "©EUROCONTROL 2023. All rights reserved" and says the data must not be used "for comparative analysis of fuel efficiency or emissions across different aircraft models". Not used for comparison, and the copy was deleted. |
| EUROCONTROL SET, ICAO ICEC | Excluded by licence (see DATA_SOURCES). |
| EEA/EMEP master emissions calculator (aviation annex) | The EEA page offers only the LTO workbook above. The master calculator was not available to us. |
| US DOT BTS Form 41 Schedule P-12(a) | Reports gallons per carrier and type of service, not per aircraft type or flight. Not used. **Schedules P-5.1 and P-5.2 do report fuel issued and airborne hours per carrier and aircraft type, and are the yardstick of R0b (next section).** |
| Manufacturer and airline public figures | None was verified in this task. Not used. |
| Other fuel models | Chevrot and Basora (JOAS, "Uncertainty Assessment of Fuel Consumption Based on Open Data") run a Monte Carlo on OpenAP inputs and quote another method (FEAT) within 5% of reported total fuel for scheduled movements. Only part of the paper was readable to us, so none of its numbers is used here. |

**What could not be validated:** the absolute fuel burn of any flight, the effect of wind, the payload assumption and the engine variant. A real validation of single
flights needs fuel burn reported by an operator for known flights. The type-level comparison of the next section is a check of the fleet average per airborne hour only.


### Fuel model against published fuel statistics (R0b, 2026-12-24)

**The finding that started it.** On the same routes over the five published days (18 to 22 December) the A320neo burned 43% less fuel than the A320 and the A321neo 40% less than the A321, where the airlines report 14% to 18%.
The 737 MAX against the 737NG (17.5%) was close to what manufacturers advertise. All four neos ran on OpenAP 2.6.2 models resolved by a synonym.

**Yardstick.** US DOT, Bureau of Transportation Statistics, Form 41 Schedules P-5.2 (large certificated carriers, TranStats table FMK) and P-5.1 (large and medium regional carriers, table FMJ), fields
`AIR_FUELS_ISSUED` (Z9210, "Aircraft Fuel Issued in gallons (000)", fuel issued during the period for revenue and non-revenue flights) and `TOTAL_AIR_HOURS` (Z6500, "Total Aircraft Airborne Hours (000)", from leaving the ground to touching it),
per carrier and aircraft type, 2025 quarter 4 to 2026 quarter 3, downloaded 2026-12-24 (US government work). Fuel per airborne hour of a type is `gallons x 6.7 lb x 0.4536 / hours` (the density only
scales every type alike and cancels below). Per carrier and type the model's fuel (mid, with taxi) per airborne hour on 18 to 22 December was set against it, for the US carriers in the five days (66 carrier-type pairs with 40 or more hours in the model sample and 3,000 or more reported hours).
**What the yardstick is not:** fuel issued also contains ground fuel, positioning, training and ferry flights and tankering, so it exceeds fuel burned in flight, and the airlines' stage lengths and loads are their own. That share is common to all types, and each
type's factor is therefore taken **relative to the same carrier's reference types** (A319, A320, A321, 737-700, -800 and -900, whose OpenAP models have their own fitted fuel-flow curve): the reference types' model against the yardstick is 0.90 to 1.11 per carrier (median 1.07,
the reference ratio), and a type's factor is its own ratio divided by its carrier's reference ratio, hours-weighted over the carriers; leave-one-carrier-out changes are reported. F9 files its A320 family lines inconsistently (A320neo 4,667 kg/h, A321ceo 1,507 kg/h, its
fleet 2,654 kg/h against 1,940 kg/h modelled) and the Alaska A330 line (1,518 kg/h, a quarter of Delta's figure, probably a part-period filing) is implausible, so these lines are not used per type.

**Cause of the neo gap (A321neo against A321, production solver, one standard flight, load as in the pipeline; ratio of fuel, the airlines report 0.82 to 0.86).**

| What was swapped in the A21N model | A21N / A321 at 1,000 km | at 2,000 km |
| --- | ---: | ---: |
| As the pipeline ran it (OpenAP's own A21N: generic fuel-flow curve times the engine's take-off fuel flow, A20N drag polar) | 0.62 | 0.61 |
| the A321 drag polar (A21N uses the A20N polar: cd0 0.017 and k 0.038 against 0.020 and 0.041, on the same 128 m2 wing) | 0.69 | 0.68 |
| the A321 masses (OEW, MTOW, fuel capacity) | 0.61 | 0.60 |
| the A21N engine's take-off fuel flow replaced by the A321's own fitted fuel-flow curve times the ratio of the take-off fuel flows | 0.63 | 0.62 |
| the A321's own fitted fuel-flow curve, unscaled | 0.82 | 0.83 |

**The cause is the fuel-flow curve.** OpenAP has a fitted fuel-flow curve against thrust for 14 types (A318 to A321, A332, A333, 737 variants, CRJ9, E170, E190, E195, E75L). Every other type, including the A320 family neos, 737 MAX and most widebodies, gets
one generic curve scaled by its engine's ICAO take-off fuel flow. That scaling assumes cruise fuel flow scales like static take-off fuel flow, which fails when the engine technology changes: the PW1133G burns 6.9 g per kN per second at take-off against 10.2 for the CFM56-5B1
(32% less), while at cruise the geared turbofan gains only about 15%. The neo is credited twice what it earns, and the same scaling overstates large old engines (GE90, CF6, PW4000, RB211). The A21N drag polar borrowed from the A20N adds about 7 points; mass data, seats and the load path
(the fuel of a flight does not depend on seats) add nothing measurable; cruise altitude and speed come from the same observed track for both types. The contributions overlap, they do not add exactly.

**The 20 most frequent types** (legs on 18 to 22 December with both airports observed: 144,594; ratio = model fuel per airborne hour of the carriers in the yardstick divided by the yardstick divided by the reference ratio 1.07, so 1.00 is agreement; kg per km is the model's fuel with taxi per great-circle kilometre of the type's legs within 25% of its median stage):

| Type | Legs (5 days) | OpenAP model | Median stage km | Model kg/km at that stage | Airlines checked | Model kg per airborne hour | US airlines kg per hour | Model / yardstick before | after | Correction | Verdict |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| B738 | 20,929 | EXACT | 1,330 | 3.62 | 6 | 2,586 | 2,771 | 1.00 | 1.00 |  | good |
| B38M | 14,887 | SYNONYM | 1,453 | 2.94 | 5 | 2,153 | 2,348 | 0.98 | 0.98 |  | good |
| A320 | 14,041 | EXACT | 1,064 | 3.92 | 5 | 2,672 | 2,794 | 1.02 | 1.02 |  | good |
| E75L | 12,410 | SYNONYM | 788 | 2.84 | 3 | 1,713 | 1,979 | 0.93 | 0.93 |  | good |
| A21N | 11,373 | SYNONYM | 1,725 | 2.55 | 6 | 1,911 | 2,567 | 0.80 | 1.09 | x1.37 | corrected |
| A321 | 7,858 | EXACT | 1,581 | 4.40 | 3 | 3,204 | 3,291 | 1.04 | 1.04 |  | good |
| B737 | 7,120 | EXACT | 938 | 3.73 | 3 | 2,488 | 2,621 | 1.02 | 1.02 |  | good |
| A20N | 6,580 | SYNONYM | 1,268 | 2.11 |  |  |  |  |  | x1.46 | no clean figures: sibling model times the A21N ratio, not comparable |
| A319 | 5,905 | EXACT | 1,043 | 3.57 | 4 | 2,399 | 2,691 | 0.95 | 0.95 |  | good |
| B739 | 5,018 | EXACT | 1,552 | 3.83 | 3 | 2,735 | 2,816 | 1.04 | 1.04 |  | good |
| B77W | 2,917 | EXACT | 6,035 | 12.81 | 2 | 11,261 | 8,228 | 1.46 | 1.05 | x0.72 | corrected |
| A359 | 3,010 | SYNONYM | 6,034 | 8.19 | 1 | 7,608 | 6,345 | 1.28 | 1.28 |  | one airline only: not comparable |
| B789 | 3,027 | EXACT | 6,678 | 7.60 | 3 | 6,757 | 5,493 | 1.32 | 1.11 | x0.84 | corrected |
| B763 | 2,964 | SYNONYM | 1,515 | 7.45 | 3 | 5,740 | 4,899 | 1.25 | 1.07 | x0.85 | corrected |
| B39M | 2,769 | SYNONYM | 2,060 | 3.07 | 2 | 2,287 | 2,267 | 1.08 | 1.08 |  | good |
| B752 | 2,043 | EXACT | 1,129 | 6.17 | 2 | 4,378 | 3,573 | 1.31 | 1.05 | x0.80 | corrected |
| A333 | 1,918 | EXACT | 3,951 | 6.19 | 1 | 5,111 | 6,329 | 0.86 | 0.86 |  | one airline only: not comparable |
| E145 | 1,861 | SYNONYM | 391 | 1.91 |  |  |  |  |  |  | no US figures: unchecked, synonym uncertainty applies |
| B77L | 1,657 | SYNONYM | 5,087 | 12.86 |  |  |  |  |  | x0.72 | no figures (freighter): B77W ratio applied, not comparable |
| E170 | 1,731 | SYNONYM | 644 | 3.17 |  |  |  |  |  |  | no US figures: unchecked, synonym uncertainty applies |

Where the model is **good** (within 8%): the 737NG and MAX families, A319, A320 and A321 (the reference types by construction, their carrier-by-carrier range is 0.92 to 1.08), E75L (0.93; one of three carriers 0.72). Where it is **off**: the A321neo by 20% low, the 777, 787-9, 767 and 757 by 25% to 47% high; types with only one US airline (A359 1.28 high, A333 0.86, CRJ9, CRJ2 and the 747s) cannot be told from that airline's habits.
Types with no US figures at all (E145, E170, A20N, B77L, AT7x, A388 ...) are unchecked.

**What was corrected, and on what evidence** (`seeds/fuel_models.toml`, `silver_star.dim_fuel_calibration`, `fact_leg_fuel_estimate.fuel_scale`): the A321neo runs on the A321 model times **0.84** (same-carrier A21N against A321 fuel per hour: American 0.845, Delta 0.818, JetBlue 0.862; the model with this ratio is within 6% of
the yardstick at the type's median stage); the B772, B77W, B752, B763 and B789 were multiplied by 0.68, 0.72, 0.80, 0.85 and 0.84 on the whole airborne flight (two or three airlines each whose factors agree within 15%, leave-one-carrier-out 0.04 to 0.07); **this was replaced by cruise-only factors, see "Cruise-only scaling" below**. Each is tested against its yardstick (`tests/test_fuel_models.py`: the corrected model within 12% on a standard flight of the type's median length, and the unscaled model outside it).
The airborne fuel of every flight of a corrected type is scaled alike (trip and the airborne part of low, mid and high, so the load interpolation stays valid); the taxi fuel, the engine's ICAO idle flow times the taxi time, is scaled only on a sibling model (review fix); the leg carries `FUEL_CALIBRATED`, the spread between airlines (8% to 12%) is added to its uncertainty as an independent error.
**Not corrected, marked `NOT_COMPARABLE`:** the A320neo and A319neo (same flaw, same A21N ratio borrowed but not validated on them: the fleet check of F9 confirms the direction), the A359, A333, CRJ9 and CRJ2 (one airline with legs each), the B744 and B748 (freighter airlines only, none with a reference type), the B77L (the B77W ratio applied; freighter airlines FDX and CKS put it at 0.63 to 0.67), and the types that run on another aircraft's model (turboprops AT72, AT75 and AT76 on an E145 jet,
MD11 on a B773, SU95 on an E170, A306, A310, B762, B733, B735, E290 on an E190). They stay in every total with an uncertainty of 15% to 50%, and the flag keeps them out of comparisons and rankings. No factor was tuned until a figure looked right: every factor is a measured ratio, and a type without a sound basis is flagged instead.

**Effect on the five published days (scratch, not published; the A320 family neos re-solved on the standard flight per leg length, the other types exact):** fuel of all OpenAP legs (all regions) 2,384 kt to 2,195 kt (-8.0%), 26.8% of the legs scaled. Neo against classic per route (routes with at least 3 flights of each type, fully observed):
A320neo against A320 **-43.3% to -18.1%** (214 routes), A321neo against A321 **-40.3% to -17.3%** (295 routes), unchanged: 737 MAX 8 against 737-800 -17.5% (920 routes), MAX 9 against 737-900 -17.1% (171), A319 against A320 -10.0% (258). By type: A320neo +47%, A321neo +38%, 777-200 -32%, 777-300ER and 777F -28%, 787-9 -16%, 767-300 -15%.
For the published open regions (Europe, North America, Oceania) the well-to-wake of OpenAP legs changes by only **+0.1%** over the five days (-0.7% to +0.7% per day), because the neo increase and the widebody decrease cancel there; by type and route the changes are large. The published Gold for types and routes with these types is therefore wrong by 15% to 47%, and the five days should be restated (owner decision).

**Limits.** The yardstick is US fleet fuel per airborne hour, with each airline's own stage lengths, loads and non-flight fuel; the factors are relative to the reference types and assume the non-flight share is the same for all types of a carrier (carrier reference ratios 0.90 to 1.11). Non-US airlines are assumed to follow. The B772 evidence includes a cargo airline (GTI).
A single whole-flight factor per type hid its dependence on stage length; the cruise-only scaling below removes most of it. The 5-day model sample is one week of December, the yardstick a year. A real validation needs fuel burned of known flights.

### Cruise-only scaling (fix/cruise-only-calibration, 2026-12-25)

**Why.** The review of R0b found that one factor on the whole flight over-corrects short widebody flights: OpenAP's generic fuel-flow curve is wrong where the thrust is low, not at take-off and in the climb.
**Where the curve is wrong (OpenAP only, independent of the yardstick).** For the types that have both a fitted curve and the generic one (the engine's take-off fuel flow times the generic shape), the ratio generic / fitted at a thrust fraction x of the engine's maximum
is, for the widebodies A332 and A333: 1.01 to 1.02 (A332) and 0.94 to 1.02 (A333) at x = 0.6 to 1.0 (climb and take-off), 1.13 to 1.19 at 0.4, 1.24 to 1.31 at 0.3, **1.31 to 1.38 at 0.25 (cruise)**, 1.40 to 1.46 at 0.2, 1.49 to 1.54 at 0.15, **1.60 to 1.74 at 0.04 to 0.10 (descent, idle)**. For the narrowbodies it
differs by type (0.75 to 1.39 below x = 0.3) and has no common sign, which is why they are not corrected. So the correction belongs to **cruise and descent**; the climb is left alone. Taxi (the ICAO idle fuel flow) is unscaled as before.
**How it works.** In the fuel worker every interval whose vertical speed is not above 300 ft/min (cruise, level stretches, descent) has its fuel flow multiplied by the type's `cruise_scale` (`seeds/fuel_models.toml`), inside the mass iteration, so low, mid and high and the load interpolation stay consistent; climb and taxi are not touched.
A sibling-model type (the A320 family neos) keeps its whole-flight ratio: its base model is a fitted curve that is right in every phase, and the neo advantage is a property of the whole engine.
**Re-derivation against the same yardstick** (BTS Form 41 P-5.1 and P-5.2, fuel per airborne hour, 2025 Q4 to 2026 Q3, redownloaded; carriers relative to their reference types as before, airborne fuel of the model, reference ratio median 1.10, 0.92 to 1.14): for each type the factor is found by bisection so that the hours-weighted
agreement with the yardstick equals the whole-flight one, with each carrier's real stage lengths and the real solver's response to a cruise scale at each stage (standard flight, 11 stage lengths, 6 scales).

| Type | Whole-flight factor (R0b) | Cruise-only factor | Carriers against the yardstick at the new factor | Leave-one-carrier-out |
| --- | ---: | ---: | --- | ---: |
| B772 | 0.67 (seed 0.68) | **0.67** | AAL 0.94, UAL 1.04 | 0.06 |
| B77W | 0.71 (0.72) | **0.71** | AAL 0.95, UAL 1.07 | 0.07 |
| B752 | 0.80 | **0.77** | DAL 0.96, UAL 1.06 | 0.06 |
| B763 | 0.84 (0.85) | **0.83** | DAL 0.95, GTI 0.90, UAL 1.06 | 0.05 |
| B789 | 0.83 (0.84) | **0.83** | AAL 0.90, ASA 0.99, UAL 1.05 | 0.09 |
| B77L | borrows B77W | **0.71** | not fitted: held-out FDX and CKS 1.00 | |

**Effect by stage length (effective multiplier on the airborne fuel against the unscaled model, standard flight, production solver).** The whole-flight factor is the same at every stage; the cruise-only factor is closer to 1 on a short flight.

| Type | whole flight | 800 km, cruise-only | 2,500 km | 7,000 km |
| --- | ---: | ---: | ---: | ---: |
| B772 | 0.67 | 0.76 | 0.71 | 0.67 |
| B77W | 0.71 | 0.80 | 0.75 | 0.71 |
| B752 | 0.80 | 0.84 | 0.80 | 0.76 |
| B763 | 0.84 | 0.88 | 0.85 | 0.83 |
| B789 | 0.83 | 0.88 | 0.85 | 0.83 |

So a 777-200 of 800 km is corrected by 24% and not by 33%; a 7,000 km flight keeps its correction. The factors of long-haul types hardly change (the BTS carriers fly long stages); the 757, which the carriers fly short, changes most.
**Held-out carriers (not used for any factor)**, corrected model against the yardstick at the carriers' stage (1.00 = agreement; whole-flight / cruise-only): UPS and FedEx 767-300 at 1,515 km 0.97 / 0.99; UPS 757 at 1,129 km 1.03 / 1.07; FedEx and Kalitta 777F at 5,087 km 1.01 / 1.00.
The 757 freighter check moves away from 1.00 by four points (inside the 15% tolerance and its 8% band); the other two move toward it.
**Limits.** The factors come from US airlines' reports (fuel issued per airborne hour, relative to their reference types) and are assumed to hold for other airlines. The split between the phases is the solver's own (vertical speed above or below 300 ft/min); the yardstick cannot show it, only the OpenAP curve comparison above does. The
descent is scaled with the same factor as the cruise although the generic curve is further off there (1.6 to 1.7 against 1.3 to 1.4): the descent is 5% to 8% of the airborne fuel and no yardstick isolates it.


**Review (merge of fix/new-engine-fuel-models, 2026-12-24).**
- **Cause and yardstick reproduced.** The reviewer re-read the installed OpenAP source (`fuel.py`, `data/fuel/fuel_models.csv`): 14 types have a fitted curve, every other type uses the `default` curve times the engine's take-off fuel flow. At a fixed cruise point (same mass, speed and altitude, no track involved) the model gives the 777-200 11.2 t/h at 230 t, the 777-300ER 11.9 t/h at 280 t, the A350-900 7.8 t/h, the 747-400 14.1 t/h, the 787-8 5.0 t/h and the A320neo 1.5 t/h at 64 t. That is the curve, not the cruise altitude, speed or mass handling.
- **Independent yardstick.** The BTS P-5.2 and P-5.1 tables were downloaded again independently (TranStats FMK and FMJ, 2025Q4 to 2026Q3, fuel issued and airborne hours in thousands). The model's airborne fuel per airborne hour (taxi excluded) on the carriers' own legs of 18 to 22 December was set against them, relative to each carrier's reference types (carrier reference ratios 0.93 to 1.15). The resulting relative biases are A21N 1.28, B772 0.67, B77W 0.71, B752 0.80, B763 0.84 and B789 0.82. They are within 0.02 of the factors above, and the reference types come out at 0.93 to 1.07.
- **Second source.** Manual and pilot figures for the 777-300ER (about 7.0 t/h at 240 t and 8.7 t/h at 300 t in cruise) and the 777-200ER (about 6 to 7 t/h) agree with the BTS levels, not with the unscaled model.
- **Held-out checks** (carriers not used for any factor, now in `tests/test_fuel_models.py`):
  - UPS and FDX freighter 767-300 (corrected model 0.95 of their fuel per hour, unscaled 1.11);
  - UPS 757-200 (1.01, unscaled 1.26);
  - FDX and CKS 777F (0.98 with the B77W ratio, unscaled 1.36);
  - Spirit's A320neo against A320 fuel per hour, 0.86, against the borrowed 0.84.
  The per-type test against the same yardstick only shows that the arithmetic is consistent: it is circular by construction.
- **Stage length.** Relative to a fitted type, a generic-curve widebody drifts by 12% to 16% between 600 and 6,000 km (B763 against A332 0.99 to 1.16, B772 against A333 1.80 to 2.02), because the curve is right at take-off and wrong in cruise. A factor fitted at long-haul stages therefore over-corrects a short widebody flight by about 5% (the freighter 767 check at 1,515 km: 0.95). This is inside the added uncertainty. Scaling only the cruise fuel flow would be more physical; that is not built.
- **Uncertainty.** For not-comparable types whose measured offset exceeded their band, the band was widened: A306 50% (model about 1.45 times the freighter airlines' fuel), A359 40% and B744 40%.


### Europe to North America as a region of its own, and the share filled in over the ocean (feat/region-eu-na, 2026-12-25)

**Region.** Legs between Europe and North America used to fall into INTERREGIONAL, a region no gate could open (23% to 27% of its legs had an unknown airport). They are now `EU_NA` (`[[pairs]]` in `seeds/regions.toml`), judged by gate 2 at the same 15% as every other region, on the same basis
(observed plus inferred airports). Measured on 18 to 22 December (legs / unknown share, limit 15%):

| Day | EU | NA | EU_NA (new) | INTERREGIONAL before | INTERREGIONAL after |
| --- | --- | --- | --- | --- | --- |
| 18 Dec | 7,982 / 10.0% | 9,998 / 10.2% | **643 / 10.6%, open** | 5,153 / 25.4% | 4,510 / 27.6% |
| 19 Dec | 7,955 / 12.0% | 25,652 / 14.9% | **1,200 / 11.5%, open** | 7,495 / 26.5% | 6,295 / 29.3% |
| 20 Dec | 8,721 / 10.3% | 23,378 / 9.5% | **1,057 / 6.7%, open** | 6,922 / 23.1% | 5,865 / 26.1% |
| 21 Dec | 8,643 / 10.5% | 22,644 / 9.3% | **1,088 / 8.0%, open** | 6,660 / 23.5% | 5,572 / 26.5% |
| 22 Dec | 7,928 / 10.4% | 24,033 / 7.8% | **1,048 / 6.1%, open** | 6,645 / 23.8% | 5,597 / 27.1% |

**The EU and NA figures do not change**: the transatlantic legs were never in them. Only INTERREGIONAL changes (its remaining legs are worse, still closed) and 643 to 1,200 legs a day (3% to 4% more) become publishable. The overall gate 2 value over the open regions moves by at most 0.1 point
(for example 14.18% to 14.09% on 19 December, which is close to the 15% line because of North America).
**Share filled in.** Each EU_NA leg carries `ocean_gap_share_pct`: the distance between consecutive positions more than 300 s apart (the stretch bridged on a great circle) over the track distance (`gap_km` in `tracks.summarize`), rounded to 0.1. A leg with positions all the way has 0.0, a leg of another region has no value.
It is in Gold (`mart_leg_flags_current`), counted in every static file (`pct_fill_ocean_gap`) and in the disclosure block (`ocean_gap`: legs, legs with a gap, median, 95th percentile, legs not comparable). The fill kind is `OCEAN_GAP`. "Ocean" is the usual case, not a test: a gap of more than 300 s over land counts too.
**Uncertainty.** The measurement of the error of a bridged stretch (E3) reaches 40% of the leg (2.78%). Beyond it the error is 2.78% times (share / 40)^2.3 (`gap_extrapolation_exponent` in `seeds/fuel_uncertainty.toml`): 5.7% at the median share of 54%, 13.7% at 80%.
The review measured longer removals (22 December, complete legs, a block of cruise removed from the airborne points and bridged, production solver): the 68th percentile of the absolute change in fuel is 0.36%, 1.6%, 4.9% and 9.1% at 20%, 40%, 55% and 70% removed on 400 legs over 800 km, and 0.36%, 0.62%, 0.84%, 1.43% and 4.6% at 20%, 40%, 55%, 70% and 80% on 323 legs over 3,300 km (90th percentile 3.0% at 70%, 10.6% with a +1.3% median bias at 80%, where the block reaches climb and descent). The author's exponent 2 fell short of the 800 km legs at 70% (8.5% against 9.1%), the measured 2.3 covers every point; for long legs it is wide. It enters the fuel band as an independent error in place of the time-share gap
term, whichever share is larger. Wind and the real routing over the ocean are not in it (no wind is modelled anywhere, see "Sources of error").
**Large gaps: graded lower or not comparable?** Data of 18 to 22 December, 4,217 transatlantic legs with a fuel estimate: every leg has a gap, the median share is 54% (5th to 95th percentile 39% to 79%), 67% of the legs are above 50%, 15% above 70%, 3.6% above 80%. Within the same type and airport pair the fuel per kilometre does not depend on the share
(slope 0.01% per point over 16 cells; median difference to the cell median 0.0% in every band), because the model fills the gap in alike, so the data cannot say the large gaps are biased; the spread inside a cell grows (middle half 2.3 points wide at 20% to 40%, 3.8 at 80% to 100%). **Chosen:** the grade stays as the existing rule gives it (a gap of more than 20% of the leg is grade C, so every transatlantic flight is C), and a leg with more than **80%** of its distance filled in is
**marked not comparable** (`NOT_COMPARABLE`, kept out of comparisons and rankings, still in the totals). Why 80%: less than a fifth of the track was received, the spread begins to grow, and it is a limit that touches 3.6% of the legs and not the typical flight. The review's removal measurement supports it: up to 70% removed the error of long legs stays under 1.5% (68th percentile), at 80% it triples and a bias appears. Grade D was not used: D means no fuel estimate or an unsettled mass, which is not the case. The 80% is a judgement and lives in the seed (`[ocean_gap]`).



### Routes over several days (feat/route-window, 2026-12-25)

One day is thin: no airline on a route has more than 15 flights on 18 December, and one day is one weather pattern and one weekday. The leg mart `mart_leg_route_current` (one row per published leg) and the window step `airlanelog route-window` combine published days.
**Which days and runs.** A window is N consecutive days ending at D. Each day is taken from the one run that no other release record of that day supersedes; a day with no record, with two current records, or published before the leg mart existed, makes the window refuse with the day and run ids named. A restated day counts once, with the run that supersedes the other.
**Same method.** The runs must agree in the digests of the method seeds (fuel models and their uncertainty, load sources and uncertainty, intensity rules, regions, route inference, types and body classes, ISO 14083 constants; the display rule file is not part of it), in the load priors file and route table, and in the code version, all read from the audit bundles. Otherwise the window is refused and the first differences are named:
the figures of a calibrated and an uncalibrated run, or of two load rules, are never averaged together.
**Cells.** A route (the airport pair as ICAO codes, direction kept, plus a direction-free key), a route by aircraft type, a route by operator. Per cell: flights, days, distinct aircraft (a count, never a list), the total well-to-wake CO2e of every flight, and from the **comparable, fully observed** flights the median and the middle half of CO2e per flight, of g per passenger-km and of g per tonne-km, the median method band (the leg-level relative uncertainty, which does not shrink with more flights because it is mostly shared), the share of each fill kind, the share of partial legs and of not comparable legs.
Not comparable types and legs (`NOT_COMPARABLE`) stay in every count and total and out of every comparison column; partial legs stay in the totals and out of the medians.
**Display rule A** (`seeds/route_window.toml`): a cell is shown with at least **10 flights on 3 days by 2 different aircraft**. Cells under it are not in the file the site reads; the manifest counts them per level and per reason.
**Complementary suppression (review):** a suppressed type or operator cell of a shown route could be computed back as the route minus its shown siblings. Within a shown route the suppressed sub-cells together (and any legs with no type or operator) must therefore meet the rule themselves (flights, days and distinct aircraft of their legs); while they do not, the smallest shown sibling is suppressed too, counted as `complementary`. Differencing between windows of different length or end day, and between the type and the operator level, is not prevented. The comparison columns of a shown cell are empty unless its comparable fully observed flights alone also meet the rule.
**Measured on the published days** (scratch, the leg mart built from the five workspaces, 130,957 legs of the open regions of which 116,889 have a route; the numbers show the rule, not the figures, because those runs predate the corrections):

| Window | Routes shown | Route by type | Route by operator | Suppressed routes / by type / by operator | Routes with 2 or more operators / 2 or more types |
| --- | ---: | ---: | ---: | --- | --- |
| 3 days (20 to 22 Dec) | 2,156 | 1,007 | 1,700 | 11,661 / 25,234 / 16,975 | 195 / 110 |
| 5 days (18 to 22 Dec) | 3,580 | 2,415 | 3,422 | 12,046 / 29,191 / 17,874 | 451 / 368 |

The 5-day routes shown carry 77,114 of the 116,889 flights with a route (66%). A cell counts as suppressed for each rule it fails, so the three reasons do not add up to the cells.
**No identifiers.** The leg mart has no icao24, registration or callsign; it has `aircraft_sk` (an independent surrogate) only so that a window can count distinct aircraft; the window mart has no such column. `verify_gold` refuses an identifier-named column in any Gold view and `verify_window` refuses one in the window mart, a cell under the rule, comparison columns without enough comparable flights, and a day with two runs.
**Limits.** Operator is the ICAO designator the callsign prefix names, which can differ from the airline that sells the seat. The display rule cannot tell how many days a cell flies in reality, only how often it was seen in the window. Medians of per-passenger figures rest on loads that are priors (the fill kind shares are in every cell).


## Load priors (M8a)

Allocation needs passengers and cargo per leg and no operator publishes them per flight, so they are priors resolved in layers from open statistics
(owner decision 2026-12-23, [source register](DATA_SOURCES.md#load-priors-bts-t-100-eurostat-statistics-canada-desnz-table-36), table in [DISCLOSURES](DISCLOSURES.md#where-a-passenger-or-cargo-number-comes-from)).
`airlanelog build-priors` builds them deterministically from the hash-pinned files into one Parquet file, pooling both directions and the trailing 12 months
(GLEC page 133 asks for load factors averaged over both directions and the year) requiring 20 departures per cell and a yearly load factor of at least 5% (below that a cell is cargo, positioning or ferry flying, 22 cells were removed). The pipeline loads that file, records its
SHA-256 in the run manifest and the audit bundle, resolves one prior per leg and measure (`sql/06_load_priors.sql`) and copies layer, source and period onto every allocation row.

- **Seats.** Order: (1) T-100 seats per departure wherever a layer has them for the type; (2) the manufacturer's own published typical seating for the standard cabin of the type (`seat_basis` = `TYPE_SEAT_PRIOR`; typical two-class for mainline jets, typical single-class for regional jets and turboprops where that is how the manufacturer publishes it, never the maximum certified or exit-limit figure; one source URL and access date per value in `seeds/aircraft_registry.toml`; dedicated freighters take none); (3) the body-class and distance average of T-100 (flagged). The spread of step 2 is measured against T-100 for the 8 types that have both (68th percentile of the absolute difference 22.0%, `seeds/load_uncertainty.toml`). Until 2026-12 a type maximum transcribed from OpenAP came before the class average (`seat_basis` = `OPENAP_MAX`, about 19% too high against T-100); it was removed because the registry may not hold OpenAP values. Step 2 applies from the first day prepared after the change of 2027-01-01 is merged; published days are unchanged.
- **Crosswalks.** `seeds/bts_aircraft_types.toml` (60 BTS codes to Doc 8643, reviewed one by one against the raw file: every row carries its departures in the window, seats per departure and top carriers as `evidence`; tested against the allowlist), IATA carrier to ICAO designator through OpenFlights only where exactly one allowlisted operator carries the code, airports through OurAirports.
  The BTS lookup label is not trusted where the traffic contradicts it: code 699 is labelled "A321neo XLR" but 578,000 departures a year at 190 seats by AA, DL, B6, F9 and NK are the A321ceo, so it maps to A321 (the A321neo is code 721, 205 seats).
  Code 748 ("EMB195") is flown only by Porter at 132 seats, the E195-E2, so it maps to E295 (owner to confirm). Code 655 covers the MD-80 family and maps to MD82 only. The build refuses to run when a code with at least 1,000 departures in the window and 30 or more seats per departure
  (or 4,000 lb or more payload per freighter departure) is neither mapped nor listed under `[[unmapped]]` with a reason (CRJ550 and the Dornier 328 are listed: no allowlisted designator).
  In the window 92% of T-100 departures have a mapped type. The rest (general aviation, helicopters, types off the allowlist) are not used.
- **Pax and cargo.** Cargo is T-100 freight plus mail per departure on passenger-configured aircraft (belly) or on freighter configurations (payload), converted from pounds. Eurostat has no cargo split, so a route
  load factor from Eurostat can sit beside a cargo figure from a lower layer. Both layers are recorded.
- **Fuel follows the resolved load factor.** The solver runs three payloads per leg (empty, the declared default of 80% of payload capacity, full). Once the loads are resolved, a leg with a passenger load factor gets its
  middle fuel estimate from the quadratic through those three runs at that load factor (`silver_star.fact_leg_fuel_load`, `05_emissions.sql`); the low and high estimates stay the empty and full aircraft. Against solving again at the load
  factor, the quadratic is off by at most 0.03% (A320, B738, A333, E190, AT76, a four-hour cruise, load factors 5% to 99%), where straight lines between the runs are off by up to 0.6%. The load factor is applied to the payload capacity by weight,
  which treats passengers, baggage and cargo as one payload. Legs without a passenger load factor (freighters, legs without a prior), legs on a surrogate type (`is_fallback`) and legs with a reviewed payload prior keep the solver's middle value, the declared 80%.
  `DEFAULT_MASS` stays on every leg with a modelled payload, at 80% or at its load factor, because either is an assumed mass (`fuel_load_source` tells them apart); `MODELLED_LOAD` says that the fuel now depends on the load prior. The per-leg
  band replaces the former fixed 10-point load-factor assumption by the measured error of the layer that supplied the load.
- **Choices that remain.** T-100 service classes F, G, L and P are pooled (scheduled and non-scheduled, including charter), and a cell may carry 0 kg of belly cargo where the carrier reports none. Both can bias a prior and are not corrected. T-100 cells with passengers equal to zero are no load-factor prior (ferry and positioning), and a positive load factor carries at least one passenger.
- **Uncertainty added to per-passenger and per-tonne figures.** For passengers: root of fuel band squared, the layer's load-factor error divided by the load factor, and the error of the seat count by its basis (`seat_sigma_pct`: OpenAP maximum 52.5%, type average 12.8% in the US and 14.7% abroad, class average 14.0%, none for reported seats). For tonnes: fuel band and the layer's cargo error in kg over the cargo assumed, capped at 999%. Values in `seeds/load_uncertainty.toml`,
  measured on T-100 itself (leave-the-cell-out, month-to-month spread inside a cell as a proxy for flight-to-flight variation). The errors are 68th percentiles of absolute differences and independence is an assumption.
- **What this does not do.** It does not validate the priors against the flights themselves. A cell is an average over a carrier's flights on a route in 12 months, and any single flight can differ by far more than the percentile shown.

### Load cells set aside (thin or implausible)

A T-100 or Eurostat cell is an average over a carrier's (or route's) departures in a window. With few departures the average is noisy, and a cell that is mostly ferry or positioning flights is not what a scheduled
flight carries. On 19 December one E175 (SkyWest, Minneapolis to Detroit, 845 km) took a carrier, route and type cell with 22 departures and a load factor of 5.8% (4 of 75 passengers) and came out at 2,544 g per passenger-km, over the limit.
The resolver now sets such a cell aside and uses the next broader layer, and the leg records the skipped cell: `fact_leg_load_prior.cell_skipped_reason` and `cell_skipped_note` (Silver), the flag `LOAD_CELL_SKIPPED`
and a note in `load_source` (Gold), the thresholds and the count in the disclosure block and the audit bundle (`load_cell_rule`).

**The rule** (`seeds/load_sources.toml`, `[cell_rule]`; layers carrier x route x type, route and carrier x type; reviewed priors, the national average, the class defaults and the DESNZ average are never set aside):
a cell is **thin** if it has fewer than **50** departures (passenger load factor, belly cargo and freighter payload), and **implausible** if its passenger load factor is under **30%** and it has fewer than **200** departures behind it.

**Evidence** (T-100 October 2025 to September 2026, 22,219 raw carrier x route x aircraft-code cells with 20 or more departures and a load factor from 5% to 100% (16,471 of them have a mapped carrier and type and are in the priors file); halves = odd and even months):

| Departures in the cell | Cells | Median difference of the two halves (load factor) | Cells whose halves differ by more than 0.2 |
| --- | ---: | ---: | ---: |
| 20 to 29 | 1,656 | 0.061 | 8.7% |
| 30 to 49 | 2,238 | 0.049 | 4.4% |
| 50 to 99 | 3,146 | 0.039 | 1.7% |
| 100 to 199 | 3,571 | 0.028 | 0.4% |
| 200 and more | 11,608 | 0.016 | 0.1% |

The noise falls steadily, with no cliff. From 50 departures fewer than 2% of cells swing by more than 0.2, and going to 100 would move twice as many flights for a gain from 1.7% to 0.4%. For belly cargo even 200 departures leave a median
difference of 17% between the halves and the cell stays noisy at every size (cargo is a small share of the mass split), so only thinness is judged. Freighter payload halves differ by 10% to 13% below 50 departures and 4% to 7% from 50.
Of 713 cells under 30% load factor, 617 are stable (both halves under 30%): these are not noise. On average 24% of the departures of the low cells with 50 or more departures are non-scheduled service (51% for the thin ones, against 1.2% over all cells). Among them are small-market routes
such as Alaska Airlines from Adak to Anchorage (PADK to PANC) and from Cordova to Yakutat (PACV to PAYA, 593 departures at 23%). Cells with 200 or more departures are therefore kept whatever their load factor. The Eurostat route layer has no cell under 50 flights and only nine under 40% (the lowest 12.5% on 1,453 flights), so the rule
does not touch it in practice. The Canadian national average has no departure count and is not judged.

**Effect on 19 to 22 December** (scratch copies of the workspaces, the same fuel and allocation code, the open regions EU, NA and OC, flights with both airports observed for the medians):

| Rule (thin / low load factor) | Flights moved to a broader layer, 19 / 20 / 21 / 22 Dec | Flights over a hard limit | Flights over 1,000 g/pkm | Highest g/pkm |
| --- | --- | --- | --- | --- |
| None | 0 / 0 / 0 / 0 | 1 / 0 / 0 / 0 | 6 / 2 / 5 / 8 | 2,544 / 1,788 / 1,273 / 1,621 |
| Under 50 or under 30% (the reviewer's suggestion) | 547 / 411 / 406 / 400 | 0 | 1 / 0 / 0 / 1 | 1,062 / 589 / 610 / 1,041 |
| **Under 50, or under 30% with under 200 (chosen)** | **542 / 407 / 403 / 396** | **0** | **1 / 0 / 0 / 1** | **1,062 / 589 / 610 / 1,041** |
| Under 50 only | 540 / 404 / 399 / 395 | 0 | 1 / 0 / 0 / 2 | 1,062 / 968 / 896 / 1,074 |
| Under 30% only | 11 / 9 / 10 / 9 | 0 | 3 / 1 / 3 / 3 | 1,222 / 1,039 / 1,258 / 1,069 |
| Under 100, or under 30% with under 200 | 1,200 / 1,032 / 978 / 946 | 0 | 1 / 0 / 0 / 0 | 1,062 / 589 / 610 / 954 |
| Under 30, or under 20% with under 100 | 216 / 130 / 146 / 131 | 0 | 3 / 1 / 2 / 2 | 1,222 / 1,039 / 1,241 / 1,069 |

The chosen rule moves 1.4% to 1.8% of the flights of the open regions (mostly thin cells) and keeps the three to five flights a day that the reviewer's rule would also move although their cells have 200 or more departures behind a low figure. It removes the 19 December outlier (the flight now takes the
SkyWest E175 carrier and type load factor of 77.7%, 58 passengers, about 175 g per passenger-km, where its 658 peers of the same type on 700 to 1,000 km have a median of 180). **Totals barely move**: well-to-wake changes on 19 December by +17 t of 490,692 t on fully observed legs
(0.004%) and +29 t of 99,924 t on partial legs (0.03%), the medians by 0.1 g per passenger-km at most, because the fuel is nearly independent of the load factor and the load only splits it between passengers and cargo. What changes is the per-passenger figure of the flights moved. The 99th percentile
of g per passenger-km is unchanged (about 310 to 320).

**Why the build still drops cells under 5%.** The builder (`loadpriors.build_t100`, `min_departures` and `min_pax_lf` in the seed) leaves out cells with fewer than 20 departures or under 5% load factor when it writes the priors file: that is "not passenger service" (cargo carriers with a cabin, ferry and charter legs),
decided once for the file, and those cells cannot be shown on a leg. The rule above works per leg at resolution and shows what it skipped. The two do not overlap (the 5% floor removed 22 cells, every cell the rule judges is in the file); folding the 5% floor into the rule would change the pinned file
and its digest (recorded in every published run), so it stays a separate build-time floor until the file is rebuilt for another reason.

### Intensity of a single leg (M8a review)

A leg intensity needs a transport distance. Legs with the same origin and destination, under 50 km, with a track over twice the straight line, or with an unobserved airport have none (`intensity_null_reason`),
and the first three also have no tonne-km or passenger-km, so no route total divides by their near-zero distance. Their fuel and kilograms stay in all totals. The numbers behind 50 km and 2.0 are in `seeds/intensity.toml`.
A leg whose primary intensity exceeds 25,000 g/tkm or 2,500 g/pkm is **withheld whole** (all its figures, in Gold, static files and totals) and counted: the intensity of a leg is fuel over a load and a distance, and when the ratio is implausible
at least one of the three is wrong, so no figure derived from them is shown, and withholding the whole leg keeps every total and every intensity over the same legs. The limits are unchanged. Gate 8 blocks the day only when more than 0.1 percent (1 in 1,000)
of the legs that would otherwise publish are withheld, overall or in any open region with at least 3 withheld legs (`max_withheld_share_pct` and `min_withheld_legs_region` in `seeds/intensity.toml`); one or two legs in a small region do not block a day. A leg is over a limit if its intensity is, under either allocation method shown in Gold. Export is also refused if any shown intensity exceeds a limit or a withheld leg is in a Gold view (`verify_gold`).
The withheld legs are listed by count, overall and per region, in the disclosure block and the audit bundle (`withheld`).

### Leg boundaries and ground-flag flicker

A leg is a stretch of airborne readings of one aircraft. Three rules in `tracks.py` keep a flickering ground flag from creating or moving a leg (measured on 2026-12-18, where 541 of 39,821 commercial legs started and ended at the same airport, 286 of them under a minute):

1. **Debounce.** A run of readings without the ground flag that lasts at most 60 seconds, with ground readings of the same aircraft directly before and after it (each at most 120 seconds away), is marked on the ground (`debounce_ground`). The blips had a median of 5 airborne readings over 21 seconds and the longest ran 59 seconds. The 120-second limit keeps a real take-off and landing around an unobserved flight apart. Debounced readings count as taxi time, so the landing is the last real airborne reading and not the end of the flicker.
2. **Flying height.** A leg needs at least one airborne reading that is not a stop reading, that is more than 1,000 ft above the nearest airport (within 15 km) or away from every airport. Readings that stay low near an airport are ground movements.
3. **Same-airport flights.** A flight that ends where it began needs at least 60 seconds in the air. Circuits and air returns last minutes (88 of 541 lasted over 20 minutes on 2026-12-18); a shorter one is an altitude spike between ground readings. Genuine same-airport flights stay legs, carry the quality flag `SAME_AIRPORT` and have no per-passenger or per-tonne figure (`intensity_null_reason`).

Fuel is accounted exactly: the legs that disappear were never flights, and their modelled take-off and landing fuel disappears with them. 2026-12-18 before and after: 310 legs removed (31.7 t modelled fuel, 77 of them without a fuel estimate), 29 flights that had no OpenAP estimate (fallback reason `MODEL_DOMAIN`, the flicker readings were outside the model's domain) now have one (+564.9 t), the other matched legs change by -8.6 t in total as arrivals move to the last real airborne reading, and one leg of 37.0 t starts more than 15 minutes from its old match. Total +561.6 t on 347,122 t. No matched leg lost its estimate and none was counted twice.

### Groups on a route

On a route page each aircraft type and each airline is put in one of three groups against the median per passenger of the whole route: clearly lower (more than 15% below), about the same (within 15%, exactly 15% included), clearly higher (more than 15% above). The threshold is `group_threshold_pct` in `seeds/route_window.toml` (owner decision of 2026-12-25; the first build used 25%). It is about the size of the model error between two types (about 11%) plus noise, so that a smaller difference is not read as real; the known 15% to 21% advantage of the A321neo and the 737 MAX is above it. The groups are not a ranking and the exporter computes them once (`sitedata._group`); the percentage against the route is always shown beside the group.

### What counts as "the same method" (2026-12-26)

A route window never mixes days built with different methods. The method of a run is the digest of the method seeds, the load priors file and route table, and the code version. For a seed the digest is of what the file means: the TOML is parsed, the keys that only explain (`reason` and `evidence`) are left out, and the rest is hashed in one canonical form. Rewording an explanation, adding a comment or reordering lines does not change it; a number, a list, a switch or any other key does. Audit bundles of earlier runs recorded only the byte digest of each seed; `seeds/seed_digest_history.toml` maps every version of each seed in git to its method digest, so those runs are compared by what their seeds meant (a digest that is not in the table stays unknown and does not match). The 20 `reason` lines added to `fuel_models.toml` on 25 December changed no number, and with this rule the days 18 to 24 December are one window again.

### The rolling window of daily operation (R5, 2026-12-25)

**Length: 7 days** (`window_days` in `seeds/route_window.toml`). The window ends on the newest published day and holds the published days among the seven calendar days. A day that was never approved, or failed a check, or was built with another method than the newest day, is left out and listed with its reason in the manifest, on the site's coverage page and in the date line of the home page; it never holds the other days back.

Evidence (the six published days, 18 to 23 December, 147,387 flights; directed routes that meet display rule A, 10 flights on 3 days by 2 aircraft). Measured, over every window of that length inside the six days: 3 days 1,682 to 2,194 routes (mean 2,061, 49.6 % of flights on a shown route); 4 days 2,775 to 3,229 (3,069, 60.5 %); 5 days 3,668 to 4,067 (3,868, 67.0 %); 6 days 4,610 (71.9 %). Projected from each route's flights per day in those six days (the projection gives the measured 4,610 at six days, and 3,681 at five against the measured 3,668 to 4,067): 7 days about 5,080, 10 days about 6,980, 14 days about 8,250. Longer windows show more routes, with falling returns per added day: about +1,000 routes for the 4th day, +800 for the 5th, +740 for the 6th, +470 for the 7th and on average +630 a day from 7 to 10 and +320 a day from 10 to 14 (the projection steps because a route has to reach a whole number of flights). Why seven: it holds every weekday exactly once, so a route that flies on weekdays only, or twice on a Saturday, is seen whole and no weekday is counted twice; it ends on the newest day, so the flights are on average three days old; and 10 or 14 days would show 38 % or 62 % more routes at the price of averaging two weeks of changing schedules, weather and fuel prices into one figure. The owner can change the length in the seed (the site builds the one length of the seed only).

**One length only, and overlapping windows.** Two windows that end one day apart share six days; the difference between them is what one day added and what one day dropped. A cell hidden by display rule A in one window but shown in the other would let a reader work out a hidden count from the difference. So the site shows one window at a time (`site-data` refuses two lengths for one end day), and each day the previous window is replaced. The windows stay in Gold (`gold/mart_route_window/`) for audit and are not published; old Pages deployments of earlier windows remain reachable by their address behind the Access wall until they are deleted in the dashboard, which is why the wall stays on (see the owner checklist). When a late approval changes the days of a window that already exists for the same end day, the old window is moved to `gold/mart_route_window/_replaced/` and the new one written; nothing is deleted.

**What the morning summary says** (`airlanelog daily prepare`, `daily.summarise`): the flights that would publish, tonnes CO2e of fully observed and of partly observed flights, the not comparable and withheld counts, every region with its flights, share of unknown airports and whether it is open, the median g CO2e per passenger-km of the comparable fully observed flights per region, the warnings, the comparison with the previous published day and the 7-day median, and flags in words for anything unusual (seed `daily.toml`: totals more than 20 % from the 7-day median, an open region within 3 points of the 15 % limit, a region that opened or closed, not comparable share moving by more than 10 points, withheld legs above 0.05 %, any warning of the run). A failed quality check is named by gate and cause; nothing is retried with other settings. Automatic approval is off in the seed and nothing approves from it: the summary only says whether the day would qualify under the conditions written there (all gates pass apart from the two known warnings, no warning of the run, legs and tonnes within 15 % of the 7-day median with at least 3 published days).

### Regions on the type and airline pages

The overview and the pages of a type or airline can be limited to a region. A route's region is the continent of its two airports (OurAirports `continent`): Europe, North America, Oceania, Asia, South America, Africa, or `intercontinental` when the two continents differ (today Europe to North America; a later group such as Europe to Asia opens by itself). The exporter works each region out from the legs of the shown cells in that region and writes it beside the global cell (`regions` in `types/` and `operators/`); the browser never filters a global figure. A region cell needs display rule A on its own (10 flights, 3 days, 2 aircraft). Differencing guard (`sitedata.region_cells`): the global cell of the band is published, so the comparable legs outside the shown regions (held-back regions, unknown airports) must be none or pass rule A themselves; if not, the smallest shown region is moved into that remainder until they do. A type or airline that is listed apart has no region cell. Intercontinental cells carry the median ocean gap share. `meta.json` lists each region with the number of types and airlines it shows. `sitecheck` re-checks the rule and the remainder on the files.

### Code revisions recorded before 2026-12-25

On 2026-12-25, before the first push to GitHub, the git history was rewritten to replace a personal email address in the commit author and committer fields with the GitHub noreply address (`git filter-repo --mailmap`). The code did not change, but every commit hash did. Runs, release records and audit bundles made before that date record the old hashes (the six published days 18 to 23 December were built at old `7b1013972792…`). The map from every old hash to its new one is kept beside the release records in the gitignored data directory, `data/candidate-2026-12-18/git-commit-map-2026-12-25.txt` (filter-repo's commit map, one `old new` pair per line). A full backup of the old history is kept outside the repository until the owner confirms the pushed repository. Look up a recorded revision there before checking it out.

### Positions of superseded runs

Cleaned positions are a working input of one run, not an archive. When a restated run of a day is published, the release record names the run it supersedes. From then on the positions that run wrote (`silver/positions/.../run-<run>-*.parquet`), its archived day state and its own tables (`runs/<run>/`) are deleted by `airlanelog purge`, whatever their date, because no calculation reads them again: a rebuild starts from the archive recorded in the audit bundle. The same applies to a failed or abandoned attempt (QA failed, or set aside before approval) whose archived day state names a day with a published run built after it. Files of the current run, of the day's current attempt, of a failed run of a day with nothing published, and of any run whose dates or day cannot be established are kept. Gold, release records and audit bundles keep everything needed to check a published figure. The deletion is logged in `retention_log.jsonl`.

### Spoofed or jammed positions (feat/followups)

On 2026-12-18, 122 of the 233 same-airport legs were at Moscow Sheremetyevo (UUEE), from six operators and nine types. Their airborne readings had a ground speed of 54.1 kt at the median (10th to 90th percentile of the leg medians 54.0 to 54.3) while the barometric altitude had a median of 8,190 ft (up to 22,000 ft) and climb and descent rates were normal;
the positions stayed inside a box of about 3 km around the airport (median 2.9 km, 90th percentile 3.4 km) while the legs lasted 6 to 20 minutes. A real aircraft at 8,000 ft does not hold a steady 54 kt over a point: this is spoofed or jammed position data (the reported speed and position are fake, the altitude comes from the pressure sensor), not circuits and not a wrong airport match.
The same signature appeared on part of longer flights. The general rule, with no airport list in it: a reading with a speed (broadcast airspeed, otherwise ground speed) under 80 kt (`MIN_AIRBORNE_SPEED_KT`) more than 3,000 ft (`MIN_SPEED_CHECK_ALT_FT`) above the ground is invalid, no allowlisted airliner flies like that. The height is the barometric altitude less the elevation of the airport snapped within 15 km of the reading, and the barometric altitude itself away from airports, so a take-off roll or taxi still flagged as airborne at a high airport (Denver, Mexico City, Bogotá, Quito, La Paz) is not taken for spoofing. Terrain away from airports is not used: an airliner is not that slow anywhere in flight. Invalid readings are repaired from their neighbours when they are at most 5% of a leg's readings, like any other bad point;
above 5% the leg gets no fuel estimate (fallback reason `IMPLAUSIBLE_SPEED`, kept apart from `INCOMPLETE_TRACK`), so no emissions of its own enter totals or Gold, and the leg stays in Silver where the reason can be counted. A turboprop in a very strong headwind can fall under 80 kt briefly, which is why a few readings are tolerated. The rule is stated in the disclosure block.

Effect on 2026-12-18 (scratch run, same Bronze): 256 of 39,512 legs (0.65%) have no fuel estimate for this reason (156 with origin UUEE, 72 with no origin airport, the rest spread over the Gulf, Turkey and the Caucasus; 188 in Europe, 39 interregional, 28 in Asia, 1 in North America; none of the allowlisted turboprops).
UUEE-origin legs lose 756 t of modelled fuel (901 t to 145 t, in 168 legs), Europe's emissions on open legs fall 1.5% (97,341 t to 95,889 t CO2e), North America moves by +0.04%. Of the 233 same-airport legs, 158 now have no fuel (75 had a fuel estimate before and after: genuine circuits and short flights).
The 130 legs that had fallen out as `MODEL_DOMAIN` drop to 46: most of them were the same spoofed readings. Whether to treat the affected flights some other way (for example from their last reliable position) is open and needs data this pipeline does not keep.

Review of the rule (merge of feat/followups): the first version measured from sea level. On 2026-12-18 it flagged 256 legs, among them a CRJ7 out of Denver (16 kt at 5,200 ft barometric: the take-off roll at an airport at 5,431 ft) and a B38M at Sofia (taxi at 3,975 ft barometric, airport at 1,742 ft), and it repaired readings on 170 legs touching an airport above 4,000 ft. Counted from the nearby airport, 253 legs remain (all with the spoofing signature, a median 54 kt with one to six distinct speed values per leg; 203 of them had a fuel estimate before, 1,325 t), and 2 legs at high airports have repaired readings. The figures above were measured with the sea-level version and move by these three legs. Holding (above 180 kt) and the allowlisted turboprops (none of 5,226 regional legs flagged) are not affected; the allowlist has no helicopters.
