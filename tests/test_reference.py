"""Reference-data loader tests. Small committed excerpts only.

Fixtures under ``tests/fixtures/`` are tiny public-domain/ODbL excerpts
(OurAirports, OpenFlights) or a hand-made DESNZ flat-file excerpt. No
personal, protected or per-airframe data is used anywhere here.
"""

import tomllib
from pathlib import Path

import duckdb
import pytest

from airlanelog.qa import apply_schema
from airlanelog.reference import (
    aircraft,
    airlines,
    airports,
    factor_set,
    factors,
    glec,
    load,
)

FIXTURES = Path(__file__).parent / "fixtures"


# --- OurAirports ---------------------------------------------------------


def test_airports_fixture_loads_valid_icao_only():
    frame = airports.load_airports(FIXTURES / "airports_excerpt.csv")
    codes = set(frame["icao_code"].to_list())
    assert {"EGLL", "KJFK", "EDDF", "OMDB"} <= codes
    # Heliport and closed field without ICAO are dropped.
    assert "" not in codes
    assert frame.height == 12
    assert frame.select("icao_code").to_series().is_duplicated().any() is False


def test_airports_reference_hash_is_stable():
    ref = airports.reference_for(FIXTURES / "airports_excerpt.csv")
    assert len(ref["sha256"]) == 64
    assert ref["byte_size"] > 0


def test_airports_load_into_dimension_with_sentinel(db):
    count = load.load_airports(db, FIXTURES / "airports_excerpt.csv")
    # 12 loaded + the -1 sentinel row.
    assert count == 13
    assert db.execute(
        "SELECT count(*) FROM silver_star.dim_airport WHERE airport_sk = -1"
    ).fetchone() == (1,)
    assert db.execute(
        "SELECT iata_code, country_iso2, elev_ft FROM silver_star.dim_airport "
        "WHERE icao_code = 'EGLL'"
    ).fetchone() == ("LHR", "GB", 83.0)
    # Reload is idempotent.
    load.load_airports(db, FIXTURES / "airports_excerpt.csv")
    assert db.execute("SELECT count(*) FROM silver_star.dim_airport").fetchone() == (
        13,
    )


SEEDS = Path(__file__).parents[1] / "src/airlanelog/seeds"
REFERENCE = Path(__file__).parents[1] / "data/reference"


def test_types_are_commercial_independent_of_fuel_models():
    from airlanelog.reference import load_types

    codes, rows, ref = load_types()
    assert len(codes) == len(rows) == 97
    assert {
        "A320",
        "B738",
        "A359",
        "B77W",
        "MD11",
        "MD82",
        "MD83",
        "MD88",
        "B732",
    } <= set(codes)
    assert all(
        r["source"]
        and r["name"]
        and r["role"] in {"PAX", "REGIONAL", "FREIGHTER", "PAX_FREIGHTER"}
        for r in rows
    )
    assert len(ref["sha256"]) == 64


def test_airlines_require_a_selected_identity():
    raw = (FIXTURES / "airlines_excerpt.dat").read_bytes()
    assert {d.code for d in airlines.load_openflights(raw)} == {
        "BAW",
        "DLH",
        "AFR",
        "UAL",
    }
    assert not airlines.load_openflights(
        raw.replace(b"Lufthansa,", b"Other,").splitlines()[2]
    )


def test_curated_cargo_evidence():
    rows = tomllib.loads((SEEDS / "cargo_operators.toml").read_text())["airlines"]
    assert {d.code for d in airlines.load_curated()} == {
        "ICV",
        "TAY",
        "DHK",
        "FDX",
        "UPS",
        "GTI",
        "CLX",
        "BOX",
        "GEC",
    }
    assert all(
        r["source"].startswith("https://www.faa.gov/")
        and r["cargo_source"].startswith("https://")
        and r["checked"]
        and r["reason"]
        for r in rows
    )


