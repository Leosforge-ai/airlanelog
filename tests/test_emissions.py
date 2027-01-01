"""Synthetic inputs only. Factor numbers here are fixtures, never sources."""

from uuid import uuid4

import duckdb
import pytest

from airlanelog import emissions
from airlanelog.qa import BlockingQAError, apply_schema, run_qa
from airlanelog.reference import iso14083
from airlanelog.reference.factor_set import STANDARD_ID_DESNZ
from airlanelog.reference.load import load_allocation_rules

TTW, WTT = 3.0, 0.5  # synthetic kg CO2e per kg fuel
PRIMARY, DESNZ, UNVERIFIED = 1, 2, 3


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 2}) as con:
        apply_schema(con)
        load_allocation_rules(con)
        yield con


def leg(db, run, build, version, purpose, *, fuel, model="OPENAP", mode="EXACT",
        gcd=1000.0, origin=1, dest=2, flight="TST123", converged=True):
    key = uuid4()
    db.execute(
        """INSERT INTO silver_star.fact_flight_leg
           (leg_key, leg_build_run_id, dep_date_sk, dep_ts_utc, aircraft_version_sk, origin_airport_sk,
            dest_airport_sk, origin_source, dest_source, operator_sk, flight_purpose, is_commercial,
            is_surface, gcd_km)
           VALUES (?,?,20000101,'2000-01-01 01:00:00+00',?,?,?,?,?,1,?,TRUE,FALSE,?)""",
        [key, build, version, origin, dest, "OBSERVED_SNAP" if origin != -1 else None,
         "OBSERVED_SNAP" if dest != -1 else None, purpose, gcd],
    )
    db.execute(
        """INSERT INTO silver_star.fact_leg_fuel_estimate
           (leg_key, calc_run_id, fuel_model_code, dep_date_sk, fuel_kg_low, fuel_kg_mid, fuel_kg_high,
            mass0_converged, is_payload_capped, openap_match_mode, is_fallback)
           VALUES (?,?,?,20000101,?,?,?,?,FALSE,?,?)""",
        [key, run, model, fuel and fuel * 0.9, fuel, fuel and fuel * 1.1, converged, mode,
         model == "DISTANCE"],
    )
    return key


@pytest.fixture
def world(db):
    run, build, source = uuid4(), uuid4(), uuid4()
    db.execute(
        """INSERT INTO bronze.ingestion_manifest
           (run_id, day, coverage_hours_present, raw_stream_records_total, bronze_written_records, dropped)
           VALUES (?, '2000-01-01', 24, 3, 1, MAP {'flags':2})""",
        [source],
    )
    db.execute(
        "INSERT INTO silver_star.dim_run_manifest (run_id, ingestion_id, leg_build_run_id, primary_factor_sk)"
        " VALUES (?,?,?,-1)",
        [run, source, build],
    )
    db.execute(
        """INSERT INTO silver_star.dim_airport (airport_sk, icao_code, country_iso2)
           VALUES (1,'XXAA','DE'), (2,'XXBB','US'), (3,'XXCC','GB')"""
    )
    db.execute("INSERT INTO silver_star.dim_operator_scd2 (operator_sk, icao_airline_code) VALUES (1,'TST')")
    db.execute(
        """INSERT INTO silver_star.dim_aircraft_type
           (doc8643_typecode, seat_prior, mtow_prior_kg, seat_source, mtow_source, seat_verified,
            mtow_verified, registry_version, registry_sha256) VALUES
           ('PAX1',100,60000,'fixture','fixture',FALSE,FALSE,'t','t'),
           ('FRT1',NULL,200000,NULL,'fixture',FALSE,FALSE,'t','t')"""
    )
    db.execute(
        """INSERT INTO silver_star.dim_aircraft_scd2 (aircraft_version_sk, aircraft_sk, doc8643_typecode)
           VALUES (1,11,'PAX1'), (2,12,'FRT1')"""
    )
    db.execute(
        """INSERT INTO silver_star.dim_allocation_load_prior VALUES
           ('PAX1', 0.8, 2000, NULL, 'FIXTURE-PRIOR', FALSE),
           ('FRT1', 0.8, 0, 20000, 'FIXTURE-PRIOR', FALSE)"""
    )
    db.execute(
        """INSERT INTO silver_star.dim_factor_set
           (factor_sk, standard_id, version, basis, ttw_co2_kg_per_unit, ttw_co2e_kg_per_unit,
            wtt_co2e_kg_per_unit, rf_co2_multiplier, is_disaggregation_verified, rfi_co2_basis)
           VALUES (1,'SYNTHETIC','f','FUEL',?,?,?,1.7,TRUE,'SOURCE_EXACT'),
                  (2,?,'f','FUEL',?,?,?,1.7,TRUE,'SOURCE_EXACT'),
                  (3,'SYNTHETIC_UNVERIFIED','f','FUEL',?,?,?,NULL,FALSE,'UNAVAILABLE')""",
        [TTW, TTW, WTT, STANDARD_ID_DESNZ, TTW, TTW, WTT, TTW, TTW, WTT],
    )
    return run, build


def rows(db, run, where="TRUE"):
    return db.execute(
        f"""SELECT leg_key, factor_sk, rule_code, pax_kg, belly_kg, total_kg, ttw_no_rf_kg, wtt_no_rf_kg,
                   ttw_co2_kg, ttw_with_rf_kg, wtt_with_rf_kg, load_basis, fuel_model_class,
                   freight_tkm, intensity_g_per_tkm, intensity_g_per_pkm, is_normative
            FROM silver_star.fact_leg_emissions_allocation a
            JOIN silver_star.dim_allocation_rule USING (alloc_rule_sk)
            WHERE calc_run_id=? AND {where} ORDER BY rule_code, factor_sk""",
        [run],
    ).fetchall()


def test_iso_constants_arithmetic():
    row, ref = iso14083.load_row()
    assert row.is_disaggregation_verified and ref["verification"] == "VERIFIED"
    assert row.rfi_co2_basis == "UNAVAILABLE"  # verified, but with no radiative-forcing basis
    assert row.ttw_co2_kg_per_unit == pytest.approx(3.16)
    wtw = row.ttw_co2e_kg_per_unit + row.wtt_co2e_kg_per_unit
    assert wtw == pytest.approx(89.0 * 43.1 / 1000)
    assert len(ref["sha256"]) == 64


def test_mass_balance_and_both_rules(db, world):
    run, build = world
    key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = {r[2]: r for r in rows(db, run, f"factor_sk={PRIMARY}")}
    total = 5000 * (TTW + WTT)
    # 80 passengers at 100 kg, 2000 kg cargo. ICAO adds 50 kg for each of 100 seats.
    belly = {"IATA_EQUAL_MASS": total * 2000 / 10000, "ICAO_PLUS_50KG_SEAT": total * 2000 / 15000}
    for rule, share in belly.items():
        r = got[rule]
        assert float(r[5]) == pytest.approx(total)
        assert float(r[4]) == pytest.approx(share, abs=1e-6)
        assert abs(float(r[3]) + float(r[4]) - float(r[5])) <= 0.01
        assert r[11] == "PRIOR" and r[12] == "EXACT" and r[0] == key
    assert got["IATA_EQUAL_MASS"][13] == pytest.approx(2.0 * 1000)
    assert got["IATA_EQUAL_MASS"][15] == pytest.approx(float(got["IATA_EQUAL_MASS"][3]) * 1000 / (80 * 1000))


def test_freighter_allocates_everything_to_cargo(db, world):
    run, build = world
    leg(db, run, build, 2, "DEDICATED_FREIGHTER", fuel=5000.0, mode="SYNONYM")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    (r,) = rows(db, run, f"factor_sk={PRIMARY}")
    assert r[2] == "FREIGHTER_100" and float(r[3]) == 0 and float(r[4]) == float(r[5])
    assert r[12] == "SYNONYM" and r[13] == pytest.approx(20 * 1000)
    assert r[14] == pytest.approx(float(r[5]) * 1000 / 20000)


def test_rfi_touches_only_verified_combustion_co2(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, UNVERIFIED, DESNZ)
    bad = rows(db, run, f"factor_sk={UNVERIFIED}")
    assert bad and all(r[9] is None and r[10] is None for r in bad)
    for r in rows(db, run, f"factor_sk={DESNZ}"):
        assert float(r[6]) == pytest.approx(5000 * TTW) and float(r[7]) == pytest.approx(5000 * WTT)
        assert float(r[9]) - float(r[6]) == pytest.approx(0.7 * float(r[8]))
        assert float(r[10]) == float(r[7])
        assert not r[16]
    assert all(r[16] for r in bad)


def test_missing_load_is_never_zero_and_blocks_gate_3(db, world):
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, PRIMARY, DESNZ)
    for r in rows(db, run):
        assert r[3] is None and r[4] is None and r[11] == "MISSING"
        assert r[15] is None and r[14] is None
        assert float(r[5]) > 0
    with pytest.raises(BlockingQAError, match="MASS_BALANCE_ALLOC"):
        run_qa(db, run)


def test_distance_fallback_has_no_uplift_and_never_zero(db, world):
    run, build = world
    db.execute(
        """INSERT INTO silver_star.dim_factor_set
           (factor_sk, standard_id, version, basis, distance_band, ttw_co2e_kg_per_unit, wtt_co2e_kg_per_unit)
           VALUES (200,?,'f','TKM','International, to/from non-UK',0.6,0.1),
                  (201,?,'f','TKM','Domestic, to/from UK',0.9,0.2)""",
        [STANDARD_ID_DESNZ, STANDARD_ID_DESNZ],
    )
    freight = leg(db, run, build, 2, "DEDICATED_FREIGHTER", fuel=None, model="DISTANCE", mode="UNSUPPORTED")
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=None, model="DISTANCE", mode="UNSUPPORTED")
    leg(db, run, build, 2, "DEDICATED_FREIGHTER", fuel=None, model="DISTANCE", mode="UNSUPPORTED",
        origin=2, dest=3)  # touches the UK, the short and long bands are unverified
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = rows(db, run)
    assert [r[0] for r in got] == [freight]
    r = got[0]
    assert r[1] == 200 and r[16] is False and r[12] == "FALLBACK"
    # 20 t over 1000 km, tonne.km factor used as published, no detour added.
    assert float(r[5]) == pytest.approx(20 * 1000 * (0.6 + 0.1))
    cmp = db.execute(
        "SELECT basis, wtw_no_rf_kg, distance_km FROM silver_star.fact_leg_emissions_defra_cmp WHERE calc_run_id=?",
        [run],
    ).fetchall()
    assert [(b, float(w), d) for b, w, d in cmp] == [("TKM", pytest.approx(14000), 1000.0)]


def test_primary_rows_do_not_sum_across_factors(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, PRIMARY, DESNZ, comparator_sks=(UNVERIFIED,))
    kinds = db.execute(
        "SELECT factor_sk, count(*) FILTER (WHERE is_normative) FROM silver_star.fact_leg_emissions_allocation"
        " WHERE calc_run_id=? GROUP BY factor_sk ORDER BY 1",
        [run],
    ).fetchall()
    assert kinds == [(1, 2), (2, 0), (3, 0)]


