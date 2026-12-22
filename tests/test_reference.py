"""Reference-data loader tests. Small committed excerpts only.

Fixtures under ``tests/fixtures/`` are tiny public-domain/ODbL excerpts
(OurAirports, OpenFlights) or a hand-made DESNZ flat-file excerpt. No
personal, protected or per-airframe data is used anywhere here.
"""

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
    assert db.execute("SELECT count(*) FROM silver_star.dim_airport").fetchone() == (13,)


# --- Curated type list and OpenAP coverage -------------------------------


def test_type_list_has_provenance_and_covers_openap():
    from airlanelog.reference import OPENAP_TYPES, load_types

    codes, rows, ref = load_types()
    assert len(codes) == len(rows) == 149
    assert {"A320", "B738", "A359", "B77W", "MD11"} <= set(codes)
    for row in rows:
        assert row["code"] and row["name"] and row["role"] and row["source"]
    # Every OpenAP 2.6.2 supported type is present.
    assert OPENAP_TYPES <= set(codes)
    assert len(ref["sha256"]) == 64


def test_openap_types_match_installed_openap_data():
    """Assert the allowlist covers the installed OpenAP model files.

    The data directory is located via ``sysconfig`` so the test never
    imports the OpenAP package (only the future fuel module may).
    """
    import sysconfig

    from airlanelog.reference import OPENAP_TYPES

    data = Path(sysconfig.get_paths()["purelib"]) / "openap" / "data" / "aircraft"
    models = {p.name[:-4].upper() for p in data.glob("*.yml")}
    assert models
    assert models <= OPENAP_TYPES


# --- Airline designators -------------------------------------------------


def test_airlines_fixture_filters_active_with_icao_code():
    rows = airlines.load_openflights((FIXTURES / "airlines_excerpt.dat").read_bytes())
    codes = {d.code for d in rows}
    assert {"BAW", "DLH", "AFR", "UAL", "GEC", "SQC"} <= codes
    # Inactive airline and non-ICAO designator are excluded.
    assert "TNT" not in codes
    assert all(len(d.code) == 3 for d in rows)


def test_curated_cargo_list_is_reviewed():
    curated = airlines.load_curated()
    codes = {d.code for d in curated}
    assert {"FDX", "UPS", "GTI", "CLX"} <= codes
    for d in curated:
        assert d.name and d.source


def test_merged_allowlist_matches_committed_file():
    merged = airlines.merge(
        airlines.load_openflights((FIXTURES / "airlines_excerpt.dat").read_bytes()),
        airlines.load_curated(),
    )
    codes, ref = airlines.load_allowlist()
    assert ref["version"] == "m3-1"
    # The committed allowlist is a superset of any small excerpt merge.
    assert {d.code for d in merged} <= set(codes)
    assert len(codes) == 1049


def test_allowlist_is_replaceable_without_code_change(tmp_path):
    dest = tmp_path / "airlines.dat"
    dest.write_bytes((FIXTURES / "airlines_excerpt.dat").read_bytes())
    result = airlines.build_openflights_list(dest)
    assert result["version"] == airlines.SEED_VERSION
    assert len(result["sha256"]) == 64
    # The rebuilt blob parses and contains curated cargo rows too.
    import tomllib

    data = tomllib.loads(result["blob"].decode())
    assert "GEC" in data["codes"]
    assert "FDX" in data["codes"]


# --- Aircraft type registry ----------------------------------------------


def test_registry_covers_all_types_and_flags_unverified():
    entries, ref = aircraft.load_registry()
    aircraft.validate_coverage()
    assert ref["version"] == "m3-1"
    assert entries["A20N"].seats == 194
    assert entries["A20N"].seat_verified is True
    # A type with no public prior stays NULL and flagged.
    unverified = [e for e in entries.values() if e.seats is None]
    assert unverified, "expected some types without a seat prior"
    for e in unverified:
        assert e.seat_verified is False


def test_registry_loads_type_level_rows_only(db):
    count = load.registry_to_scd2(db)
    assert count == 149
    row = db.execute(
        "SELECT icao24, registration FROM silver_star.dim_aircraft_scd2 "
        "WHERE openap_typecode = 'A20N'"
    ).fetchone()
    assert row == (None, None)
    assert db.execute(
        "SELECT count(*) FROM silver_star.dim_aircraft_scd2 WHERE aircraft_sk <> -1"
    ).fetchone() == (0,)


# --- DESNZ / DEFRA factors ------------------------------------------------


def test_factor_parser_keeps_source_row_ref_verbatim():
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    refs = {f.source_row_ref for f in parsed}
    assert "1_101_1009_15_2" in refs
    assert "27_317_3152_14_1" in refs
    co2 = next(f for f in parsed if f.source_row_ref == "1_101_1009_15_2")
    assert co2.uom == "tonnes"
    assert co2.factor_2026 == pytest.approx(3149.67)


def test_aviation_and_freight_selection():
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    selected = factors.aviation_factors(parsed)
    level2 = {f.level2 for f in selected}
    assert "Liquid fuels" in level2
    assert "Freight flights" in level2


def test_factor_rows_normalise_to_kg_basis():
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    rows = factor_set.desnz_rows(parsed)
    assert len(rows) == 1
    row = rows[0]
    assert row.basis == "FUEL"
    assert row.ttw_co2_kg_per_unit == pytest.approx(3.14967)
    assert row.source_row_ref == "1_101_1009_15_2"
    assert row.is_disaggregation_verified is True
    # WTT row stays a separate row with no combustion CO2.
    wtt = factor_set.desnz_wtt_rows(parsed)
    assert len(wtt) == 1
    assert wtt[0].wtt_co2e_kg_per_unit == pytest.approx(0.66179468)
    assert wtt[0].ttw_co2_kg_per_unit is None
    # Freight TKM rows keep the published band and value.
    freight = factor_set.defra_freight_rows(parsed)
    assert {r.distance_band for r in freight} == {
        "Domestic, to/from UK",
        "Short-haul, to/from UK",
    }


def test_factor_set_loads_into_dimension(db):
    parsed = factors.parse(FIXTURES / "desnz_flat_excerpt.xlsx")
    count = load.load_factor_set(db, parsed)
    assert count == len(factor_set.desnz_rows(parsed)) + len(
        factor_set.desnz_wtt_rows(parsed)
    ) + len(factor_set.defra_freight_rows(parsed))
    assert db.execute(
        "SELECT source_row_ref FROM silver_star.dim_factor_set "
        "WHERE basis='FUEL' AND ttw_co2_kg_per_unit IS NOT NULL"
    ).fetchone() == ("1_101_1009_15_2",)


# --- GLEC isolation -------------------------------------------------------


def test_glec_rows_are_always_unverified():
    reviewed = [
        {
            "source_row_ref": "GLEC-v3.3-tableX-row1",
            "basis": "FUEL",
            "ttw_co2_kg_per_unit": 3.1,
            "rfi_co2_basis": "SOURCE_EXACT",
        }
    ]
    rows = glec.rows_from_review(reviewed)
    assert rows[0].is_disaggregation_verified is False
    assert rows[0].standard_id == glec.GLEC_STANDARD_ID


def test_glec_empty_without_review():
    assert glec.rows_from_review([]) == []


def test_glec_rejects_incomplete_row():
    with pytest.raises(ValueError, match="source_row_ref and basis"):
        glec.rows_from_review([{"basis": "FUEL"}])


# --- Shared fixture -------------------------------------------------------


@pytest.fixture
def db():
    with duckdb.connect(config={"threads": 2}) as con:
        apply_schema(con)
        con.execute("SET schema='silver_star'")
        yield con
