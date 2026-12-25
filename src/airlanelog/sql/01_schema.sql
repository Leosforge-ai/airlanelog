-- Local contracts. M1 Parquet remains immutable. Load candidate facts before QA.
CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver_stg;
CREATE SCHEMA IF NOT EXISTS silver_star;
CREATE SCHEMA IF NOT EXISTS gold;

CREATE TABLE IF NOT EXISTS bronze.ingestion_manifest (
    run_id UUID PRIMARY KEY, day DATE NOT NULL, release_tag VARCHAR,
    file_sha256 VARCHAR, byte_size UBIGINT, pre_bronze_filter_ver VARCHAR,
    code_version VARCHAR, source_name VARCHAR, license_id VARCHAR, fetched_at_utc TIMESTAMPTZ,
    kept_aircraft UBIGINT, kept_points UBIGINT,
    seeds JSON, coverage_hours_present UTINYINT NOT NULL CHECK (coverage_hours_present <= 24),
    raw_stream_records_total UBIGINT NOT NULL, bronze_written_records UBIGINT NOT NULL,
    dropped MAP(VARCHAR, UBIGINT) NOT NULL
);

CREATE TABLE IF NOT EXISTS silver_stg.track_points_clean (
    ingestion_id UUID NOT NULL, flight_date DATE NOT NULL, aircraft_sk BIGINT NOT NULL,
    ts_epoch_ms BIGINT NOT NULL, lat DOUBLE, lon DOUBLE, is_on_ground BOOLEAN,
    alt_baro_ft DOUBLE, alt_geom_ft DOUBLE, gs_kts DOUBLE, track_deg DOUBLE,
    vert_rate_fpm DOUBLE, tas_est_kts DOUBLE, tas_source VARCHAR,
    wind_u_mps DOUBLE, wind_v_mps DOUBLE, flight_phase VARCHAR, dt_s DOUBLE,
    src_type VARCHAR, nic INTEGER, nac_p INTEGER, sil INTEGER, rc DOUBLE, rssi DOUBLE
);

CREATE TABLE IF NOT EXISTS silver_stg.flight_legs_stitched (
    leg_key UUID DEFAULT uuid(), leg_build_run_id UUID NOT NULL, aircraft_sk BIGINT NOT NULL,
    dep_date_utc DATE NOT NULL, dep_ts_utc TIMESTAMPTZ NOT NULL, arr_ts_utc TIMESTAMPTZ,
    origin_icao VARCHAR, dest_icao VARCHAR, origin_snap_dist_km DOUBLE, dest_snap_dist_km DOUBLE,
    track_dist_km DOUBLE, gcd_km DOUBLE, gap_count INTEGER, max_gap_s DOUBLE,
    completeness_score DOUBLE, quality_flags VARCHAR[], flight_purpose VARCHAR NOT NULL,
    PRIMARY KEY (leg_key, leg_build_run_id)
);