def test_flags_reach_gold_and_gates_pass(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, mode="SYNONYM")
    leg(db, run, build, 2, "DEDICATED_FREIGHTER", fuel=5000.0)
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    flags = dict(
        db.execute(
            "SELECT fuel_model_class, load_basis FROM gold.mart_leg_flags_current ORDER BY 1"
        ).fetchall()
    )
    assert flags == {"EXACT": "PRIOR", "SYNONYM": "PRIOR"}
    (agg,) = db.execute(
        "SELECT legs, wtw_full_leg_kg + coalesce(wtw_observed_segment_only_kg, 0), pct_fuel_exact, pct_fuel_synonym, pct_load_assumed FROM gold.mart_emissions_by_operator_day"
    ).fetchall()
    assert agg[0] == 2 and agg[1] == pytest.approx(2 * 17500) and agg[2:] == (50.0, 50.0, 100.0)
    assert db.execute("SELECT eligible_legs, legs_with_emissions FROM gold.mart_run_coverage").fetchone() == (2, 2)
    # Default rule only, so a leg is counted once in the published views.
    assert db.execute("SELECT count(*) FROM gold.mart_leg_emissions_current").fetchone() == (2,)


def test_second_calculation_and_unstaged_runs_are_refused(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, PRIMARY, DESNZ)
    with pytest.raises(ValueError, match="already has emissions"):
        emissions.calculate(db, run, PRIMARY, DESNZ)
    with pytest.raises(ValueError, match="staged run"):
        emissions.calculate(db, uuid4(), PRIMARY, DESNZ)


def test_unknown_factor_is_refused(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    with pytest.raises(ValueError, match="FUEL rows"):
        emissions.calculate(db, run, 999, DESNZ)


def test_glec_rows_stay_unverified_and_the_iso_set_follows_its_record(db, tmp_path, monkeypatch):
    import hashlib

    from airlanelog.reference import glec
    from airlanelog.reference.load import load_glec_factors, load_iso_factor

    sk = load_iso_factor(db)
    assert load_iso_factor(db) == sk  # idempotent
    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(b"synthetic")
    digest = hashlib.sha256(b"synthetic").hexdigest()
    monkeypatch.setattr(glec, "GLEC_PDF_SHA256", digest)
    assert load_glec_factors(db, [{"source_row_ref": "p87", "basis": "FUEL"}], pdf) == 1
    got = db.execute(
        "SELECT standard_id, is_disaggregation_verified, rfi_co2_basis, source_doc_id "
        "FROM silver_star.dim_factor_set WHERE standard_id IN (?,?) ORDER BY 1",
        [iso14083.STANDARD_ID_ISO, glec.GLEC_STANDARD_ID],
    ).fetchall()
    # GLEC rows are always unverified; the ISO 14083/CORSIA set takes its flag from the verification record in its seed.
    assert {g[0]: g[1] for g in got} == {glec.GLEC_STANDARD_ID: False, iso14083.STANDARD_ID_ISO: True}
    assert got[0][3] == f"GLEC_Framework_v3.3@sha256:{digest}"
    pdf.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="pinned SHA-256"):
        load_glec_factors(db, [{"source_row_ref": "p88", "basis": "FUEL"}], pdf)
    assert db.execute("SELECT count(*) FROM silver_star.dim_factor_set").fetchone() == (2,)


def status(db, run):
    return {
        k: (s_, r)
        for k, s_, r in db.execute(
            "SELECT leg_key, status, reason FROM silver_star.fact_leg_fallback_status WHERE calc_run_id=?",
            [run],
        ).fetchall()
    }


def test_passenger_fallback_and_recorded_reasons(db, world):
    run, build = world
    db.execute(
        """INSERT INTO silver_star.dim_factor_set
           (factor_sk, standard_id, version, basis, distance_band, ttw_co2e_kg_per_unit, wtt_co2e_kg_per_unit)
           VALUES (210,?,'f','PKM','International, to/from non-UK',0.08,0.02)""",
        [STANDARD_ID_DESNZ],
    )
    ok = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=None, model="DISTANCE", mode="UNSUPPORTED")
    uk = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=None, model="DISTANCE", mode="UNSUPPORTED",
             origin=2, dest=3)
    unknown = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=None, model="DISTANCE", mode="UNSUPPORTED",
                  origin=-1, dest=2)
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior WHERE doc8643_typecode='FRT1'")
    noload = leg(db, run, build, 2, "DEDICATED_FREIGHTER", fuel=None, model="DISTANCE", mode="UNSUPPORTED")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = status(db, run)
    assert got[ok] == ("EMITTED", None)
    assert got[uk] == ("NOT_QUANTIFIED", "UK_BAND_BOUNDARY_UNVERIFIED")
    assert got[unknown] == ("NOT_QUANTIFIED", "AIRPORT_COUNTRY_UNKNOWN")
    assert got[noload] == ("NOT_QUANTIFIED", "NO_LOAD_PRIOR")
    (r,) = rows(db, run)
    # 80 passengers over 1000 km at 0.1 kg per passenger.km, never a fuel row.
    assert r[0] == ok and float(r[5]) == pytest.approx(80 * 1000 * 0.10) and not r[16]
    assert float(r[3]) == float(r[5]) and float(r[4]) == 0 and r[12] == "FALLBACK"


def test_unverified_primary_factor_never_reaches_gold(db, world):
    run, build = world
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, UNVERIFIED, DESNZ)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    assert db.execute("SELECT count(*) FROM silver_star.v_publishable").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM gold.mart_leg_emissions_current").fetchone() == (0,)


def test_factor_without_co2e_fails_closed(db, world):
    run, build = world
    db.execute(
        "INSERT INTO silver_star.dim_factor_set (factor_sk, standard_id, version, basis, ttw_co2_kg_per_unit,"
        " wtt_co2e_kg_per_unit) VALUES (9,'GLEC_FRAMEWORK_V3_3','v',  'FUEL', 3.0, 0.5)"
    )
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    with pytest.raises(ValueError, match="lack ttw_co2e"):
        emissions.calculate(db, run, 9, DESNZ)
    assert db.execute("SELECT count(*) FROM silver_star.fact_leg_emissions_allocation").fetchone() == (0,)


def test_glec_digest_lands_in_manifest(db, world, tmp_path, monkeypatch):
    import hashlib

    from airlanelog.reference import glec
    from airlanelog.reference.load import load_glec_factors

    run, build = world
    pdf = tmp_path / "synthetic.pdf"
    pdf.write_bytes(b"synthetic")
    digest = hashlib.sha256(b"synthetic").hexdigest()
    monkeypatch.setattr(glec, "GLEC_PDF_SHA256", digest)
    load_glec_factors(
        db,
        [{"source_row_ref": "p87", "basis": "FUEL", "factor_sk": 1500, "ttw_co2e_kg_per_unit": 3.0,
          "wtt_co2e_kg_per_unit": 0.5, "ttw_co2_kg_per_unit": 2.9}],
        pdf,
    )
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    emissions.calculate(db, run, 1500, DESNZ)
    assert db.execute("SELECT glec_source_sha256 FROM silver_star.dim_run_manifest").fetchone() == (digest,)
    assert rows(db, run, "factor_sk=1500")[0][6] is not None
    # Rows from an unverified GLEC factor carry no RF columns.
    assert all(r[9] is None for r in rows(db, run, "factor_sk=1500"))


def test_operator_key_is_a_stable_function_of_the_designator(db):
    import hashlib

    for prefix in ("KLM", "DLH", "UAL"):
        expected = int(hashlib.md5(f"OP|{prefix}".encode()).hexdigest()[:12], 16) + 1
        assert db.execute("SELECT silver_star.operator_key(?)", [prefix]).fetchone() == (expected,)
    keys = {db.execute("SELECT silver_star.operator_key(?)", [p]).fetchone()[0] for p in ("KLM", "DLH", "UAL")}
    assert len(keys) == 3 and min(keys) > 0


def stitch(db, build, key, o_region, d_region):
    db.execute(
        """INSERT INTO silver_stg.flight_legs_stitched
           (leg_key, leg_build_run_id, aircraft_sk, dep_date_utc, dep_ts_utc, flight_purpose,
            origin_region, dest_region)
           VALUES (?,?,11,'2000-01-01','2000-01-01 01:00:00+00','SCHEDULED_PAX_BELLY',?,?)""",
        [key, build, o_region, d_region],
    )


def test_regions_are_judged_separately_and_inference_is_flagged(db, world):
    run, build = world
    eu = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)  # fully observed
    na = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=2, dest=-1)
    asia = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=-1, dest=-1)
    for key, region in ((eu, "EU"), (na, "NA"), (asia, "AS")):
        stitch(db, build, key, region, region)
    # The table inferred the missing North American destination, nothing for Asia.
    db.execute(
        "UPDATE silver_star.fact_flight_leg SET dest_airport_inferred_sk=1, dest_source='CALLSIGN_ROUTE_TABLE',"
        " origin_source='OBSERVED_SNAP' WHERE leg_key=?",
        [na],
    )
    db.execute("UPDATE silver_star.fact_flight_leg SET origin_source='OBSERVED_SNAP', dest_source='OBSERVED_SNAP' WHERE leg_key=?", [eu])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    got = {
        r[0]: r[1:]
        for r in db.execute(
            "SELECT region, legs, pct_observed, pct_with_inferred, passed FROM silver_star.fact_region_gate"
        ).fetchall()
    }
    assert got == {"EU": (1, 0.0, 0.0, True), "NA": (1, 100.0, 0.0, True), "AS": (1, 100.0, 100.0, False)}
    assert db.execute(
        "SELECT measured_value, passed FROM silver_star.fact_pipeline_qa WHERE gate_id=2"
    ).fetchone() == (0.0, True)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    published = {
        k: (o, d, cov)
        for k, o, d, cov in db.execute(
            "SELECT leg_key, origin_source, dest_source, fuel_track_coverage FROM gold.mart_leg_flags_current"
        ).fetchall()
    }
    assert set(published) == {eu, na}  # the closed Asian region is not published
    assert published[eu] == ("OBSERVED_SNAP", "OBSERVED_SNAP", "FULL_LEG")
    assert published[na] == ("OBSERVED_SNAP", "CALLSIGN_ROUTE_TABLE", "OBSERVED_SEGMENT_ONLY")
    (agg,) = db.execute("SELECT legs, pct_endpoint_inferred FROM gold.mart_emissions_by_operator_day").fetchall()
    assert agg == (2, 50.0)
    # Every leg-level Gold view carries the source flags, and partial fuel stays out of full totals.
    flags = {
        "v_agent_iata_current": "leg_key",
        "v_agent_icao_cmp": "leg_key",
        "mart_leg_emissions_current": "leg_key",
        "mart_iso14083_disclosure": "leg_key",
        "mart_defra_reconciliation": "leg_key",
        "mart_audit_lineage_export": "leg_key",
        "mart_leg_flags_current": "leg_key",
    }
    for view in flags:
        got = {
            k: (o, d, c)
            for k, o, d, c in db.execute(
                f"SELECT leg_key, origin_source, dest_source, fuel_track_coverage FROM gold.{view}"
            ).fetchall()
        }
        assert got == {
            eu: ("OBSERVED_SNAP", "OBSERVED_SNAP", "FULL_LEG"),
            na: ("OBSERVED_SNAP", "CALLSIGN_ROUTE_TABLE", "OBSERVED_SEGMENT_ONLY"),
        }, view
    for table in ("operator", "route", "type"):
        row = db.execute(
            "SELECT sum(legs), sum(legs_observed_segment_only), sum(wtw_full_leg_kg),"
            f" sum(wtw_observed_segment_only_kg) FROM gold.mart_emissions_by_{table}_day"
        ).fetchone()
        assert row == (2, 1, pytest.approx(17500), pytest.approx(17500)), table
    # Intensities use full legs only, so the partial leg's route never appears.
    assert db.execute(
        "SELECT origin_airport_sk, dest_airport_sk FROM gold.mart_route_intensity_monthly"
    ).fetchall() == [(1, 2)]
    # Observed columns were never overwritten by the inference.
    assert db.execute("SELECT dest_airport_sk FROM silver_star.fact_flight_leg WHERE leg_key=?", [na]).fetchone() == (-1,)


