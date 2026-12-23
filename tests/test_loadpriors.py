"""Layered load priors on synthetic reference rows and legs. No real flight, carrier route or load figure is used as truth."""

import hashlib
from datetime import date
from uuid import uuid4

import duckdb
import pytest

from airlanelog import loadpriors
from airlanelog.errors import SafeError
from airlanelog.qa import apply_schema

CSV_HEADER = "DEPARTURES_PERFORMED,PAYLOAD,SEATS,PASSENGERS,FREIGHT,MAIL,DISTANCE,UNIQUE_CARRIER,CARRIER,ORIGIN,DEST,AIRCRAFT_TYPE,AIRCRAFT_CONFIG,YEAR,MONTH,CLASS\n"


def row(deps, seats, pax, freight, mail, miles, carrier, origin, dest, bts, config=1, year=2026, month=3):
    return f"{deps},0,{seats},{pax},{freight},{mail},{miles},{carrier},{carrier},{origin},{dest},{bts},{config},{year},{month},F\n"


@pytest.fixture
def db():
    with duckdb.connect() as con:
        apply_schema(con)
        con.execute(
            """INSERT INTO silver_star.dim_airport (airport_sk, icao_code, iata_code, country_iso2) VALUES
               (1, 'KAAA', 'AAA', 'US'), (2, 'KBBB', 'BBB', 'US'), (3, 'KCCC', 'CCC', 'US')"""
        )
        yield con


def test_crosswalk_targets_are_allowlisted_types_and_codes_are_unique():
    mapping = loadpriors.bts_crosswalk()
    assert mapping["614"] == "B738" and mapping["694"] == "A320" and mapping["722"] == "A20N" and len(mapping) >= 50
    assert "416" not in mapping  # a Cessna Caravan is not on the allowlist


def test_carrier_codes_need_exactly_one_allowlisted_operator():
    dat = (
        b'1,"A","\\N","DL","DAL","DELTA","United States","Y"\n'
        b'2,"B","\\N","XX","DLH","LH","Germany","Y"\n'
        b'3,"C","\\N","XX","BAW","BA","United Kingdom","Y"\n'  # two allowlisted operators share the IATA code
        b'4,"D","\\N","ZZ","ZZZ","NOPE","Nowhere","Y"\n'  # not an allowlisted operator
        b'5,"E","\\N","AA","AAL","AMERICAN","United States","N"\n'  # inactive
    )
    assert loadpriors.iata_to_icao_carrier(dat) == {"DL": "DAL"}


def test_t100_cells_pool_directions_months_and_apply_the_minimum(db, tmp_path):
    rows = [
        # two directions and two months of one carrier on one route and type: 40 departures, 5,600 seats, 4,480 passengers
        row(10, 1400, 1120, 1000, 0, 100, "DL", "AAA", "BBB", "614", month=3),
        row(10, 1400, 1120, 0, 1000, 100, "DL", "BBB", "AAA", "614", month=3),
        row(10, 1400, 1120, 1000, 0, 100, "DL", "AAA", "BBB", "614", month=4),
        row(10, 1400, 1120, 1000, 0, 100, "DL", "BBB", "AAA", "614", month=4),
        # too few departures for a cell of its own
        row(5, 700, 700, 0, 0, 100, "DL", "AAA", "CCC", "614"),
        # a freighter configuration and a month outside the window
        row(30, 0, 0, 0, 90000, 2000, "5X", "AAA", "BBB", "614", config=2),
        row(40, 5600, 100, 0, 0, 100, "DL", "AAA", "BBB", "614", year=2025, month=1),
        # a type that is not on the allowlist
        row(50, 250, 200, 0, 0, 100, "DL", "AAA", "BBB", "416"),
    ]
    path = tmp_path / "t100.csv"
    path.write_text(CSV_HEADER + "".join(rows))
    info = loadpriors.build_t100(db, [path], ("2025-10", "2026-09"), {"DL": "DAL", "5X": "UPS"}, 20, "f" * 64)
    got = {
        (m, g): v
        for m, g, v in db.execute(
            "SELECT measure, grain, value FROM silver_star.dim_allocation_load_prior_v2 WHERE operator_icao = 'DAL' OR operator_icao IS NULL"
        ).fetchall()
        if g == "CARRIER_ROUTE_TYPE"
    }
    assert got[("PAX_LF", "CARRIER_ROUTE_TYPE")] == pytest.approx(4480 / 5600)
    assert got[("SEATS", "CARRIER_ROUTE_TYPE")] == pytest.approx(5600 / 40)
    assert got[("BELLY_KG", "CARRIER_ROUTE_TYPE")] == pytest.approx(4000 * loadpriors.LB_TO_KG / 40)
    cell = db.execute(
        "SELECT airport_a, airport_b, doc8643_typecode, n_departures, ref_period_start, ref_period_end, source_sha256"
        " FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = 'CARRIER_ROUTE_TYPE' AND measure = 'PAX_LF'"
    ).fetchall()
    assert cell == [("KAAA", "KBBB", "B738", 40.0, date(2025, 10, 1), date(2026, 9, 30), "f" * 64)]  # the 5-departure route is absent
    freighter = db.execute(
        "SELECT operator_icao, value FROM silver_star.dim_allocation_load_prior_v2 WHERE measure = 'FREIGHTER_KG' AND grain = 'CARRIER_TYPE'"
    ).fetchall()
    assert freighter == [("UPS", pytest.approx(90000 * loadpriors.LB_TO_KG / 30))]
    assert info["departures_with_mapped_type"] < info["departures_total"]  # the Cessna type is counted as unmapped
    assert db.execute("SELECT count(*) FROM silver_star.dim_allocation_load_prior_v2 WHERE grain = 'CLASS_DISTANCE_DEFAULT'").fetchone()[0] > 0


