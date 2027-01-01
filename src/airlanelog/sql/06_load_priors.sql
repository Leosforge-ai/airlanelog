-- Resolve one prior per leg and measure, first match in layer order wins and grains are never stacked.
-- Layers: 0 reviewed or observed per type, 1 carrier x route x type, 3 route, 4 carrier x type, 5 country,
-- 6 type over all carriers and class x distance default, 7 DESNZ haul average.
CREATE TEMP TABLE lp_leg AS
SELECT l.leg_key, op.icao_airline_code AS operator_icao, a.doc8643_typecode AS type, ty.body_class,
       l.flight_purpose = 'DEDICATED_FREIGHTER' AS is_freighter,
       least(oa.icao_code, da.icao_code) AS apt_lo, greatest(oa.icao_code, da.icao_code) AS apt_hi,
       IF(oa.country_iso2 = da.country_iso2, oa.country_iso2, NULL) AS domestic_country,
       coalesce(oa.country_iso2 = 'US' OR da.country_iso2 = 'US', FALSE) AS touches_us,
       CASE WHEN l.gcd_km IS NULL THEN NULL WHEN l.gcd_km < 500 THEN '0-500' WHEN l.gcd_km < 1500 THEN '500-1500'
            WHEN l.gcd_km < 3500 THEN '1500-3500' ELSE '3500+' END AS band,
       CASE WHEN oa.country_iso2 IS NULL OR da.country_iso2 IS NULL OR l.gcd_km IS NULL THEN NULL
            WHEN oa.country_iso2 = da.country_iso2 THEN 'DOMESTIC'
            WHEN l.gcd_km < __DESNZ_BOUNDARY_KM__ THEN 'SHORT' ELSE 'LONG' END AS haul,
       coalesce(a.seats_installed, IF(l.flight_purpose = 'DEDICATED_FREIGHTER', NULL, ty.seat_prior)) AS type_seats  -- a passenger cabin count says nothing about a freighter
FROM silver_star.dim_run_manifest m
JOIN silver_star.fact_flight_leg l ON l.leg_build_run_id = m.leg_build_run_id
JOIN silver_star.dim_aircraft_scd2 a ON a.aircraft_version_sk = l.aircraft_version_sk
LEFT JOIN silver_star.dim_aircraft_type ty ON ty.doc8643_typecode = a.doc8643_typecode
LEFT JOIN silver_star.dim_operator_scd2 op ON op.operator_sk = l.operator_sk AND l.operator_sk <> -1
LEFT JOIN silver_star.dim_airport oa
  ON oa.airport_sk = IF(l.origin_airport_sk <> -1, l.origin_airport_sk, l.origin_airport_inferred_sk)
LEFT JOIN silver_star.dim_airport da
  ON da.airport_sk = IF(l.dest_airport_sk <> -1, l.dest_airport_sk, l.dest_airport_inferred_sk)
WHERE m.run_id = $run AND l.is_commercial AND NOT l.is_surface;

CREATE TEMP TABLE lp_prior AS
SELECT measure, grain, operator_icao, airport_a, airport_b, doc8643_typecode, country_iso2, body_class, distance_band,
       value, n_departures, source_code, ref_period_start, ref_period_end,
       CASE grain WHEN 'CARRIER_ROUTE_TYPE' THEN 10 WHEN 'ROUTE' THEN 30 WHEN 'CARRIER_TYPE' THEN 40 WHEN 'COUNTRY' THEN 50
                  WHEN 'TYPE_ALL_CARRIERS' THEN 55 WHEN 'CLASS_DISTANCE_DEFAULT' THEN 60 ELSE 70 END AS rank,
       FALSE AS is_observed
FROM silver_star.dim_allocation_load_prior_v2
UNION ALL BY NAME SELECT 'PAX_LF' AS measure, 'REVIEWED_TYPE' AS grain, doc8643_typecode, pax_load_factor AS value, 1.0 AS n_departures,
       source_ref AS source_code, 0 AS rank, is_observed FROM silver_star.dim_allocation_load_prior