def test_neither_mode_can_be_excluded_from_the_gate_basis(db, world):
    for include, expected in ((True, True), (False, False)):
        db.execute("DELETE FROM silver_star.fact_region_gate")
        run, build = uuid4(), uuid4()
        db.execute(
            "INSERT INTO silver_star.dim_run_manifest (run_id, ingestion_id, leg_build_run_id, primary_factor_sk)"
            " SELECT ?, ingestion_id, ?, -1 FROM silver_star.dim_run_manifest LIMIT 1",
            [run, build],
        )
        key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=2, dest=-1)
        stitch(db, build, key, "NA", "NA")
        db.execute(
            "UPDATE silver_star.fact_flight_leg SET dest_airport_inferred_sk=1, dest_source='CALLSIGN_ROUTE_TABLE',"
            " inference_mode='NEITHER_OBSERVED' WHERE leg_key=?",
            [key],
        )
        db.execute("UPDATE control.region_policy SET include_neither=?", [include])
        row = db.execute(
            "SELECT pct_with_inferred, pct_without_neither, neither_inferred_legs, passed"
            " FROM control.region_gate_calc WHERE calc_run_id=? AND region='NA'",
            [run],
        ).fetchone()
        assert row == (0.0, 100.0, 1, expected)


# --- M7: approval, export, static files and audit bundle ---------------------------------


def approved_world(db, world, tmp_path):
    from airlanelog import publish

    run, build = world
    eu = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    na = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=2, dest=-1, mode="SYNONYM")
    asia = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=-1, dest=-1)
    for key, region in ((eu, "EU"), (na, "NA"), (asia, "AS")):
        stitch(db, build, key, region, region)
    db.execute(
        "UPDATE silver_star.fact_flight_leg SET dest_airport_inferred_sk=1, dest_source='CALLSIGN_ROUTE_TABLE',"
        " inference_mode='ORIGIN_OBSERVED' WHERE leg_key=?",
        [na],
    )
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    return publish, run, (eu, na, asia)


def test_approval_needs_a_passed_run_and_a_reference(db, world, tmp_path):
    publish, run, _ = approved_world(db, world, tmp_path)
    with pytest.raises(ValueError, match="approval_ref"):
        publish.approve(db, run, "  ")
    publish.approve(db, run, "TICKET-1")
    assert db.execute("SELECT run_status FROM silver_star.dim_run_manifest").fetchone() == ("APPROVED",)
    assert db.execute("SELECT calc_run_id FROM silver_star.current_release").fetchone() == (run,)
    publish.approve(db, run, "TICKET-1")  # repeating the same approval after a crash is fine
    with pytest.raises(ValueError, match="another reference"):
        publish.approve(db, run, "TICKET-OTHER")
    assert db.execute("SELECT count(*) FROM silver_star.run_approval").fetchone() == (1,)


def test_failed_or_unapproved_runs_cannot_be_exported(db, world, tmp_path):
    publish, run, _ = approved_world(db, world, tmp_path)
    with pytest.raises(ValueError, match="approved current release"):
        publish.export_gold(db, tmp_path, run)
    assert not (tmp_path / "gold").exists()


def test_gold_export_layout_zstd_immutable_and_separate(db, world, tmp_path):
    publish, run, (eu, na, _asia) = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    first = publish.export_gold(db, tmp_path, run)
    assert first["day"] == "2000-01-01" and len(first["files"]) == len(publish.GOLD_VIEWS)
    for f in first["files"]:
        assert f["path"].startswith("gold/") and f"dep_date=2000-01-01/run-{run}.parquet" in f["path"]
    legs_file = tmp_path / "gold/mart_leg_emissions_current/dep_date=2000-01-01" / f"run-{run}.parquet"
    codec = db.execute("SELECT DISTINCT compression FROM parquet_metadata(?)", [str(legs_file)]).fetchone()
    assert codec == ("ZSTD",)
    assert {r[0] for r in db.execute("SELECT leg_key FROM read_parquet(?)", [str(legs_file)]).fetchall()} == {eu, na}
    # Nothing leaks into Bronze or Silver trees, and a second export changes nothing.
    assert {p.name for p in tmp_path.iterdir()} == {"gold"}
    assert publish.export_gold(db, tmp_path, run) == first


def test_static_files_are_built_from_open_regions_with_flags(db, world, tmp_path):
    import json as js

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    info = publish.build_static(db, tmp_path, run)
    out = tmp_path / "static/dt=2000-01-01" / f"run-{run}"
    summary = js.loads((out / "summary.json").read_text())
    assert summary["totals"]["legs"] == 2  # the closed Asian region is absent
    assert summary["totals"]["legs_observed_segment_only"] == 1
    assert summary["totals"]["wtw_full_leg_kg"] == pytest.approx(17500)
    assert summary["totals"]["wtw_observed_segment_only_kg"] == pytest.approx(17500)
    assert {r["region"]: r["open"] for r in summary["regions"]} == {"AS": False, "EU": True, "NA": True}
    assert summary["factors"][0]["is_factor_verified"] is True
    assert {a["id"] for a in summary["attribution"]} >= {"adsb.lol", "OurAirports", "OpenFlights", "DESNZ"}
    assert "VRS" not in {a["id"] for a in summary["attribution"]}  # no route table in this run
    routes = js.loads((out / "routes.json").read_text())
    assert routes["rows"][0]["pct_endpoint_inferred"] in (0.0, 100.0) and routes["total"] == len(routes["rows"])
    assert info["bytes"] < publish.STATIC_LIMIT_BYTES
    for name in ("operators.json", "types.json", "routes.json", "summary.json"):
        text = (out / name).read_text()
        assert "icao24" not in text and "registration" not in text
    publish.build_static(db, tmp_path, run)  # identical rebuild is accepted
    (out / "summary.json").write_text("{}")
    with pytest.raises(FileExistsError):
        publish.build_static(db, tmp_path, run)


def test_static_route_list_is_capped_and_says_so(db, world, tmp_path, monkeypatch):
    import json as js

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    monkeypatch.setattr(publish, "STATIC_ROUTE_LIMIT", 1)
    publish.build_static(db, tmp_path, run)
    routes = js.loads((tmp_path / "static/dt=2000-01-01" / f"run-{run}" / "routes.json").read_text())
    summary = js.loads((tmp_path / "static/dt=2000-01-01" / f"run-{run}" / "summary.json").read_text())
    assert len(routes["rows"]) == 1 and routes["total"] == 2
    assert (summary["routes_listed"], summary["routes_total"]) == (1, 2)


def test_audit_bundle_and_release_record(db, world, tmp_path):
    import hashlib as h
    import json as js

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    exported = publish.export_gold(db, tmp_path, run)
    static = publish.build_static(db, tmp_path, run)
    ref = tmp_path / "ref.csv"
    ref.write_text("synthetic reference")
    publish.build_audit(db, tmp_path, run, exported, {"airports": ref})
    out = tmp_path / "audit" / str(run)
    bundle = js.loads((out / "audit_bundle.json").read_text())
    assert bundle["status"] == "APPROVED" and bundle["approval"][0]["approval_ref"] == "TICKET-1"
    assert bundle["code"]["airlanelog"] and "commit" in bundle["code"]
    assert bundle["inputs"]["reference_files"]["airports"] == h.sha256(b"synthetic reference").hexdigest()
    assert {"types.toml", "route_inference.toml", "regions.toml", "iso14083_corsia.toml"} <= set(bundle["inputs"]["seed_digests"])
    assert len(bundle["gates"]) == 14 and all(g["passed"] or g["severity"] == "WARNING" for g in bundle["gates"])
    assert {r["region"]: r["passed"] for r in bundle["region_gate"]} == {"AS": False, "EU": True, "NA": True}
    assert bundle["row_counts"]["fact_flight_leg"] == 3 and bundle["row_counts"]["fact_leg_fuel_estimate"] == 3
    assert bundle["inputs"]["bronze_manifests"][0]["day"] == "2000-01-01"
    assert bundle["exports"] == exported["files"]
    assert "adsb.lol" in (out / "ATTRIBUTION.md").read_text()
    for line in (out / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert h.sha256((out / name).read_bytes()).hexdigest() == digest
    release = publish.write_release(db, tmp_path, run, exported, static, None)
    record = js.loads(release.read_text())
    assert record["run_id"] == str(run) and record["approval_ref"] == "TICKET-1"
    assert record["audit_bundle_sha256"] == h.sha256((out / "audit_bundle.json").read_bytes()).hexdigest()
    # An existing bundle is never rewritten, even by a later code revision.
    before = (out / "audit_bundle.json").read_text()
    publish.build_audit(db, tmp_path, run, exported, {})
    assert (out / "audit_bundle.json").read_text() == before


def test_restatement_adds_a_run_and_never_overwrites(db, world, tmp_path):
    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    first = publish.export_gold(db, tmp_path, run)
    publish.build_audit(db, tmp_path, run, first, {})
    publish.write_release(db, tmp_path, run, first, publish.build_static(db, tmp_path, run), None)
    old_hashes = {f["path"]: f["sha256"] for f in first["files"]}
    # A second calculation of the same day in a new build.
    run2, build2 = uuid4(), uuid4()
    db.execute(
        "INSERT INTO silver_star.dim_run_manifest (run_id, ingestion_id, leg_build_run_id, primary_factor_sk, supersedes_run_id)"
        " SELECT ?, ingestion_id, ?, -1, ? FROM silver_star.dim_run_manifest WHERE run_id=?",
        [run2, build2, run, run],
    )
    k = leg(db, run2, build2, 1, "SCHEDULED_PAX_BELLY", fuel=4000.0)
    stitch(db, build2, k, "EU", "EU")
    emissions.calculate(db, run2, PRIMARY, DESNZ)
    run_qa(db, run2)
    publish.approve(db, run2, "TICKET-2")
    assert db.execute("SELECT calc_run_id FROM silver_star.current_release").fetchone() == (run2,)
    second = publish.export_gold(db, tmp_path, run2)
    publish.build_audit(db, tmp_path, run2, second, {})
    publish.write_release(db, tmp_path, run2, second, publish.build_static(db, tmp_path, run2), str(run))
    assert {f["path"]: f["sha256"] for f in first["files"]} == old_hashes
    for f in first["files"]:
        assert (tmp_path / f["path"]).exists()
        assert (tmp_path / f["path"].replace(str(run), str(run2))).exists()
    assert len(list((tmp_path / "gold/mart_leg_emissions_current/dep_date=2000-01-01").glob("run-*.parquet"))) == 2
    assert publish.previous_release(tmp_path, "2000-01-01", str(run2)) == str(run)
    # The first run is no longer exportable once it stopped being the current release.
    with pytest.raises(ValueError, match="approved current release"):
        publish.export_gold(db, tmp_path, run)


# --- M7b: every kind of filled-in value is flagged ---------------------------------------


def test_each_kind_of_filling_is_flagged_on_the_leg_and_counted_in_the_block(db, world, tmp_path):
    from airlanelog import disclosure

    run, build = world
    clean = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    messy = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=2, dest=-1, mode="SYNONYM", converged=False)
    for key in (clean, messy):
        stitch(db, build, key, "EU", "EU")
    db.execute(
        "UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='SYNTHETIC-REVIEWED', tas_source='MODE_S_TAS',"
        " gap_interpolated_pct=0, bad_point_pct=0, is_payload_capped=FALSE WHERE leg_key=?",
        [clean],
    )
    db.execute(
        "UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='OPENAP_DIAGNOSTIC', tas_source='GS_RAW',"
        " gap_interpolated_pct=12.5, bad_point_pct=2.0, is_payload_capped=FALSE WHERE leg_key=?",
        [messy],
    )
    db.execute(
        "UPDATE silver_star.fact_flight_leg SET dest_airport_inferred_sk=1, dest_source='CALLSIGN_ROUTE_TABLE' WHERE leg_key=?",
        [messy],
    )
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    got = dict(db.execute("SELECT leg_key, fill_kinds FROM gold.mart_leg_flags_current").fetchall())
    # The reviewed prior and a modelled load: only the load is filled in for the clean leg.
    assert got[clean] == ["ASSUMED_SEATS", "MODELLED_LOAD"]
    assert set(got[messy]) == {
        "INFERRED_AIRPORT", "PARTIAL_TRACK", "SYNONYM_MODEL", "INTERPOLATED_GAP", "REPAIRED_POINTS",
        "GROUND_SPEED_AS_AIRSPEED", "DEFAULT_MASS", "UNCONVERGED_OR_CAPPED", "ASSUMED_SEATS", "MODELLED_LOAD",
    }  # DEFAULT_MASS although its fuel follows the resolved load factor: that payload is still assumed
    assert set(got[messy]) <= set(disclosure.CODES)
    block = disclosure.block(db, run)
    counts = {k["code"]: (k["legs"], k["pct"]) for k in block["kinds"]}
    assert block["legs"] == 2 and counts["MODELLED_LOAD"] == (2, 100.0) and counts["INTERPOLATED_GAP"] == (1, 50.0)
    assert counts["SURROGATE_MODEL"] == (0, 0.0) and counts["DISTANCE_FALLBACK"] == (0, 0.0)
    assert all(k["text"] and k["title"] for k in block["kinds"]) and block["general"]
    grades = {g["grade"]: g["legs"] for g in block["uncertainty"]["grades"]}
    assert sum(grades.values()) == 2 and set(grades) == {"A", "B", "C", "D"} and all(g["meaning"] for g in block["uncertainty"]["grades"])
    assert "does not contain the error of the fuel model" in " ".join(block["uncertainty"]["text"])
    # The aggregates carry one percentage per kind.
    (agg,) = db.execute("SELECT pct_fill_interpolated_gap, pct_fill_inferred_airport, pct_fill_synonym_model FROM gold.mart_emissions_by_operator_day").fetchall()
    assert agg == (50.0, 50.0, 50.0)


