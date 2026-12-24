-- M5. All amounts are kg CO2e from the mid fuel scenario (trip plus taxi). Low and
-- high stay in the fuel fact for sensitivity. Every figure comes from a factor row
-- and the fuel fact. Loads are priors or MISSING, never inferred in this file.
-- The middle fuel estimate at the leg's own load. Only legs fuelled by the OpenAP diagnostic envelope (empty, default fraction,
-- full) and with a resolved passenger load factor are interpolated; everything else keeps the solver's middle value.
INSERT INTO silver_star.fact_leg_fuel_load
SELECT leg_key, calc_run_id, fraction,
       IF(fraction IS NULL, 'DEFAULT_LOAD_FRACTION', 'RESOLVED_LOAD_FACTOR'),
       -- Quadratic through the three solver runs (empty, default fraction, full): within 0.03 percent of solving again at the
       -- fraction, where straight lines between them are off by up to 0.6 percent (METHODOLOGY).
       IF(fraction IS NULL, fuel_kg_mid,
          fuel_kg_low * (fraction - __DEFAULT_LOAD_FRACTION__) * (fraction - 1) / __DEFAULT_LOAD_FRACTION__
          + fuel_kg_mid * fraction * (fraction - 1) / (__DEFAULT_LOAD_FRACTION__ * (__DEFAULT_LOAD_FRACTION__ - 1))
          + fuel_kg_high * fraction * (fraction - __DEFAULT_LOAD_FRACTION__) / (1 - __DEFAULT_LOAD_FRACTION__))
FROM (
    SELECT f.leg_key, f.calc_run_id, f.fuel_kg_low, f.fuel_kg_mid, f.fuel_kg_high,
           IF(f.fuel_model_code = 'OPENAP' AND f.load_prior_ref = 'OPENAP_DIAGNOSTIC' AND NOT f.is_fallback
              AND f.fuel_kg_low IS NOT NULL AND f.fuel_kg_mid IS NOT NULL AND f.fuel_kg_high IS NOT NULL AND lp.pax_lf IS NOT NULL,
              least(1.0, greatest(0.0, lp.pax_lf)), NULL) AS fraction
    FROM silver_star.fact_leg_fuel_estimate f
    LEFT JOIN silver_star.fact_leg_load_prior lp ON lp.leg_key = f.leg_key AND lp.calc_run_id = f.calc_run_id
    WHERE f.calc_run_id = $run
);

CREATE TEMP TABLE em_base AS
SELECT f.leg_key, f.fuel_model_code, coalesce(fl.fuel_kg_mid, f.fuel_kg_mid) AS fuel_kg, f.is_fallback,
       CASE WHEN f.fuel_model_code = 'DISTANCE' OR f.is_fallback THEN 'FALLBACK'
            WHEN f.openap_match_mode IN ('EXACT','SYNONYM','SURROGATE') THEN f.openap_match_mode
            ELSE 'FALLBACK' END AS fuel_model_class,
       l.dep_date_sk, l.flight_purpose, l.gcd_km, l.origin_airport_sk, l.dest_airport_sk,
       -- Why a leg has no intensity. The first rule that applies wins. Kilograms are never affected.
       CASE WHEN IF(l.origin_airport_sk <> -1, l.origin_airport_sk, l.origin_airport_inferred_sk)
                 = IF(l.dest_airport_sk <> -1, l.dest_airport_sk, l.dest_airport_inferred_sk) THEN 'SAME_AIRPORT'
            WHEN l.gcd_km IS NULL OR l.gcd_km < __MIN_INTENSITY_KM__ THEN 'BELOW_MIN_DISTANCE'
            WHEN l.track_dist_km > __MAX_TRACK_RATIO__ * l.gcd_km THEN 'NOT_POINT_TO_POINT'
            WHEN l.origin_source IS DISTINCT FROM 'OBSERVED_SNAP' OR l.dest_source IS DISTINCT FROM 'OBSERVED_SNAP' THEN 'OBSERVED_SEGMENT_ONLY'
       END AS intensity_null_reason,
       lp.seats AS seats, lp.load_source AS load_prior_ref, coalesce(lp.is_observed, FALSE) AS is_observed,
       lp.load_grain, lp.load_source || coalesce(' [narrower cell skipped: ' || lp.cell_skipped_note || ']', '') AS load_source,
       lp.cell_skipped_reason IS NOT NULL AS load_cell_skipped, lp.load_ref_period, lp.load_sample_departures,
       IF(l.flight_purpose = 'DEDICATED_FREIGHTER', lp.freighter_grain, lp.belly_grain) AS cargo_grain,
       coalesce(lp.is_default_load, FALSE) AS is_default_load, lp.seat_basis,
       IF(l.flight_purpose = 'DEDICATED_FREIGHTER', lp.freighter_kg, lp.belly_kg) AS cargo_kg,
       IF(l.flight_purpose <> 'DEDICATED_FREIGHTER' AND lp.seats IS NOT NULL AND lp.pax_lf IS NOT NULL,
          -- A positive load factor means at least one passenger: zero would leave nothing to allocate to.
          IF(lp.pax_lf > 0, greatest(1, round(lp.pax_lf * lp.seats)::INTEGER), round(lp.pax_lf * lp.seats)::INTEGER), NULL) AS pax_carried,
       oa.country_iso2 AS origin_country, da.country_iso2 AS dest_country
