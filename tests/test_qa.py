"""Synthetic gate inputs only. No official factors, flight identifiers or real aircraft."""

import hashlib
import secrets
from contextlib import nullcontext
from uuid import uuid4

import duckdb
import pytest

from airlanelog import disclosure
from airlanelog.qa import BlockingQAError, apply_schema, run_qa

GRADES = "pct_grade_a pct_grade_b pct_grade_c pct_grade_d wtw_full_leg_low_kg wtw_full_leg_high_kg"
FILL = GRADES + " " + " ".join(f"pct_fill_{c.lower()}" for c in disclosure.CODES)


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 2}) as con:
        apply_schema(con)
        con.execute("SET schema='silver_star'")
        yield con


@pytest.fixture
def staged(db):
    run, build, source, leg = (uuid4() for _ in range(4))
    db.execute(
        """
        INSERT INTO bronze.ingestion_manifest
            (run_id, day, coverage_hours_present, raw_stream_records_total, bronze_written_records, dropped)
        VALUES (?, '2000-01-01', 24, 6, 1, MAP {'flags':2, 'type':3})
    """,
        [source],
    )
    db.execute(
        """
        INSERT INTO dim_run_manifest (run_id, ingestion_id, leg_build_run_id, primary_factor_sk)
        VALUES (?, ?, ?, 1)
    """,
        [run, source, build],
    )
    db.execute(
        """
        INSERT INTO dim_aircraft_scd2 (aircraft_version_sk, aircraft_sk, icao24, registration)
        VALUES (1, ?, '000001', 'SYNTHETIC-ONLY')
    """,
        [secrets.randbelow(2**62) + 1],
    )
    db.execute("""
        INSERT INTO dim_airport (airport_sk) VALUES (1), (2);
        INSERT INTO dim_factor_set
            (factor_sk, standard_id, version, basis, is_disaggregation_verified, rfi_co2_basis)
        VALUES (1, 'SYNTHETIC', 'fixture', 'FUEL', TRUE, 'SOURCE_EXACT');
        INSERT INTO dim_allocation_rule (alloc_rule_sk, rule_code)
        VALUES (1, 'IATA_EQUAL_MASS'), (2, 'ICAO_PLUS_50KG_SEAT');
    """)
    db.execute(
        """
        INSERT INTO fact_flight_leg
            (leg_key, leg_build_run_id, dep_date_sk, dep_ts_utc, aircraft_version_sk,
             origin_airport_sk, dest_airport_sk, origin_source, dest_source, flight_purpose, is_commercial, is_surface)
        VALUES (?, ?, 20000101, '2000-01-01 01:00:00+00', 1, 1, 2, 'OBSERVED_SNAP', 'OBSERVED_SNAP', 'SCHEDULED_PAX_BELLY', TRUE, FALSE)
    """,
        [leg, build],
    )
    db.execute(
        """
        INSERT INTO fact_leg_fuel_estimate
            (leg_key, calc_run_id, fuel_model_code, dep_date_sk, mass0_converged, is_payload_capped)
        VALUES (?, ?, 'OPENAP', 20000101, TRUE, FALSE)
    """,
        [leg, run],
    )
    db.execute(
        """
        INSERT INTO fact_leg_emissions_allocation
            (leg_key, calc_run_id, factor_sk, alloc_rule_sk, dep_month_sk, pax_kg, belly_kg, total_kg,
             ttw_co2_kg, ttw_no_rf_kg, wtt_no_rf_kg, ttw_with_rf_kg, wtt_with_rf_kg,
             intensity_g_per_tkm, freight_tkm,fuel_model_code,fuel_scenario)
        SELECT ?, ?, 1, alloc_rule_sk, 200001, 75, 25, 100, 10, 80, 20, 87, 20, 500, 50, 'OPENAP','mid'
        FROM dim_allocation_rule
    """,
        [leg, run],
    )
    db.execute(
        """
        INSERT INTO fact_leg_emissions_defra_cmp VALUES (?, ?, 'FUEL', 100,1,NULL,'OPENAP','mid')
    """,
        [leg, run],
    )
    return run