def test_gold_view_without_its_flags_is_caught_and_blocks_the_export(db, world, tmp_path):
    from airlanelog import disclosure

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    assert disclosure.verify_gold(db) == []
    db.execute("CREATE VIEW gold.mart_unflagged AS SELECT leg_key, origin_airport_sk, wtw_no_rf_kg, intensity_g_per_pkm FROM silver_star.v_publishable")
    db.execute("CREATE VIEW gold.mart_unflagged_total AS SELECT calc_run_id, sum(wtw_no_rf_kg) AS wtw_no_rf_kg, count(*) AS legs FROM silver_star.v_publishable GROUP BY 1")
    problems = disclosure.verify_gold(db)
    assert any("mart_unflagged: airport shown without dest_source, origin_source" in p for p in problems)
    assert any("mart_unflagged: fuel-derived value shown without fill_kinds, fuel_track_coverage" in p for p in problems)
    assert any("mart_unflagged: intensity shown without intensity_null_reason, load_basis" in p for p in problems)
    assert any("mart_unflagged_total: fuel-derived value shown without" in p and "pct_fill_interpolated_gap" in p for p in problems)
    for call in (lambda: publish.export_gold(db, tmp_path, run), lambda: publish.build_static(db, tmp_path, run)):
        with pytest.raises(ValueError, match="without their disclosure flags"):
            call()
    assert not (tmp_path / "gold").exists() and not (tmp_path / "static").exists()


def test_static_files_and_gold_sidecars_carry_the_disclosure_block(db, world, tmp_path):
    import json as js

    from airlanelog import disclosure

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    exported = publish.export_gold(db, tmp_path, run)
    publish.build_static(db, tmp_path, run)
    out = tmp_path / "static/dt=2000-01-01" / f"run-{run}"
    for name in ("summary.json", "operators.json", "types.json", "routes.json"):
        data = js.loads((out / name).read_text())
        assert data["disclosure"]["legs"] == 2 and [k["code"] for k in data["disclosure"]["kinds"]] == list(disclosure.CODES)
        assert data["disclosure"]["general"] and all(k["text"] for k in data["disclosure"]["kinds"])
        for row in data.get("rows", []):
            assert set(disclosure.STATIC_ROW_KEYS) <= set(row)
    for f in exported["files"]:
        side = js.loads((tmp_path / f["disclosure"]).read_text())
        assert side["rows"] == f["rows"] and side["legs"] == 2 and len(side["kinds"]) == len(disclosure.CODES)
    with pytest.raises(ValueError, match="no disclosure block"):
        disclosure.verify_static({"x.json": {"rows": []}})
    with pytest.raises(ValueError, match="without pct_fill_inferred_airport"):
        row = {k: 0 for k in disclosure.STATIC_ROW_KEYS if k != "pct_fill_inferred_airport"}
        disclosure.verify_static({"x.json": {"disclosure": {}, "rows": [row]}})


def test_the_sql_conditions_and_the_registry_cover_the_same_kinds():
    from airlanelog import disclosure

    assert len(set(disclosure.CODES)) == len(disclosure.CODES) == 17
    sql = disclosure.fill_kinds_sql()
    assert all(f"'{c}'" in sql for c in disclosure.CODES)


def test_load_and_amount_columns_need_their_flags_too(db, world, tmp_path):
    from airlanelog import disclosure

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    for name, cols in {
        "split": "leg_key, pax_kg, belly_kg",
        "amount": "leg_key, ttw_no_rf_kg",
        "split_total": "calc_run_id, sum(pax_km) AS pax_km, count(*) AS legs",
    }.items():
        tail = "" if "sum(" not in cols else " GROUP BY calc_run_id"
        db.execute(f"CREATE VIEW gold.mart_{name} AS SELECT {cols} FROM silver_star.v_candidate{tail}")
    problems = " ".join(disclosure.verify_gold(db))
    assert "mart_split: load-derived value shown without load_basis" in problems
    assert "mart_split: load-derived value shown without fill_kinds" in problems
    assert "mart_amount: fuel-derived value shown without fill_kinds, fuel_track_coverage" in problems
    assert "mart_split_total: load-derived value shown without pct_fill_modelled_load" in problems


def test_a_fallback_release_is_declared_in_the_disclosure_block(db, world, tmp_path):
    from airlanelog import disclosure

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    db.execute(
        "UPDATE bronze.ingestion_manifest SET release_tag='v2000.01.01-planes-readsb-staging-0',"
        " tag_requested='v2000.01.01-planes-readsb-prod-0', fallback='staging-0',"
        " archive_quality='{\"ok\": false, \"reasons\": [\"MISSING_TRACE_FOLDERS\"]}'"
    )
    block = disclosure.block(db, run)
    assert block["sources"][0]["fallback"] == "staging-0"
    text = " ".join(block["source_notes"])
    assert "staging-0 release" in text and "looked cut short (MISSING_TRACE_FOLDERS)" in text
    publish.build_static(db, tmp_path, run)
    import json as js

    summary = js.loads((tmp_path / "static/dt=2000-01-01" / f"run-{run}" / "summary.json").read_text())
    assert summary["disclosure"]["source_notes"] == block["source_notes"]
    exported = publish.export_gold(db, tmp_path, run)
    side = js.loads((tmp_path / exported["files"][0]["disclosure"]).read_text())
    assert side["source_notes"] == block["source_notes"]


# --- M8a: layered load priors ----------------------------------------------------------------------------------


def v2(db, measure, grain, value, n=100, **keys):
    cols = {"operator_icao": None, "airport_a": None, "airport_b": None, "doc8643_typecode": None,
            "country_iso2": None, "body_class": None, "distance_band": None, **keys}
    (sk,) = db.execute("SELECT coalesce(max(prior_sk), 0) + 1 FROM silver_star.dim_allocation_load_prior_v2").fetchone()
    db.execute(
        "INSERT INTO silver_star.dim_allocation_load_prior_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [sk, measure, grain, cols["operator_icao"], cols["airport_a"], cols["airport_b"], cols["doc8643_typecode"],
         cols["country_iso2"], cols["body_class"], cols["distance_band"], value, n, f"SRC_{grain}", "test licence",
         "2025-10-01", "2026-09-30", "a" * 64],
    )


def resolved(db, run):
    return db.execute(
        "SELECT pax_lf, pax_lf_grain, seats, seats_grain, seat_basis, belly_kg, belly_grain, is_default_load,"
        " load_source, load_ref_period FROM silver_star.fact_leg_load_prior WHERE calc_run_id=?",
        [run],
    ).fetchone()


def test_each_layer_wins_in_order_and_grains_are_never_stacked(db, world):
    from airlanelog import loadpriors

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)  # XXAA (DE) to XXBB (US), operator TST, type PAX1
    v2(db, "PAX_LF", "DESNZ_HAUL", 0.70, distance_band="SHORT")
    v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.71, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "PAX_LF", "COUNTRY", 0.72, country_iso2="DE")  # needs a domestic leg, this one is international
    v2(db, "PAX_LF", "CARRIER_TYPE", 0.73, operator_icao="TST", doc8643_typecode="PAX1")
    v2(db, "PAX_LF", "ROUTE", 0.74, airport_a="XXAA", airport_b="XXBB")
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.75, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.99, operator_icao="OTHER", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    order = ["CARRIER_ROUTE_TYPE", "ROUTE", "CARRIER_TYPE", "CLASS_DISTANCE_DEFAULT", "DESNZ_HAUL"]
    expected_lf = {"CARRIER_ROUTE_TYPE": 0.75, "ROUTE": 0.74, "CARRIER_TYPE": 0.73, "CLASS_DISTANCE_DEFAULT": 0.71, "DESNZ_HAUL": 0.70}
    for grain in order:
        db.execute("DELETE FROM silver_star.fact_leg_load_prior")
        assert loadpriors.resolve(db, run) == 1
        got = resolved(db, run)
        assert (got[0], got[1]) == (expected_lf[grain], grain)
        assert got[7] == (grain in loadpriors.DEFAULT_GRAINS)  # the default flag
        db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = ? AND operator_icao IS DISTINCT FROM 'OTHER'", [grain])
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    loadpriors.resolve(db, run)
    assert resolved(db, run)[:2] == (None, None)  # nothing left, the load stays missing
    assert loadpriors.LAYER["CARRIER_ROUTE_TYPE"] < loadpriors.LAYER["ROUTE"] < loadpriors.LAYER["CARRIER_TYPE"] < loadpriors.LAYER["COUNTRY"]