CREATE TABLE IF NOT EXISTS silver_star.dim_airport (
    airport_sk BIGINT PRIMARY KEY, icao_code VARCHAR, iata_code VARCHAR, country_iso2 VARCHAR,
    is_eu_eea BOOLEAN, is_uk_domestic BOOLEAN, elev_ft DOUBLE, geom_point GEOMETRY
);
CREATE UNIQUE INDEX IF NOT EXISTS airport_icao ON silver_star.dim_airport (icao_code);
ALTER TABLE silver_star.dim_airport ADD COLUMN IF NOT EXISTS latitude_deg DOUBLE;
ALTER TABLE silver_star.dim_airport ADD COLUMN IF NOT EXISTS longitude_deg DOUBLE;
ALTER TABLE silver_star.dim_airport ADD COLUMN IF NOT EXISTS source_sha256 VARCHAR;
CREATE TABLE IF NOT EXISTS silver_star.airport_source (
    sha256 VARCHAR PRIMARY KEY, downloaded_on DATE, byte_size UBIGINT NOT NULL,
    loaded_at TIMESTAMPTZ NOT NULL DEFAULT current_timestamp
);
CREATE TABLE IF NOT EXISTS silver_star.airport_snapshot (
    source_sha256 VARCHAR NOT NULL REFERENCES silver_star.airport_source,
    airport_sk BIGINT NOT NULL, icao_code VARCHAR NOT NULL, iata_code VARCHAR,
    country_iso2 VARCHAR, elev_ft DOUBLE, latitude_deg DOUBLE, longitude_deg DOUBLE,
    geom_point GEOMETRY, PRIMARY KEY (source_sha256, airport_sk)
);
CREATE TABLE IF NOT EXISTS silver_star.dim_aircraft_type (
    doc8643_typecode VARCHAR PRIMARY KEY, seat_prior INTEGER, mtow_prior_kg DOUBLE,
    seat_source VARCHAR, mtow_source VARCHAR,
    seat_verified BOOLEAN NOT NULL DEFAULT FALSE, mtow_verified BOOLEAN NOT NULL DEFAULT FALSE,
    registry_version VARCHAR NOT NULL, registry_sha256 VARCHAR NOT NULL
);
CREATE TABLE IF NOT EXISTS silver_star.dim_aircraft_scd2 (
    aircraft_version_sk BIGINT PRIMARY KEY, aircraft_sk BIGINT NOT NULL,
    icao24 VARCHAR, registration VARCHAR, doc8643_typecode VARCHAR, openap_typecode VARCHAR,
    openap_match_mode VARCHAR, airframe_role VARCHAR, is_p2f_conversion BOOLEAN,
    seats_installed INTEGER, mtow_kg DOUBLE, valid_from_utc TIMESTAMPTZ,
    valid_to_utc TIMESTAMPTZ, is_current BOOLEAN, classifier_rule_ver VARCHAR,
    CHECK ((aircraft_version_sk = -1 AND aircraft_sk = -1) OR (aircraft_version_sk > 0 AND aircraft_sk > 0))
);
CREATE TABLE IF NOT EXISTS silver_star.dim_operator_scd2 (
    operator_sk BIGINT PRIMARY KEY, icao_airline_code VARCHAR, operator_name VARCHAR,
    valid_from_utc TIMESTAMPTZ, valid_to_utc TIMESTAMPTZ
);
INSERT INTO silver_star.dim_airport (airport_sk) VALUES (-1) ON CONFLICT DO NOTHING;
INSERT INTO silver_star.dim_aircraft_scd2 (aircraft_version_sk, aircraft_sk)
VALUES (-1, -1) ON CONFLICT DO NOTHING;
INSERT INTO silver_star.dim_operator_scd2 (operator_sk) VALUES (-1) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS silver_star.dim_factor_set (
    factor_sk BIGINT PRIMARY KEY, standard_id VARCHAR NOT NULL, version VARCHAR NOT NULL,
    basis VARCHAR NOT NULL CHECK (basis IN ('FUEL','TKM','PKM')),
    distance_band VARCHAR, gwp_basis VARCHAR, fuel_pathway VARCHAR, lhv_mj_per_kg DOUBLE,
    ttw_co2_kg_per_unit DOUBLE, ttw_ch4_kg_per_unit DOUBLE, ttw_n2o_kg_per_unit DOUBLE,
    wtt_co2e_kg_per_unit DOUBLE, co2_biogenic_kg_per_unit DOUBLE,
    rf_co2_multiplier DECIMAL(8,4) DEFAULT 1.7,
    is_disaggregation_verified BOOLEAN NOT NULL DEFAULT FALSE,
    rfi_co2_basis VARCHAR NOT NULL DEFAULT 'UNAVAILABLE',
    source_doc_id VARCHAR, source_row_ref VARCHAR, effective_from DATE, effective_to DATE
);
-- Preserve M2 databases while separating gas mass from published CO2 equivalents.
ALTER TABLE silver_star.dim_factor_set ADD COLUMN IF NOT EXISTS ttw_co2e_kg_per_unit DOUBLE;
ALTER TABLE silver_star.dim_factor_set ADD COLUMN IF NOT EXISTS ttw_ch4_co2e_kg_per_unit DOUBLE;
ALTER TABLE silver_star.dim_factor_set ADD COLUMN IF NOT EXISTS ttw_n2o_co2e_kg_per_unit DOUBLE;
ALTER TABLE silver_star.dim_factor_set ADD COLUMN IF NOT EXISTS wtt_source_row_ref VARCHAR;
CREATE TABLE IF NOT EXISTS silver_star.dim_disclosure (
    disclosure_sk BIGINT PRIMARY KEY, disclosure_code VARCHAR NOT NULL,
    disclosure_value VARCHAR, locale VARCHAR, legal_basis VARCHAR, is_normative_scope BOOLEAN,
    effective_from_utc TIMESTAMPTZ, approved_by VARCHAR, approval_ref VARCHAR,
    CHECK (disclosure_sk = 0 OR (disclosure_sk > 0 AND length(trim(approval_ref)) > 0 AND approval_ref IS NOT NULL))
);
INSERT INTO silver_star.dim_disclosure (disclosure_sk, disclosure_code, disclosure_value)
VALUES (0, 'INTENTIONALLY_BLANK', NULL) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS silver_star.dim_allocation_rule (
    alloc_rule_sk BIGINT PRIMARY KEY, rule_code VARCHAR NOT NULL UNIQUE,
    pax_mass_kg DOUBLE, seat_struct_mass_kg DOUBLE, excludes_uld_tare BOOLEAN DEFAULT TRUE
);
CREATE TABLE IF NOT EXISTS silver_star.dim_run_manifest (
    run_id UUID PRIMARY KEY DEFAULT uuid(), ingestion_id UUID NOT NULL,
    leg_build_run_id UUID NOT NULL, primary_factor_sk BIGINT NOT NULL,
    approved_disclosure_sk BIGINT DEFAULT 0, manifest_sha256 VARCHAR,
    git_commit_sha VARCHAR, openap_ver VARCHAR, supersedes_run_id UUID,
    run_status VARCHAR NOT NULL DEFAULT 'STAGED'
        CHECK (run_status IN ('STAGED','QA_PASSED','QA_FAILED','APPROVED'))
);
-- Publication is a separate step. A date points at at most one approved run.
CREATE TABLE IF NOT EXISTS silver_star.current_release (
    dep_date_sk INTEGER PRIMARY KEY, calc_run_id UUID NOT NULL
);
CREATE TABLE IF NOT EXISTS silver_star.fact_flight_leg (
    leg_key UUID NOT NULL, leg_build_run_id UUID NOT NULL, dep_date_sk INTEGER NOT NULL,
    dep_ts_utc TIMESTAMPTZ NOT NULL, arr_ts_utc TIMESTAMPTZ,
    aircraft_version_sk BIGINT NOT NULL DEFAULT -1 REFERENCES silver_star.dim_aircraft_scd2,
    origin_airport_sk BIGINT NOT NULL DEFAULT -1 REFERENCES silver_star.dim_airport,
    dest_airport_sk BIGINT NOT NULL DEFAULT -1 REFERENCES silver_star.dim_airport,
    operator_sk BIGINT NOT NULL DEFAULT -1 REFERENCES silver_star.dim_operator_scd2,
    flight_purpose VARCHAR NOT NULL, is_commercial BOOLEAN NOT NULL,
    is_surface BOOLEAN NOT NULL, track_dist_km DOUBLE, gcd_km DOUBLE,
    PRIMARY KEY (leg_key, leg_build_run_id)
);