UNION ALL BY NAME SELECT 'BELLY_KG' AS measure, 'REVIEWED_TYPE' AS grain, doc8643_typecode, belly_cargo_kg AS value,
       1.0 AS n_departures, source_ref AS source_code, 0 AS rank, is_observed FROM silver_star.dim_allocation_load_prior
UNION ALL BY NAME SELECT 'FREIGHTER_KG' AS measure, 'REVIEWED_TYPE' AS grain, doc8643_typecode,
       freighter_cargo_kg AS value, 1.0 AS n_departures, source_ref AS source_code, 0 AS rank, is_observed
       FROM silver_star.dim_allocation_load_prior WHERE freighter_cargo_kg IS NOT NULL;

-- Seat order: (1) T-100 seats observed for the type (any carrier layer), (2) the manufacturer seat prior of the type registry (TYPE_SEAT_PRIOR, if one is set),
-- (3) the T-100 average of the body class and distance band, the last resort. Dedicated freighters take no seat prior.
CREATE TEMP TABLE lp_seat_class AS
SELECT g.leg_key, p.value AS class_seats, p.n_departures AS class_seats_n,
       strftime(p.ref_period_start, '%Y-%m') || '..' || strftime(p.ref_period_end, '%Y-%m') AS class_seats_period, p.source_code AS class_seats_source
FROM lp_leg g JOIN lp_prior p ON p.measure = 'SEATS' AND p.grain = 'CLASS_DISTANCE_DEFAULT'
 AND p.body_class = g.body_class AND p.distance_band = g.band AND NOT g.is_freighter;

-- Every matching prior per leg and measure, narrowest layer first, with the reason a cell must not be used. The load cells of the sampled
-- layers (carrier x route x type, route, carrier x type; the national country average counts no departures) are skipped when they are too thin (fewer departures than
-- __THIN_DEPARTURES__) or, for the passenger load factor, implausibly low (under __IMPLAUSIBLE_PAX_LF__ unless the cell has at least
-- __LOW_LF_MIN_DEPARTURES__ departures behind it). Reviewed per-type priors, the country average, the class defaults and the DESNZ haul average are never
-- skipped, so a leg always ends on a prior. Seats are physical figures and are not skipped (seeds/load_sources.toml, [cell_rule]).
CREATE TEMP TABLE lp_cand AS
SELECT g.leg_key, p.measure, p.grain, p.value, p.n_departures, p.source_code, p.is_observed, p.rank,
       coalesce(strftime(p.ref_period_start, '%Y-%m') || '..' || strftime(p.ref_period_end, '%Y-%m'), 'reviewed') AS period,
       CASE WHEN p.measure IN ('PAX_LF', 'BELLY_KG', 'FREIGHTER_KG') AND p.grain IN ('CARRIER_ROUTE_TYPE', 'ROUTE', 'CARRIER_TYPE')
                 AND p.n_departures < __THIN_DEPARTURES__ THEN 'THIN'
            WHEN p.measure = 'PAX_LF' AND p.grain IN ('CARRIER_ROUTE_TYPE', 'ROUTE', 'CARRIER_TYPE') AND p.value < __IMPLAUSIBLE_PAX_LF__
                 AND p.n_departures < __LOW_LF_MIN_DEPARTURES__ THEN 'IMPLAUSIBLE_LOW'
       END AS skip_reason
