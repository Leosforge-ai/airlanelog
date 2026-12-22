# AirLaneLog — Emissions & Physics Methodology

Proposed methodology. All source values, versions and interpretations remain unverified. Target alignment with **GLEC Framework v3.3** (October 2026) and **DIN EN ISO 14083:2024-06**, using **UK DESNZ / DEFRA 2026 v1.2** strictly in an isolated comparison/fallback table.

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
Keep `is_disaggregation_verified = FALSE` until visual verification.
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
derived, not typed. The set is loaded unverified, covers CO2 only and is
**not** GLEC-verified. GLEC rows load only through `verify_glec_source`, stay
unverified until the owner checks them against the PDF, and never replace
the primary set silently. DESNZ is a separate comparator and the only set
that is currently verified.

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
while coverage rose from 78% to 84%. The chosen settings are in `seeds/route_inference.toml`:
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
