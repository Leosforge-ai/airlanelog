-- Left joins preserve incomplete candidates for QA. No natural aircraft identifiers.
CREATE OR REPLACE VIEW silver_star.v_candidate_base AS
SELECT a.*, m.leg_build_run_id, m.primary_factor_sk, m.approved_disclosure_sk,
       m.run_status, r.rule_code, l.dep_date_sk, l.dep_ts_utc, l.flight_purpose,
       IF(l.origin_airport_sk <> -1, l.origin_airport_sk, coalesce(l.origin_airport_inferred_sk, -1)) AS origin_airport_sk,
       IF(l.dest_airport_sk <> -1, l.dest_airport_sk, coalesce(l.dest_airport_inferred_sk, -1)) AS dest_airport_sk,
       coalesce(l.origin_source, 'NONE') AS origin_source, coalesce(l.dest_source, 'NONE') AS dest_source,
       l.origin_missing_km, l.dest_missing_km, l.ocean_gap_share_pct,
       ac.aircraft_sk,
       l.operator_sk, ac.doc8643_typecode, ty.body_class, f.standard_id AS factor_standard, f.version AS factor_version,
       (l.is_commercial AND NOT l.is_surface
        AND l.flight_purpose IN ('SCHEDULED_PAX_BELLY','DEDICATED_FREIGHTER','COMBI','DIVERSION'))
          AS eligible,
       (a.factor_sk = m.primary_factor_sk AND a.is_normative) AS is_primary,
       (r.rule_code = CASE WHEN l.flight_purpose = 'DEDICATED_FREIGHTER'
                           THEN 'FREIGHTER_100' ELSE 'IATA_EQUAL_MASS' END) AS is_default_rule,
       a.ttw_no_rf_kg + a.wtt_no_rf_kg AS wtw_no_rf_kg,
       f.basis, f.rf_co2_multiplier, f.is_disaggregation_verified, f.rfi_co2_basis,
       fe.gap_interpolated_pct AS fe_gap_interpolated_pct, fe.bad_point_pct AS fe_bad_point_pct,
       fe.tas_source AS fe_tas_source, fe.mass0_converged AS fe_mass0_converged,
       fe.is_payload_capped AS fe_is_payload_capped, fe.load_prior_ref AS fe_payload_prior_ref,
       fe.fuel_scale AS fe_fuel_scale, fe.fuel_comparable AS fe_fuel_comparable, fe.fuel_model_unc_pct AS fe_model_unc_pct,
       fe.fuel_kg_low AS fe_fuel_kg_low, coalesce(fl.fuel_kg_mid, fe.fuel_kg_mid) AS fe_fuel_kg_mid, fe.fuel_kg_high AS fe_fuel_kg_high,
       fl.load_fraction AS fuel_load_fraction, coalesce(fl.load_source, 'DEFAULT_LOAD_FRACTION') AS fuel_load_source,
       d.disclosure_sk IS NOT NULL AS disclosure_found, d.disclosure_value,
       -- A leg whose primary intensity is above a plausibility limit (seeds/intensity.toml) under either allocation method in Gold is withheld whole:
       -- every row of it carries the reason and v_publishable leaves it out, so the totals and the intensities cover the same legs.
       IF(ol.leg_key IS NOT NULL, 'INTENSITY_OVER_LIMIT', NULL) AS withheld_reason
FROM silver_star.fact_leg_emissions_allocation a
LEFT JOIN silver_star.dim_run_manifest m ON m.run_id = a.calc_run_id
LEFT JOIN silver_star.fact_flight_leg l
  ON l.leg_key = a.leg_key AND l.leg_build_run_id = m.leg_build_run_id
LEFT JOIN silver_star.dim_aircraft_scd2 ac ON ac.aircraft_version_sk = l.aircraft_version_sk
LEFT JOIN silver_star.dim_aircraft_type ty ON ty.doc8643_typecode = ac.doc8643_typecode
LEFT JOIN silver_star.dim_allocation_rule r USING (alloc_rule_sk)
LEFT JOIN silver_star.dim_factor_set f USING (factor_sk)
LEFT JOIN silver_star.dim_disclosure d USING (disclosure_sk)
LEFT JOIN silver_star.fact_leg_fuel_estimate fe
  ON fe.leg_key = a.leg_key AND fe.calc_run_id = a.calc_run_id AND fe.fuel_model_code = a.fuel_model_code
