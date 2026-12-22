-- Left joins preserve incomplete candidates for QA. No natural aircraft identifiers.
CREATE OR REPLACE VIEW silver_star.v_candidate AS
SELECT a.*, m.leg_build_run_id, m.primary_factor_sk, m.approved_disclosure_sk,
       m.run_status, r.rule_code, l.dep_date_sk, l.dep_ts_utc, l.flight_purpose,
       l.origin_airport_sk, l.dest_airport_sk, ac.aircraft_sk,
       l.operator_sk, ac.doc8643_typecode, ty.body_class, f.standard_id AS factor_standard, f.version AS factor_version,
       (l.is_commercial AND NOT l.is_surface
        AND l.flight_purpose IN ('SCHEDULED_PAX_BELLY','DEDICATED_FREIGHTER','COMBI','DIVERSION'))
          AS eligible,
       (a.factor_sk = m.primary_factor_sk AND a.is_normative) AS is_primary,
       (r.rule_code = CASE WHEN l.flight_purpose = 'DEDICATED_FREIGHTER'
                           THEN 'FREIGHTER_100' ELSE 'IATA_EQUAL_MASS' END) AS is_default_rule,
       a.ttw_no_rf_kg + a.wtt_no_rf_kg AS wtw_no_rf_kg,
       f.basis, f.rf_co2_multiplier, f.is_disaggregation_verified, f.rfi_co2_basis,
       d.disclosure_sk IS NOT NULL AS disclosure_found, d.disclosure_value
FROM silver_star.fact_leg_emissions_allocation a
LEFT JOIN silver_star.dim_run_manifest m ON m.run_id = a.calc_run_id
LEFT JOIN silver_star.fact_flight_leg l
  ON l.leg_key = a.leg_key AND l.leg_build_run_id = m.leg_build_run_id
LEFT JOIN silver_star.dim_aircraft_scd2 ac ON ac.aircraft_version_sk = l.aircraft_version_sk
LEFT JOIN silver_star.dim_aircraft_type ty ON ty.doc8643_typecode = ac.doc8643_typecode
LEFT JOIN silver_star.dim_allocation_rule r USING (alloc_rule_sk)
LEFT JOIN silver_star.dim_factor_set f USING (factor_sk)
LEFT JOIN silver_star.dim_disclosure d USING (disclosure_sk);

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
    UNION ALL SELECT calc_run_id,'comparison',sha256(to_json(d)) FROM silver_star.fact_leg_emissions_defra_cmp d
    UNION ALL SELECT calc_run_id,'qa',sha256(to_json(q)) FROM silver_star.fact_pipeline_qa q
)
SELECT run_id AS calc_run_id, sha256(string_agg(kind||digest,'' ORDER BY kind,digest)) AS digest
FROM records GROUP BY run_id;

CREATE OR REPLACE VIEW silver_star.v_publishable AS
SELECT c.leg_key, c.aircraft_sk, c.calc_run_id, c.dep_ts_utc,
       c.origin_airport_sk, c.dest_airport_sk, c.wtw_no_rf_kg,
       c.disclosure_value, c.rule_code, c.is_default_rule, c.freight_tkm, c.belly_kg,
       c.pax_kg, c.pax_km, c.operator_sk, c.doc8643_typecode, c.body_class, c.fuel_model_class,
       c.load_basis, c.load_prior_ref, c.factor_standard, c.factor_version,
       c.is_disaggregation_verified, c.intensity_g_per_tkm, c.intensity_g_per_pkm
FROM silver_star.v_candidate c
JOIN (SELECT calc_run_id FROM control.qa_binding JOIN control.run_digest USING(calc_run_id,digest)) bound USING(calc_run_id)
JOIN silver_star.current_release USING (dep_date_sk, calc_run_id)
JOIN (
    SELECT calc_run_id FROM silver_star.fact_pipeline_qa
    GROUP BY calc_run_id
    HAVING count(*) = 14 AND bool_and(passed OR severity = 'WARNING')
) checked USING (calc_run_id)
WHERE c.run_status = 'APPROVED' AND c.eligible AND c.is_primary AND c.fuel_scenario = 'mid'
  AND c.is_disaggregation_verified IS TRUE
  AND c.disclosure_found AND c.disclosure_sk = coalesce(c.approved_disclosure_sk, 0)
  AND (c.disclosure_sk <> 0 OR c.disclosure_value IS NULL);

CREATE OR REPLACE VIEW gold.v_agent_iata_current AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE rule_code = 'IATA_EQUAL_MASS';

CREATE OR REPLACE VIEW gold.v_agent_icao_cmp AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE rule_code = 'ICAO_PLUS_50KG_SEAT';

CREATE OR REPLACE VIEW gold.mart_leg_emissions_current AS
SELECT leg_key, aircraft_sk, calc_run_id, dep_ts_utc, origin_airport_sk,
       dest_airport_sk, wtw_no_rf_kg, disclosure_value
FROM silver_star.v_publishable WHERE is_default_rule;

CREATE OR REPLACE VIEW gold.mart_route_intensity_monthly AS
SELECT calc_run_id, date_trunc('month', dep_ts_utc AT TIME ZONE 'UTC') AS dep_month,
       origin_airport_sk, dest_airport_sk, rule_code,
       sum(belly_kg) * 1000 / sum(freight_tkm) AS intensity_g_per_tkm
FROM silver_star.v_publishable
WHERE is_default_rule AND freight_tkm > 0 AND belly_kg IS NOT NULL
GROUP BY ALL;

