# AirLaneLog — Emissions & Physics Methodology

Aligned with **GLEC Framework v3.3** (published Oct 27, 2026) and **DIN EN ISO 14083:2024-06**, using **UK DESNZ / DEFRA 2026 v1.2** strictly in an isolated comparison/fallback table.

---

## 1. Movement Reconstruction & Signal Cleaning (`adsb.lol`)

- **Source:** `adsblol/globe_history_2026` (~6.1 GiB/day compressed split tar: `.tar.aa`, `.tar.ab` — read `PREFERRED_RELEASES.txt`, verify byte size vs trailing 14-day median, stream via `tarfile(..., mode='r|*')`). Skip `heatmap/`.
- **Mixed-type `alt_baro` safety:** Explicitly cast `alt_baro_raw: String` -> `is_on_ground = (alt_baro_raw == "ground")`, `alt_baro_ft = cast(Float64, strict=False)`.
- **Deduplication & resampling:** Prefer `adsb > mlat > tisb`; drop kinematic speed jumps (`> 700 kts` implied between adjacent pings); resample `CLB`/`DES` (`|vs| > 250 fpm`) to **5 s** and `CRZ` to **30 s**.
- **Airspeed (`TAS`) priority:**
  1. Observed Mode-S EHS `tas` / `mach` / `oat` (`MODE_S_TAS` / `MODE_S_MACH`).
  2. ERA5 hourly `u`/`v` wind correction on priority routes (`GS_ERA5_WIND`):
     - `u_kts = 1.943844 * u_mps`, `v_kts = 1.943844 * v_mps`
     - `v_gx = gs * sin(trk)`, `v_gy = gs * cos(trk)`
     - `tas_kts = sqrt((v_gx - u_kts)^2 + (v_gy - v_kts)^2)`
  3. Raw `gs` fallback (`GS_RAW`).
- **Midnight stitching:** Union `[D-1, D, D+1]`; split on ground/airport proximity (`< 1,000 ft` within `15 km` for `> 10 min`) or gap `> 45 min` (oceanic exception up to `240 min`); keep only legs where `dep_ts_utc` falls on day `D`.

---

## 2. Fuel Burn Estimation (`OpenAP 2.6.2` + Fallbacks)

- **Primary (Trajectory-based):** Flat batch-vectorized NumPy solver grouped by `openap_typecode` using `np.add.reduceat` and cached `FuelFlow` models (`@lru_cache`). Covers 36 native aircraft types plus 20+ synonyms in OpenAP `2.6.2`.
- **Distance-aware fixed-point `mass0` solver (replaces unrealistic fixed MTOW fractions):**
  - `base_mass = oew + est_payload_kg + reserve_fuel_kg` (run separately for `low` / `mid` / `high` payload priors from `dim_load_prior`).
  - Seed `mass0 = clip(base_mass + 0.25 * max(0, mtow - base_mass), oew, mtow)`.
  - Iterate up to 3 passes (`tol_kg = 25.0`): compute `ff_a`, derive leg-local exclusive prefix burn with **half-step midpoint lag**, recompute `ff_b` at `mass_mid`, integrate `trip_fuel_airborne_kg`, update `target_mass0 = base_mass + new_trip_fuel`, flag `is_payload_capped = (target_mass0 > mtow)` and `mass0_converged`.
- **Gap handling:** Clip short gaps at `dt_s <= 120` (trapezoidal midpoint). For oceanic gaps `dt_s > 300`, insert synthetic great-circle cruise waypoints at interpolated FL/TAS with `vs = 0` and record `gap_interpolated_pct`.
- **Taxi / LTO separation:** Track `taxi_lto_fuel_kg` separately from `trip_fuel_airborne_kg` (observed surface duration capped realistically or ICAO default LTO taxi times with OpenAP idle thrust).
- **Fallbacks (when OpenAP unsupported or track missing):**
  1. Calibrated OD x typecode median surrogate cache (P10/P50/P90).
  2. **EUROCONTROL Small Emitters Tool 2026 (v5.16, released Nov 20, 2026)** fuel-burn curves with **ICAO detour/stacking uplift** on GCD (`< 550 km: +50 km`; `550–5,500 km: +100 km`; `> 5,500 km: +125 km`).
  3. **DESNZ 2026 v1.2** distance-based fallback (`fact_leg_emissions_defra_cmp` only — **do NOT add ICAO detour uplift**, already baked in).