def test_deny_list_applies_after_merging():
    denied = airlines.exclusions()
    assert {
        "AIO",
        "IAM",
        "RSD",
        "DME",
        "EJA",
        "XSR",
        "XOJ",
        "DEA",
        "BZD",
        "CEO",
        "BIH",
        "SMW",
        "NWA",
    } <= denied
    assert not airlines.merge(
        [airlines.Designator(c, "fixture", "", "test") for c in denied]
    )
    codes, ref = airlines.load_allowlist()
    assert not set(codes) & denied
    assert len(codes) == 174
    assert ref["version"] == airlines.SEED_VERSION


def test_build_from_excerpt():
    result = airlines.build_openflights_list(FIXTURES / "airlines_excerpt.dat")
    data = tomllib.loads(result["blob"].decode())
    assert {"BAW", "DLH", "GEC", "FDX"} <= set(data["codes"])
    assert "SQC" in data["codes"]


@pytest.mark.skipif(
    not (REFERENCE / "airlines.dat").exists(), reason="optional OpenFlights snapshot"
)
def test_full_build_is_reproducible():
    assert (
        airlines.build_openflights_list(REFERENCE / "airlines.dat")["blob"]
        == (SEEDS / "designators.toml").read_bytes()
    )


# --- Aircraft type registry ----------------------------------------------


def test_registry_covers_all_types_and_flags_unverified():
    entries, ref = aircraft.load_registry()
    aircraft.validate_coverage()
    assert ref["version"] == "m3-5"
    assert entries["A20N"].mtow_kg == 79000
    assert entries["A20N"].mtow_source == "FAA ACD MTOW_lb 174165 lb"
    assert all(not e.mtow_verified for e in entries.values())
    # The FAA file has no seat column: the seat priors are the manufacturers' typical seating, each with its own document and access date.
    seated = {c: e for c, e in entries.items() if e.seats is not None}
    assert set(seated) == {"A318", "A332", "AT75", "AT76", "B734", "B735", "B738", "B744", "B748", "B752", "B763", "B77L", "B77W", "E195", "E290"}
    assert all(e.seat_verified and "accessed 2027-01-01" in e.seat_source and "https://" in e.seat_source for e in seated.values())
    assert all("openap" not in e.seat_source.lower() for e in entries.values())
    assert all(not e.seat_verified and not e.seat_source for c, e in entries.items() if c not in seated)  # SU95 has no manufacturer figure yet
    assert all(0 < e.seats < 600 for e in seated.values())
    assert (seated["A318"].seats, seated["B748"].seats, seated["E195"].seats) == (107, 467, 116) and "B773" not in seated  # two-class A318, the stated 467 of the 747-8, single-class E195; the 777-300 has only a baseline figure
    assert sum(e.mtow_kg is not None for e in entries.values()) == 33
    assert all(e.mtow_source.startswith("FAA ACD") for e in entries.values() if e.mtow_kg is not None)


def test_registry_loads_type_level_rows_only(db):
    for _ in range(2):
        assert load.load_aircraft_types(db) == 97
    assert db.execute(
        "SELECT seat_prior, mtow_prior_kg, seat_verified, mtow_verified FROM dim_aircraft_type WHERE doc8643_typecode='A20N'"
    ).fetchone() == (None, 79000, False, False)
    assert db.execute(
        "SELECT seat_prior, seat_verified FROM dim_aircraft_type WHERE doc8643_typecode='B738'"
    ).fetchone() == (160, True)
    assert db.execute(
        "SELECT aircraft_version_sk,aircraft_sk FROM dim_aircraft_scd2"
    ).fetchall() == [(-1, -1)]
    with pytest.raises(duckdb.ConstraintException):
        db.execute(
            "INSERT INTO dim_aircraft_scd2 (aircraft_version_sk,aircraft_sk) VALUES (1,-1)"
        )


# --- DESNZ / DEFRA factors ------------------------------------------------