FROM silver_star.fact_leg_fuel_estimate f
LEFT JOIN silver_star.fact_leg_fuel_load fl ON fl.leg_key = f.leg_key AND fl.calc_run_id = f.calc_run_id
JOIN silver_star.dim_run_manifest m ON m.run_id = f.calc_run_id
JOIN silver_star.fact_flight_leg l ON l.leg_key = f.leg_key AND l.leg_build_run_id = m.leg_build_run_id
JOIN silver_star.dim_aircraft_scd2 a USING (aircraft_version_sk)
LEFT JOIN silver_star.dim_aircraft_type t ON t.doc8643_typecode = a.doc8643_typecode
LEFT JOIN silver_star.fact_leg_load_prior lp ON lp.leg_key = f.leg_key AND lp.calc_run_id = f.calc_run_id
LEFT JOIN silver_star.dim_airport oa ON oa.airport_sk = l.origin_airport_sk
LEFT JOIN silver_star.dim_airport da ON da.airport_sk = l.dest_airport_sk
WHERE f.calc_run_id = $run AND l.is_commercial AND NOT l.is_surface
  AND l.flight_purpose IN ('SCHEDULED_PAX_BELLY','DEDICATED_FREIGHTER','COMBI','DIVERSION');

-- Fuel-based rows for the primary factor and any comparator, one per rule.
INSERT INTO silver_star.fact_leg_emissions_allocation BY NAME
WITH x AS (
    SELECT b.*, r.alloc_rule_sk, r.rule_code, f.factor_sk, f.rf_co2_multiplier,
           (f.factor_sk = $primary) AS is_normative,
           b.fuel_kg * f.ttw_co2e_kg_per_unit AS ttw, b.fuel_kg * f.wtt_co2e_kg_per_unit AS wtt,
           b.fuel_kg * f.ttw_co2_kg_per_unit AS ttw_co2,
           (f.is_disaggregation_verified AND f.rfi_co2_basis IN ('SOURCE_EXACT','STOICH_3_16_REF')
            AND f.ttw_co2_kg_per_unit IS NOT NULL) AS rf_ok,
           CASE WHEN b.flight_purpose = 'DEDICATED_FREIGHTER' THEN b.cargo_kg IS NOT NULL
                ELSE b.cargo_kg IS NOT NULL AND b.pax_carried IS NOT NULL END AS load_ok,
           coalesce(b.pax_carried, 0) * r.pax_mass_kg + coalesce(b.seats, 0) * coalesce(r.seat_struct_mass_kg, 0)
             + coalesce(b.cargo_kg, 0) AS mass_total
    FROM em_base b
    JOIN silver_star.dim_factor_set f ON list_contains($factors, f.factor_sk) AND f.basis = 'FUEL'
    JOIN silver_star.dim_allocation_rule r ON r.rule_code =
         CASE WHEN b.flight_purpose = 'DEDICATED_FREIGHTER' THEN 'FREIGHTER_100' END
      OR (b.flight_purpose <> 'DEDICATED_FREIGHTER' AND r.rule_code IN ('IATA_EQUAL_MASS','ICAO_PLUS_50KG_SEAT'))
    WHERE b.fuel_kg IS NOT NULL AND f.ttw_co2e_kg_per_unit IS NOT NULL AND f.wtt_co2e_kg_per_unit IS NOT NULL
), y AS (
    SELECT *, (ttw + wtt)::DECIMAL(24,8) AS total,
           CASE WHEN NOT load_ok THEN NULL WHEN rule_code = 'FREIGHTER_100' THEN 1.0
                WHEN mass_total > 0 THEN cargo_kg / mass_total END AS s_belly
    FROM x
), z AS (
    SELECT *, IF(s_belly IS NULL, NULL, (total * s_belly)::DECIMAL(24,8)) AS belly
    FROM y
)
SELECT leg_key, $run AS calc_run_id, factor_sk, alloc_rule_sk, dep_date_sk // 100 AS dep_month_sk,
       seats AS seats_installed, pax_carried, 0 AS disclosure_sk, TRUE AS contains_odbl_derived,
       'B' AS iso14083_option, is_normative,
       IF(belly IS NULL, NULL, total - belly) AS pax_kg, belly AS belly_kg, total AS total_kg,
       ttw_co2::DECIMAL(24,8) AS ttw_co2_kg, ttw::DECIMAL(24,8) AS ttw_no_rf_kg, wtt::DECIMAL(24,8) AS wtt_no_rf_kg,
       IF(rf_ok, (ttw + (rf_co2_multiplier - 1) * ttw_co2)::DECIMAL(24,8), NULL) AS ttw_with_rf_kg,
       IF(rf_ok, wtt::DECIMAL(24,8), NULL) AS wtt_with_rf_kg,
       IF(belly IS NOT NULL AND cargo_kg * gcd_km > 0 AND intensity_null_reason IS NULL,
          belly * 1000 / (cargo_kg / 1000 * gcd_km), NULL) AS intensity_g_per_tkm,
       -- Transport work only for legs with a transport distance, so a route total never divides by a near-zero distance.
       IF(load_ok AND coalesce(intensity_null_reason, 'OBSERVED_SEGMENT_ONLY') = 'OBSERVED_SEGMENT_ONLY', cargo_kg / 1000 * gcd_km, NULL) AS freight_tkm,
       fuel_model_code, 'mid' AS fuel_scenario, fuel_model_class,
       IF(load_ok, IF(is_observed, 'OBSERVED', 'PRIOR'), 'MISSING') AS load_basis,
       IF(load_ok, load_prior_ref, NULL) AS load_prior_ref,
       IF(load_ok, cargo_kg, NULL) AS cargo_kg, gcd_km AS distance_km,
       IF(load_ok, load_grain, NULL) AS load_grain, IF(load_ok, cargo_grain, NULL) AS cargo_grain, IF(load_ok, load_source, NULL) AS load_source,
       IF(load_ok, load_ref_period, NULL) AS load_ref_period, IF(load_ok, load_sample_departures, NULL) AS load_sample_departures,
       IF(load_ok, is_default_load, FALSE) AS is_default_load, IF(load_ok, seat_basis, NULL) AS seat_basis, IF(load_ok, load_cell_skipped, FALSE) AS load_cell_skipped,
       IF(load_ok AND pax_carried > 0 AND coalesce(intensity_null_reason, 'OBSERVED_SEGMENT_ONLY') = 'OBSERVED_SEGMENT_ONLY', pax_carried * gcd_km, NULL) AS pax_km,
       intensity_null_reason,
       IF(load_ok AND pax_carried * gcd_km > 0 AND belly IS NOT NULL AND intensity_null_reason IS NULL,
          (total - belly) * 1000 / (pax_carried * gcd_km), NULL) AS intensity_g_per_pkm