LEFT JOIN silver_star.fact_leg_fuel_load fl ON fl.leg_key = a.leg_key AND fl.calc_run_id = a.calc_run_id
LEFT JOIN (
    SELECT x.leg_key, x.calc_run_id
    FROM silver_star.fact_leg_emissions_allocation x
    JOIN silver_star.dim_run_manifest xm ON xm.run_id = x.calc_run_id
    JOIN silver_star.fact_flight_leg xl ON xl.leg_key = x.leg_key AND xl.leg_build_run_id = xm.leg_build_run_id
    JOIN silver_star.dim_allocation_rule xr ON xr.alloc_rule_sk = x.alloc_rule_sk
    WHERE x.factor_sk = xm.primary_factor_sk AND x.is_normative
      AND xr.rule_code IN (CASE WHEN xl.flight_purpose = 'DEDICATED_FREIGHTER' THEN 'FREIGHTER_100' ELSE 'IATA_EQUAL_MASS' END, 'ICAO_PLUS_50KG_SEAT')
      AND (x.intensity_g_per_tkm > __LIMIT_TKM__ OR x.intensity_g_per_pkm > __LIMIT_PKM__)
    GROUP BY x.leg_key, x.calc_run_id
) ol ON ol.leg_key = a.leg_key AND ol.calc_run_id = a.calc_run_id;

-- Each kind of filled-in value as a flag (see airlanelog.disclosure, the only list).
CREATE OR REPLACE VIEW silver_star.v_candidate_flagged AS
SELECT *, __FILL_KINDS__ AS fill_kinds FROM silver_star.v_candidate_base;

-- Load envelope (empty to full aircraft), quantified relative uncertainty and quality grade.
-- Seeded by seeds/fuel_uncertainty.toml. See docs/METHODOLOGY.md, uncertainty and accuracy.
CREATE OR REPLACE VIEW silver_star.v_candidate AS
SELECT *,__BAND_COLUMNS__
FROM silver_star.v_candidate_flagged;

-- Hash typed rows independently, preserving multiplicity regardless of scan order.
CREATE OR REPLACE VIEW control.run_digest AS
WITH records AS (
    SELECT r.run_id, 'manifest' AS kind, sha256(to_json(r)) AS digest
    FROM (SELECT * EXCLUDE(run_status) FROM silver_star.dim_run_manifest) r
    UNION ALL SELECT r.run_id,'source',sha256(to_json(b)) FROM silver_star.dim_run_manifest r
        JOIN bronze.ingestion_manifest b ON b.run_id=r.ingestion_id
    UNION ALL SELECT r.run_id,'leg',sha256(to_json(l)||coalesce(to_json(a),''))
        FROM silver_star.dim_run_manifest r JOIN silver_star.fact_flight_leg l USING(leg_build_run_id)
        LEFT JOIN silver_star.dim_aircraft_scd2 a USING(aircraft_version_sk)
    UNION ALL SELECT calc_run_id,'allocation',sha256(to_json(c))
        FROM (SELECT * EXCLUDE(run_status) FROM silver_star.v_candidate) c
    UNION ALL SELECT calc_run_id,'fuel',sha256(to_json(f)) FROM silver_star.fact_leg_fuel_estimate f
    UNION ALL SELECT calc_run_id,'fuel_load',sha256(to_json(f)) FROM silver_star.fact_leg_fuel_load f
    UNION ALL SELECT calc_run_id,'comparison',sha256(to_json(d)) FROM silver_star.fact_leg_emissions_defra_cmp d
    UNION ALL SELECT calc_run_id,'qa',sha256(to_json(q)) FROM silver_star.fact_pipeline_qa q
    UNION ALL SELECT calc_run_id,'region',sha256(to_json(g)) FROM silver_star.fact_region_gate g
)
SELECT run_id AS calc_run_id, sha256(string_agg(kind||digest,'' ORDER BY kind,digest)) AS digest
FROM records GROUP BY run_id;