-- Gate 1 detects duplicate candidates before publication.
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_fuel_estimate (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL, fuel_model_code VARCHAR NOT NULL,
    dep_date_sk INTEGER NOT NULL, trip_fuel_airborne_kg DOUBLE, taxi_lto_fuel_kg DOUBLE,
    fuel_kg_low DOUBLE, fuel_kg_mid DOUBLE, fuel_kg_high DOUBLE,
    mass0_converged BOOLEAN, is_payload_capped BOOLEAN, gap_interpolated_pct DOUBLE,
    tas_source VARCHAR, fallback_reason VARCHAR, input_payload_hash VARCHAR
);
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_emissions_allocation (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL,
    factor_sk BIGINT NOT NULL REFERENCES silver_star.dim_factor_set,
    alloc_rule_sk BIGINT NOT NULL REFERENCES silver_star.dim_allocation_rule,
    dep_month_sk INTEGER NOT NULL, seats_installed INTEGER, pax_carried INTEGER,
    disclosure_sk BIGINT DEFAULT 0, contains_odbl_derived BOOLEAN DEFAULT TRUE,
    iso14083_option VARCHAR, is_normative BOOLEAN NOT NULL DEFAULT TRUE,
    pax_kg DECIMAL(24,8), belly_kg DECIMAL(24,8), total_kg DECIMAL(24,8),
    ttw_co2_kg DECIMAL(24,8), ttw_no_rf_kg DECIMAL(24,8) NOT NULL,
    wtt_no_rf_kg DECIMAL(24,8) NOT NULL, ttw_with_rf_kg DECIMAL(24,8),
    wtt_with_rf_kg DECIMAL(24,8), intensity_g_per_tkm DOUBLE, freight_tkm DOUBLE,
    PRIMARY KEY (leg_key, calc_run_id, factor_sk, alloc_rule_sk)
);
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_emissions_defra_cmp (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL,
    basis VARCHAR NOT NULL CHECK (basis IN ('FUEL','TKM','PKM')),
    wtw_no_rf_kg DECIMAL(24,8) NOT NULL,
    PRIMARY KEY (leg_key, calc_run_id, basis)
);
CREATE TABLE IF NOT EXISTS silver_star.fact_pipeline_qa (
    calc_run_id UUID NOT NULL, gate_id UTINYINT NOT NULL, check_name VARCHAR NOT NULL,
    severity VARCHAR NOT NULL CHECK (severity IN ('BLOCKING','WARNING')),
    measured_value DOUBLE, comparison VARCHAR NOT NULL, threshold DOUBLE NOT NULL,
    passed BOOLEAN NOT NULL, PRIMARY KEY (calc_run_id, gate_id),
    UNIQUE (calc_run_id, check_name)
);