FROM z;

-- Isolated DESNZ fuel comparison. Never feeds the primary row.
INSERT INTO silver_star.fact_leg_emissions_defra_cmp BY NAME
SELECT b.leg_key, $run AS calc_run_id, 'FUEL' AS basis,
       (b.fuel_kg * (f.ttw_co2e_kg_per_unit + f.wtt_co2e_kg_per_unit))::DECIMAL(24,8) AS wtw_no_rf_kg,
       f.factor_sk, NULL::DOUBLE AS distance_km, b.fuel_model_code, 'mid' AS fuel_scenario
FROM em_base b, silver_star.dim_factor_set f
WHERE f.factor_sk = $desnz AND b.fuel_kg IS NOT NULL
  AND f.ttw_co2e_kg_per_unit IS NOT NULL AND f.wtt_co2e_kg_per_unit IS NOT NULL;

-- DESNZ distance fallback for legs without any fuel number. The published
-- per-unit totals already include route detour, so no uplift is added. Freighters
-- use tonne.km, passenger legs use passenger.km. UK short-haul and long-haul bands
-- have no verified boundary and stay unmapped. Every DISTANCE leg gets one status
-- row, so a missing result always has a recorded reason and is never zero.
CREATE TEMP TABLE em_dist AS
SELECT b.*, f.factor_sk, f.ttw_co2e_kg_per_unit AS ttw_f, f.wtt_co2e_kg_per_unit AS wtt_f,
       b.flight_purpose = 'DEDICATED_FREIGHTER' AS is_freight,
       IF(b.flight_purpose = 'DEDICATED_FREIGHTER', b.cargo_kg / 1000 * b.gcd_km,
          b.pax_carried * b.gcd_km) AS units,
       CASE WHEN b.origin_country IS NULL OR b.dest_country IS NULL THEN NULL
            WHEN b.origin_country = 'GB' AND b.dest_country = 'GB' THEN 'Domestic, to/from UK'
            WHEN 'GB' NOT IN (b.origin_country, b.dest_country) THEN 'International, to/from non-UK' END AS band,
       (b.origin_country IS NOT NULL AND b.dest_country IS NOT NULL
        AND 'GB' IN (b.origin_country, b.dest_country)
        AND NOT (b.origin_country = 'GB' AND b.dest_country = 'GB')) AS uk_unmapped