def results(db, run):
    return db.execute(
        """
        SELECT gate_id, check_name, severity, measured_value, comparison, threshold, passed
        FROM fact_pipeline_qa WHERE calc_run_id = ? ORDER BY gate_id
    """,
        [run],
    ).fetchall()


def test_ddl_idempotent(db):
    apply_schema(db)
    for table, key in (
        ("dim_aircraft_scd2", "aircraft_sk"),
        ("dim_airport", "airport_sk"),
        ("dim_operator_scd2", "operator_sk"),
    ):
        assert db.execute(f"SELECT {key} FROM {table}").fetchall() == [(-1,)]
    assert db.execute(
        "SELECT disclosure_sk,disclosure_value FROM dim_disclosure"
    ).fetchall() == [(0, None)]
    assert db.execute("SELECT * FROM gold.v_agent_iata_current").fetchall() == []


def test_all_pass_and_preserve_results(db, staged):
    run_qa(db, staged)
    before = results(db, staged)
    assert [r[0] for r in before] == list(range(1, 15))
    assert all(r[-1] and r[3] is not None for r in before)
    assert [r[0] for r in before if r[2] == "WARNING"] == [2, 7, 8, 9]
    with pytest.raises(ValueError, match="staged"):
        run_qa(db, staged)
    apply_schema(db)
    assert results(db, staged) == before


@pytest.mark.parametrize(
    ("gate", "corruption"),
    [
        (1, "INSERT INTO fact_leg_fuel_estimate SELECT * FROM fact_leg_fuel_estimate"),
        (2, "UPDATE fact_flight_leg SET dest_airport_sk=-1"),
        (
            3,
            "UPDATE fact_leg_emissions_allocation SET belly_kg=30 WHERE alloc_rule_sk=2",
        ),
        (4, "UPDATE fact_leg_emissions_allocation SET wtt_with_rf_kg=21"),
        (5, "UPDATE dim_factor_set SET is_disaggregation_verified=FALSE"),
        (6, "UPDATE fact_leg_emissions_defra_cmp SET wtw_no_rf_kg=98"),
        (7, "UPDATE fact_leg_fuel_estimate SET is_payload_capped=TRUE"),
        (8, "UPDATE fact_leg_emissions_allocation SET intensity_g_per_tkm=249"),
        (9, "UPDATE bronze.ingestion_manifest SET coverage_hours_present=23"),
        (10, "UPDATE fact_flight_leg SET is_surface=TRUE"),
        (
            11,
            "UPDATE dim_disclosure SET disclosure_value='INVALID' WHERE disclosure_sk=0",
        ),
        (
            12,
            "UPDATE dim_run_manifest SET approved_disclosure_sk=7; UPDATE fact_leg_emissions_allocation SET disclosure_sk=7",
        ),
        (
            13,
            "INSERT INTO dim_disclosure (disclosure_sk, disclosure_code, approval_ref) VALUES (1,'TEST','TEST'); UPDATE fact_leg_emissions_allocation SET disclosure_sk=1",
        ),
        (14, "UPDATE bronze.ingestion_manifest SET raw_stream_records_total=5"),
    ],
)
def test_one_failure_per_gate(db, staged, gate, corruption):
    db.execute(corruption)
    blocking = gate not in (7, 8, 9)
    with pytest.raises(BlockingQAError) if blocking else nullcontext():
        run_qa(db, staged)
    rows = results(db, staged)
    assert len(rows) == 14
    assert [r[0] for r in rows if not r[-1]] == [gate]
    assert rows[gate - 1][2] == ("BLOCKING" if blocking else "WARNING")
    assert db.execute("SELECT run_status FROM dim_run_manifest").fetchone() == (
        "QA_FAILED" if blocking else "QA_PASSED",
    )


