INSERT INTO silver_star.dim_fuel_model
SELECT row_number() OVER (ORDER BY doc8643_typecode,code),doc8643_typecode,code
FROM silver_star.dim_aircraft_type CROSS JOIN (VALUES ('OPENAP'),('OD_TYPE_MEDIAN'),('DISTANCE')) m(code);

INSERT INTO silver_star.dim_operator_scd2 (operator_sk,icao_airline_code)
SELECT silver_star.operator_key(prefix),prefix
FROM (SELECT DISTINCT left(flight,3) AS prefix FROM work WHERE flight IS NOT NULL)
ON CONFLICT DO NOTHING;

CREATE TEMP TABLE versions AS
SELECT row_number() OVER (ORDER BY w.aircraft_sk) AS aircraft_version_sk,
       w.aircraft_sk,i.icao24,i.registration,w.type AS doc8643_typecode,
       max(w.openap_typecode) AS openap_typecode, max(w.openap_match_mode) AS openap_match_mode,
       min(dep_ts_utc) AS valid_from_utc,TRUE AS is_current
FROM work w JOIN read_parquet($identities) i USING(aircraft_sk)
GROUP BY w.aircraft_sk,i.icao24,i.registration,w.type;
INSERT INTO silver_star.dim_aircraft_scd2 BY NAME SELECT * FROM versions;