FROM em_base b
LEFT JOIN silver_star.dim_factor_set f ON f.standard_id = $desnz_standard
 AND f.basis = IF(b.flight_purpose = 'DEDICATED_FREIGHTER', 'TKM', 'PKM')
 AND f.distance_band = CASE WHEN b.origin_country = 'GB' AND b.dest_country = 'GB' THEN 'Domestic, to/from UK'
                            WHEN b.origin_country IS NOT NULL AND b.dest_country IS NOT NULL
                             AND 'GB' NOT IN (b.origin_country, b.dest_country) THEN 'International, to/from non-UK' END
WHERE b.fuel_kg IS NULL AND b.fuel_model_code = 'DISTANCE';

CREATE TEMP TABLE em_fallback AS
SELECT * FROM em_dist
WHERE factor_sk IS NOT NULL AND wtt_f IS NOT NULL AND units > 0 AND gcd_km > 0
  AND CASE WHEN is_freight THEN cargo_kg IS NOT NULL ELSE pax_carried IS NOT NULL AND cargo_kg IS NOT NULL END;

INSERT INTO silver_star.fact_leg_fallback_status BY NAME
SELECT d.leg_key, $run AS calc_run_id, IF(e.leg_key IS NULL, 'NOT_QUANTIFIED', 'EMITTED') AS status,
       CASE WHEN e.leg_key IS NOT NULL THEN NULL
            WHEN d.origin_country IS NULL OR d.dest_country IS NULL THEN 'AIRPORT_COUNTRY_UNKNOWN'
            WHEN d.uk_unmapped THEN 'UK_BAND_BOUNDARY_UNVERIFIED'
            WHEN d.gcd_km IS NULL OR d.gcd_km <= 0 THEN 'NO_DISTANCE'
            WHEN d.cargo_kg IS NULL OR (NOT d.is_freight AND d.pax_carried IS NULL) THEN 'NO_LOAD_PRIOR'
            WHEN d.factor_sk IS NULL OR d.wtt_f IS NULL THEN 'NO_FACTOR_ROW'
            ELSE 'OTHER' END AS reason