def test_factor_parser_keeps_source_row_ref_verbatim():
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    refs = {f.source_row_ref for f in parsed}
    assert "1_101_1009_15_2" in refs
    assert "27_317_3152_14_1" in refs
    co2 = next(f for f in parsed if f.source_row_ref == "1_101_1009_15_2")
    assert co2.uom == "tonnes"
    assert co2.factor_2026 == pytest.approx(3149.67)


def test_factor_rows_normalise_to_kg_basis():
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    rows = factor_set.desnz_rows(parsed)
    assert len(rows) == 1
    row = rows[0]
    assert row.basis == "FUEL"
    assert row.ttw_co2_kg_per_unit == pytest.approx(3.14967)
    assert row.source_row_ref == "1_101_1009_15_2"
    assert row.is_disaggregation_verified is True
    assert row.wtt_co2e_kg_per_unit == pytest.approx(0.66179468)
    assert row.wtt_source_row_ref == "11_101_1009_15_1"
    assert row.gwp_basis is None
    freight = factor_set.defra_freight_rows(parsed)
    assert {r.source_row_ref for r in freight} == {
        "27_317_3153_14_1",
        "27_317_3155_14_1",
    }
    assert all(
        r.ttw_co2_kg_per_unit is None
        and r.rfi_co2_basis == "UNAVAILABLE"
        and not r.is_disaggregation_verified
        and r.rf_co2_multiplier is None
        for r in freight
    )
    assert freight[0].ttw_co2e_kg_per_unit == pytest.approx(2.71931)
    with pytest.raises(ValueError, match="verification"):
        factor_set.desnz_rows(parsed[1:])


def test_factor_set_loads_into_dimension(db):
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    assert load.load_factor_set(db, parsed) == 3
    assert db.execute(
        "SELECT source_row_ref,wtt_source_row_ref FROM dim_factor_set WHERE basis='FUEL'"
    ).fetchall() == [("1_101_1009_15_2", "11_101_1009_15_1")]
    assert db.execute(
        "SELECT count(*) FROM dim_factor_set WHERE basis='TKM' AND ttw_co2_kg_per_unit IS NULL AND rf_co2_multiplier IS NULL AND NOT is_disaggregation_verified"
    ).fetchone() == (2,)


@pytest.mark.skipif(
    not (REFERENCE / "desnz-2026-flat.xlsx").exists(),
    reason="optional official DESNZ workbook",
)
def test_official_layout_no_rf_only(db):
    source = REFERENCE / "desnz-2026-flat.xlsx"
    assert (
        factors.reference_for(source)["sha256"]
        == "a9a455ab396dae226d510c7be6233748416d490c41a5d20f3dc7a0c45feecd5e"
    )
    parsed = factors.parse(source)
    assert len(parsed) == 7035
    assert load.load_factor_set(db, parsed) == 9
    cells = {f.source_row_ref: f for f in parsed}
    pairs = db.execute(
        "SELECT source_row_ref, wtt_source_row_ref, ttw_co2e_kg_per_unit, wtt_co2e_kg_per_unit FROM dim_factor_set WHERE basis='TKM'"
    ).fetchall()
    assert len(pairs) == 4
    for direct, upstream, total, wtt in pairs:
        assert cells[direct].column_text == cells[upstream].column_text == "Without RF"
        assert cells[direct].ghg_unit == cells[upstream].ghg_unit == "kg CO2e"
        assert cells[direct].level3 == cells[upstream].level3
        assert (total, wtt) == (cells[direct].factor_2026, cells[upstream].factor_2026)
    ppairs = db.execute(
        "SELECT source_row_ref, wtt_source_row_ref, ttw_co2e_kg_per_unit, wtt_co2e_kg_per_unit FROM dim_factor_set WHERE basis='PKM'"
    ).fetchall()
    assert len(ppairs) == 4
    for direct, upstream, total, wtt in ppairs:
        for ref in (direct, upstream):
            c = cells[ref]
            assert (c.column_text, c.uom, c.ghg_unit, c.level4) == (
                "Without RF",
                "passenger.km",
                "kg CO2e",
                "Average passenger",
            )
        assert cells[direct].level3 == cells[upstream].level3
        assert (total, wtt) == (cells[direct].factor_2026, cells[upstream].factor_2026)
    assert db.execute(
        "SELECT count(*) FROM dim_factor_set WHERE is_disaggregation_verified AND rfi_co2_basis='SOURCE_EXACT' AND basis='FUEL'"
    ).fetchone() == (1,)