INSERT INTO silver_stg.flight_legs_stitched BY NAME
SELECT leg_key,$build AS leg_build_run_id,w.aircraft_sk,$date AS dep_date_utc,dep_ts_utc,arr_ts_utc,
       origin_icao,dest_icao,origin_icao_inferred,dest_icao_inferred,
       CASE WHEN origin_icao IS NOT NULL THEN 'OBSERVED_SNAP' WHEN origin_icao_inferred IS NOT NULL THEN 'CALLSIGN_ROUTE_TABLE' END AS origin_source,
       CASE WHEN dest_icao IS NOT NULL THEN 'OBSERVED_SNAP' WHEN dest_icao_inferred IS NOT NULL THEN 'CALLSIGN_ROUTE_TABLE' END AS dest_source,
       inference_evidence,route_table_sha256,
       origin_region,dest_region,origin_snap_dist_km,dest_snap_dist_km,track_dist_km,gcd_km,gap_count,gap_km,max_gap_s,gap_durations_s,split_reason,
       flight_purpose,struct_pack(icao24:=v.icao24,origin_icao:=origin_icao,dest_icao:=dest_icao,bucket:=departure//900000) AS match_key_15m,
       list_filter([IF(gap_count>0,'GAP_BRIDGED',NULL),
                    IF($partial AND NOT ground_start AND departure-epoch_ms($date::TIMESTAMP)<=2700000,'OPEN_START',NULL),
                    IF($partial AND NOT ground_end AND epoch_ms($date::TIMESTAMP)+86400000-arrival<=2700000,'OPEN_END',NULL),
                    IF(count(*) OVER (PARTITION BY v.icao24,origin_icao,dest_icao,departure//900000)>1,'AMBIGUOUS_MATCH',NULL),
                    IF(origin_icao IS NULL OR dest_icao IS NULL,'UNKNOWN_AIRPORT',NULL),
                    IF(origin_icao IS NOT NULL AND origin_icao = dest_icao,'SAME_AIRPORT',NULL),
                    IF(origin_icao IS NULL AND origin_icao_inferred IS NOT NULL,'INFERRED_ORIGIN',NULL),
                    IF(dest_icao IS NULL AND dest_icao_inferred IS NOT NULL,'INFERRED_DEST',NULL)],lambda s: s IS NOT NULL) AS quality_flags
FROM work w JOIN versions v ON w.aircraft_sk=v.aircraft_sk AND w.type=v.doc8643_typecode;

INSERT INTO silver_star.fact_flight_leg BY NAME
SELECT leg_key,$build AS leg_build_run_id,strftime($date,'%Y%m%d')::INT AS dep_date_sk,dep_ts_utc,arr_ts_utc,
       v.aircraft_version_sk,coalesce(o.operator_sk,-1) AS operator_sk,origin_airport_sk,dest_airport_sk,origin_airport_inferred_sk,dest_airport_inferred_sk,
       CASE WHEN origin_icao IS NOT NULL THEN 'OBSERVED_SNAP' WHEN origin_icao_inferred IS NOT NULL THEN 'CALLSIGN_ROUTE_TABLE' END AS origin_source,
       CASE WHEN dest_icao IS NOT NULL THEN 'OBSERVED_SNAP' WHEN dest_icao_inferred IS NOT NULL THEN 'CALLSIGN_ROUTE_TABLE' END AS dest_source,
       route_table_sha256,json_extract_string(inference_evidence,'$.rule') AS inference_mode,
       IF(origin_icao IS NULL AND origin_icao_inferred IS NOT NULL, greatest(0, json_extract(inference_evidence,'$.along_first_km')::DOUBLE), NULL) AS origin_missing_km,
       IF(dest_icao IS NULL AND dest_icao_inferred IS NOT NULL, greatest(0, json_extract(inference_evidence,'$.length_km')::DOUBLE - json_extract(inference_evidence,'$.along_last_km')::DOUBLE), NULL) AS dest_missing_km,flight_purpose,TRUE AS is_commercial,
       FALSE AS is_surface,track_dist_km,gcd_km,gap_km,
       IF(EXISTS (SELECT 1 FROM silver_star.dim_region_pair pr WHERE pr.continent_a=w.origin_region AND pr.continent_b=w.dest_region),
          round(least(100.0, 100.0*coalesce(w.gap_km,0)/nullif(w.track_dist_km,0)),1),NULL) AS ocean_gap_share_pct
FROM work w JOIN versions v ON w.aircraft_sk=v.aircraft_sk AND w.type=v.doc8643_typecode AND w.dep_ts_utc>=v.valid_from_utc
LEFT JOIN silver_star.dim_operator_scd2 o ON o.icao_airline_code=left(w.flight,3);

INSERT INTO silver_star.fact_leg_fuel_estimate BY NAME
SELECT leg_key,$run AS calc_run_id,strftime($date,'%Y%m%d')::INT AS dep_date_sk,
       m.model_sk,m.fuel_model_code,
       w.is_fallback,w.fallback_reason,s.calibration_ref,
       w.openap_match_mode,w.openap_typecode,w.openap_aircraft,w.openap_drag,w.openap_wrap,
       r.review_ref AS surrogate_review_ref,
       IF(w.fuel_model_code='DISTANCE',NULL,coalesce(p.source_ref,'OPENAP_DIAGNOSTIC')) AS load_prior_ref,
       -- The scale corrects the airborne fuel. The taxi fuel is the engine's ICAO idle fuel flow times the taxi time and stays as it is,
       -- except on a sibling model, where it is the sibling's engine and the cited neo ratio applies to it as well.
       coalesce(s.trip_p50,w.trip_fuel_airborne_kg*coalesce(fc.scale,1.0)) AS trip_fuel_airborne_kg,
       coalesce(s.taxi_kg,w.taxi_lto_fuel_kg*IF(fc.sibling_model IS NULL,1.0,coalesce(fc.scale,1.0))) AS taxi_lto_fuel_kg,
       coalesce(s.trip_p10+s.taxi_kg,(w.fuel_kg_low-w.taxi_lto_fuel_kg)*coalesce(fc.scale,1.0)+w.taxi_lto_fuel_kg*IF(fc.sibling_model IS NULL,1.0,coalesce(fc.scale,1.0))) AS fuel_kg_low,
       coalesce(s.trip_p50+s.taxi_kg,(w.fuel_kg_mid-w.taxi_lto_fuel_kg)*coalesce(fc.scale,1.0)+w.taxi_lto_fuel_kg*IF(fc.sibling_model IS NULL,1.0,coalesce(fc.scale,1.0))) AS fuel_kg_mid,
       coalesce(s.trip_p90+s.taxi_kg,(w.fuel_kg_high-w.taxi_lto_fuel_kg)*coalesce(fc.scale,1.0)+w.taxi_lto_fuel_kg*IF(fc.sibling_model IS NULL,1.0,coalesce(fc.scale,1.0))) AS fuel_kg_high,
       -- A cruise scale was applied in the worker (cruise and descent fuel flow, never climb or taxi); fc.scale above is 1.0 for such a type.
       IF(w.fuel_model_code='OPENAP' AND (fc.scale<>1.0 OR fc.cruise_scale IS NOT NULL),coalesce(fc.cruise_scale,fc.scale),NULL) AS fuel_scale,
       IF(fc.doc8643_typecode IS NULL,NULL,fc.comparable) AS fuel_comparable,
       fc.unc_pct AS fuel_model_unc_pct,
       mass0_converged,is_payload_capped,gap_interpolated_pct,bad_point_pct,tas_source
FROM work w LEFT JOIN silver_star.dim_load_prior p ON p.doc8643_typecode=w.type
LEFT JOIN silver_star.openap_surrogate r ON r.doc8643_typecode=w.type AND w.openap_match_mode='SURROGATE'
LEFT JOIN silver_star.dim_fuel_calibration fc ON fc.doc8643_typecode=w.type
LEFT JOIN silver_star.fuel_surrogate s
  ON w.fuel_model_code='DISTANCE'  AND w.origin_icao=s.origin_icao AND w.dest_icao=s.dest_icao
  AND w.type=s.doc8643_typecode
LEFT JOIN silver_star.dim_fuel_model m ON m.doc8643_typecode=w.type
  AND m.fuel_model_code=IF(s.calibration_ref IS NULL,w.fuel_model_code,'OD_TYPE_MEDIAN');

SELECT CASE WHEN count(*)>0 THEN error('unmapped fuel model') END
FROM silver_star.fact_leg_fuel_estimate WHERE model_sk IS NULL;