FROM em_dist d LEFT JOIN em_fallback e USING (leg_key);

INSERT INTO silver_star.fact_leg_emissions_defra_cmp BY NAME
SELECT leg_key, $run AS calc_run_id, IF(is_freight, 'TKM', 'PKM') AS basis,
       (units * (ttw_f + wtt_f))::DECIMAL(24,8) AS wtw_no_rf_kg,
       factor_sk, gcd_km AS distance_km, fuel_model_code, 'mid' AS fuel_scenario
FROM em_fallback;

INSERT INTO silver_star.fact_leg_emissions_allocation BY NAME
SELECT e.leg_key, $run AS calc_run_id, e.factor_sk, r.alloc_rule_sk, e.dep_date_sk // 100 AS dep_month_sk,
       e.seats AS seats_installed, IF(e.is_freight, NULL, e.pax_carried) AS pax_carried, 0 AS disclosure_sk,
       TRUE AS contains_odbl_derived, IF(e.is_freight, 'C', 'C') AS iso14083_option, FALSE AS is_normative,
       IF(e.is_freight, 0, e.units * (e.ttw_f + e.wtt_f))::DECIMAL(24,8) AS pax_kg,
       IF(e.is_freight, e.units * (e.ttw_f + e.wtt_f), 0)::DECIMAL(24,8) AS belly_kg,
       (e.units * (e.ttw_f + e.wtt_f))::DECIMAL(24,8) AS total_kg, NULL::DECIMAL(24,8) AS ttw_co2_kg,
       (e.units * e.ttw_f)::DECIMAL(24,8) AS ttw_no_rf_kg, (e.units * e.wtt_f)::DECIMAL(24,8) AS wtt_no_rf_kg,
       NULL::DECIMAL(24,8) AS ttw_with_rf_kg, NULL::DECIMAL(24,8) AS wtt_with_rf_kg,
       IF(e.is_freight, (e.ttw_f + e.wtt_f) * 1000, NULL) AS intensity_g_per_tkm,
       IF(e.is_freight, e.units, NULL) AS freight_tkm,
       e.fuel_model_code, 'mid' AS fuel_scenario, 'FALLBACK' AS fuel_model_class,
       IF(e.is_observed, 'OBSERVED', 'PRIOR') AS load_basis, e.load_prior_ref, e.cargo_kg,
       e.gcd_km AS distance_km, IF(e.is_freight, NULL, e.units) AS pax_km,
       IF(e.is_freight, NULL, (e.ttw_f + e.wtt_f) * 1000) AS intensity_g_per_pkm,
       TRUE AS is_fallback_distance,
       e.load_grain, e.cargo_grain, e.load_source, e.load_ref_period, e.load_sample_departures, e.is_default_load, e.seat_basis, e.load_cell_skipped
FROM em_fallback e
JOIN silver_star.dim_allocation_rule r ON r.rule_code = IF(e.is_freight, 'FREIGHTER_100', 'IATA_EQUAL_MASS');