CREATE OR REPLACE VIEW gold.mart_iso14083_disclosure AS
SELECT leg_key, calc_run_id, disclosure_value
FROM gold.mart_leg_emissions_current;

CREATE OR REPLACE VIEW gold.mart_defra_reconciliation AS
SELECT g.leg_key, g.calc_run_id, g.wtw_no_rf_kg, d.wtw_no_rf_kg AS defra_wtw_no_rf_kg
FROM gold.mart_leg_emissions_current g
JOIN silver_star.fact_leg_emissions_defra_cmp d USING (leg_key, calc_run_id)
WHERE d.basis = 'FUEL';

CREATE OR REPLACE VIEW gold.mart_audit_lineage_export AS
SELECT leg_key, aircraft_sk, calc_run_id
FROM gold.mart_leg_emissions_current;

-- Estimate flags per leg. Intensities are modelled from priors unless load_basis says
-- OBSERVED, and stay NULL when a load is missing.
CREATE OR REPLACE VIEW gold.mart_leg_flags_current AS
SELECT leg_key, aircraft_sk, calc_run_id, wtw_no_rf_kg, fuel_model_class, load_basis,
       load_prior_ref, factor_standard, factor_version,
       is_disaggregation_verified AS is_factor_verified,
       intensity_g_per_pkm AS intensity_g_per_pkm_modelled,
       intensity_g_per_tkm AS intensity_g_per_tkm_modelled
FROM silver_star.v_publishable WHERE is_default_rule;

CREATE OR REPLACE VIEW gold.mart_emissions_by_operator_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.operator_sk, o.icao_airline_code, count(*) AS legs, sum(p.wtw_no_rf_kg) AS wtw_no_rf_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified
FROM silver_star.v_publishable p
LEFT JOIN silver_star.dim_operator_scd2 o USING (operator_sk)
WHERE p.is_default_rule GROUP BY ALL;

CREATE OR REPLACE VIEW gold.mart_emissions_by_route_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.origin_airport_sk, p.dest_airport_sk, oa.icao_code AS origin_icao, da.icao_code AS dest_icao,
       count(*) AS legs, sum(p.wtw_no_rf_kg) AS wtw_no_rf_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified
FROM silver_star.v_publishable p
LEFT JOIN silver_star.dim_airport oa ON oa.airport_sk = p.origin_airport_sk
LEFT JOIN silver_star.dim_airport da ON da.airport_sk = p.dest_airport_sk
WHERE p.is_default_rule GROUP BY ALL;

CREATE OR REPLACE VIEW gold.mart_emissions_by_type_day AS
SELECT p.calc_run_id, CAST(p.dep_ts_utc AT TIME ZONE 'UTC' AS DATE) AS dep_date,
       p.doc8643_typecode, p.body_class, count(*) AS legs, sum(p.wtw_no_rf_kg) AS wtw_no_rf_kg,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'EXACT') / count(*) AS pct_fuel_exact,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SYNONYM') / count(*) AS pct_fuel_synonym,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'SURROGATE') / count(*) AS pct_fuel_surrogate,
       100.0 * count(*) FILTER (WHERE p.fuel_model_class = 'FALLBACK') / count(*) AS pct_fuel_fallback,
       100.0 * count(*) FILTER (WHERE p.load_basis <> 'OBSERVED') / count(*) AS pct_load_assumed,
       100.0 * count(*) FILTER (WHERE NOT p.is_disaggregation_verified) / count(*) AS pct_factor_unverified,
       sum(p.belly_kg) * 1000 / nullif(sum(p.freight_tkm), 0) AS intensity_g_per_tkm_modelled,
       sum(p.pax_kg) * 1000 / nullif(sum(p.pax_km), 0) AS intensity_g_per_pkm_modelled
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
 'mart_emissions_by_type_day','mart_run_coverage');

-- Disjoint regional diagnostics, plus a global total. No regional gate overrides.
CREATE OR REPLACE VIEW control.gate2_by_region AS
WITH scope AS (
    SELECT r.run_id AS calc_run_id,
           CASE WHEN s.origin_region IS NULL OR s.dest_region IS NULL
                  OR 'UNKNOWN' IN (s.origin_region,s.dest_region) THEN 'UNKNOWN'
                WHEN s.origin_region = s.dest_region THEN s.origin_region
                ELSE 'INTERREGIONAL' END AS region,
           (a.aircraft_sk=-1 OR l.origin_airport_sk=-1 OR l.dest_airport_sk=-1) AS unknown_key,
           (l.origin_airport_sk<>-1 AND l.dest_airport_sk<>-1) AS both_known
    FROM silver_star.dim_run_manifest r
    JOIN silver_star.fact_flight_leg l USING(leg_build_run_id)
    LEFT JOIN silver_star.dim_aircraft_scd2 a USING(aircraft_version_sk)
    LEFT JOIN silver_stg.flight_legs_stitched s USING(leg_build_run_id,leg_key)
    WHERE l.is_commercial AND NOT l.is_surface
)
SELECT calc_run_id,coalesce(region,'GLOBAL') AS region,count(*) AS legs,
       countif(unknown_key) AS unknown_legs,100.0*countif(unknown_key)/count(*) AS gate2_pct,
       100.0*countif(both_known)/count(*) AS both_airports_pct
FROM scope GROUP BY GROUPING SETS ((calc_run_id,region),(calc_run_id));
