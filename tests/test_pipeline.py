"""End to end on synthetic archives: ingest, build, emissions, QA, publish, resume."""

import json
from datetime import timedelta
from pathlib import Path

import duckdb
import pytest
from test_ingest import DAY, pack, parts, trace

from airlanelog import cli, legs, pipeline
from airlanelog.reference import load

FIXTURES = Path(__file__).parent / "fixtures"
AIRPORTS = FIXTURES / "airports_excerpt.csv"
DESNZ = FIXTURES / "desnz_flat_excerpt.xlsx"


@pytest.fixture
def archives(tmp_path):
    """Two A320 legs EDDF to EGLL crossing midnight, split over D-1, D and D+1."""
    out = {}
    start = trace()["timestamp"] - 1799
    for offset in (-1, 0, 1):
        entries = []
        for i in range(2):
            rows = []
            for n in range(31):
                if (n >= 15) != bool(offset):
                    continue
                rows.append(
                    [n * 120, 50.026706 + (51.470748 - 50.026706) * n / 30,
                     8.55835 + (-0.459909 - 8.55835) * n / 30, 30000, 380, 270, 0, 0,
                     {"flight": "DLH123", "tas": 410}, "adsb_icao"]
                )
            entries.append(trace(icao=f"{i + 1:06x}", t="A320", timestamp=start, trace=rows))
        folder = tmp_path / f"parts{offset}"
        folder.mkdir()
        out[DAY + timedelta(days=offset)] = tuple(parts(folder, pack(entries)))
    return out


def _priors_file(tmp_path, seats=150.0):
    """A minimal layered priors file (one T-100-style seat cell for the A320), the format build-priors writes."""
    path = tmp_path / f"priors-{seats:g}.parquet"
    with duckdb.connect() as db:
        db.execute(
            f"""COPY (SELECT 1::BIGINT AS prior_sk, 'SEATS' AS measure, 'TYPE_ALL_CARRIERS' AS grain, NULL::VARCHAR AS operator_icao,
                       NULL::VARCHAR AS airport_a, NULL::VARCHAR AS airport_b, 'A320' AS doc8643_typecode, NULL::VARCHAR AS country_iso2,
                       NULL::VARCHAR AS body_class, NULL::VARCHAR AS distance_band, {seats}::DOUBLE AS value, 100.0::DOUBLE AS n_departures,
                       'SYNTHETIC' AS source_code, 'test' AS licence, DATE '2025-10-01' AS ref_period_start,
                       DATE '2026-09-30' AS ref_period_end, 'synthetic' AS source_sha256) TO '{path}' (FORMAT parquet)"""
        )
    return path


def run(tmp_path, archives, **kwargs):
    return pipeline.run_day(
        DAY, tmp_path / "lake", airports=AIRPORTS, desnz=DESNZ, local_parts=archives, shards=1, **kwargs
    )