def test_country_layer_needs_a_domestic_leg_and_seats_prefer_reported_figures(db, world):
    from airlanelog import loadpriors

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    domestic = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=800.0, origin=1, dest=1)  # both ends in DE
    v2(db, "PAX_LF", "COUNTRY", 0.82, country_iso2="DE")
    v2(db, "SEATS", "CARRIER_TYPE", 140.0, n=500, operator_icao="TST", doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    got = db.execute(
        "SELECT pax_lf, pax_lf_grain, seats, seats_grain, seat_basis FROM silver_star.fact_leg_load_prior WHERE leg_key=?", [domestic]
    ).fetchone()
    assert got == (0.82, "COUNTRY", 140.0, "CARRIER_TYPE", "BTS_T100:CARRIER_TYPE")
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE measure = 'SEATS'")
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    loadpriors.resolve(db, run)
    assert db.execute("SELECT seats, seats_grain, seat_basis FROM silver_star.fact_leg_load_prior").fetchone() == (100.0, "TYPE_SEAT_PRIOR", "TYPE_SEAT_PRIOR")


def test_allocation_carries_layer_source_period_and_the_default_label_into_gold(db, world, tmp_path):
    import json as js

    from airlanelog import disclosure

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    keys = {
        "route": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0),
        "default": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0, origin=1, dest=2),
    }
    db.execute("UPDATE silver_star.fact_flight_leg SET operator_sk = 1")
    v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.7, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, body_class="NARROWBODY", distance_band="500-1500")
    for key in keys.values():
        stitch(db, build, key, "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    row = db.execute(
        "SELECT load_grain, load_source, load_ref_period, is_default_load, seat_basis, load_sample_departures, pax_carried, cargo_kg"
        " FROM silver_star.fact_leg_emissions_allocation WHERE leg_key=? AND factor_sk=? AND alloc_rule_sk=1",
        [keys["route"], PRIMARY],
    ).fetchone()
    assert row == ("CLASS_DISTANCE_DEFAULT", "SRC_CLASS_DISTANCE_DEFAULT", "2025-10..2026-09", True, "TYPE_SEAT_PRIOR", 100.0, 70, 1500.0)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    flags = db.execute(
        "SELECT fill_kinds, load_grain, load_source, load_ref_period, seat_basis FROM gold.mart_leg_flags_current WHERE leg_key=?",
        [keys["route"]],
    ).fetchone()
    assert {"DEFAULT_LOAD", "MODELLED_LOAD", "ASSUMED_SEATS"} <= set(flags[0])
    assert flags[1:] == ("CLASS_DISTANCE_DEFAULT", "SRC_CLASS_DISTANCE_DEFAULT", "2025-10..2026-09", "TYPE_SEAT_PRIOR")
    block = disclosure.block(db, run)
    counts = {k["code"]: k["legs"] for k in block["kinds"]}
    assert counts["DEFAULT_LOAD"] == 2 and counts["ASSUMED_SEATS"] == 2
    assert js.dumps(block)  # serialisable for a site


def test_load_layer_error_enters_the_fuel_band_and_the_per_passenger_and_per_tonne_bands(db, world):
    import math

    from airlanelog import uncertainty

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    a = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='REVIEWED', tas_source='MODE_S_TAS', gap_interpolated_pct=0, bad_point_pct=0, is_payload_capped=FALSE")
    db.execute("UPDATE silver_star.fact_flight_leg SET operator_sk = 1")
    stitch(db, build, a, "EU", "EU")
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.8, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    v2(db, "SEATS", "CARRIER_ROUTE_TYPE", 100.0, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, body_class="NARROWBODY", distance_band="500-1500")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [run])
    loads = uncertainty.load_load_seed()
    lf = loads["lf_sigma_points"]["CARRIER_ROUTE_TYPE"]
    fuel_rel, per_pax, per_t = db.execute(
        "SELECT fuel_rel_uncertainty_pct, intensity_pkm_rel_uncertainty_pct, intensity_tkm_rel_uncertainty_pct FROM gold.mart_leg_flags_current"
    ).fetchone()
    assert fuel_rel == pytest.approx(lf / 100 * (1.1 - 0.9) * 100)  # fixture scenarios 0.9 and 1.1
    assert per_pax == pytest.approx(math.hypot(fuel_rel, lf / 0.8))  # reported seats, so no seat error is added
    assert per_t == pytest.approx(math.hypot(fuel_rel, loads["cargo_sigma_kg_per_departure"]["CLASS_DISTANCE_DEFAULT"] / 1500 * 100))
    # With the certified maximum as the seat count the per-passenger band grows by the measured seat error.
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE measure = 'SEATS'")
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='STAGED'")
    db.execute("DELETE FROM silver_star.fact_leg_emissions_allocation")
    db.execute("DELETE FROM silver_star.fact_leg_emissions_defra_cmp")
    db.execute("DELETE FROM silver_star.fact_leg_fallback_status")
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    db.execute("DELETE FROM silver_star.fact_leg_fuel_load")
    assert emissions.calculate(db, run, PRIMARY, DESNZ)
    wider = db.execute("SELECT intensity_pkm_rel_uncertainty_pct FROM silver_star.v_candidate WHERE is_primary AND is_default_rule").fetchone()[0]
    assert wider == pytest.approx(math.hypot(fuel_rel, lf / 0.8, loads["seats"]["seat_prior_abs_p68_pct"]))


def test_a_class_default_seat_count_is_the_last_resort_behind_the_type_prior(db, world):
    from airlanelog import loadpriors

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)
    v2(db, "SEATS", "CLASS_DISTANCE_DEFAULT", 123.0, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "PAX_LF", "DESNZ_HAUL", 0.8, distance_band="SHORT")
    loadpriors.resolve(db, run)
    # The registry prior knows the seats of this type (100), so the class average does not override it.
    assert db.execute("SELECT seats, seats_grain, seat_basis, is_default_load FROM silver_star.fact_leg_load_prior").fetchone() == (100.0, "TYPE_SEAT_PRIOR", "TYPE_SEAT_PRIOR", True)
    db.execute("UPDATE silver_star.dim_aircraft_type SET seat_prior = NULL")
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    loadpriors.resolve(db, run)
    assert db.execute("SELECT seats, seats_grain, seat_basis, is_default_load FROM silver_star.fact_leg_load_prior").fetchone() == (
        123.0, "CLASS_DISTANCE_DEFAULT", "BTS_T100:CLASS_DISTANCE_DEFAULT", True
    )


def test_seat_order_observed_then_manufacturer_prior_then_class_default(db, world):
    from airlanelog import loadpriors

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)
    v2(db, "SEATS", "CLASS_DISTANCE_DEFAULT", 123.0, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "PAX_LF", "DESNZ_HAUL", 0.8, distance_band="SHORT")

    def seats():
        db.execute("DELETE FROM silver_star.fact_leg_load_prior")
        loadpriors.resolve(db, run)
        return db.execute("SELECT seats, seats_grain, seat_basis FROM silver_star.fact_leg_load_prior").fetchone()

    assert seats() == (100.0, "TYPE_SEAT_PRIOR", "TYPE_SEAT_PRIOR")  # a type with a prior beats the class default
    v2(db, "SEATS", "TYPE_ALL_CARRIERS", 150.0, n=900, doc8643_typecode="PAX1")
    assert seats()[0] == 150.0  # seats observed for the type beat the manufacturer prior
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE measure = 'SEATS' AND grain = 'TYPE_ALL_CARRIERS'")
    db.execute("UPDATE silver_star.dim_aircraft_type SET seat_prior = NULL")
    assert seats() == (123.0, "CLASS_DISTANCE_DEFAULT", "BTS_T100:CLASS_DISTANCE_DEFAULT")  # a type without a prior falls to the class default


def test_a_dedicated_freighter_takes_no_manufacturer_seat_prior(db, world):
    from airlanelog import loadpriors

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    freighter = leg(db, run, build, 1, "DEDICATED_FREIGHTER", fuel=5000.0, gcd=1000.0)
    v2(db, "FREIGHTER_KG", "CLASS_DISTANCE_DEFAULT", 9000.0, body_class="NARROWBODY", distance_band="500-1500")
    loadpriors.resolve(db, run)
    assert db.execute("SELECT seats, seat_basis FROM silver_star.fact_leg_load_prior WHERE leg_key=?", [freighter]).fetchone() == (None, None)


def test_the_manufacturer_seat_prior_reaches_the_disclosure_and_the_seat_error(db):
    from airlanelog import disclosure, uncertainty

    kind = next(k for k in disclosure.KINDS if k.code == "ASSUMED_SEATS")
    assert db.execute(f"SELECT count(*) FROM (SELECT 'TYPE_SEAT_PRIOR' AS seat_basis) WHERE {kind.sql}").fetchone() == (1,)
    assert "manufacturer" in kind.text
    assert "WHEN 'TYPE_SEAT_PRIOR' THEN 22.0" in uncertainty.band_columns()


def test_a_tiny_load_factor_still_carries_one_passenger(db, world):
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)
    v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.0004, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 0.0, body_class="NARROWBODY", distance_band="500-1500")
    stitch(db, build, key, "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = db.execute(
        "SELECT pax_carried, pax_kg IS NOT NULL FROM silver_star.fact_leg_emissions_allocation WHERE leg_key=? AND factor_sk=? AND alloc_rule_sk=1",
        [key, PRIMARY],
    ).fetchone()
    assert got == (1, True)


def intensity_world(db, world):
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    for band in ("0-500", "500-1500"):
        v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.8, body_class="NARROWBODY", distance_band=band)
        v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, body_class="NARROWBODY", distance_band=band)
    return run, build


def test_a_leg_without_a_transport_distance_has_no_intensity_and_says_why(db, world):
    run, build = intensity_world(db, world)
    keys = {
        "normal": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0, origin=1, dest=2),
        "same": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=900.0, gcd=900.0, origin=1, dest=1),
        "short": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=300.0, gcd=20.0, origin=1, dest=2),
        "circuit": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=9000.0, gcd=100.0, origin=1, dest=2),
        "segment": leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0, origin=1, dest=-1),
    }
    db.execute("UPDATE silver_star.fact_flight_leg SET track_dist_km = gcd_km * 1.1")
    db.execute("UPDATE silver_star.fact_flight_leg SET track_dist_km = 5000 WHERE leg_key = ?", [keys["circuit"]])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    rows = {
        name: db.execute(
            "SELECT intensity_null_reason, intensity_g_per_tkm, intensity_g_per_pkm, freight_tkm, pax_km, total_kg"
            " FROM silver_star.fact_leg_emissions_allocation WHERE leg_key=? AND factor_sk=? AND alloc_rule_sk=1",
            [key, PRIMARY],
        ).fetchone()
        for name, key in keys.items()
    }
    assert rows["normal"][0] is None and rows["normal"][1] > 0 and rows["normal"][2] > 0 and rows["normal"][3] > 0
    for name, reason in (("same", "SAME_AIRPORT"), ("short", "BELOW_MIN_DISTANCE"), ("circuit", "NOT_POINT_TO_POINT")):
        got = rows[name]
        # No intensity and no transport work, but the kilograms stay in the totals.
        assert got[0] == reason and got[1] is None and got[2] is None and got[3] is None and got[4] is None and got[5] > 0
    # A leg with one unobserved airport keeps its transport work, only the leg-level intensity is withheld.
    assert rows["segment"][0] == "OBSERVED_SEGMENT_ONLY" and rows["segment"][1] is None and rows["segment"][2] is None
    assert rows["segment"][3] > 0 and rows["segment"][4] > 0


def test_gate_8_blocks_an_extreme_intensity_and_only_warns_for_a_value_outside_the_band(db, world):
    run, build = intensity_world(db, world)
    leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0, origin=1, dest=2)
    stitch(db, build, leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=4000.0, gcd=900.0, origin=1, dest=2), "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    # Push one intensity above the limit of seeds/intensity.toml.
    db.execute(
        "UPDATE silver_star.fact_leg_emissions_allocation SET intensity_g_per_tkm = 30000 WHERE leg_key = (SELECT min(leg_key) FROM silver_star.fact_leg_emissions_allocation)"
    )
    with pytest.raises(BlockingQAError, match="INTENSITY_BAND"):
        run_qa(db, run)
    assert db.execute("SELECT severity, passed FROM silver_star.fact_pipeline_qa WHERE gate_id = 8").fetchone() == ("BLOCKING", False)