-- One row per commercial airborne leg with its region and unknown-key flags, observed and
-- with route-table inference. Regions come from seeds/regions.toml via silver_star.dim_region.
CREATE OR REPLACE VIEW control.leg_region AS
SELECT r.run_id AS calc_run_id, l.leg_key,
       CASE WHEN ro.region IS NULL OR rd.region IS NULL THEN 'UNKNOWN'
            WHEN pr.region IS NOT NULL THEN pr.region
            WHEN ro.region = rd.region THEN ro.region ELSE 'INTERREGIONAL' END AS region,
       (a.aircraft_sk = -1 OR l.origin_airport_sk = -1 OR l.dest_airport_sk = -1) AS unknown_observed,
       (a.aircraft_sk = -1
        OR (l.origin_airport_sk = -1 AND l.origin_airport_inferred_sk IS NULL)
        OR (l.dest_airport_sk = -1 AND l.dest_airport_inferred_sk IS NULL)) AS unknown_with_inferred,
       (l.origin_airport_sk <> -1 AND l.dest_airport_sk <> -1) AS both_observed,
       ((l.origin_airport_sk <> -1 OR l.origin_airport_inferred_sk IS NOT NULL)
        AND (l.dest_airport_sk <> -1 OR l.dest_airport_inferred_sk IS NOT NULL)) AS both_with_inferred,
       coalesce(l.inference_mode = 'NEITHER_OBSERVED', FALSE) AS inferred_by_neither
FROM silver_star.dim_run_manifest r
JOIN silver_star.fact_flight_leg l USING (leg_build_run_id)
LEFT JOIN silver_star.dim_aircraft_scd2 a USING (aircraft_version_sk)
LEFT JOIN silver_stg.flight_legs_stitched s USING (leg_build_run_id, leg_key)
LEFT JOIN silver_star.dim_region ro ON ro.continent = s.origin_region
LEFT JOIN silver_star.dim_region rd ON rd.continent = s.dest_region
LEFT JOIN silver_star.dim_region_pair pr ON pr.continent_a = s.origin_region AND pr.continent_b = s.dest_region
WHERE l.is_commercial AND NOT l.is_surface;

-- Gate 2 per region at the seed threshold. Observed, observed plus inferred, and observed plus
-- inferred without the NEITHER_OBSERVED mode are all reported. The seed names the judged basis and
-- whether the NEITHER_OBSERVED mode counts toward it.
CREATE OR REPLACE VIEW control.region_gate_calc AS
WITH policy AS (SELECT * FROM control.region_policy),
g AS (
    SELECT calc_run_id, region, count(*) AS legs,
           countif(unknown_observed) AS unknown_observed,
           countif(unknown_with_inferred) AS unknown_with_inferred,
           countif(IF(inferred_by_neither, unknown_observed, unknown_with_inferred)) AS unknown_without_neither,
           countif(inferred_by_neither AND unknown_observed AND NOT unknown_with_inferred) AS neither_inferred_legs,
           countif(both_observed) AS both_observed, countif(both_with_inferred) AS both_with_inferred
    FROM control.leg_region GROUP BY calc_run_id, region
)
SELECT g.*, 100.0 * unknown_observed / legs AS pct_observed,
       100.0 * unknown_with_inferred / legs AS pct_with_inferred,
       100.0 * unknown_without_neither / legs AS pct_without_neither,
       p.include_neither, p.threshold_pct, p.gate_basis,
       CASE WHEN p.gate_basis = 'OBSERVED' THEN unknown_observed
            WHEN p.include_neither THEN unknown_with_inferred ELSE unknown_without_neither END AS unknown_judged,
       100.0 * (CASE WHEN p.gate_basis = 'OBSERVED' THEN unknown_observed
                     WHEN p.include_neither THEN unknown_with_inferred ELSE unknown_without_neither END)
             / legs <= p.threshold_pct AS passed
FROM g CROSS JOIN policy p;