FROM lp_leg g JOIN lp_prior p ON
     (p.measure IN ('PAX_LF', 'SEATS', 'BELLY_KG') AND NOT g.is_freighter OR p.measure = 'FREIGHTER_KG' AND g.is_freighter)
 AND NOT (p.measure = 'SEATS' AND p.grain = 'CLASS_DISTANCE_DEFAULT')
 AND CASE p.grain
       WHEN 'REVIEWED_TYPE' THEN p.doc8643_typecode = g.type
       WHEN 'CARRIER_ROUTE_TYPE' THEN p.operator_icao = g.operator_icao AND p.airport_a = g.apt_lo
            AND p.airport_b = g.apt_hi AND p.doc8643_typecode = g.type
       WHEN 'ROUTE' THEN p.airport_a = g.apt_lo AND p.airport_b = g.apt_hi
       WHEN 'CARRIER_TYPE' THEN p.operator_icao = g.operator_icao AND p.doc8643_typecode = g.type
       WHEN 'COUNTRY' THEN p.country_iso2 = g.domestic_country
       WHEN 'TYPE_ALL_CARRIERS' THEN p.doc8643_typecode = g.type
       WHEN 'CLASS_DISTANCE_DEFAULT' THEN p.body_class = g.body_class AND p.distance_band = g.band
       WHEN 'DESNZ_HAUL' THEN p.distance_band = g.haul END;

-- One best usable prior per leg and measure (first match in layer order, then the larger sample), and every narrower cell that was
-- skipped on the way to it, with the reason.
CREATE TEMP TABLE lp_best AS
SELECT * EXCLUDE (rn) FROM (
    SELECT leg_key, measure, grain, value, n_departures, source_code, is_observed, period, rank,
           row_number() OVER (PARTITION BY leg_key, measure ORDER BY rank, n_departures DESC, source_code) AS rn
    FROM lp_cand WHERE skip_reason IS NULL
) WHERE rn = 1;

CREATE TEMP TABLE lp_skipped AS
SELECT c.leg_key, array_to_string(list_sort(list_distinct(list(c.skip_reason))), '+') AS reason,
       array_to_string(list(c.measure || ' ' || c.grain || ' ' || c.skip_reason || ' (' || round(c.n_departures)::BIGINT::VARCHAR || ' departures, '
                       || round(c.value, 3)::VARCHAR || ')' ORDER BY c.measure, c.rank), '; ') AS note
FROM lp_cand c LEFT JOIN lp_best b ON b.leg_key = c.leg_key AND b.measure = c.measure
WHERE c.skip_reason IS NOT NULL AND c.rank < coalesce(b.rank, 1000)
GROUP BY c.leg_key;

