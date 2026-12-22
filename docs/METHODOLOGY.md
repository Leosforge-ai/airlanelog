# AirLaneLog — Emissions & Physics Methodology

Proposed methodology. All source values, versions and interpretations remain unverified. Target alignment with **GLEC Framework v3.3** (published Oct 27, 2026) and **DIN EN ISO 14083:2024-06**, using **UK DESNZ / DEFRA 2026 v1.2** strictly in an isolated comparison/fallback table.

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
- **Midnight stitching:** Union `[D-1, D, D+1]`; split on ground/airport proximity (`< 1,000 ft` within `15 km` for `> 10 min`) or gap `> 45 min` (oceanic exception up to `240 min`); keep only legs where `dep_ts_utc` falls on day `D`.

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
- **Gap handling:** Clip short gaps at `dt_s <= 120` (trapezoidal midpoint). For oceanic gaps `dt_s > 300`, insert synthetic great-circle cruise waypoints at interpolated FL/TAS with `vs = 0` and record `gap_interpolated_pct`.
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
Aircraft or type changes end a segment. A caller may supply a Polars
predicate marking confirmed oceanic gaps. Without evidence the ordinary
45-minute limit applies. A single day cannot prove truncation. Mark an
open edge when the airborne segment lacks a ground endpoint and starts or
ends within 45 minutes of the missing partition.

Require two airborne observations. Departure and arrival are the first
and last such timestamps. Track distance sums airborne arcs and GCD uses
their endpoints on a 6,371 km sphere. Purpose is provisional. Use cargo
type evidence, supplemented by operator evidence for convertible types.
Other candidates default to passenger service. This does not verify ferry,
diversion, charter or individual payload status. Review before M5 allocation.

### Fuel and allocation

Use exact OpenAP types with synonyms disabled. Missing drag or kinematic
models count as unsupported. Subdivide airborne intervals into equal steps
of at most 120 s, interpolating midpoint TAS and altitude. For gaps above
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