-- Legs withheld for an intensity above a plausibility limit, against the legs that would otherwise publish (eligible, primary,
-- default rule, in an open region, or in any region when none is open, as for gate 2). One row per region and one overall row (region NULL).
CREATE OR REPLACE VIEW control.withheld_summary AS
WITH legs AS (
    SELECT c.calc_run_id, c.leg_key, lr.region, c.withheld_reason IS NOT NULL AS withheld, coalesce(g.passed, FALSE) AS region_open
    FROM silver_star.v_candidate c
    JOIN control.leg_region lr ON lr.calc_run_id = c.calc_run_id AND lr.leg_key = c.leg_key
    LEFT JOIN control.region_gate_calc g ON g.calc_run_id = c.calc_run_id AND g.region = lr.region
    WHERE c.eligible AND c.is_primary AND c.is_default_rule
), scoped AS (
    SELECT *, bool_or(region_open) OVER (PARTITION BY calc_run_id) AS any_open FROM legs
)
SELECT calc_run_id, region, count(DISTINCT leg_key) AS legs, count(DISTINCT leg_key) FILTER (WHERE withheld) AS withheld_legs
FROM scoped WHERE region_open OR NOT any_open
GROUP BY GROUPING SETS ((calc_run_id, region), (calc_run_id));

CREATE OR REPLACE VIEW silver_star.v_publishable AS
SELECT c.leg_key, c.aircraft_sk, c.calc_run_id, c.dep_ts_utc,
       c.origin_airport_sk, c.dest_airport_sk, c.wtw_no_rf_kg,
       c.disclosure_value, c.rule_code, c.is_default_rule, c.freight_tkm, c.belly_kg,
       c.origin_source, c.dest_source, c.pax_kg, c.pax_km, c.operator_sk, c.doc8643_typecode, c.body_class, c.fuel_model_class,
       c.load_basis, c.load_prior_ref, c.factor_standard, c.factor_version,
       c.is_disaggregation_verified, c.intensity_g_per_tkm, c.intensity_g_per_pkm, c.fill_kinds,
       c.fuel_quality_grade, c.fuel_rel_uncertainty_pct, c.wtw_low_kg, c.wtw_high_kg, c.fuel_partial_shortfall_pct,
       c.intensity_pkm_rel_uncertainty_pct, c.intensity_tkm_rel_uncertainty_pct,
       c.load_grain, c.load_source, c.load_ref_period, c.load_sample_departures, c.is_default_load, c.seat_basis,
       c.intensity_null_reason, c.fuel_load_source, c.fuel_load_fraction, c.ocean_gap_share_pct,
       IF(c.origin_source = 'OBSERVED_SNAP' AND c.dest_source = 'OBSERVED_SNAP', 'FULL_LEG', 'OBSERVED_SEGMENT_ONLY')
           AS fuel_track_coverage
FROM silver_star.v_candidate c
JOIN (SELECT calc_run_id FROM control.qa_binding JOIN control.run_digest USING(calc_run_id,digest)) bound USING(calc_run_id)
JOIN silver_star.current_release USING (dep_date_sk, calc_run_id)
JOIN (
    SELECT calc_run_id FROM silver_star.fact_pipeline_qa
    GROUP BY calc_run_id
    HAVING count(*) = 14 AND bool_and(passed OR severity = 'WARNING')
) checked USING (calc_run_id)
WHERE c.run_status = 'APPROVED' AND c.eligible AND c.is_primary AND c.fuel_scenario = 'mid' AND c.withheld_reason IS NULL
  AND c.is_disaggregation_verified IS TRUE
  AND EXISTS (SELECT 1 FROM control.leg_region lr
              JOIN silver_star.fact_region_gate g ON g.calc_run_id = lr.calc_run_id AND g.region = lr.region AND g.passed
              WHERE lr.calc_run_id = c.calc_run_id AND lr.leg_key = c.leg_key)
  AND c.disclosure_found AND c.disclosure_sk = coalesce(c.approved_disclosure_sk, 0)
  AND (c.disclosure_sk <> 0 OR c.disclosure_value IS NULL);

CREATE OR REPLACE VIEW gold.v_agent_iata_current AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, origin_source, dest_source, fuel_track_coverage, fill_kinds,
       fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg, fuel_partial_shortfall_pct, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE rule_code = 'IATA_EQUAL_MASS';