def test_a_day_without_load_priors_stops_at_qa_failed(tmp_path, archives):
    result = run(tmp_path, archives)
    lake = tmp_path / "lake"
    assert result["status"] == "QA_FAILED"
    assert {g[1] for g in result["gates"] if not g[4] and g[2] == "BLOCKING"} == {"MASS_BALANCE_ALLOC"}
    assert not (lake / "gold").exists() and not (lake / "static").exists()
    run_id = result["run_id"]
    # the reason is obvious: a warning in the result, the pipeline manifest and the audit bundle
    assert [w["code"] for w in result["warnings"]] == ["NO_LOAD_PRIORS"] and "gate 3" in result["warnings"][0]["text"]
    bundle = json.loads((lake / "audit" / run_id / "audit_bundle.json").read_text())
    assert [w["code"] for w in bundle["warnings"]] == ["NO_LOAD_PRIORS"]
    assert [w["code"] for w in json.loads((lake / "runs" / run_id / "pipeline_manifest.json").read_text())["warnings"]] == ["NO_LOAD_PRIORS"]
    assert (lake / "audit" / run_id / "audit_bundle.json").exists()
    manifest = json.loads((lake / "runs" / run_id / "pipeline_manifest.json").read_text())
    assert set(manifest["steps"]) == {"ingest", "build", "emissions", "qa"}
    # Positions sit in dated Silver partitions, the workspace copy is gone.
    assert sorted(p.name for p in (lake / "silver/positions").iterdir())
    with duckdb.connect(str(lake / "work" / DAY.isoformat() / "workspace.duckdb"), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (0,)
    # An approval reference cannot publish a failed run.
    again = run(tmp_path, archives, approval_ref="TICKET-1")
    assert again["status"] == "QA_FAILED" and not (lake / "gold").exists()


def test_rerun_is_idempotent_and_does_no_work(tmp_path, archives, monkeypatch):
    first = run(tmp_path, archives)
    calls = []
    monkeypatch.setattr(legs, "build", lambda *a, **k: calls.append(a))
    second = run(tmp_path, archives)
    assert calls == [] and second["run_id"] == first["run_id"] and second["status"] == first["status"]


def test_interrupted_run_resumes_after_the_finished_step(tmp_path, archives, monkeypatch):
    real_build, builds = legs.build, []
    monkeypatch.setattr(legs, "build", lambda *a, **k: builds.append(1) or real_build(*a, **k))

    def boom(*args, **kwargs):
        raise RuntimeError("simulated crash")

    real_calc = pipeline.emissions.calculate
    monkeypatch.setattr(pipeline.emissions, "calculate", boom)
    with pytest.raises(RuntimeError, match="simulated"):
        run(tmp_path, archives)
    state = json.loads((tmp_path / "lake/work" / DAY.isoformat() / "state.json").read_text())
    assert set(state["steps"]) == {"ingest", "build"}
    monkeypatch.setattr(pipeline.emissions, "calculate", real_calc)
    result = run(tmp_path, archives)
    assert builds == [1] and result["status"] == "QA_FAILED" and result["run_id"] == state["run_id"]


def _verified_with_priors(monkeypatch):
    """Test-only stand-in for owner inputs: reviewed loads and a verified primary factor."""
    real = load.load_aircraft_types

    def wrapped(db):
        n = real(db)
        db.execute("INSERT INTO silver_star.dim_allocation_load_prior VALUES ('A320', 0.8, 0, NULL, 'SYNTHETIC-PRIOR', FALSE) ON CONFLICT DO NOTHING")
        db.execute("UPDATE silver_star.dim_factor_set SET is_disaggregation_verified=TRUE, rfi_co2_basis='SOURCE_EXACT' WHERE standard_id='ISO14083_CORSIA'")
        # The registry ships no seat prior (the FAA file has no seat column), so the test supplies a synthetic one.
        db.execute("UPDATE silver_star.dim_aircraft_type SET seat_prior=180 WHERE doc8643_typecode='A320'")
        return n

    monkeypatch.setattr(pipeline.load, "load_aircraft_types", wrapped)


def test_publish_needs_an_approval_reference_then_exports_everything(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    waiting = run(tmp_path, archives)
    assert waiting["status"] == "AWAITING_APPROVAL" and not (lake / "gold").exists()
    published = run(tmp_path, archives, approval_ref="TICKET-1")
    run_id = published["run_id"]
    assert published["status"] == "PUBLISHED" and run_id == waiting["run_id"]
    gold = lake / "gold/mart_leg_emissions_current/dep_date=2026-12-18"
    assert sorted(p.name for p in gold.iterdir()) == [f"run-{run_id}.disclosure.json", f"run-{run_id}.parquet"]
    with duckdb.connect() as db:
        assert db.execute("SELECT count(*) FROM read_parquet(?)", [str(gold / f"run-{run_id}.parquet")]).fetchone() == (2,)
    assert (lake / "static/dt=2026-12-18" / f"run-{run_id}" / "summary.json").exists()
    release = json.loads(next((lake / "gold/_releases/dep_date=2026-12-18").iterdir()).read_text())
    assert release["run_id"] == run_id and release["approval_ref"] == "TICKET-1" and release["supersedes_run_id"] is None
    bundle = json.loads((lake / "audit" / run_id / "audit_bundle.json").read_text())
    assert bundle["status"] == "APPROVED" and len(bundle["inputs"]["bronze_manifests"]) == 3
    assert {g["gate_id"] for g in bundle["gates"]} == set(range(1, 15)) and bundle["exports"]
    # Rerunning a published day returns the record and writes nothing new.
    before = sorted(str(p) for p in lake.rglob("*"))
    assert run(tmp_path, archives, approval_ref="TICKET-1")["status"] == "PUBLISHED"
    assert sorted(str(p) for p in lake.rglob("*")) == before


def test_restate_adds_a_second_run_beside_the_first(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    first = run(tmp_path, archives, approval_ref="TICKET-1", load_priors=priors)
    old_files = {str(p): p.read_bytes() for p in (lake / "gold").rglob("*.parquet")}
    second = run(tmp_path, archives, approval_ref="TICKET-2", restate=True)
    assert second["status"] == "PUBLISHED" and second["run_id"] != first["run_id"]
    assert all(p.read_bytes() == data for p, data in ((Path(k), v) for k, v in old_files.items()))
    releases = sorted((lake / "gold/_releases/dep_date=2026-12-18").iterdir())
    records = {json.loads(p.read_text())["run_id"]: json.loads(p.read_text()) for p in releases}
    assert records[second["run_id"]]["supersedes_run_id"] == first["run_id"]
    assert len(list((lake / "gold/mart_leg_emissions_current/dep_date=2026-12-18").glob("*.parquet"))) == 2


def test_command_line_runs_a_day_and_purges(tmp_path, archives, capsys):
    args = ["run", "--day", DAY.isoformat(), "--data-dir", str(tmp_path / "cli"), "--airports", str(AIRPORTS), "--desnz", str(DESNZ),
            "--load-priors", str(tmp_path / "no-priors.parquet")]
    for day, (aa, ab) in archives.items():
        args += ["--local-parts", day.isoformat(), str(aa), str(ab)]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "QA_FAILED"  # no priors file, so the loads stay missing
    assert cli.main(["purge", "--data-dir", str(tmp_path / "cli"), "--today", "2027-06-01"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] and len(dry["partitions"]) > 0
    assert (tmp_path / "cli/bronze").exists() and len(list((tmp_path / "cli/bronze").iterdir())) == 3
    assert cli.main(["purge", "--data-dir", str(tmp_path / "cli"), "--today", "2027-06-01", "--execute"]) == 0
    assert not list((tmp_path / "cli/bronze").iterdir())
    assert cli.main(["purge", "--data-dir", str(tmp_path / "cli"), "--silver-position-days", "91"]) == 1
    assert "between 1 and 90" in capsys.readouterr().err


def test_publishing_resumes_after_a_crash_between_approval_and_release(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    real = pipeline.publish.write_release

    def boom(*args, **kwargs):
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(pipeline.publish, "write_release", boom)
    with pytest.raises(RuntimeError, match="simulated"):
        run(tmp_path, archives, approval_ref="TICKET-1")
    assert not (tmp_path / "lake/gold/_releases").exists()
    monkeypatch.setattr(pipeline.publish, "write_release", real)
    result = run(tmp_path, archives, approval_ref="TICKET-1")
    assert result["status"] == "PUBLISHED" and list((tmp_path / "lake/gold/_releases").rglob("release-*.json"))


def test_a_partial_run_is_never_published(tmp_path, archives):
    with pytest.raises(ValueError, match="cannot be published"):
        run(tmp_path, {DAY: archives[DAY]}, approval_ref="TICKET-1", partial=True)
    assert not (tmp_path / "lake/gold").exists()


def test_a_run_awaiting_approval_keeps_no_positions_in_its_workspace(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    result = run(tmp_path, archives)
    assert result["status"] == "AWAITING_APPROVAL"
    workspace = tmp_path / "lake/work" / DAY.isoformat() / "workspace.duckdb"
    with duckdb.connect(str(workspace), read_only=True) as db:
        assert db.execute("SELECT count(*) FROM silver_stg.track_points_clean").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM silver_star.fact_flight_leg").fetchone()[0] == 2
    assert list((tmp_path / "lake/silver/positions").rglob("*.parquet"))  # the positions are in dated Parquet
    # Approval after the compaction still works on the rewritten workspace.
    assert run(tmp_path, archives, approval_ref="TICKET-1")["status"] == "PUBLISHED"


def kwargs(archives):
    return {"airports": AIRPORTS, "desnz": DESNZ, "shards": 1, "local_parts": archives}


def test_a_workspace_purged_before_approval_is_rebuilt_from_bronze(tmp_path, archives, monkeypatch):
    from datetime import date

    from airlanelog import retention

    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    assert run(tmp_path, archives)["status"] == "AWAITING_APPROVAL"
    # Eight days later the 7-day periods have removed the workspace, the positions and the filtered Bronze.
    purged = retention.purge(lake, DAY + timedelta(days=8), dry_run=False)
    assert {p["kind"] for p in purged["partitions"]} >= {"workspace_file", "silver_positions", "bronze"}
    assert not (lake / "work" / DAY.isoformat() / "workspace.duckdb").exists() and not list((lake / "bronze").iterdir())
    # The run starts again: it fetches the archive again, the original bytes must match, then it builds and publishes.
    again = run(tmp_path, archives, approval_ref="TICKET-1")
    assert again["status"] == "PUBLISHED" and len(list((lake / "bronze").iterdir())) == 3 and isinstance(DAY, date)


def test_rebuild_recalculates_an_old_day_from_the_recorded_inputs(tmp_path, archives, monkeypatch):
    from airlanelog import retention

    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    first = run(tmp_path, archives, approval_ref="TICKET-1", load_priors=priors)
    old_files = {str(p): p.read_bytes() for p in (lake / "gold").rglob("run-*.parquet")}
    # Everything the pipeline needs to recompute has expired: Bronze, positions and the workspace.
    retention.purge(lake, DAY + timedelta(days=60), dry_run=False)
    assert not list((lake / "bronze").iterdir()) and not (lake / "work" / DAY.isoformat() / "workspace.duckdb").exists()
    result = pipeline.rebuild_day(DAY, lake, approval_ref="TICKET-2", load_priors=priors, **kwargs(archives))
    assert result["status"] == "PUBLISHED" and result["run_id"] != first["run_id"]
    assert result["rebuild"] == {
        "original_run": first["run_id"],
        "differences": {"code": False, "code_commit": False, "seeds": [], "reference_files": [], "load_priors": False},
    }
    assert len(list((lake / "bronze").iterdir())) == 3
    assert all(Path(k).read_bytes() == v for k, v in old_files.items())
    releases = [json.loads(p.read_text()) for p in (lake / "gold/_releases/dep_date=2026-12-18").iterdir()]
    assert {r["run_id"]: r["supersedes_run_id"] for r in releases}[result["run_id"]] == first["run_id"]
    assert "airlanelog rebuild --day 2026-12-18" in json.loads((lake / "audit" / first["run_id"] / "audit_bundle.json").read_text())["how_to_rebuild"]


def test_rebuild_refuses_a_different_archive_or_an_unpublished_day(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    with pytest.raises(ValueError, match="no published run"):
        pipeline.rebuild_day(DAY, lake, load_priors=priors, **kwargs(archives))
    run(tmp_path, archives, approval_ref="TICKET-1", load_priors=priors)
    other = dict(archives)
    folder = tmp_path / "different"
    folder.mkdir()
    other[DAY] = tuple(parts(folder, pack([trace(icao="0000ff", t="A320")])))  # a valid but different archive
    import shutil

    shutil.rmtree(lake / "bronze" / f"dt={DAY.isoformat()}")
    with pytest.raises(ValueError, match="differs from the original run"):
        pipeline.rebuild_day(DAY, lake, load_priors=priors, **kwargs(other))


def test_the_rebuild_command_runs_from_the_command_line(tmp_path, archives, monkeypatch, capsys):
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    run(tmp_path, archives, approval_ref="TICKET-1", load_priors=priors)
    args = ["rebuild", "--day", DAY.isoformat(), "--data-dir", str(lake), "--airports", str(AIRPORTS), "--desnz", str(DESNZ), "--approval-ref", "TICKET-2",
            "--load-priors", str(priors)]
    for day, (aa, ab) in archives.items():
        args += ["--local-parts", day.isoformat(), str(aa), str(ab)]
    assert cli.main(args) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rebuild"]["differences"]["seeds"] == [] and out["rebuild"]["differences"]["load_priors"] is False
    with duckdb.connect(str(lake / "work" / DAY.isoformat() / "workspace.duckdb"), read_only=True) as db:
        from airlanelog.loadpriors import sha256_file

        assert db.execute("SELECT load_priors_sha256 FROM silver_star.dim_run_manifest").fetchone() == (sha256_file(priors),)


def test_a_rebuild_never_runs_without_loads(tmp_path, archives, monkeypatch, capsys):
    """A missing priors file stops the rebuild before anything is ingested, from Python and from the command line."""
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    priors = _priors_file(tmp_path)
    first = run(tmp_path, archives, approval_ref="TICKET-1", load_priors=priors)
    missing = tmp_path / "no-priors.parquet"
    with pytest.raises(ValueError, match="load priors"):
        pipeline.rebuild_day(DAY, lake, load_priors=missing, **kwargs(archives))
    with pytest.raises(ValueError, match="load priors"):
        pipeline.rebuild_day(DAY, lake, **kwargs(archives))
    args = ["rebuild", "--day", DAY.isoformat(), "--data-dir", str(lake), "--airports", str(AIRPORTS), "--desnz", str(DESNZ),
            "--load-priors", str(missing)]
    assert cli.main(args) == 1
    assert "load priors" in capsys.readouterr().err
    # Nothing new was built: the published run is still the only one.
    assert sorted(p.name for p in (lake / "runs").iterdir()) == [first["run_id"]]


def test_a_rebuild_reports_changed_load_priors(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    run(tmp_path, archives, approval_ref="TICKET-1", load_priors=_priors_file(tmp_path, seats=150.0))
    result = pipeline.rebuild_day(DAY, lake, load_priors=_priors_file(tmp_path, seats=160.0), **kwargs(archives))
    assert result["rebuild"]["differences"]["load_priors"] is True


def make_bronze_and_states(root, days, verified):
    for d in days:
        (root / "bronze" / f"dt={d}").mkdir(parents=True)
        (root / "bronze" / f"dt={d}" / "_manifest.json").write_text("{}")
    for d in verified:
        (root / "work" / str(d)).mkdir(parents=True, exist_ok=True)
        (root / "work" / str(d) / "state.json").write_text(json.dumps({"steps": {"qa": {"outcome": "QA_PASSED"}}}))


def test_bronze_is_released_only_when_all_three_readers_are_verified(tmp_path):
    from datetime import date

    root = tmp_path / "lake"
    d = [date(2026, 12, 14) + timedelta(days=i) for i in range(5)]
    make_bronze_and_states(root, d, verified=[d[0], d[1], d[2]])
    # Days 14, 15 and 16 are verified: only day 15 has all of 14, 15 and 16, so only its Bronze goes.
    assert pipeline.release_bronze(root, d[1]) == [d[1].isoformat()]
    assert sorted(p.name for p in (root / "bronze").iterdir()) == [f"dt={x}" for x in (d[0], d[2], d[3], d[4])]
    assert pipeline.release_bronze(root, d[1]) == []  # idempotent
    # A failed neighbour keeps its Bronze, since a retry needs it.
    (root / "work" / str(d[3])).mkdir(parents=True)
    (root / "work" / str(d[3]) / "state.json").write_text(json.dumps({"steps": {"qa": {"outcome": "QA_FAILED"}}}))
    (root / "work" / str(d[4])).mkdir(parents=True)
    (root / "work" / str(d[4]) / "state.json").write_text(json.dumps({"steps": {"qa": {"outcome": "QA_PASSED"}}}))
    assert pipeline.release_bronze(root, d[3]) == []
    assert d[2].isoformat() in " ".join(p.name for p in (root / "bronze").iterdir())


def test_a_single_verified_run_keeps_its_bronze_until_the_neighbour_runs_exist(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    result = run(tmp_path, archives)
    assert result["status"] == "AWAITING_APPROVAL" and result["bronze_released"] == []
    assert len(list((tmp_path / "lake/bronze").iterdir())) == 3
    assert len(list((tmp_path / "lake/manifests/ingest").iterdir())) == 3  # the fingerprints stay


def test_layered_load_priors_reach_the_allocation_manifest_audit_and_gold(tmp_path, archives, monkeypatch):
    import hashlib

    from airlanelog.qa import apply_schema

    real = load.load_aircraft_types

    def verified(db):
        n = real(db)
        db.execute("UPDATE silver_star.dim_factor_set SET is_disaggregation_verified=TRUE, rfi_co2_basis='SOURCE_EXACT' WHERE standard_id='ISO14083_CORSIA'")
        # The registry ships no seat prior (the FAA file has no seat column), so the test supplies a synthetic one.
        db.execute("UPDATE silver_star.dim_aircraft_type SET seat_prior=180 WHERE doc8643_typecode='A320'")
        return n

    monkeypatch.setattr(pipeline.load, "load_aircraft_types", verified)
    priors = tmp_path / "priors.parquet"
    with duckdb.connect() as con:
        apply_schema(con)
        rows = [
            (1, "PAX_LF", "CLASS_DISTANCE_DEFAULT", None, None, None, None, None, "NARROWBODY", "500-1500", 0.8, 5000),
            (2, "BELLY_KG", "CLASS_DISTANCE_DEFAULT", None, None, None, None, None, "NARROWBODY", "500-1500", 500.0, 5000),
            (3, "SEATS", "TYPE_ALL_CARRIERS", None, None, None, "A320", None, None, None, 150.0, 5000),
        ]
        for sk, measure, grain, op, a, b, typ, country, body, band, value, n in rows:
            con.execute(
                "INSERT INTO silver_star.dim_allocation_load_prior_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                [sk, measure, grain, op, a, b, typ, country, body, band, value, n, "TEST_SOURCE", "test licence", "2025-10-01", "2026-09-30", "b" * 64],
            )
        con.execute("COPY silver_star.dim_allocation_load_prior_v2 TO ? (FORMAT parquet)", [str(priors)])
    digest = hashlib.sha256(priors.read_bytes()).hexdigest()
    waiting = run(tmp_path, archives, load_priors=priors)
    assert waiting["status"] == "AWAITING_APPROVAL"
    published = run(tmp_path, archives, load_priors=priors, approval_ref="TICKET-1")
    assert published["status"] == "PUBLISHED"
    lake = tmp_path / "lake"
    bundle = json.loads((lake / "audit" / published["run_id"] / "audit_bundle.json").read_text())
    assert bundle["inputs"]["load_priors_sha256"] == digest
    assert {"BTS_T100", "Eurostat", "StatCan"} <= {a["id"] for a in bundle["attribution"]}
    with duckdb.connect() as db:
        gold = next((lake / "gold/mart_leg_flags_current/dep_date=2026-12-18").glob("*.parquet"))
        got = db.execute("SELECT load_grain, load_source, load_ref_period, seat_basis, fill_kinds FROM read_parquet(?)", [str(gold)]).fetchall()
    assert len(got) == 2
    for grain, source, period, seats, kinds in got:
        assert (grain, source, period) == ("CLASS_DISTANCE_DEFAULT", "TEST_SOURCE", "2025-10..2026-09")
        assert seats == "BTS_T100:TYPE_ALL_CARRIERS_NON_US" and "DEFAULT_LOAD" in kinds and "ASSUMED_SEATS" in kinds
    side = json.loads(next((lake / "gold/mart_leg_flags_current/dep_date=2026-12-18").glob("*.disclosure.json")).read_text())
    assert {k["code"]: k["legs"] for k in side["kinds"]}["DEFAULT_LOAD"] == 2


def test_a_run_without_a_priors_file_warns_at_the_start_and_with_one_it_does_not(tmp_path, archives, monkeypatch, capsys):
    _verified_with_priors(monkeypatch)
    missing = tmp_path / "no-priors.parquet"
    result = run(tmp_path, archives, load_priors=missing)
    err = capsys.readouterr().err
    assert "WARNING NO_LOAD_PRIORS" in err and "build-priors" in err and str(missing) in err
    assert result["warnings"][0]["code"] == "NO_LOAD_PRIORS"
    capsys.readouterr()
    clean = run(tmp_path / "other", archives, load_priors=_priors_file(tmp_path))
    assert clean["warnings"] == [] and "WARNING" not in capsys.readouterr().err


def test_the_load_priors_warning_belongs_to_the_run_that_loaded_them_not_to_the_approval(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    built = run(tmp_path, archives, load_priors=_priors_file(tmp_path))
    assert built["status"] == "AWAITING_APPROVAL" and built["warnings"] == []
    # approving from a place without the priors file says nothing about loads the run already had
    published = run(tmp_path, archives, approval_ref="TICKET-1", load_priors=tmp_path / "elsewhere.parquet")
    assert published["status"] == "PUBLISHED" and published["warnings"] == []
    bundle = json.loads((tmp_path / "lake" / "audit" / published["run_id"] / "audit_bundle.json").read_text())
    assert bundle["warnings"] == []