def test_gold_contract(db, staged):
    db.execute("INSERT INTO current_release VALUES (20000101,?)", [staged])
    run_qa(db, staged)
    assert db.execute("SELECT * FROM gold.v_agent_iata_current").fetchall() == []
    db.execute("UPDATE dim_run_manifest SET run_status='APPROVED'")
    base = "leg_key aircraft_sk calc_run_id dep_ts_utc origin_airport_sk dest_airport_sk origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade fuel_rel_uncertainty_pct wtw_low_kg wtw_high_kg fuel_partial_shortfall_pct wtw_no_rf_kg disclosure_value"
    expected = {
        "v_agent_iata_current": base,
        "v_agent_icao_cmp": base,
        "mart_leg_emissions_current": base,
        "mart_route_intensity_monthly": "calc_run_id dep_month origin_airport_sk dest_airport_sk rule_code intensity_g_per_tkm legs legs_observed_segment_only " + FILL,
        "mart_iso14083_disclosure": "leg_key calc_run_id origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade disclosure_value",
        "mart_defra_reconciliation": "leg_key calc_run_id origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade wtw_no_rf_kg defra_wtw_no_rf_kg",
        "mart_audit_lineage_export": "leg_key aircraft_sk calc_run_id origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade",
        "mart_leg_flags_current": "leg_key aircraft_sk calc_run_id wtw_no_rf_kg fuel_model_class load_basis load_prior_ref factor_standard factor_version origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade fuel_rel_uncertainty_pct wtw_low_kg wtw_high_kg fuel_partial_shortfall_pct load_grain load_source load_ref_period load_sample_departures seat_basis intensity_null_reason fuel_load_source fuel_load_fraction ocean_gap_share_pct is_factor_verified intensity_g_per_pkm_modelled intensity_g_per_tkm_modelled intensity_pkm_rel_uncertainty_pct intensity_tkm_rel_uncertainty_pct",
        "mart_emissions_by_operator_day": "calc_run_id dep_date operator_sk icao_airline_code legs legs_observed_segment_only wtw_full_leg_kg wtw_observed_segment_only_kg pct_fuel_exact pct_fuel_synonym pct_fuel_surrogate pct_fuel_fallback pct_load_assumed pct_factor_unverified pct_endpoint_inferred " + FILL,
        "mart_emissions_by_route_day": "calc_run_id dep_date origin_airport_sk dest_airport_sk origin_icao dest_icao legs legs_observed_segment_only wtw_full_leg_kg wtw_observed_segment_only_kg pct_fuel_exact pct_fuel_synonym pct_fuel_surrogate pct_fuel_fallback pct_load_assumed pct_factor_unverified pct_endpoint_inferred " + FILL,
        "mart_emissions_by_type_day": "calc_run_id dep_date doc8643_typecode body_class legs legs_observed_segment_only wtw_full_leg_kg wtw_observed_segment_only_kg pct_fuel_exact pct_fuel_synonym pct_fuel_surrogate pct_fuel_fallback pct_load_assumed pct_factor_unverified pct_endpoint_inferred " + FILL + " intensity_g_per_tkm_modelled intensity_g_per_pkm_modelled",
        "mart_run_coverage": "calc_run_id eligible_legs legs_with_emissions",
        "mart_leg_route_current": "leg_key aircraft_sk calc_run_id dep_date origin_icao dest_icao route_key doc8643_typecode body_class operator_icao origin_source dest_source fuel_track_coverage fill_kinds fuel_quality_grade comparable load_basis intensity_null_reason wtw_no_rf_kg wtw_low_kg wtw_high_kg fuel_rel_uncertainty_pct intensity_g_per_pkm_modelled intensity_g_per_tkm_modelled",
    }
    names = db.execute(
        "SELECT table_name FROM information_schema.views WHERE table_schema='gold'"
    ).fetchall()
    assert {name for (name,) in names} == set(expected)
    natural = db.execute(
        "SELECT icao24,registration FROM dim_aircraft_scd2 WHERE aircraft_sk<>-1"
    ).fetchone()
    forbidden = set(natural)
    for raw in natural:
        for alg in ("md5", "sha1", "sha256", "sha512"):
            forbidden.add(hashlib.new(alg, raw.encode()).hexdigest())
        forbidden.add(raw.encode().hex())
    for name, columns in expected.items():
        view = db.execute(f"SELECT * FROM gold.{name}")
        assert [d[0] for d in view.description] == columns.split()
        rows = view.fetchall()
        assert len(rows) == 1
        for value in rows[0]:
            assert str(value).lower() not in {token.lower() for token in forbidden}
    assert (
        db.execute(
            "SELECT leg_key,aircraft_sk,disclosure_value FROM gold.v_agent_iata_current"
        ).fetchall()
        == db.execute("""
        SELECT leg_key,aircraft_sk,NULL FROM fact_flight_leg JOIN dim_aircraft_scd2 USING (aircraft_version_sk)
    """).fetchall()
    )


