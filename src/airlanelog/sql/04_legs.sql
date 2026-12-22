CREATE TEMP TABLE versions AS
SELECT row_number() OVER (ORDER BY w.aircraft_sk) AS aircraft_version_sk,
       w.aircraft_sk,i.icao24,i.registration,w.type AS doc8643_typecode,
       CASE WHEN bool_or(w.fuel_model_code='OPENAP') THEN w.type END AS openap_typecode,
       CASE WHEN bool_or(w.fuel_model_code='OPENAP') THEN 'EXACT' WHEN bool_or(w.fallback_reason='NO_NATIVE_MODEL') THEN 'UNSUPPORTED' END AS openap_match_mode,
       min(dep_ts_utc) AS valid_from_utc,TRUE AS is_current
FROM work w JOIN read_parquet($identities) i USING(aircraft_sk)
GROUP BY w.aircraft_sk,i.icao24,i.registration,w.type;
INSERT INTO silver_star.dim_aircraft_scd2 BY NAME SELECT * FROM versions;

INSERT INTO silver_stg.flight_legs_stitched BY NAME
SELECT leg_key,$build AS leg_build_run_id,w.aircraft_sk,$date AS dep_date_utc,dep_ts_utc,arr_ts_utc,
       origin_icao,dest_icao,origin_snap_dist_km,dest_snap_dist_km,track_dist_km,gcd_km,gap_count,max_gap_s,
       flight_purpose,struct_pack(icao24:=v.icao24,origin_icao:=origin_icao,dest_icao:=dest_icao,bucket:=departure//900000) AS match_key_15m,
       list_filter([IF($partial AND NOT ground_start AND departure-epoch_ms($date::TIMESTAMP)<=2700000,'OPEN_START',NULL),
                    IF($partial AND NOT ground_end AND epoch_ms($date::TIMESTAMP)+86400000-arrival<=2700000,'OPEN_END',NULL),
                    IF(count(*) OVER (PARTITION BY v.icao24,origin_icao,dest_icao,departure//900000)>1,'AMBIGUOUS_MATCH',NULL),
                    IF(origin_icao IS NULL OR dest_icao IS NULL,'UNKNOWN_AIRPORT',NULL)],lambda s: s IS NOT NULL) AS quality_flags
FROM work w JOIN versions v ON w.aircraft_sk=v.aircraft_sk AND w.type=v.doc8643_typecode;

INSERT INTO silver_star.fact_flight_leg BY NAME
SELECT leg_key,$build AS leg_build_run_id,strftime($date,'%Y%m%d')::INT AS dep_date_sk,dep_ts_utc,arr_ts_utc,
       v.aircraft_version_sk,origin_airport_sk,dest_airport_sk,flight_purpose,TRUE AS is_commercial,
       FALSE AS is_surface,track_dist_km,gcd_km
FROM work w JOIN versions v ON w.aircraft_sk=v.aircraft_sk AND w.type=v.doc8643_typecode AND w.dep_ts_utc>=v.valid_from_utc;

INSERT INTO silver_star.fact_leg_fuel_estimate BY NAME
SELECT leg_key,$run AS calc_run_id,strftime($date,'%Y%m%d')::INT AS dep_date_sk,
       fuel_model_code,is_fallback,fallback_reason,trip_fuel_airborne_kg,taxi_lto_fuel_kg,
       fuel_kg_low,fuel_kg_mid,fuel_kg_high,mass0_converged,is_payload_capped,gap_interpolated_pct,tas_source
FROM work;