INSERT INTO silver_star.fact_leg_load_prior BY NAME
WITH pivoted AS (
    SELECT g.leg_key,
        max(value) FILTER (measure = 'PAX_LF') AS pax_lf, max(grain) FILTER (measure = 'PAX_LF') AS pax_lf_grain,
        max(source_code) FILTER (measure = 'PAX_LF') AS pax_lf_source, max(period) FILTER (measure = 'PAX_LF') AS pax_lf_period,
        max(n_departures) FILTER (measure = 'PAX_LF') AS pax_lf_n,
        max(value) FILTER (measure = 'SEATS') AS t100_seats, max(grain) FILTER (measure = 'SEATS') AS seats_grain,
        max(source_code) FILTER (measure = 'SEATS') AS seats_source, max(period) FILTER (measure = 'SEATS') AS seats_period,
        max(n_departures) FILTER (measure = 'SEATS') AS seats_n,
        max(value) FILTER (measure = 'BELLY_KG') AS belly_kg, max(grain) FILTER (measure = 'BELLY_KG') AS belly_grain,
        max(source_code) FILTER (measure = 'BELLY_KG') AS belly_source, max(period) FILTER (measure = 'BELLY_KG') AS belly_period,
        max(n_departures) FILTER (measure = 'BELLY_KG') AS belly_n,
        max(value) FILTER (measure = 'FREIGHTER_KG') AS freighter_kg, max(grain) FILTER (measure = 'FREIGHTER_KG') AS freighter_grain,
        max(source_code) FILTER (measure = 'FREIGHTER_KG') AS freighter_source, max(period) FILTER (measure = 'FREIGHTER_KG') AS freighter_period,
        max(n_departures) FILTER (measure = 'FREIGHTER_KG') AS freighter_n,
        coalesce(bool_or(is_observed) FILTER (measure IN ('PAX_LF', 'BELLY_KG', 'FREIGHTER_KG')), FALSE) AS is_observed
    FROM lp_leg g LEFT JOIN lp_best b USING (leg_key) GROUP BY g.leg_key
)
SELECT p.leg_key, $run AS calc_run_id, p.pax_lf, p.pax_lf_grain, p.pax_lf_source, p.pax_lf_period, p.pax_lf_n,
       coalesce(p.t100_seats, g.type_seats, sc.class_seats) AS seats,
       CASE WHEN p.t100_seats IS NOT NULL THEN p.seats_grain WHEN g.type_seats IS NOT NULL THEN 'TYPE_SEAT_PRIOR'
            WHEN sc.class_seats IS NOT NULL THEN 'CLASS_DISTANCE_DEFAULT' END AS seats_grain,
       CASE WHEN p.t100_seats IS NOT NULL THEN p.seats_source WHEN g.type_seats IS NOT NULL THEN 'TYPE_SEAT_PRIOR'
            ELSE sc.class_seats_source END AS seats_source,
       IF(p.t100_seats IS NOT NULL, p.seats_period, sc.class_seats_period) AS seats_period,
       coalesce(p.seats_n, sc.class_seats_n) AS seats_n,
       p.belly_kg, p.belly_grain, p.belly_source, p.belly_period, p.belly_n,
       p.freighter_kg, p.freighter_grain, p.freighter_source, p.freighter_period, p.freighter_n,
       p.is_observed,
       coalesce(p.pax_lf_grain IN ('CLASS_DISTANCE_DEFAULT', 'DESNZ_HAUL'), FALSE)
         OR coalesce(p.belly_grain = 'CLASS_DISTANCE_DEFAULT', FALSE)
         OR coalesce(p.freighter_grain IN ('CLASS_DISTANCE_DEFAULT', 'TYPE_ALL_CARRIERS'), FALSE)
         OR (p.t100_seats IS NULL AND g.type_seats IS NULL AND sc.class_seats IS NOT NULL) AS is_default_load,
       CASE WHEN p.t100_seats IS NOT NULL AND p.seats_grain = 'TYPE_ALL_CARRIERS' AND NOT g.touches_us THEN 'BTS_T100:TYPE_ALL_CARRIERS_NON_US'
            WHEN p.t100_seats IS NOT NULL THEN 'BTS_T100:' || p.seats_grain WHEN g.type_seats IS NOT NULL THEN 'TYPE_SEAT_PRIOR'
            WHEN sc.class_seats IS NOT NULL THEN 'BTS_T100:CLASS_DISTANCE_DEFAULT' END AS seat_basis,
       CASE WHEN g.is_freighter THEN p.freighter_grain ELSE p.pax_lf_grain END AS load_grain,
       array_to_string(list_sort(list_distinct(list_filter(
           [p.pax_lf_source, p.belly_source, p.freighter_source, p.seats_source], lambda s: s IS NOT NULL))), '+') AS load_source,
       array_to_string(list_sort(list_distinct(list_filter(
           [p.pax_lf_period, p.belly_period, p.freighter_period], lambda s: s IS NOT NULL AND s <> 'reviewed'))), '; ') AS load_ref_period,
       coalesce(least(p.pax_lf_n, p.belly_n), p.pax_lf_n, p.freighter_n) AS load_sample_departures,
       sk.reason AS cell_skipped_reason, sk.note AS cell_skipped_note
FROM pivoted p JOIN lp_leg g USING (leg_key) LEFT JOIN lp_seat_class sc USING (leg_key) LEFT JOIN lp_skipped sk USING (leg_key);