def test_boundary_severity_and_run_isolation(db, staged):
    db.execute("""
        INSERT INTO fact_flight_leg
        SELECT l.* REPLACE (uuid() AS leg_key, IF(i<=3,-1,1) AS aircraft_version_sk)
        FROM fact_flight_leg l CROSS JOIN range(1,20) t(i);
        INSERT INTO fact_leg_fuel_estimate
        SELECT f.* REPLACE (uuid() AS leg_key, i<>1 AS mass0_converged)
        FROM fact_leg_fuel_estimate f CROSS JOIN range(1,20) t(i);
        INSERT INTO fact_leg_fuel_estimate
        SELECT * REPLACE ('ALTERNATE' AS fuel_model_code) FROM fact_leg_fuel_estimate;
        INSERT INTO fact_leg_fuel_estimate
        SELECT * REPLACE (uuid() AS calc_run_id, FALSE AS mass0_converged) FROM fact_leg_fuel_estimate;
        UPDATE fact_leg_emissions_allocation SET belly_kg=25.01, ttw_with_rf_kg=87.01,
            intensity_g_per_tkm=250;
        UPDATE fact_leg_emissions_defra_cmp SET wtw_no_rf_kg=101;
        INSERT INTO fact_leg_emissions_defra_cmp
        SELECT * REPLACE ('TKM' AS basis, 500 AS wtw_no_rf_kg) FROM fact_leg_emissions_defra_cmp;
    """)
    run_qa(db, staged)
    rows = results(db, staged)
    assert [r[0] for r in rows if not r[-1]] == [2, 7]
    assert rows[1][2:] == ("WARNING", 15.0, "<=", 0, False)
    assert rows[6][2:] == ("WARNING", 5.0, "<", 5, False)
    assert rows[5][3] == 1.0


@pytest.mark.parametrize(
    ("statement", "gate"),
    [
        ("UPDATE dim_factor_set SET rfi_co2_basis='UNAVAILABLE'", 5),
        ("UPDATE fact_leg_emissions_allocation SET ttw_with_rf_kg=NULL", 4),
        ("UPDATE fact_leg_emissions_allocation SET ttw_with_rf_kg=88", 4),
        ("UPDATE fact_leg_emissions_allocation SET total_kg=NULL", 3),
        ("UPDATE fact_flight_leg SET is_commercial=FALSE", 10),
        ("CREATE VIEW gold.invalid AS SELECT icao24 FROM dim_aircraft_scd2", 10),
        ("UPDATE bronze.ingestion_manifest SET dropped=MAP {'type':NULL}", 14),
        ("UPDATE fact_leg_emissions_defra_cmp SET basis='TKM'", 6),
    ],
)
def test_fail_closed(db, staged, statement, gate):
    db.execute(statement)
    with pytest.raises(BlockingQAError):
        run_qa(db, staged)
    assert [r[0] for r in results(db, staged) if not r[-1]] == [gate]


