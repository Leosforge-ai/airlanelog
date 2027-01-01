import json
import re
import tomllib

import duckdb
import pytest
from test_pipeline import DAY, archives, run  # noqa: F401 - archives is a fixture

from airlanelog.reference import iso14083
from airlanelog.reference import load as load_mod

SEED = iso14083._seed_bytes().decode()


def row_for(text):
    row, ref = iso14083.load_row(text.encode())
    return row, ref


def test_the_seed_carries_a_complete_record_and_sets_the_flag():
    row, ref = row_for(SEED)
    assert row.is_disaggregation_verified and ref["verification"] == "VERIFIED" and ref["problems"] == []
    record = iso14083.verification_record()
    assert record["status"] == "VERIFIED" and record["verified_on"] == "2026-12-23" and "Hollnagel" in record["verified_by"]
    assert [c["name"] for c in record["constants"]] == list(iso14083.CONSTANTS)
    for c in record["constants"]:
        assert c["method"] and c["unit"] and c["sources"]
        assert all(s["document"] and s["edition"] and s["locator"] for s in c["sources"])
    lhv = next(c for c in record["constants"] if c["name"] == "lhv_mj_per_kg")
    assert "printed page 87" in lhv["sources"][0]["locator"] and "ISO 14083:2023 itself was not read" in lhv["caveat"]
    assert len(record["seed_sha256"]) == 64


def cut(pattern, text=SEED, count=1):
    out, n = re.subn(pattern, "", text, count=count, flags=re.DOTALL | re.MULTILINE)
    assert n, pattern
    return out


@pytest.mark.parametrize(
    ("label", "text", "problem"),
    [
        ("no record at all", re.split(r"\n# Verification record", SEED)[0], "no verified_by"),
        ("no verifier", cut(r'^verified_by = .*\n'), "no verified_by"),
        ("no date", cut(r'^verified_on = .*\n'), "no valid verified_on date"),
        ("a bad date", SEED.replace('verified_on = "2026-12-23"', 'verified_on = "yesterday"'), "no valid verified_on date"),
        ("a constant without an entry", cut(r'\[\[verification\.constant\]\]\nname = "wtw_g_co2e_per_mj".*', SEED), "wtw_g_co2e_per_mj: 0 verification entries"),
        ("a source without a page", cut(r'^locator = "page 1, step 2.*\n'), "ttw_co2_kg_per_kg: source 1 has no locator"),
        ("a source without an edition", cut(r'^edition = "7th edition, November 2025"\n'), "wtw_g_co2e_per_mj: source 1 has no edition"),
        ("a constant without sources", cut(r'\[\[verification\.constant\.source\]\]\ndocument = "Smart Freight.*?locator = [^\n]*\n'), "lhv_mj_per_kg: no source"),
        ("no method", cut(r'^method = "Visual check.*\n'), "lhv_mj_per_kg: no method"),
        ("a constant changed after the check", SEED.replace("lhv_mj_per_kg = 43.1", "lhv_mj_per_kg = 43.0", 1), "lhv_mj_per_kg: the verified value differs"),
    ],
)
def test_a_missing_or_partial_record_leaves_the_set_unverified(label, text, problem):
    tomllib.loads(text)  # the variant is still valid TOML
    row, ref = row_for(text)
    assert not row.is_disaggregation_verified, label
    assert ref["verification"] == "UNVERIFIED" and any(problem in p for p in ref["problems"]), (label, ref["problems"])
    record = iso14083.verification_record(text.encode())
    assert record["status"] == "UNVERIFIED" and record["problems"]


def test_the_loaded_row_carries_the_flag_into_the_factor_table():
    with duckdb.connect() as db:
        from airlanelog.qa import apply_schema

        apply_schema(db)
        sk = load_mod.load_iso_factor(db)
        assert db.execute("SELECT is_disaggregation_verified, rfi_co2_basis FROM silver_star.dim_factor_set WHERE factor_sk=?", [sk]).fetchone() == (True, "UNAVAILABLE")


def priors_only(monkeypatch):
    """Reviewed loads for the test aircraft, and nothing else: the factor set keeps the flag the seed gives it."""
    real = load_mod.load_aircraft_types

    def wrapped(db):
        n = real(db)
        db.execute("INSERT INTO silver_star.dim_allocation_load_prior VALUES ('A320', 0.8, 0, NULL, 'SYNTHETIC-PRIOR', FALSE) ON CONFLICT DO NOTHING")
        db.execute("UPDATE silver_star.dim_aircraft_type SET seat_prior=180 WHERE doc8643_typecode='A320'")  # synthetic: the registry ships no seat prior
        return n

    monkeypatch.setattr("airlanelog.pipeline.load.load_aircraft_types", wrapped)


def gold_rows(lake, run_id):
    with duckdb.connect() as db:
        return db.execute("SELECT count(*) FROM read_parquet(?)", [str(lake / f"gold/mart_leg_emissions_current/dep_date=2026-12-18/run-{run_id}.parquet")]).fetchone()[0]


def test_a_verified_set_fills_gold_and_publishes_the_record(tmp_path, archives, monkeypatch):  # noqa: F811
    priors_only(monkeypatch)
    lake = tmp_path / "lake"
    assert run(tmp_path, archives)["status"] == "AWAITING_APPROVAL"
    published = run(tmp_path, archives, approval_ref="TICKET-1")
    assert published["status"] == "PUBLISHED"
    run_id = published["run_id"]
    assert gold_rows(lake, run_id) == 2  # the two legs of the synthetic day
    disclosure = json.loads((lake / f"gold/mart_leg_emissions_current/dep_date=2026-12-18/run-{run_id}.disclosure.json").read_text())
    assert disclosure["factor_verification"]["status"] == "VERIFIED" and disclosure["factor_verification"]["constants"]
    bundle = json.loads((lake / "audit" / run_id / "audit_bundle.json").read_text())
    assert bundle["inputs"]["factor_verification"]["status"] == "VERIFIED"
    assert bundle["inputs"]["factor_verification"]["seed_sha256"] == bundle["inputs"]["seed_digests"]["iso14083_corsia.toml"]
    static = json.loads((lake / f"static/dt=2026-12-18/run-{run_id}/summary.json").read_text())
    assert static["disclosure"]["factor_verification"]["verified_by"]


def test_a_partial_record_publishes_an_empty_gold_and_says_why(tmp_path, archives, monkeypatch):  # noqa: F811
    priors_only(monkeypatch)
    partial = cut(r'^locator = "page 1, step 2.*\n').encode()
    monkeypatch.setattr(iso14083, "_seed_bytes", lambda: partial)
    lake = tmp_path / "lake"
    assert run(tmp_path, archives)["status"] == "AWAITING_APPROVAL"
    published = run(tmp_path, archives, approval_ref="TICKET-1")
    run_id = published["run_id"]
    assert gold_rows(lake, run_id) == 0  # no verified primary factor, nothing in Gold
    disclosure = json.loads((lake / f"gold/mart_leg_emissions_current/dep_date=2026-12-18/run-{run_id}.disclosure.json").read_text())
    assert disclosure["factor_verification"]["status"] == "UNVERIFIED"
    assert any("no locator" in p for p in disclosure["factor_verification"]["problems"])
    bundle = json.loads((lake / "audit" / run_id / "audit_bundle.json").read_text())
    assert bundle["inputs"]["factor_verification"]["status"] == "UNVERIFIED"