def test_verify_gold_refuses_an_extreme_intensity(db, world, tmp_path):
    from airlanelog import disclosure

    publish, run, _ = approved_world(db, world, tmp_path)
    publish.approve(db, run, "TICKET-1")
    assert disclosure.verify_gold(db) == []
    db.execute("CREATE VIEW gold.mart_extreme AS SELECT leg_key, load_basis, intensity_null_reason, 99999.0 AS intensity_g_per_tkm_modelled FROM silver_star.v_publishable")
    db.execute("CREATE VIEW gold.mart_no_reason AS SELECT leg_key, load_basis, intensity_g_per_pkm FROM silver_star.v_publishable")
    problems = " ".join(disclosure.verify_gold(db))
    assert "mart_no_reason: intensity shown without intensity_null_reason" in problems
    assert "mart_extreme: " in problems and "rows with intensity_g_per_tkm_modelled above 25000" in problems


def test_a_us_type_average_used_outside_the_united_states_is_an_assumed_seat_count(db, world):
    from airlanelog import disclosure, loadpriors
    from airlanelog.uncertainty import load_load_seed

    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    abroad = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=800.0, origin=1, dest=3)  # DE to GB
    us = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=800.0, origin=1, dest=2)  # DE to US
    v2(db, "SEATS", "TYPE_ALL_CARRIERS", 150.0, n=900, doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    basis = dict(db.execute("SELECT leg_key, seat_basis FROM silver_star.fact_leg_load_prior").fetchall())
    assert basis[abroad] == "BTS_T100:TYPE_ALL_CARRIERS_NON_US" and basis[us] == "BTS_T100:TYPE_ALL_CARRIERS"
    kind = next(k for k in disclosure.KINDS if k.code == "ASSUMED_SEATS")
    assert "BTS_T100:TYPE_ALL_CARRIERS_NON_US" in kind.sql and "TYPE_SEAT_PRIOR" in kind.sql
    # every seat basis that can occur has an error figure in the seed, carrier-specific seats none
    sigma = load_load_seed()["seat_sigma_pct"]
    assert {"TYPE_SEAT_PRIOR", "BTS_T100:TYPE_ALL_CARRIERS", "BTS_T100:TYPE_ALL_CARRIERS_NON_US", "BTS_T100:CLASS_DISTANCE_DEFAULT"} <= set(sigma)


def test_a_legacy_openap_max_leg_keeps_assumed_seats_and_its_seat_error(db):
    from airlanelog import disclosure, uncertainty
    # Runs published before 2027-01 carry seat_basis OPENAP_MAX; a rebuild or a recompute of their gold must not lose the flag or the error.
    kind = next(k for k in disclosure.KINDS if k.code == "ASSUMED_SEATS")
    for basis, flagged in [("OPENAP_MAX", 1), ("TYPE_SEAT_PRIOR", 1), ("BTS_T100:CARRIER_TYPE", 0)]:
        assert db.execute(f"SELECT count(*) FROM (SELECT '{basis}' AS seat_basis) WHERE {kind.sql}").fetchone() == (flagged,)
    sigma = uncertainty.load_load_seed()["seat_sigma_pct"]
    assert sigma["OPENAP_MAX"] == 52.5  # the legacy basis keeps the error it was published with
    assert sigma["TYPE_SEAT_PRIOR"] == uncertainty.load_load_seed()["seats"]["seat_prior_abs_p68_pct"] == 22.0  # measured for the manufacturer priors
    assert "WHEN 'OPENAP_MAX' THEN 52.5" in uncertainty.band_columns()


def fuel_load_world(db, world, lf):
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    if lf is not None:
        v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", lf, body_class="NARROWBODY", distance_band="500-1500")
        v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, body_class="NARROWBODY", distance_band="500-1500")
    key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=10000.0, gcd=1000.0)  # low 9000, mid 10000, high 11000
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='OPENAP_DIAGNOSTIC' WHERE leg_key=?", [key])
    return run, key


def lagrange(lf, low=9000.0, mid=10000.0, high=11000.0, d=0.8):
    """The quadratic through (0, low), (d, mid) and (1, high)."""
    return low * (lf - d) * (lf - 1) / d + mid * lf * (lf - 1) / (d * (d - 1)) + high * lf * (lf - d) / (1 - d)


@pytest.mark.parametrize(
    ("lf", "expected"),
    [(0.4, lagrange(0.4)), (0.8, 10000.0), (0.9, lagrange(0.9)), (1.0, 11000.0), (0.0, 9000.0)],
)
def test_the_fuel_estimate_uses_the_resolved_load_factor(db, world, lf, expected):
    v2_run = fuel_load_world(db, world, lf)
    run, key = v2_run
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = db.execute("SELECT load_fraction, load_source, fuel_kg_mid FROM silver_star.fact_leg_fuel_load WHERE leg_key=?", [key]).fetchone()
    assert got == (pytest.approx(lf), "RESOLVED_LOAD_FACTOR", pytest.approx(expected))
    (total,) = db.execute(
        "SELECT total_kg FROM silver_star.fact_leg_emissions_allocation WHERE leg_key=? AND factor_sk=? AND alloc_rule_sk=1", [key, PRIMARY]
    ).fetchone()
    assert float(total) == pytest.approx(expected * (TTW + WTT))
    # the envelope stays an empty and a full aircraft; the mass is still assumed (now from the load prior), so the flag stays
    row = db.execute("SELECT fe_fuel_kg_low, fe_fuel_kg_mid, fe_fuel_kg_high, fuel_load_source, list_contains(fill_kinds, 'DEFAULT_MASS') FROM silver_star.v_candidate WHERE leg_key=? AND factor_sk=?", [key, PRIMARY]).fetchone()
    assert row == (pytest.approx(9000.0), pytest.approx(expected), pytest.approx(11000.0), "RESOLVED_LOAD_FACTOR", True)


def test_the_default_load_fraction_stays_where_no_load_factor_or_payload_prior_exists(db, world):
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.4, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, body_class="NARROWBODY", distance_band="500-1500")
    reviewed = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=10000.0, gcd=1000.0)  # a reviewed payload prior: its own low, mid, high
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='REVIEWED' WHERE leg_key=?", [reviewed])
    no_lf = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=10000.0, gcd=300.0)  # no prior for this distance band: no load factor
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET load_prior_ref='OPENAP_DIAGNOSTIC' WHERE leg_key=?", [no_lf])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = dict(db.execute("SELECT leg_key, load_source || ':' || fuel_kg_mid FROM silver_star.fact_leg_fuel_load").fetchall())
    assert got[reviewed] == "DEFAULT_LOAD_FRACTION:10000.0" and got[no_lf] == "DEFAULT_LOAD_FRACTION:10000.0"
    kinds = dict(db.execute("SELECT leg_key, list_contains(fill_kinds, 'DEFAULT_MASS') FROM silver_star.v_candidate WHERE factor_sk=? AND alloc_rule_sk=1", [PRIMARY]).fetchall())
    assert kinds[no_lf] is True


# --- Legs above a plausibility limit are withheld whole, and the day is blocked above 1 in 1,000 ---


def clones(db, build, template, n, region):
    """n copies of a template leg (legs, fuel rows and region stitching), returned as their keys."""
    db.execute("CREATE OR REPLACE TEMP TABLE clone_keys AS SELECT uuid() AS k FROM range(?)", [n])
    db.execute(
        "INSERT INTO silver_star.fact_flight_leg BY NAME SELECT l.* REPLACE (m.k AS leg_key) FROM silver_star.fact_flight_leg l, clone_keys m WHERE l.leg_key = ?",
        [template],
    )
    db.execute(
        "INSERT INTO silver_star.fact_leg_fuel_estimate BY NAME SELECT f.* REPLACE (m.k AS leg_key) FROM silver_star.fact_leg_fuel_estimate f, clone_keys m WHERE f.leg_key = ?",
        [template],
    )
    db.execute(
        "INSERT INTO silver_stg.flight_legs_stitched (leg_key, leg_build_run_id, aircraft_sk, dep_date_utc, dep_ts_utc, flight_purpose, origin_region, dest_region)"
        " SELECT m.k, ?, 11, '2000-01-01', '2000-01-01 01:00:00+00', 'SCHEDULED_PAX_BELLY', ?, ? FROM clone_keys m",
        [build, region, region],
    )
    return [r[0] for r in db.execute("SELECT k FROM clone_keys").fetchall()]


def fleet(db, world, eu, na=0):
    """A passenger fleet of eu legs in Europe and na in North America, every one with the same normal intensity."""
    run, build = intensity_world(db, world)
    keys = {}
    for region, n, origin, dest in (("EU", eu, 1, 2), ("NA", na, 2, 1)):
        if n:
            template = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0, origin=origin, dest=dest)
            db.execute("UPDATE silver_star.fact_flight_leg SET track_dist_km = gcd_km * 1.1 WHERE leg_key = ?", [template])
            keys[region] = clones(db, build, template, n, region)
            db.execute("DELETE FROM silver_star.fact_leg_fuel_estimate WHERE leg_key = ?", [template])
            db.execute("DELETE FROM silver_star.fact_flight_leg WHERE leg_key = ?", [template])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    return run, build, keys


def push_over(db, keys, column="intensity_g_per_pkm", value=2600.0):
    """Make the given legs implausible: an intensity above a hard limit of seeds/intensity.toml."""
    db.execute("CREATE OR REPLACE TEMP TABLE over_keys AS SELECT unnest(?::UUID[]) AS k", [keys])
    db.execute(f"UPDATE silver_star.fact_leg_emissions_allocation SET {column} = ? WHERE leg_key IN (SELECT k FROM over_keys)", [value])


def gate8(db, run):
    return db.execute(
        "SELECT severity, passed, measured_value, comparison, threshold FROM silver_star.fact_pipeline_qa WHERE calc_run_id = ? AND gate_id = 8", [run]
    ).fetchone()


def test_no_leg_over_a_limit_withholds_nothing(db, world):
    run, _build, _keys = fleet(db, world, 500)
    run_qa(db, run)
    assert gate8(db, run)[:2] == ("WARNING", True)
    assert db.execute("SELECT count(*) FROM silver_star.v_candidate WHERE withheld_reason IS NOT NULL").fetchone() == (0,)
    assert db.execute("SELECT region, legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? ORDER BY region NULLS FIRST", [run]).fetchall() == [
        (None, 500, 0), ("EU", 500, 0)]


def test_one_leg_in_thirty_thousand_passes_the_gate_and_is_counted(db, world):
    run, _build, keys = fleet(db, world, 30_000)
    push_over(db, [keys["EU"][0]], "intensity_g_per_tkm", 30000.0)
    run_qa(db, run)  # one in 30,000 is below 1 in 1,000: no BLOCKING gate
    assert gate8(db, run)[:2] == ("WARNING", True)
    assert db.execute("SELECT legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? AND region IS NULL", [run]).fetchone() == (30_000, 1)


