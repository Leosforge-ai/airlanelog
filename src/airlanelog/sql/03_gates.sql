-- Scope every measurement to one calculation, its build and its source manifest.
WITH run AS (
    SELECT * FROM silver_star.dim_run_manifest WHERE run_id = $run_id
), source AS (
    SELECT b.* FROM run r LEFT JOIN bronze.ingestion_manifest b ON b.run_id = r.ingestion_id
), fuel AS (
    SELECT * FROM silver_star.fact_leg_fuel_estimate WHERE calc_run_id = $run_id
), legs AS (
    SELECT l.*, a.aircraft_sk
    FROM silver_star.fact_flight_leg l JOIN run USING (leg_build_run_id)
    LEFT JOIN silver_star.dim_aircraft_scd2 a USING (aircraft_version_sk)
    WHERE l.is_commercial AND NOT l.is_surface
), candidates AS (
    SELECT * FROM silver_star.v_candidate WHERE calc_run_id = $run_id
), rf AS (
    SELECT * FROM candidates WHERE wtt_with_rf_kg IS NOT NULL OR ttw_with_rf_kg IS NOT NULL
), parity AS (
    SELECT (d.wtw_no_rf_kg - c.wtw_no_rf_kg) * 100 / nullif(c.wtw_no_rf_kg, 0) AS delta_pct
    FROM candidates c
    LEFT JOIN silver_star.fact_leg_emissions_defra_cmp d
      ON d.leg_key = c.leg_key AND d.calc_run_id = c.calc_run_id AND d.basis = 'FUEL' AND d.factor_sk IS NOT NULL AND d.fuel_model_code=c.fuel_model_code AND d.fuel_scenario=c.fuel_scenario
    WHERE c.is_primary AND c.is_default_rule AND c.basis = 'FUEL'
), unknowns AS (
    -- Gate 2 per region: judge the legs of open regions, or all legs when none is open.
    SELECT coalesce(CASE WHEN bool_or(passed) THEN
        100.0 * sum(IF(passed, unknown_judged, 0)) / nullif(sum(IF(passed, legs, 0)), 0)
        ELSE 100.0 * sum(unknown_judged) / nullif(sum(legs), 0) END, 0) AS pct
    FROM control.region_gate_calc WHERE calc_run_id = $run_id
), unexpected_gold AS (
    SELECT * FROM control.gold_contract g FULL JOIN
      (SELECT view_name,sql FROM duckdb_views() WHERE database_name=current_database() AND schema_name='gold')
    USING(view_name) WHERE definition IS DISTINCT FROM sql
    UNION ALL BY NAME SELECT table_name AS view_name FROM duckdb_tables()
      WHERE database_name=current_database() AND schema_name='gold'
), measures (id, name, severity, value_measured, op, limit_value) AS (
    SELECT 1, 'PK_UNIQUENESS', 'BLOCKING',
           count(*) - count(DISTINCT (leg_key, calc_run_id, fuel_model_code)), '=', 0
    FROM fuel
    UNION ALL
    SELECT 2, 'UNKNOWN_SENTINEL_SHARE', IF(pct > 15, 'BLOCKING', 'WARNING'),
           pct, '<=', IF(pct > 15, 15, 0) FROM unknowns
    UNION ALL
    SELECT 3, 'MASS_BALANCE_ALLOC', 'BLOCKING',
           count(*) FILTER (WHERE (abs(pax_kg + belly_kg - total_kg) <= 0.01) IS NOT TRUE),
           '=', 0 FROM candidates WHERE flight_purpose IN ('SCHEDULED_PAX_BELLY','COMBI')
    UNION ALL
    SELECT 4, 'RFI_ISOLATION', 'BLOCKING',
           count(*) FILTER (WHERE (wtt_with_rf_kg = wtt_no_rf_kg
               AND rf_co2_multiplier = 1.7
               AND abs(ttw_with_rf_kg - ttw_no_rf_kg
                       - (rf_co2_multiplier - 1) * ttw_co2_kg) <= 0.01) IS NOT TRUE),
           '=', 0 FROM rf
    UNION ALL
    SELECT 5, 'FACTOR_DISAGG_VERIFIED', 'BLOCKING',
           count(*) FILTER (WHERE (is_disaggregation_verified
               AND rfi_co2_basis IN ('SOURCE_EXACT','STOICH_3_16_REF')) IS NOT TRUE),
           '=', 0 FROM rf
    UNION ALL
    SELECT 6, 'GLEC_VS_DESNZ_PARITY', 'BLOCKING',
           CASE WHEN count(*)=0 AND EXISTS (SELECT 1 FROM legs)
                AND NOT EXISTS (SELECT 1 FROM legs l
                  LEFT JOIN fuel f USING(leg_key)
                  LEFT JOIN candidates c ON c.leg_key=l.leg_key AND c.is_primary AND c.is_default_rule
                  WHERE (f.is_fallback AND c.basis IN ('TKM','PKM') AND c.fuel_model_code=f.fuel_model_code) IS NOT TRUE)
                THEN 0 WHEN count(delta_pct) = count(*) THEN abs(median(delta_pct)) END,
           '<=', 1 FROM parity
    UNION ALL
    SELECT 7, 'OPENAP_CONVERGENCE', 'WARNING',
           100.0 * count(*) FILTER (WHERE mass0_converged IS NOT TRUE OR is_payload_capped IS NOT FALSE)
           / nullif(count(*), 0), '<', 5 FROM fuel WHERE fuel_model_code = 'OPENAP'
    UNION ALL
    -- A leg above a plausibility limit is withheld from Gold whole (candidates.withheld_reason) and counted. The gate is BLOCKING when
    -- the withheld legs are more than 1 in 1,000 (seeds/intensity.toml, max_withheld_share_pct) of the legs that would otherwise publish,
    -- of all open regions together, or of one open region that also has at least min_withheld_legs_region withheld legs (one or two
    -- legs never block a day through a small region); the integer test withheld * 100000 > legs * milli-percent avoids a float boundary.
    -- Otherwise the gate only warns, and counts the legs outside the band (withheld legs and legs without an intensity are not counted).
    SELECT 8, 'INTENSITY_BAND',
           IF(w.blocked, 'BLOCKING', 'WARNING'),
           IF(w.blocked, w.worst_pct, b.band_legs),
           IF(w.blocked, '<=', '='),
           IF(w.blocked, __MAX_WITHHELD_PCT__, 0)
    FROM (SELECT coalesce(bool_or(withheld_legs * 100000 > legs * __MAX_WITHHELD_MILLI_PCT__), FALSE) AS blocked,
                 coalesce(max(100.0 * withheld_legs / nullif(legs, 0)), 0) AS worst_pct
          FROM control.withheld_summary WHERE calc_run_id = $run_id
            AND (region IS NULL OR withheld_legs >= __MIN_WITHHELD_REGION__)) w,
         (SELECT count(DISTINCT leg_key) FILTER (WHERE withheld_reason IS NULL AND intensity_g_per_tkm IS NOT NULL
                                                  AND intensity_g_per_tkm NOT BETWEEN __BAND_LO__ AND __BAND_HI__) AS band_legs
          FROM candidates WHERE is_primary AND is_default_rule) b
    UNION ALL
    SELECT 9, 'DAY_COVERAGE_HOURS', 'WARNING', coverage_hours_present, '=', 24 FROM source
    UNION ALL
    -- Check proposed rows before Gold filters would hide a bad candidate.
    SELECT 10, 'NON_AVIATION_EXCLUDE', 'BLOCKING',
           count(*) FILTER (WHERE eligible IS NOT TRUE
               OR fuel_scenario IS NULL OR fuel_scenario NOT IN ('low','mid','high')
               OR NOT EXISTS (SELECT 1 FROM fuel f WHERE f.leg_key=candidates.leg_key
                    AND f.fuel_model_code=candidates.fuel_model_code)) + (SELECT count(*) FROM unexpected_gold),
           '=', 0 FROM candidates
    UNION ALL
    SELECT 11, 'DISCLOSURE_ID0_MUST_BE_NULL', 'BLOCKING', count(*), '=', 1
    FROM silver_star.dim_disclosure
    WHERE disclosure_sk = 0 AND disclosure_value IS NULL AND disclosure_code = 'INTENTIONALLY_BLANK'
    UNION ALL
    SELECT 12, 'DISCLOSURE_FK_INTEGRITY', 'BLOCKING',
           count(*) FILTER (WHERE NOT disclosure_found), '=', 0 FROM candidates
    UNION ALL
    SELECT 13, 'DISCLOSURE_DEFAULT_ZERO_GUARD', 'BLOCKING',
           count(*) FILTER (WHERE disclosure_sk IS DISTINCT FROM coalesce(approved_disclosure_sk, 0)),
           '=', 0 FROM candidates
    UNION ALL
    SELECT 14, 'PRE_BRONZE_DROP_RECONCILE', 'BLOCKING',
           CASE WHEN list_count(map_values(dropped)) = len(map_values(dropped))
                THEN abs(raw_stream_records_total::HUGEINT - bronze_written_records::HUGEINT
                         - coalesce(list_sum(map_values(dropped)), 0)::HUGEINT) END,
           '=', 0 FROM source
)
SELECT $run_id AS calc_run_id, id AS gate_id, name, severity, value_measured, op, limit_value,
       coalesce(CASE op WHEN '=' THEN value_measured = limit_value
                        WHEN '<' THEN value_measured < limit_value
                        WHEN '<=' THEN value_measured <= limit_value END, FALSE)
FROM measures ORDER BY id;