-- Policy only. No deletion, scheduling or mutation of published data in M2.
-- Owner decisions of 2026-12-22: Silver positions hard-delete at 90 days with
-- no exception for a missing Gold snapshot; the identity mapping lives as long
-- as Gold exists (blocklist removal still deletes a mapping on request).
CREATE SCHEMA IF NOT EXISTS control;
CREATE OR REPLACE VIEW control.retention_policy AS
SELECT 7::INTEGER AS bronze_partition_days,
       30::INTEGER AS bronze_partition_max_days,
       48::INTEGER AS hot_buffer_hours_if_enabled,
       7::INTEGER AS silver_position_days,
       90::INTEGER AS silver_position_max_days,
       FALSE AS silver_snapshot_guard,
       'HARD_MAX_90_DAYS' AS silver_hard_cap_policy,
       'WHILE_GOLD_EXISTS' AS silver_identity_mapping_policy,
       TRUE AS blocklist_removal_deletes_mapping,
       NULL::INTEGER AS gold_retention_days, -- no fixed end
       7::INTEGER AS gold_snapshot_interval_days,
       'monthly' AS blocklist_purge_schedule;

-- M4 lineage. Allocation amounts are WTW no-RF kg CO2e, including total_kg.
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS is_fallback BOOLEAN DEFAULT false;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS fuel_model_code VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS fuel_scenario VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_defra_cmp ADD COLUMN IF NOT EXISTS factor_sk BIGINT;
ALTER TABLE silver_star.fact_leg_emissions_defra_cmp ADD COLUMN IF NOT EXISTS distance_km DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_defra_cmp ADD COLUMN IF NOT EXISTS fuel_model_code VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_defra_cmp ADD COLUMN IF NOT EXISTS fuel_scenario VARCHAR;
CREATE TABLE IF NOT EXISTS control.qa_binding(calc_run_id UUID PRIMARY KEY, digest VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS control.gold_contract(view_name VARCHAR PRIMARY KEY, definition VARCHAR NOT NULL);

ALTER TABLE silver_stg.track_points_clean ADD COLUMN IF NOT EXISTS leg_key UUID;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS match_key_15m STRUCT(icao24 VARCHAR, origin_icao VARCHAR, dest_icao VARCHAR, bucket BIGINT);
CREATE TABLE IF NOT EXISTS control.fuel_qa AS SELECT * FROM silver_star.fact_pipeline_qa WHERE FALSE;

-- Optional independently calibrated OD/type priors. Never train on the target day.
CREATE TABLE IF NOT EXISTS silver_star.fuel_surrogate (
    origin_icao VARCHAR, dest_icao VARCHAR, doc8643_typecode VARCHAR,
    calibration_ref VARCHAR NOT NULL CHECK (length(trim(calibration_ref))>0),
    trip_p10 DOUBLE NOT NULL, trip_p50 DOUBLE NOT NULL, trip_p90 DOUBLE NOT NULL,
    taxi_kg DOUBLE NOT NULL,
    PRIMARY KEY (origin_icao,dest_icao,doc8643_typecode),
    CHECK (trip_p10>0 AND trip_p10<=trip_p50 AND trip_p50<=trip_p90 AND isfinite(trip_p90)
           AND taxi_kg>=0 AND isfinite(taxi_kg))
);
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS calibration_ref VARCHAR;

-- R0b: the type-level corrections of seeds/fuel_models.toml for this workspace, and what each leg got from them. The scale multiplies the airborne
-- fuel of the leg (trip, and the airborne part of low, mid and high), and the taxi fuel too on a sibling model; a type that is not comparable has no scale
-- but a wider uncertainty and the flag.
CREATE TABLE IF NOT EXISTS silver_star.dim_fuel_calibration (
    doc8643_typecode VARCHAR PRIMARY KEY, scale DOUBLE NOT NULL CHECK (scale > 0 AND isfinite(scale)), comparable BOOLEAN NOT NULL,
    unc_pct DOUBLE NOT NULL CHECK (unc_pct > 0 AND isfinite(unc_pct)), sibling_model VARCHAR, evidence VARCHAR NOT NULL
);
ALTER TABLE silver_star.dim_fuel_calibration ADD COLUMN IF NOT EXISTS cruise_scale DOUBLE;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS fuel_scale DOUBLE;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS fuel_comparable BOOLEAN;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS fuel_model_unc_pct DOUBLE;

-- Optional reviewed payload and reserve scenarios by type for this workspace.
CREATE TABLE IF NOT EXISTS silver_star.dim_load_prior (
    doc8643_typecode VARCHAR PRIMARY KEY, source_ref VARCHAR NOT NULL CHECK(length(trim(source_ref))>0),
    payload_low_kg DOUBLE NOT NULL,payload_mid_kg DOUBLE NOT NULL,payload_high_kg DOUBLE NOT NULL,
    reserve_fuel_kg DOUBLE NOT NULL,
    CHECK (payload_low_kg>=0 AND payload_low_kg<=payload_mid_kg AND payload_mid_kg<=payload_high_kg
        AND isfinite(payload_high_kg) AND reserve_fuel_kg>=0 AND isfinite(reserve_fuel_kg))
);
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS load_prior_ref VARCHAR;

-- No default substitutes. A reviewed mapping never overrides a built-in model.
CREATE TABLE IF NOT EXISTS silver_star.openap_surrogate (
    doc8643_typecode VARCHAR PRIMARY KEY REFERENCES silver_star.dim_aircraft_type,
    model_typecode VARCHAR NOT NULL REFERENCES silver_star.dim_aircraft_type,
    review_ref VARCHAR NOT NULL CHECK (length(trim(review_ref))>0),
    rationale VARCHAR NOT NULL CHECK (length(trim(rationale))>0),
    CHECK (doc8643_typecode<>model_typecode)
);
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS openap_match_mode VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS openap_typecode VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS openap_aircraft VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS openap_drag VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS openap_wrap VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS surrogate_review_ref VARCHAR;
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS bad_point_pct DOUBLE;

ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS origin_region VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS dest_region VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS gap_durations_s DOUBLE[];
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS gap_km DOUBLE;
-- Two continents whose legs form a region of their own for gate 2 (seeds/regions.toml, [[pairs]]); both directions are stored.
CREATE TABLE IF NOT EXISTS silver_star.dim_region_pair (continent_a VARCHAR NOT NULL, continent_b VARCHAR NOT NULL, region VARCHAR NOT NULL, PRIMARY KEY (continent_a, continent_b));
-- The share of the distance of a leg between two paired continents with no positions received (filled in on a great circle), percent. NULL on every other leg.
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS gap_km DOUBLE;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS ocean_gap_share_pct DOUBLE;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS split_reason VARCHAR;

-- Each admitted type gets a distance fallback key, including unsupported
-- types. Only the reviewed openap_surrogate table can change a model.
CREATE TABLE IF NOT EXISTS silver_star.dim_fuel_model (
    model_sk BIGINT PRIMARY KEY,
    doc8643_typecode VARCHAR NOT NULL REFERENCES silver_star.dim_aircraft_type,
    fuel_model_code VARCHAR NOT NULL,
    UNIQUE (doc8643_typecode,fuel_model_code)
);
ALTER TABLE silver_star.fact_leg_fuel_estimate ADD COLUMN IF NOT EXISTS model_sk BIGINT;

-- M5 allocation lineage. Loads are never observed in this project yet, so every
-- passenger and cargo mass comes from a reviewed prior with a source, or is MISSING.
-- A MISSING load leaves pax_kg and belly_kg NULL, which gate 3 blocks.
CREATE TABLE IF NOT EXISTS silver_star.dim_allocation_load_prior (
    doc8643_typecode VARCHAR PRIMARY KEY REFERENCES silver_star.dim_aircraft_type,
    pax_load_factor DOUBLE NOT NULL CHECK (pax_load_factor BETWEEN 0 AND 1),
    belly_cargo_kg DOUBLE NOT NULL CHECK (belly_cargo_kg >= 0 AND isfinite(belly_cargo_kg)),
    freighter_cargo_kg DOUBLE CHECK (freighter_cargo_kg IS NULL OR freighter_cargo_kg > 0),
    source_ref VARCHAR NOT NULL CHECK (length(trim(source_ref)) > 0),
    is_observed BOOLEAN NOT NULL DEFAULT FALSE
);
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS fuel_model_class VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_basis VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_prior_ref VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS cargo_kg DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS distance_km DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS pax_km DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS intensity_g_per_pkm DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS is_fallback_distance BOOLEAN DEFAULT FALSE;

-- Why a distance-only leg has no emissions row. EMITTED legs have a reason of NULL.
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_fallback_status (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL,
    status VARCHAR NOT NULL CHECK (status IN ('EMITTED','NOT_QUANTIFIED')),
    reason VARCHAR, PRIMARY KEY (leg_key, calc_run_id),
    CHECK ((status = 'EMITTED') = (reason IS NULL))
);
ALTER TABLE silver_star.dim_run_manifest ADD COLUMN IF NOT EXISTS glec_source_sha256 VARCHAR;
ALTER TABLE silver_star.dim_aircraft_type ADD COLUMN IF NOT EXISTS body_class VARCHAR;
-- Stable operator key from the airline designator, identical in every run and database.
CREATE OR REPLACE MACRO silver_star.operator_key(prefix) AS
    ('0x' || left(md5('OP|' || prefix), 12))::BIGINT + 1;

-- Route inference (M5b). origin_icao and origin_airport_sk always mean the observed snap.
-- An inferred airport sits in its own columns and never overwrites an observed one.
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS origin_icao_inferred VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS dest_icao_inferred VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS origin_source VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS dest_source VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS inference_evidence VARCHAR;
ALTER TABLE silver_stg.flight_legs_stitched ADD COLUMN IF NOT EXISTS route_table_sha256 VARCHAR;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS origin_airport_inferred_sk BIGINT;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS dest_airport_inferred_sk BIGINT;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS origin_source VARCHAR;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS dest_source VARCHAR;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS route_table_sha256 VARCHAR;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS inference_mode VARCHAR;
ALTER TABLE silver_star.dim_run_manifest ADD COLUMN IF NOT EXISTS route_table_sha256 VARCHAR;

-- Gate 2 regions from a tracked seed (seeds/regions.toml), loaded by reference.load.
CREATE TABLE IF NOT EXISTS silver_star.dim_region (continent VARCHAR PRIMARY KEY, region VARCHAR NOT NULL);
CREATE TABLE IF NOT EXISTS control.region_policy (
    threshold_pct DOUBLE NOT NULL, gate_basis VARCHAR NOT NULL
        CHECK (gate_basis IN ('OBSERVED','OBSERVED_PLUS_INFERRED')), version VARCHAR NOT NULL
);
ALTER TABLE control.region_policy ADD COLUMN IF NOT EXISTS include_neither BOOLEAN DEFAULT TRUE;
-- Persisted per-region gate 2 results. Publication reads these, never a recomputation.
CREATE TABLE IF NOT EXISTS silver_star.fact_region_gate (
    calc_run_id UUID NOT NULL, region VARCHAR NOT NULL, legs BIGINT NOT NULL,
    unknown_observed BIGINT NOT NULL, unknown_with_inferred BIGINT NOT NULL,
    pct_observed DOUBLE NOT NULL, pct_with_inferred DOUBLE NOT NULL,
    unknown_without_neither BIGINT NOT NULL, pct_without_neither DOUBLE NOT NULL,
    neither_inferred_legs BIGINT NOT NULL, include_neither BOOLEAN NOT NULL,
    threshold_pct DOUBLE NOT NULL, gate_basis VARCHAR NOT NULL, passed BOOLEAN NOT NULL,
    PRIMARY KEY (calc_run_id, region)
);

-- Human approval of a run that passed QA. Kept outside the run manifest, so approving does not
-- change the digest that QA bound.
CREATE TABLE IF NOT EXISTS silver_star.run_approval (
    calc_run_id UUID PRIMARY KEY, approval_ref VARCHAR NOT NULL CHECK (length(trim(approval_ref)) > 0),
    approved_by VARCHAR NOT NULL, approved_at TIMESTAMPTZ NOT NULL
);

-- Per-asset provenance of the adsb.lol archive of a day (tag used, fallback, parts with our SHA-256).
ALTER TABLE bronze.ingestion_manifest ADD COLUMN IF NOT EXISTS tag_requested VARCHAR;
ALTER TABLE bronze.ingestion_manifest ADD COLUMN IF NOT EXISTS fallback VARCHAR;
ALTER TABLE bronze.ingestion_manifest ADD COLUMN IF NOT EXISTS repository VARCHAR;
ALTER TABLE bronze.ingestion_manifest ADD COLUMN IF NOT EXISTS assets JSON;
ALTER TABLE bronze.ingestion_manifest ADD COLUMN IF NOT EXISTS archive_quality JSON;

-- Distance along the route between an inferred airport and the first or last observed position.
-- It says how much of the flight the fuel estimate does not cover.
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS origin_missing_km DOUBLE;
ALTER TABLE silver_star.fact_flight_leg ADD COLUMN IF NOT EXISTS dest_missing_km DOUBLE;

-- M8a layered load priors. One row is one measure at one grain with provenance. Precedence is the grain,
-- see sql/06_load_priors.sql. The older dim_allocation_load_prior stays as layer 0 (reviewed or observed priors per type).
CREATE TABLE IF NOT EXISTS silver_star.dim_allocation_load_prior_v2 (
    prior_sk BIGINT PRIMARY KEY,
    measure VARCHAR NOT NULL CHECK (measure IN ('PAX_LF', 'SEATS', 'BELLY_KG', 'FREIGHTER_KG')),
    grain VARCHAR NOT NULL CHECK (grain IN ('CARRIER_ROUTE_TYPE', 'ROUTE', 'CARRIER_TYPE', 'COUNTRY',
        'TYPE_ALL_CARRIERS', 'CLASS_DISTANCE_DEFAULT', 'DESNZ_HAUL')),
    operator_icao VARCHAR, airport_a VARCHAR, airport_b VARCHAR, doc8643_typecode VARCHAR,
    country_iso2 VARCHAR, body_class VARCHAR, distance_band VARCHAR,
    value DOUBLE NOT NULL CHECK (isfinite(value) AND value >= 0),
    n_departures DOUBLE NOT NULL, source_code VARCHAR NOT NULL, licence VARCHAR NOT NULL,
    ref_period_start DATE NOT NULL, ref_period_end DATE NOT NULL, source_sha256 VARCHAR NOT NULL
);
-- The prior each leg of a calculation resolved to, per measure, with grain, source and reference period.
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_load_prior (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL,
    pax_lf DOUBLE, pax_lf_grain VARCHAR, pax_lf_source VARCHAR, pax_lf_period VARCHAR, pax_lf_n DOUBLE,
    seats DOUBLE, seats_grain VARCHAR, seats_source VARCHAR, seats_period VARCHAR, seats_n DOUBLE,
    belly_kg DOUBLE, belly_grain VARCHAR, belly_source VARCHAR, belly_period VARCHAR, belly_n DOUBLE,
    freighter_kg DOUBLE, freighter_grain VARCHAR, freighter_source VARCHAR, freighter_period VARCHAR, freighter_n DOUBLE,
    is_observed BOOLEAN NOT NULL DEFAULT FALSE, is_default_load BOOLEAN NOT NULL DEFAULT FALSE,
    seat_basis VARCHAR, load_grain VARCHAR, load_source VARCHAR, load_ref_period VARCHAR, load_sample_departures DOUBLE,
    PRIMARY KEY (leg_key, calc_run_id)
);
-- A narrower load cell skipped because it was too thin or implausibly low (seeds/load_sources.toml, [cell_rule]): why, and which cell.
ALTER TABLE silver_star.fact_leg_load_prior ADD COLUMN IF NOT EXISTS cell_skipped_reason VARCHAR;
ALTER TABLE silver_star.fact_leg_load_prior ADD COLUMN IF NOT EXISTS cell_skipped_note VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_cell_skipped BOOLEAN DEFAULT FALSE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_grain VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_source VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_ref_period VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS load_sample_departures DOUBLE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS is_default_load BOOLEAN DEFAULT FALSE;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS seat_basis VARCHAR;
ALTER TABLE silver_star.dim_run_manifest ADD COLUMN IF NOT EXISTS code_dirty BOOLEAN;
-- Fuel of a leg at the payload its resolved passenger load factor implies. The solver runs only an empty, a default-load and
-- a full aircraft (fact_leg_fuel_estimate low, mid, high); this interpolates the middle value, low and high stay the envelope.
CREATE TABLE IF NOT EXISTS silver_star.fact_leg_fuel_load (
    leg_key UUID NOT NULL, calc_run_id UUID NOT NULL, load_fraction DOUBLE,
    load_source VARCHAR NOT NULL CHECK (load_source IN ('RESOLVED_LOAD_FACTOR', 'DEFAULT_LOAD_FRACTION')),
    fuel_kg_mid DOUBLE, PRIMARY KEY (leg_key, calc_run_id)
);
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS intensity_null_reason VARCHAR;
ALTER TABLE silver_star.dim_run_manifest ADD COLUMN IF NOT EXISTS load_priors_sha256 VARCHAR;
ALTER TABLE silver_star.fact_leg_emissions_allocation ADD COLUMN IF NOT EXISTS cargo_grain VARCHAR;