CREATE OR REPLACE VIEW gold.v_agent_icao_cmp AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, origin_source, dest_source, fuel_track_coverage, fill_kinds,
       fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg, fuel_partial_shortfall_pct, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE rule_code = 'ICAO_PLUS_50KG_SEAT';

CREATE OR REPLACE VIEW gold.mart_leg_emissions_current AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, origin_source, dest_source, fuel_track_coverage, fill_kinds,
       fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg, fuel_partial_shortfall_pct, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE is_default_rule;

CREATE OR REPLACE VIEW gold.mart_route_intensity_monthly AS
-- Full-leg observations only: a leg with an inferred or missing end never enters an intensity.
SELECT calc_run_id, date_trunc('month', dep_ts_utc AT TIME ZONE 'UTC') AS dep_month,
       origin_airport_sk, dest_airport_sk, rule_code,
       sum(belly_kg) * 1000 / sum(freight_tkm) AS intensity_g_per_tkm,
       count(*) AS legs, count(*) FILTER (WHERE fuel_track_coverage <> 'FULL_LEG') AS legs_observed_segment_only,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'A') / count(*) AS pct_grade_a,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'B') / count(*) AS pct_grade_b,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'C') / count(*) AS pct_grade_c,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'D') / count(*) AS pct_grade_d,
       sum(p.wtw_low_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_low_kg,
       sum(p.wtw_high_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_high_kg,
       __PCT_FILL_p__
FROM silver_star.v_publishable p
WHERE is_default_rule AND freight_tkm > 0 AND belly_kg IS NOT NULL AND fuel_track_coverage = 'FULL_LEG'
GROUP BY ALL;

CREATE OR REPLACE VIEW gold.mart_iso14083_disclosure AS
SELECT leg_key, calc_run_id, origin_source, dest_source, fuel_track_coverage, fill_kinds, fuel_quality_grade, disclosure_value
FROM gold.mart_leg_emissions_current;

CREATE OR REPLACE VIEW gold.mart_defra_reconciliation AS
SELECT g.leg_key, g.calc_run_id, g.origin_source, g.dest_source, g.fuel_track_coverage, g.fill_kinds, g.fuel_quality_grade,
       g.wtw_no_rf_kg, d.wtw_no_rf_kg AS defra_wtw_no_rf_kg
FROM gold.mart_leg_emissions_current g
JOIN silver_star.fact_leg_emissions_defra_cmp d USING (leg_key, calc_run_id)
WHERE d.basis = 'FUEL';

CREATE OR REPLACE VIEW gold.mart_audit_lineage_export AS
SELECT leg_key, aircraft_sk, calc_run_id, origin_source, dest_source, fuel_track_coverage, fill_kinds, fuel_quality_grade
FROM gold.mart_leg_emissions_current;

-- Estimate flags per leg. Intensities are modelled from priors unless load_basis says
-- OBSERVED, and stay NULL when a load is missing.
CREATE OR REPLACE VIEW gold.mart_leg_flags_current AS
SELECT leg_key, aircraft_sk, calc_run_id, wtw_no_rf_kg, fuel_model_class, load_basis,
       load_prior_ref, factor_standard, factor_version, origin_source, dest_source,
       fuel_track_coverage, fill_kinds, fuel_quality_grade, fuel_rel_uncertainty_pct, wtw_low_kg, wtw_high_kg,
       fuel_partial_shortfall_pct, load_grain, load_source, load_ref_period, load_sample_departures, seat_basis,
       intensity_null_reason, fuel_load_source, fuel_load_fraction, ocean_gap_share_pct, is_disaggregation_verified AS is_factor_verified,
       intensity_g_per_pkm AS intensity_g_per_pkm_modelled,
       intensity_g_per_tkm AS intensity_g_per_tkm_modelled,
       intensity_pkm_rel_uncertainty_pct, intensity_tkm_rel_uncertainty_pct
FROM silver_star.v_publishable WHERE is_default_rule;

CREATE OR REPLACE VIEW gold.mart_emissions_by_operator_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.operator_sk, o.icao_airline_code, count(*) AS legs,
       count(*) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS legs_observed_segment_only,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_kg,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS wtw_observed_segment_only_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified,
       100.0 * count(*) FILTER (WHERE 'CALLSIGN_ROUTE_TABLE' IN (p.origin_source, p.dest_source)) / count(*) AS pct_endpoint_inferred,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'A') / count(*) AS pct_grade_a,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'B') / count(*) AS pct_grade_b,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'C') / count(*) AS pct_grade_c,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'D') / count(*) AS pct_grade_d,
       sum(p.wtw_low_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_low_kg,
       sum(p.wtw_high_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_high_kg,
       __PCT_FILL_p__
FROM silver_star.v_publishable p
LEFT JOIN silver_star.dim_operator_scd2 o USING (operator_sk)
WHERE p.is_default_rule GROUP BY ALL;

-- One row per published leg for route comparison over several days (R1). The route is the airport pair as ICAO codes with the direction kept and a
-- direction-free key; the operator is the ICAO airline designator the callsign prefix names, the type its ICAO designator. A leg whose type or length of
-- gap makes it not comparable stays in the mart with comparable = FALSE, so totals can include it and comparisons can leave it out. No icao24,
-- registration or callsign; aircraft_sk is the independent surrogate, there only so that a window can count distinct aircraft.
CREATE OR REPLACE VIEW gold.mart_leg_route_current AS
SELECT p.leg_key, p.aircraft_sk, p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       oa.icao_code AS origin_icao, da.icao_code AS dest_icao,
       IF(oa.icao_code IS NULL OR da.icao_code IS NULL, NULL, least(oa.icao_code, da.icao_code) || '-' || greatest(oa.icao_code, da.icao_code)) AS route_key,
       p.doc8643_typecode, p.body_class, o.icao_airline_code AS operator_icao,
       p.origin_source, p.dest_source, p.fuel_track_coverage, p.fill_kinds, p.fuel_quality_grade,
       NOT list_contains(p.fill_kinds, 'NOT_COMPARABLE') AS comparable, p.load_basis, p.intensity_null_reason,
       p.wtw_no_rf_kg, p.wtw_low_kg, p.wtw_high_kg, p.fuel_rel_uncertainty_pct,
       p.intensity_g_per_pkm AS intensity_g_per_pkm_modelled, p.intensity_g_per_tkm AS intensity_g_per_tkm_modelled
FROM silver_star.v_publishable p
LEFT JOIN silver_star.dim_airport oa ON oa.airport_sk = p.origin_airport_sk AND p.origin_airport_sk <> -1
LEFT JOIN silver_star.dim_airport da ON da.airport_sk = p.dest_airport_sk AND p.dest_airport_sk <> -1
LEFT JOIN silver_star.dim_operator_scd2 o ON o.operator_sk = p.operator_sk AND p.operator_sk <> -1
WHERE p.is_default_rule;

CREATE OR REPLACE VIEW gold.mart_emissions_by_route_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.origin_airport_sk, p.dest_airport_sk, oa.icao_code AS origin_icao, da.icao_code AS dest_icao,
       count(*) AS legs,
       count(*) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS legs_observed_segment_only,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_kg,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS wtw_observed_segment_only_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified,
       100.0 * count(*) FILTER (WHERE 'CALLSIGN_ROUTE_TABLE' IN (p.origin_source, p.dest_source)) / count(*) AS pct_endpoint_inferred,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'A') / count(*) AS pct_grade_a,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'B') / count(*) AS pct_grade_b,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'C') / count(*) AS pct_grade_c,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'D') / count(*) AS pct_grade_d,
       sum(p.wtw_low_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_low_kg,
       sum(p.wtw_high_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_high_kg,
       __PCT_FILL_p__
FROM silver_star.v_publishable p
LEFT JOIN silver_star.dim_airport oa ON oa.airport_sk = p.origin_airport_sk
LEFT JOIN silver_star.dim_airport da ON da.airport_sk = p.dest_airport_sk
WHERE p.is_default_rule GROUP BY ALL;

CREATE OR REPLACE VIEW gold.mart_emissions_by_type_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.doc8643_typecode, p.body_class, count(*) AS legs,
       count(*) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS legs_observed_segment_only,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_kg,
       sum(p.wtw_no_rf_kg) FILTER (WHERE p.fuel_track_coverage <> 'FULL_LEG') AS wtw_observed_segment_only_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified,
       100.0 * count(*) FILTER (WHERE 'CALLSIGN_ROUTE_TABLE' IN (p.origin_source, p.dest_source)) / count(*) AS pct_endpoint_inferred,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'A') / count(*) AS pct_grade_a,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'B') / count(*) AS pct_grade_b,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'C') / count(*) AS pct_grade_c,
       100.0 * count(*) FILTER (WHERE p.fuel_quality_grade = 'D') / count(*) AS pct_grade_d,
       sum(p.wtw_low_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_low_kg,
       sum(p.wtw_high_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') AS wtw_full_leg_high_kg,
       __PCT_FILL_p__,
       sum(p.belly_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') * 1000
           / nullif(sum(p.freight_tkm) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG'), 0) AS intensity_g_per_tkm_modelled,
       sum(p.pax_kg) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG') * 1000
           / nullif(sum(p.pax_km) FILTER (WHERE p.fuel_track_coverage = 'FULL_LEG'), 0) AS intensity_g_per_pkm_modelled
FROM silver_star.v_publishable p
WHERE p.is_default_rule GROUP BY ALL;

-- Coverage of the published run: legs without inputs never receive a zero.
CREATE OR REPLACE VIEW gold.mart_run_coverage AS
SELECT m.run_id AS calc_run_id, count(*) AS eligible_legs,
       count(*) FILTER (WHERE l.leg_key IN (SELECT leg_key FROM silver_star.v_publishable
                                            WHERE calc_run_id = m.run_id)) AS legs_with_emissions
FROM silver_star.dim_run_manifest m
JOIN silver_star.fact_flight_leg l USING (leg_build_run_id)
WHERE m.run_id IN (SELECT calc_run_id FROM silver_star.v_publishable)
  AND l.is_commercial AND NOT l.is_surface GROUP BY m.run_id;

-- Capture only packaged definitions immediately after installing them.
INSERT OR REPLACE INTO control.gold_contract
SELECT view_name, sql FROM duckdb_views()
WHERE database_name=current_database() AND schema_name='gold' AND view_name IN
('v_agent_iata_current','v_agent_icao_cmp','mart_leg_emissions_current','mart_route_intensity_monthly',
 'mart_iso14083_disclosure','mart_defra_reconciliation','mart_audit_lineage_export',
 'mart_leg_flags_current','mart_emissions_by_operator_day','mart_emissions_by_route_day',
 'mart_emissions_by_type_day','mart_run_coverage','mart_leg_route_current');

-- Diagnostic report, regions plus a global total. gate2_pct and both_airports_pct stay
-- observed-only, the *_with_inferred columns add the route-table result.
CREATE OR REPLACE VIEW control.gate2_by_region AS
SELECT calc_run_id, region, legs, unknown_observed AS unknown_legs, pct_observed AS gate2_pct,
       100.0 * both_observed / legs AS both_airports_pct,
       unknown_with_inferred AS unknown_legs_with_inferred, pct_with_inferred AS gate2_pct_with_inferred,
       100.0 * both_with_inferred / legs AS both_airports_with_inferred_pct, passed AS region_open,
       neither_inferred_legs, pct_without_neither AS gate2_pct_with_inferred_without_neither
FROM control.region_gate_calc
UNION ALL
SELECT calc_run_id, 'GLOBAL', sum(legs), sum(unknown_observed), 100.0 * sum(unknown_observed) / sum(legs),
       100.0 * sum(both_observed) / sum(legs), sum(unknown_with_inferred),
       100.0 * sum(unknown_with_inferred) / sum(legs), 100.0 * sum(both_with_inferred) / sum(legs), NULL,
       sum(neither_inferred_legs), 100.0 * sum(unknown_without_neither) / sum(legs)
FROM control.region_gate_calc GROUP BY calc_run_id;