def test_passenger_rows_reject_ambiguous_band():
    def cell(ref, level1, level2, value):
        return factors.Factor(ref, 1, "Scope 3", level1, level2, "Domestic, to/from UK",
                              "Average passenger", "Without RF", "passenger.km", "kg CO2e", value)

    a = cell("a", "Business travel- air", "Flights", 1.0)
    rows = factor_set.defra_passenger_rows([a, cell("b", "WTT- business travel- air", "WTT- flights", 0.5)])
    assert [(r.basis, r.source_row_ref, r.wtt_co2e_kg_per_unit) for r in rows] == [("PKM", "a", 0.5)]
    with pytest.raises(ValueError, match="ambiguous"):
        factor_set.defra_passenger_rows([a, a])


# --- GLEC isolation -------------------------------------------------------


@pytest.fixture
def glec_source(tmp_path, monkeypatch):
    """A synthetic stand-in for the pinned PDF. The real file is never read."""
    path = tmp_path / "synthetic.pdf"
    path.write_bytes(b"synthetic glec stand-in")
    import hashlib

    monkeypatch.setattr(
        glec, "GLEC_PDF_SHA256", hashlib.sha256(path.read_bytes()).hexdigest()
    )
    return path


def test_glec_rows_are_always_unverified(glec_source):
    reviewed = [
        {
            "source_row_ref": "GLEC-v3.3-tableX-row1",
            "basis": "FUEL",
            "ttw_co2_kg_per_unit": 3.1,
            "rfi_co2_basis": "SOURCE_EXACT",
        }
    ]
    rows = glec.rows_from_review(reviewed, source=glec_source)
    assert rows[0].is_disaggregation_verified is False
    assert rows[0].standard_id == glec.GLEC_STANDARD_ID
    assert rows[0].source_doc_id == f"GLEC_Framework_v3.3@sha256:{glec.GLEC_PDF_SHA256}"


def test_glec_empty_without_review(glec_source):
    assert glec.rows_from_review([], source=glec_source) == []


def test_glec_rejects_incomplete_row(glec_source):
    with pytest.raises(ValueError, match="source_row_ref and basis"):
        glec.rows_from_review([{"basis": "FUEL"}], source=glec_source)


def test_glec_source_mismatch_and_missing(glec_source, tmp_path):
    glec_source.write_bytes(b"changed")
    row = [{"source_row_ref": "x", "basis": "FUEL"}]
    with pytest.raises(ValueError, match="pinned SHA-256"):
        glec.rows_from_review(row, source=glec_source)
    with pytest.raises(FileNotFoundError):
        glec.verify_glec_source(tmp_path / "absent.pdf")


def test_glec_pinned_digests_are_well_formed():
    for digest in (glec.GLEC_PDF_SHA256, glec.GLEC_CROSSWALK_SHA256):
        assert len(digest) == 64 and int(digest, 16) >= 0


# --- Shared fixture -------------------------------------------------------


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 2}) as con:
        apply_schema(con)
        con.execute("SET schema='silver_star'")
        yield con