def test_a_withheld_leg_is_absent_from_every_gold_figure_and_counted_in_the_disclosure(db, world, tmp_path):
    import json as js

    from airlanelog import disclosure, publish

    run, _build, keys = fleet(db, world, 3000)
    over = keys["EU"][0]
    push_over(db, [over], "intensity_g_per_tkm", 30000.0)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    # Every row of the leg carries the reason, the leg is in no Gold view and no Gold figure sums it.
    assert db.execute("SELECT DISTINCT withheld_reason FROM silver_star.v_candidate WHERE leg_key = ?", [over]).fetchall() == [("INTENSITY_OVER_LIMIT",)]
    for view in ("mart_leg_emissions_current", "mart_leg_flags_current", "mart_iso14083_disclosure", "mart_audit_lineage_export", "v_agent_iata_current", "v_agent_icao_cmp"):
        assert db.execute(f"SELECT count(*) FROM gold.{view} WHERE leg_key = ?", [over]).fetchone() == (0,), view
    assert db.execute("SELECT count(*) FROM gold.mart_leg_emissions_current").fetchone() == (2999,)
    (per_leg,) = db.execute(
        "SELECT wtw_no_rf_kg FROM silver_star.v_candidate WHERE is_primary AND is_default_rule AND leg_key = ?", [keys["EU"][1]]
    ).fetchone()
    (route_total,) = db.execute("SELECT sum(coalesce(wtw_full_leg_kg, 0) + coalesce(wtw_observed_segment_only_kg, 0)) FROM gold.mart_emissions_by_route_day").fetchone()
    assert abs(float(route_total) - 2999 * float(per_leg)) < 1e-3 * 2999
    assert disclosure.verify_gold(db) == []
    # The disclosure block, the static files and the audit bundle give the count.
    block = disclosure.block(db, run)
    assert block["withheld"]["legs_withheld"] == 1 and block["withheld"]["legs_considered"] == 3000
    assert block["withheld"]["regions"] == [{"region": "EU", "legs_considered": 3000, "legs_withheld": 1}]
    assert any("withheld" in line for line in block["intensity_rules"])
    exported = publish.export_gold(db, tmp_path, run)
    publish.build_static(db, tmp_path, run)
    publish.build_audit(db, tmp_path, run, exported)
    bundle = js.loads((tmp_path / "audit" / str(run) / "audit_bundle.json").read_text())
    assert bundle["withheld"]["legs_withheld"] == 1 and bundle["withheld"]["reason"] == "INTENSITY_OVER_LIMIT"
    summary = js.loads(next((tmp_path / "static").glob("*/run-*/summary.json")).read_text())
    assert summary["disclosure"]["withheld"]["legs_withheld"] == 1


@pytest.mark.parametrize("n_over, blocked", [(1, False), (2, True)])
def test_more_than_one_in_a_thousand_blocks_the_day(db, world, n_over, blocked):
    # Exactly 1 in 1,000 passes; 2 in 1,000 is more than that.
    run, _build, keys = fleet(db, world, 1000)
    push_over(db, keys["EU"][:n_over])
    if blocked:
        with pytest.raises(BlockingQAError, match="INTENSITY_BAND"):
            run_qa(db, run)
        severity, passed, value, op, limit = gate8(db, run)
        assert (severity, passed, op, limit) == ("BLOCKING", False, "<=", 0.1) and abs(value - 0.2) < 1e-9
        assert db.execute("SELECT run_status FROM silver_star.dim_run_manifest WHERE run_id = ?", [run]).fetchone() == ("QA_FAILED",)
    else:
        run_qa(db, run)
        assert gate8(db, run)[:2] == ("WARNING", True)


@pytest.mark.parametrize("n_over, blocked", [(1, False), (2, False), (3, True)])
def test_a_cluster_in_a_small_open_region_blocks_the_day_but_one_or_two_legs_do_not(db, world, n_over, blocked):
    # 1 to 3 in 5,100 overall (below 1 in 1,000); 1 to 3 in 100 in North America, above the share, so only the regional minimum
    # of three withheld legs (seeds/intensity.toml, min_withheld_legs_region) decides.
    assert emissions.intensity_rules()["min_withheld_legs_region"] == 3
    run, _build, keys = fleet(db, world, 5000, na=100)
    push_over(db, keys["NA"][:n_over])
    if blocked:
        with pytest.raises(BlockingQAError, match="INTENSITY_BAND"):
            run_qa(db, run)
        severity, passed, value, _op, _limit = gate8(db, run)
        assert (severity, passed) == ("BLOCKING", False) and abs(value - 3.0) < 1e-9
    else:
        run_qa(db, run)
        assert gate8(db, run)[:2] == ("WARNING", True)
    assert db.execute("SELECT region, legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? ORDER BY region NULLS FIRST", [run]).fetchall() == [
        (None, 5100, n_over), ("EU", 5000, 0), ("NA", 100, n_over)]


def test_a_leg_over_a_limit_under_the_comparison_allocation_only_is_withheld_too(db, world):
    from airlanelog import disclosure, publish

    run, _build, keys = fleet(db, world, 3000)
    over = keys["EU"][0]
    db.execute(
        """UPDATE silver_star.fact_leg_emissions_allocation SET intensity_g_per_pkm = 2600.0 WHERE leg_key = ? AND alloc_rule_sk =
           (SELECT alloc_rule_sk FROM silver_star.dim_allocation_rule WHERE rule_code = 'ICAO_PLUS_50KG_SEAT')""",
        [over],
    )
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    # the ICAO comparison view is in Gold too: without withholding, verify_gold would stop the export after approval
    assert db.execute("SELECT count(*) FROM gold.v_agent_icao_cmp WHERE leg_key = ?", [over]).fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM gold.v_agent_iata_current WHERE leg_key = ?", [over]).fetchone() == (0,)
    assert disclosure.verify_gold(db) == []


def test_a_closed_region_does_not_count_and_does_not_publish(db, world):
    run, _build, keys = fleet(db, world, 1000, na=20)
    # Make every North American leg unknown (no origin airport), so that the region closes at the 15 percent line.
    db.execute("UPDATE silver_star.fact_flight_leg SET origin_airport_sk = -1, origin_source = NULL, origin_airport_inferred_sk = NULL WHERE leg_key IN (SELECT unnest(?::UUID[]))", [keys["NA"]])
    push_over(db, keys["NA"][:5])
    run_qa(db, run)  # the five legs are in a closed region and not in the pool
    assert db.execute("SELECT legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? AND region IS NULL", [run]).fetchone() == (1000, 0)


def test_verify_gold_catches_a_withheld_leg_that_reaches_a_gold_view(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, _build, keys = fleet(db, world, 3000)
    push_over(db, keys["EU"][:1])
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    assert disclosure.verify_gold(db) == []
    db.execute("CREATE VIEW gold.mart_leak AS SELECT leg_key, calc_run_id FROM silver_star.v_candidate WHERE withheld_reason IS NOT NULL AND is_default_rule AND is_primary")
    assert any("mart_leak: 1 legs withheld for an intensity above a plausibility limit" in p for p in disclosure.verify_gold(db))
    with pytest.raises(Exception, match="mart_leak"):
        disclosure.assert_gold_flags(db)


# --- A thin or implausible load cell falls back to the next broader layer, and the leg says so ---


def cell_world(db, world):
    """One German-to-US passenger leg and the broad layers behind it: carrier and type 77 percent (5,000 departures), class default 71 percent."""
    run, build = world
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("UPDATE silver_star.dim_aircraft_type SET body_class='NARROWBODY'")
    key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=1000.0)
    v2(db, "PAX_LF", "CARRIER_TYPE", 0.77, n=5000, operator_icao="TST", doc8643_typecode="PAX1")
    v2(db, "PAX_LF", "CLASS_DISTANCE_DEFAULT", 0.71, n=10, body_class="NARROWBODY", distance_band="500-1500")
    v2(db, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", 1500.0, n=10, body_class="NARROWBODY", distance_band="500-1500")
    return run, build, key


def cell_row(db, key):
    return db.execute(
        "SELECT pax_lf, pax_lf_grain, pax_lf_n, cell_skipped_reason, cell_skipped_note FROM silver_star.fact_leg_load_prior WHERE leg_key = ?", [key]
    ).fetchone()


def test_a_thin_cell_falls_back_to_the_next_layer_and_says_why(db, world):
    from airlanelog import loadpriors

    run, _build, key = cell_world(db, world)
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.60, n=22, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    got = cell_row(db, key)
    assert got[:4] == (0.77, "CARRIER_TYPE", 5000.0, "THIN")
    assert "PAX_LF CARRIER_ROUTE_TYPE THIN (22 departures, 0.6)" in got[4]


def test_an_implausibly_low_cell_falls_back_unless_it_is_well_sampled(db, world):
    from airlanelog import loadpriors

    run, _build, key = cell_world(db, world)
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.058, n=120, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    got = cell_row(db, key)
    assert got[:4] == (0.77, "CARRIER_TYPE", 5000.0, "IMPLAUSIBLE_LOW") and "0.058" in got[4]
    # The same low figure from a cell with 500 departures is real service (essential air service, positioning programmes) and stays.
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    db.execute("UPDATE silver_star.dim_allocation_load_prior_v2 SET n_departures = 500 WHERE grain = 'CARRIER_ROUTE_TYPE'")
    loadpriors.resolve(db, run)
    assert cell_row(db, key) == (0.058, "CARRIER_ROUTE_TYPE", 500.0, None, None)


def test_a_good_cell_is_used_and_nothing_is_flagged(db, world):
    from airlanelog import loadpriors

    run, _build, key = cell_world(db, world)
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.64, n=120, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    assert cell_row(db, key) == (0.64, "CARRIER_ROUTE_TYPE", 120.0, None, None)


def test_a_chain_of_skipped_cells_ends_on_a_layer_that_is_never_skipped(db, world):
    from airlanelog import loadpriors

    run, _build, key = cell_world(db, world)
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = 'CARRIER_TYPE'")
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.60, n=22, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    v2(db, "PAX_LF", "ROUTE", 0.55, n=40, airport_a="XXAA", airport_b="XXBB")
    v2(db, "PAX_LF", "CARRIER_TYPE", 0.20, n=100, operator_icao="TST", doc8643_typecode="PAX1")
    loadpriors.resolve(db, run)
    got = cell_row(db, key)
    # The class default has only 10 departures and is used all the same: the last resort is never skipped.
    assert got[:3] == (0.71, "CLASS_DISTANCE_DEFAULT", 10.0)
    assert got[3] == "IMPLAUSIBLE_LOW+THIN"
    assert got[4].split("; ") == [
        "PAX_LF CARRIER_ROUTE_TYPE THIN (22 departures, 0.6)",
        "PAX_LF ROUTE THIN (40 departures, 0.55)",
        "PAX_LF CARRIER_TYPE IMPLAUSIBLE_LOW (100 departures, 0.2)",
    ]


def test_seats_and_the_country_average_are_not_skipped_for_being_thin(db, world):
    from airlanelog import loadpriors

    run, build, key = cell_world(db, world)
    v2(db, "SEATS", "CARRIER_ROUTE_TYPE", 150.0, n=22, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    domestic = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, gcd=800.0, origin=1, dest=1)
    v2(db, "PAX_LF", "COUNTRY", 0.82, n=0, country_iso2="DE")  # a national average counts no departures
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = 'CARRIER_TYPE'")
    loadpriors.resolve(db, run)
    assert db.execute("SELECT seats, seats_grain FROM silver_star.fact_leg_load_prior WHERE leg_key = ?", [key]).fetchone() == (150.0, "CARRIER_ROUTE_TYPE")
    assert cell_row(db, domestic)[:2] == (0.82, "COUNTRY") and cell_row(db, domestic)[3] is None


def test_a_reviewed_prior_and_the_class_default_are_never_set_aside(db, world):
    from airlanelog import loadpriors

    run, _build, key = cell_world(db, world)
    # a reviewed per-type prior counts one "departure" and a low load factor, and still wins: an owner reviewed it
    db.execute("INSERT INTO silver_star.dim_allocation_load_prior VALUES ('PAX1', 0.25, 0, NULL, 'REVIEWED-TEST', FALSE)")
    loadpriors.resolve(db, run)
    assert cell_row(db, key)[:2] == (0.25, "REVIEWED_TYPE") and cell_row(db, key)[3] is None
    # without it and without the carrier and type, the class default with 10 departures is used, not skipped for being thin
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior")
    db.execute("DELETE FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = 'CARRIER_TYPE'")
    db.execute("DELETE FROM silver_star.fact_leg_load_prior")
    loadpriors.resolve(db, run)
    assert cell_row(db, key)[:2] == (0.71, "CLASS_DISTANCE_DEFAULT") and cell_row(db, key)[3] is None


def test_the_skipped_cell_reaches_the_allocation_the_disclosure_and_gold(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, build, key = cell_world(db, world)
    v2(db, "PAX_LF", "CARRIER_ROUTE_TYPE", 0.058, n=22, operator_icao="TST", airport_a="XXAA", airport_b="XXBB", doc8643_typecode="PAX1")
    stitch(db, build, key, "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    kinds, source, grain = db.execute(
        "SELECT fill_kinds, load_source, load_grain FROM gold.mart_leg_flags_current WHERE leg_key = ?", [key]
    ).fetchone()
    assert "LOAD_CELL_SKIPPED" in kinds and grain == "CARRIER_TYPE"
    assert "narrower cell skipped: PAX_LF CARRIER_ROUTE_TYPE THIN (22 departures, 0.058)" in source
    block = disclosure.block(db, run)
    assert {k["code"]: k["legs"] for k in block["kinds"]}["LOAD_CELL_SKIPPED"] == 1
    assert block["load_cell_rule"]["legs_with_skipped_cell"] == 1 and block["load_cell_rule"]["thin_departures"] == 50
    assert disclosure.verify_gold(db) == []


def test_the_cell_rule_is_validated(db, world):
    from airlanelog import loadpriors

    assert loadpriors.cell_rule()["thin_departures"] >= 1
    for bad in ({"thin_departures": 0}, {"implausible_pax_lf": 1.5}, {"low_lf_min_departures": 1}):
        with pytest.raises(ValueError, match="invalid load cell rule"):
            loadpriors.cell_rule(bad)


# --- R0b: calibrated and not comparable fuel models reach the flags, the uncertainty and the disclosure ---


def test_a_scaled_type_and_a_not_comparable_type_are_flagged_widened_and_listed(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, build = world
    plain = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    scaled = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    unsure = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
    for key in (plain, scaled, unsure):
        stitch(db, build, key, "EU", "EU")
    db.execute("INSERT INTO silver_star.dim_fuel_calibration VALUES ('PAX1', 1.0, TRUE, 8.0, NULL, 'test evidence', 0.68)")
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET fuel_scale = 0.68, fuel_comparable = TRUE, fuel_model_unc_pct = 8.0 WHERE leg_key = ?", [scaled])
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET fuel_comparable = FALSE, fuel_model_unc_pct = 30.0 WHERE leg_key = ?", [unsure])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    got = {
        k: db.execute("SELECT fill_kinds, fuel_rel_uncertainty_pct, fuel_quality_grade FROM gold.mart_leg_emissions_current WHERE leg_key = ?", [k]).fetchone()
        for k in (plain, scaled, unsure)
    }
    assert "FUEL_CALIBRATED" in got[scaled][0] and "NOT_COMPARABLE" not in got[scaled][0]
    assert "NOT_COMPARABLE" in got[unsure][0] and "FUEL_CALIBRATED" not in got[unsure][0]
    assert "FUEL_CALIBRATED" not in got[plain][0] and "NOT_COMPARABLE" not in got[plain][0]
    # The yardstick spread is added to the band as an independent error, honestly wider, never narrower.
    assert got[unsure][1] > got[scaled][1] > got[plain][1]
    assert got[unsure][1] >= 30.0
    assert all(g[2] in ("B", "C", "D") for g in (got[scaled], got[unsure]))
    block = disclosure.block(db, run)
    assert {k["code"]: k["legs"] for k in block["kinds"]}["FUEL_CALIBRATED"] == 1
    assert {k["code"]: k["legs"] for k in block["kinds"]}["NOT_COMPARABLE"] == 1
    assert block["fuel_models"]["types"][0]["type"] == "PAX1" and block["fuel_models"]["types"][0]["legs"] == 3
    assert disclosure.verify_gold(db) == []


# --- R2: legs between Europe and North America are a region of their own for gate 2 -------------------------------------------------------------


def region_rows(db):
    return dict(db.execute("SELECT leg_key, region FROM control.leg_region").fetchall())


def test_a_leg_between_europe_and_north_america_belongs_to_eu_na_in_both_directions(db, world):
    run, build = world
    legs_ = {
        "east": ("NA", "EU"),
        "west": ("EU", "NA"),
        "inside_eu": ("EU", "EU"),
        "inside_na": ("NA", "NA"),
        "asia": ("EU", "AS"),
        "south": ("NA", "SA"),
        "unlabelled": ("EU", None),
    }
    keys = {}
    for name, (o, d) in legs_.items():
        keys[name] = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
        stitch(db, build, keys[name], o, d)
    emissions.calculate(db, run, PRIMARY, DESNZ)
    got = region_rows(db)
    assert {n: got[k] for n, k in keys.items()} == {
        "east": "EU_NA", "west": "EU_NA", "inside_eu": "EU", "inside_na": "NA", "asia": "INTERREGIONAL", "south": "INTERREGIONAL", "unlabelled": "UNKNOWN"}
    assert db.execute("SELECT count(*) FROM silver_star.dim_region_pair").fetchone() == (2,)


def eu_na_fleet(db, world, n, unknown):
    """n legs between Europe and North America, `unknown` of them with no known origin airport, plus ten fully known European legs."""
    run, build = world
    for i in range(n):
        key = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=-1 if i < unknown else 1)
        stitch(db, build, key, "EU", "NA")
    for _ in range(10):
        stitch(db, build, leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0), "EU", "EU")
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    return {r[0]: r[1:] for r in db.execute("SELECT region, legs, pct_observed, passed, threshold_pct FROM silver_star.fact_region_gate").fetchall()}