---

## 3. Jet Kerosene Fuel-to-Emissions Factors

| Source / Standard | LHV (MJ/kg) | TTW (kg/kg fuel) | WTT (kg/kg fuel) | WTW (kg/kg fuel) | Verification Note |
|---|---:|---:|---:|---:|---|
| **GLEC v3.1 / v3.2** *(verify v3.3 PDF crosswalk)* | `43.1` | `3.18` *(73.9 g/MJ)* | `0.651–0.66` | `3.84` *(89.0 g/MJ)* | Check `SFC-PRO-004-2 v05 Crosswalk GLEC Framework.pdf` before setting `is_disaggregation_verified = TRUE`. |
| **ISO 14083 + CORSIA (exact unrounded)** | `43.1` | `3.1894` *(74 g/MJ)* | `0.6465` *(15 g/MJ)* | `3.8359` *(89 g/MJ)* | Do not fabricate CO2 vs CH4/N2O sub-split in prod; gate RF via `is_disaggregation_verified`. |
| **IATA RP 1726 / RP 1678 & CORSIA** | — | `3.16` *(CO2 only)* | — | `3.84` *(SAF Jan 2025)* | Industry CO2-only combustion default (CountEmissions annex also cites 3.15). |
| **DESNZ / DEFRA 2026 v1.2** *(isolated fallback/cmp)* | `~43.91` | **`3.17837`** | **`0.66179`** | **`3.84016`** | **No RF.** Sum of CO2 `3.14967` + CH4 `0.0021952` + N2O `0.02650` (`1_101_1009_15_1`) + WTT (`11_101_1009_15_1`). |
| **DESNZ / DEFRA 2026 v1.2 (With 1.7x RF)** | `~43.91` | **`5.38313`** | **`0.66179`** | **`6.04493`** | **1.7x on CO2 ONLY** (`5.35444` CO2 + unchanged CH4/N2O/WTT). Non-normative. |

*Note:* DESNZ 2026 international (non-UK) freight distance fallback (`kg CO2e/tkm`): TTW no RF `0.53130`, TTW with RF `0.89939`, WTT `0.13516`, WTW no RF `0.66646`, WTW with RF `1.03455`. Domestic average passenger (`kg CO2e/pax-km`): TTW no RF `0.13552`, with RF `0.22928`. Load remaining UK Domestic/Short-haul/Long-haul rows verbatim from the revised XLSX.

---

## 4. Payload & Cabin Allocation Formulas

Every leg is flagged with its **ISO 14083 Clause 7.2 option** (`A` primary carrier fuel, `B` OpenAP trajectory model, `C` default/fallback, `D` operator-supplied intensity). Marginal "free ride" belly accounting is rejected. **Exclude ULD/pallet tare weight** from `M_cargo+mail`.

### Option A — Equal-Mass (`IATA RP 1726 / RP 1678`, GLEC v3)
- `M_total = (N_pax * 100) + M_cargo+mail`
- `s_belly = M_cargo+mail / M_total`, `s_pax = 1 - s_belly`

### Option B — Furnishings Correction (`ICAO ICEC v13.1` formula — free to implement)
- `M_total = (N_pax * 100) + (N_seats_installed * 50) + M_cargo+mail`
- `s_belly = M_cargo+mail / M_total`
- Store `seats_installed` separately from `pax_carried`. Distribute `s_pax` across cabins via `dim_cabin_class_multiplier`.

### Option C — Dedicated Freighter (`IATA RP 1678`)
- `100%` of emissions belong to `M_cargo+mail`: `EF_leg (kg CO2e/kg) = (fuel_kg * EF_fuel) / M_cargo+mail`.

---

## 5. Sanity-Check Intensity Benchmarks (GLEC v3.1 / v3.2 WTW)

| Mode / Service | WTT (g/tkm) | TTW (g/tkm) | WTW (g CO2e/tkm) |
|---|---:|---:|---:|
| Freighter — short-haul (`< 1,500 km`) | 261 | 1,255 | **1,516** |
| Freighter — long-haul (`>= 1,500 km`) | 105 | 503 | **608** |
| Belly freight — short-haul (`< 1,500 km`) | 213 | 1,026 | **1,239** |
| Belly freight — long-haul (`>= 1,500 km`) | 161 | 775 | **936** |
| *Dry container ship (sealanelog cross-check)* | *1.1* | *6.17* | ***7.27*** |