def test_airport_keys_survive_new_sort_order_and_refresh(db, tmp_path):
    from datetime import date

    source = FIXTURES / "airports_excerpt.csv"
    lines = source.read_bytes().splitlines(keepends=True)
    subset = tmp_path / "subset.csv"
    subset.write_bytes(
        lines[0] + b"".join(reversed(lines[2:])).replace(b",83,EU,GB", b",80,EU,GB")
    )
    load.load_airports(db, subset)
    old = dict(db.execute("SELECT icao_code,airport_sk FROM dim_airport").fetchall())
    assert "CYYZ" not in old
    assert db.execute(
        "SELECT elev_ft FROM dim_airport WHERE icao_code='EGLL'"
    ).fetchone() == (80,)
    load.load_airports(db, source, downloaded_on=date(2026, 12, 22))
    new = dict(db.execute("SELECT icao_code,airport_sk FROM dim_airport").fetchall())
    assert new["CYYZ"] > max(old.values())
    assert old.items() <= new.items()
    assert db.execute("""
        SELECT elev_ft,sha256,downloaded_on FROM dim_airport a
        JOIN airport_source s ON a.source_sha256=s.sha256 WHERE icao_code='EGLL'
    """).fetchone() == (
        83,
        airports.reference_for(source)["sha256"],
        date(2026, 12, 22),
    )


@pytest.mark.skipif(
    not (REFERENCE / "airports.csv").exists(), reason="optional OurAirports download"
)
def test_full_airports_provenance(db):
    from datetime import date

    source = REFERENCE / "airports.csv"
    assert load.load_airports(db, source) == 10794
    assert db.execute(
        "SELECT sha256,downloaded_on,byte_size FROM airport_source"
    ).fetchone() == (load.OURAIRPORTS_SHA256, date(2026, 12, 22), source.stat().st_size)


def test_stale_factor_set_cannot_silently_survive(db):
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    assert load.load_factor_set(db, parsed) == 3
    assert load.load_factor_set(db, parsed) == 3
    db.execute(
        "UPDATE dim_factor_set SET is_disaggregation_verified=TRUE WHERE basis='TKM'"
    )
    with pytest.raises(ValueError, match="factor key conflict"):
        load.load_factor_set(db, parsed)


def test_airport_refresh_keeps_referenced_geometry_and_exposes_new_snapshot(
    db, tmp_path
):
    original = FIXTURES / "airports_excerpt.csv"
    load.load_airports(db, original)
    db.execute("""
        INSERT INTO fact_flight_leg (leg_key,leg_build_run_id,dep_date_sk,dep_ts_utc,
            origin_airport_sk,flight_purpose,is_commercial,is_surface)
        SELECT uuid(),uuid(),20000101,TIMESTAMPTZ '2000-01-01 01:00+00',airport_sk,
               'SCHEDULED_PAX_BELLY',TRUE,FALSE FROM dim_airport WHERE icao_code='EGLL'
    """)
    updated = tmp_path / "updated.csv"
    updated.write_bytes(original.read_bytes().replace(b"51.470748,", b"51.47,"))
    for _ in range(2):
        load.load_airports(db, updated)
    assert db.execute(
        """
        SELECT d.latitude_deg,s.latitude_deg FROM fact_flight_leg l
        JOIN dim_airport d ON d.airport_sk=l.origin_airport_sk
        JOIN airport_snapshot s USING(airport_sk)
        WHERE s.source_sha256=? AND d.icao_code=s.icao_code
    """,
        [airports.reference_for(updated)["sha256"]],
    ).fetchall() == [(51.470748, 51.47)]


def test_body_classes_cover_the_allowlist_and_known_types():
    from airlanelog.reference import body_class

    classes, ref = body_class.load_body_classes()
    assert len(classes) == 97 and len(ref["sha256"]) == 64
    assert {c for c, k in classes.items() if k == "WIDEBODY"} >= {"A333", "B77W", "B789", "MD11", "B744"}
    assert [classes[c] for c in ("A320", "B738", "BCS3", "B752")] == ["NARROWBODY"] * 4
    assert [classes[c] for c in ("AT72", "E190", "CRJ9", "DH8D")] == ["REGIONAL"] * 4
    assert set(classes.values()) <= set(body_class.CLASSES)


def test_body_class_reaches_the_dimension(db):
    load.load_aircraft_types(db)
    assert db.execute(
        "SELECT count(*) FILTER (WHERE body_class IS NULL), count(DISTINCT body_class) FROM dim_aircraft_type"
    ).fetchone() == (0, 3)