def test_distinct_approval_factor_method_and_run(db, staged):
    db.execute("""
        UPDATE fact_leg_emissions_allocation SET ttw_no_rf_kg=90, ttw_with_rf_kg=97 WHERE alloc_rule_sk=2;
        INSERT INTO dim_factor_set SELECT * REPLACE (2 AS factor_sk) FROM dim_factor_set;
        INSERT INTO fact_leg_emissions_allocation
        SELECT * REPLACE (2 AS factor_sk, 120 AS ttw_no_rf_kg, 127 AS ttw_with_rf_kg)
        FROM fact_leg_emissions_allocation;
        INSERT INTO fact_leg_emissions_allocation
        SELECT * REPLACE (uuid() AS calc_run_id, NULL AS disclosure_sk)
        FROM fact_leg_emissions_allocation;
    """)
    run_qa(db, staged)
    db.execute("UPDATE dim_run_manifest SET run_status='APPROVED'")
    assert db.execute("SELECT * FROM gold.mart_leg_emissions_current").fetchall() == []
    db.execute("INSERT INTO current_release VALUES (20000101,?)", [staged])
    assert db.execute(
        "SELECT wtw_no_rf_kg FROM gold.v_agent_iata_current"
    ).fetchall() == [(100,)]
    assert db.execute("SELECT wtw_no_rf_kg FROM gold.v_agent_icao_cmp").fetchall() == [
        (110,)
    ]
    with pytest.raises(ValueError, match="staged"):
        run_qa(db, staged)


def test_partial_fuel_comparison_cannot_hide_missing_leg(db, staged):
    db.execute("""
        CREATE TEMP TABLE extra AS SELECT uuid() AS id;
        INSERT INTO fact_leg_fuel_estimate SELECT * REPLACE ((SELECT id FROM extra) AS leg_key) FROM fact_leg_fuel_estimate;
        INSERT INTO fact_flight_leg SELECT * REPLACE ((SELECT id FROM extra) AS leg_key)
            FROM fact_flight_leg;
        INSERT INTO fact_leg_emissions_allocation SELECT * REPLACE ((SELECT id FROM extra) AS leg_key)
            FROM fact_leg_emissions_allocation;
    """)
    with pytest.raises(BlockingQAError, match="GLEC_VS_DESNZ_PARITY"):
        run_qa(db, staged)
    assert [r[0] for r in results(db, staged) if not r[-1]] == [6]


def test_retention_settings_are_explicit_and_idempotent(db):
    apply_schema(db)
    assert db.execute("""
        SELECT bronze_partition_days, hot_buffer_hours_if_enabled, silver_position_days,
               silver_snapshot_guard, silver_hard_cap_policy,
               silver_identity_mapping_policy, blocklist_removal_deletes_mapping,
               gold_retention_days, gold_snapshot_interval_days, blocklist_purge_schedule
        FROM control.retention_policy
    """).fetchall() == [
        (7, 48, 7, False, "HARD_MAX_90_DAYS", "WHILE_GOLD_EXISTS", True, None, 7, "monthly")
    ]


def test_changed_content_loses_publication(db, staged):
    run_qa(db, staged)
    db.execute("UPDATE dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO current_release VALUES (20000101,?)", [staged])
    assert db.execute("SELECT count(*) FROM gold.v_agent_iata_current").fetchone() == (
        1,
    )
    db.execute("UPDATE fact_leg_fuel_estimate SET fuel_kg_mid=77")
    assert not db.execute("SELECT * FROM gold.v_agent_iata_current").fetchall()


def test_alias_cannot_hide_identifier(db, staged):
    db.execute(
        "CREATE OR REPLACE VIEW gold.mart_audit_lineage_export AS SELECT icao24 AS leg_key FROM dim_aircraft_scd2"
    )
    with pytest.raises(BlockingQAError, match="NON_AVIATION"):
        run_qa(db, staged)


def test_all_distance_fallback(db, staged):
    db.execute("""
        UPDATE fact_leg_emissions_defra_cmp SET basis='TKM',distance_km=123,fuel_model_code='DISTANCE';
        UPDATE dim_factor_set SET basis='TKM';
        UPDATE fact_leg_fuel_estimate SET fuel_model_code='DISTANCE',is_fallback=TRUE;
        UPDATE fact_leg_emissions_allocation SET fuel_model_code='DISTANCE',ttw_with_rf_kg=NULL,wtt_with_rf_kg=NULL;
    """)
    run_qa(db, staged)
    assert results(db, staged)[5][-1]