@pytest.mark.parametrize("unknown, opens", [(3, True), (4, False)])
def test_the_eu_na_region_is_judged_at_the_same_limit_as_every_other_region(db, world, unknown, opens):
    got = eu_na_fleet(db, world, 20, unknown)  # 3 of 20 is exactly 15%: open, 4 of 20 is 20%: closed
    assert got["EU_NA"][0] == 20 and got["EU_NA"][2] is opens
    assert {v[3] for v in got.values()} == {15.0}  # one limit for all regions, not a looser one for this one
    assert got["EU"] == (10, 0.0, True, 15.0)  # the European legs are not touched by the new region


def test_a_closed_eu_na_region_is_not_published_and_an_open_one_is(db, world):
    got = eu_na_fleet(db, world, 20, 4)
    assert got["EU_NA"][2] is False
    db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED'")
    db.execute("INSERT INTO silver_star.current_release VALUES (20000101, ?)", [world[0]])
    assert db.execute("SELECT count(*) FROM gold.mart_leg_emissions_current").fetchone() == (10,)


def test_the_ocean_gap_share_is_a_filled_in_value_that_widens_the_uncertainty(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, build = world
    keys = {}
    for name, share in (("none", 0.0), ("half", 50.0), ("most", 90.0), ("european", None)):
        keys[name] = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0)
        stitch(db, build, keys[name], "EU", "EU" if share is None else "NA")
        db.execute("UPDATE silver_star.fact_flight_leg SET ocean_gap_share_pct = ? WHERE leg_key = ?", [share, keys[name]])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    got = {
        n: db.execute("SELECT fill_kinds, fuel_rel_uncertainty_pct, ocean_gap_share_pct FROM gold.mart_leg_flags_current WHERE leg_key = ?", [k]).fetchone()
        for n, k in keys.items()
    }
    assert "OCEAN_GAP" not in got["none"][0] and "OCEAN_GAP" not in got["european"][0] and "NOT_COMPARABLE" not in got["none"][0]
    assert "OCEAN_GAP" in got["half"][0] and "NOT_COMPARABLE" not in got["half"][0]
    assert "OCEAN_GAP" in got["most"][0] and "NOT_COMPARABLE" in got["most"][0]  # above 80 percent: not comparable
    assert got["none"][2] == 0.0 and got["half"][2] == 50.0 and got["european"][2] is None
    # The error grows with the share filled in, beyond the 40 percent the measurement reaches (extrapolated, see fuel_uncertainty.toml).
    assert got["european"][1] <= got["none"][1] < got["half"][1] < got["most"][1]
    block = disclosure.block(db, run)
    assert block["ocean_gap"] == {
        "legs": 3, "legs_with_gap": 2, "median_share_pct": 50.0, "p95_share_pct": pytest.approx(86.0), "not_comparable_over_pct": 80.0, "legs_not_comparable": 1}
    assert {k["code"]: k["legs"] for k in block["kinds"]}["OCEAN_GAP"] == 2
    assert disclosure.verify_gold(db) == []


# --- R1: the leg mart for routes over several days ----------------------------------------------------------------------------------------------


def test_the_leg_route_mart_has_one_row_per_published_leg_with_route_type_operator_and_the_comparable_flag(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, build = world
    east = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=1, dest=3)  # XXAA to XXCC
    west = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=3, dest=1)
    unsure = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=1, dest=3)
    unknown = leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=-1, dest=3)
    for key in (east, west, unsure, unknown):
        stitch(db, build, key, "EU", "EU")
    for _ in range(30):  # enough known airports for gate 2 to leave the one unknown leg alone
        stitch(db, build, leg(db, run, build, 1, "SCHEDULED_PAX_BELLY", fuel=5000.0, origin=2, dest=3), "EU", "EU")
    db.execute("UPDATE silver_star.fact_leg_fuel_estimate SET fuel_comparable = FALSE, fuel_model_unc_pct = 30.0 WHERE leg_key = ?", [unsure])
    emissions.calculate(db, run, PRIMARY, DESNZ)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    got = {r[0]: r[1:] for r in db.execute(
        "SELECT leg_key, origin_icao, dest_icao, route_key, doc8643_typecode, operator_icao, comparable, fuel_track_coverage, fill_kinds FROM gold.mart_leg_route_current"
    ).fetchall()}
    assert {east, west, unsure, unknown} <= set(got) and len(got) == 34  # one row per published leg, none dropped
    assert got[east][:5] == ("XXAA", "XXCC", "XXAA-XXCC", "PAX1", "TST") and got[west][:3] == ("XXCC", "XXAA", "XXAA-XXCC")  # direction kept, one key for both
    assert got[east][5] is True and got[unsure][5] is False and "NOT_COMPARABLE" in got[unsure][7]  # flagged, never dropped
    assert got[unknown][0] is None and got[unknown][2] is None  # an unknown airport has no route
    assert got[unknown][1] == "XXCC"
    cols = {r[0] for r in db.execute("DESCRIBE gold.mart_leg_route_current").fetchall()}
    assert not [c for c in cols if disclosure._IDENTIFIER.search(c)] and {"aircraft_sk", "leg_key"} <= cols
    assert disclosure.verify_gold(db) == []
    assert "mart_leg_route_current" in publish.GOLD_VIEWS
    assert db.execute("SELECT count(*) FROM gold.mart_leg_route_current").fetchone() == (34,)


def test_verify_gold_refuses_a_gold_view_with_an_identifier_column(db, world, tmp_path):
    from airlanelog import disclosure, publish

    run, _build, _keys = fleet(db, world, 20)
    run_qa(db, run)
    publish.approve(db, run, "TICKET-1")
    assert disclosure.verify_gold(db) == []
    db.execute("CREATE VIEW gold.mart_leak AS SELECT leg_key, calc_run_id, 'XYZ123' AS registration, 'abc123' AS icao24 FROM silver_star.v_publishable WHERE is_default_rule")
    problems = " ".join(disclosure.verify_gold(db))
    assert "mart_leak: identifier column registration" in problems and "mart_leak: identifier column icao24" in problems