def test_files_must_match_their_pinned_digest(tmp_path):
    f = tmp_path / "a.csv"
    f.write_bytes(b"data")
    digest = hashlib.sha256(b"data").hexdigest()
    assert loadpriors.verify_files(tmp_path, [{"name": "a.csv", "sha256": digest}])
    with pytest.raises(ValueError, match="pinned SHA-256"):
        loadpriors.verify_files(tmp_path, [{"name": "a.csv", "sha256": "0" * 64}])
    with pytest.raises(FileNotFoundError):
        loadpriors.verify_files(tmp_path, [{"name": "missing.csv", "sha256": digest}])
    assert uuid4()


def test_a_cell_with_almost_no_passengers_is_no_load_factor_prior(db, tmp_path):
    path = tmp_path / "t100.csv"
    # 30 departures of 4,200 seats: no passengers, 2% and 6% load factor on three routes
    path.write_text(
        CSV_HEADER
        + row(30, 4200, 0, 0, 0, 100, "DL", "AAA", "BBB", "614")
        + row(30, 4200, 84, 0, 0, 100, "DL", "AAA", "CCC", "614")
        + row(30, 4200, 252, 0, 0, 100, "DL", "BBB", "CCC", "614")
    )
    loadpriors.build_t100(db, [path], ("2025-10", "2026-09"), {"DL": "DAL"}, 20, "f" * 64)
    got = db.execute(
        "SELECT airport_a, airport_b, value FROM silver_star.dim_allocation_load_prior_v2"
        " WHERE measure = 'PAX_LF' AND grain = 'CARRIER_ROUTE_TYPE'"
    ).fetchall()
    assert got == [("KBBB", "KCCC", pytest.approx(0.06))]  # a yearly average under 5% is not passenger service


def test_core_airliners_have_a_crosswalk_row_and_the_a321_is_not_the_neo():
    mapped = loadpriors.bts_crosswalk()
    assert mapped["699"] == "A321" and mapped["721"] == "A21N"  # BTS labels 699 A321neo XLR, the traffic is the ceo
    needed = {"A319", "A320", "A321", "A20N", "A21N", "B737", "B738", "B739", "B38M", "B39M", "B752", "B763", "B772", "B77W",
              "B788", "B789", "A332", "A333", "A359", "E170", "E75L", "CRJ7", "CRJ9", "BCS1", "BCS3", "E190", "E295"}
    assert needed <= set(mapped.values())
    assert not (loadpriors.bts_unmapped().keys() & mapped.keys())


def test_a_large_unmapped_aircraft_code_stops_the_build(db, tmp_path):
    path = tmp_path / "t100.csv"
    # 3,000 departures of a 150-seat code that is neither mapped nor listed, next to a mapped one
    path.write_text(CSV_HEADER + row(3000, 450000, 360000, 0, 0, 500, "DL", "AAA", "BBB", "999") + row(30, 5100, 4000, 0, 0, 100, "DL", "AAA", "BBB", "614"))
    with pytest.raises(SafeError, match="999"):
        loadpriors.build_t100(db, [path], ("2025-10", "2026-09"), {"DL": "DAL"}, 20, "f" * 64)
    # a listed code, small traffic and a general-aviation seat count do not trigger it
    path.write_text(CSV_HEADER + row(3000, 9000, 6000, 0, 0, 500, "DL", "AAA", "BBB", "415") + row(30, 5100, 4000, 0, 0, 100, "DL", "AAA", "BBB", "614")
                    + row(50, 7500, 6000, 0, 0, 500, "DL", "AAA", "BBB", "998"))
    loadpriors.build_t100(db, [path], ("2025-10", "2026-09"), {"DL": "DAL"}, 20, "f" * 64)
