"""Run one departure day end to end: ingest D-1, D, D+1, build, emissions, QA, publish.

Idempotent and resumable. Progress lives in ``work/<day>/state.json``. A finished step is
skipped on the next call, an interrupted build starts over in a fresh workspace, and a
published day returns its existing result unless ``restate`` asks for a new run, which
adds a run beside the old one and never overwrites it. Publishing needs a human
``approval_ref`` and a run that passed every blocking gate. A partial run is never published.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import duckdb

from . import codeversion, emissions, ingest, legs, loadpriors, publish, qa, retention
from .errors import SafeError
from .qa import BlockingQAError
from .reference import factors as factors_mod
from .reference import load
from .reference.factor_set import STANDARD_ID_DESNZ
from .reference.iso14083 import STANDARD_ID_ISO


def release_tag(day: date) -> str:
    return f"v{day:%Y.%m.%d}-planes-readsb-prod-0"


class DayState:
    """Small JSON progress record. Written atomically after every step."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text()) if path.exists() else {}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1, sort_keys=True) + "\n")
        tmp.rename(self.path)

    def done(self, step):
        return self.data.get("steps", {}).get(step, {}).get("status") == "done"

    def mark(self, step, **detail):
        self.data.setdefault("steps", {})[step] = {"status": "done", "at": datetime.now(UTC).isoformat(), **detail}
        self.save()


def _connect(path: Path):
    return duckdb.connect(str(path), config={"threads": 3, "memory_limit": "4GB", "temp_directory": str(path.parent / "spill")})


def _has_bronze(root: Path, day: date) -> bool:
    return (Path(root) / "bronze" / f"dt={day.isoformat()}" / "_manifest.json").exists()


def _verified(root: Path, day: date) -> bool:
    """A day's run built Silver and passed every blocking gate. Failed or unfinished runs may need their Bronze again."""
    path = Path(root) / "work" / day.isoformat() / "state.json"
    if not path.exists():
        return False
    return json.loads(path.read_text()).get("steps", {}).get("qa", {}).get("outcome") == "QA_PASSED"


def release_bronze(root: Path, around: date) -> list[str]:
    """Delete the filtered Bronze of every day near ``around`` whose readers are all verified.

    Bronze of day X is read by the runs of X-1, X and X+1. Once all three passed QA the day is deleted, because the
    adsb.lol archive is the raw record and ``manifests/ingest`` keeps its fingerprint. A day whose neighbours
    were never run stays until the retention period removes it. Returns the deleted days.
    """
    removed = []
    for offset in (-1, 0, 1):
        x = around + timedelta(days=offset)
        target = Path(root) / "bronze" / f"dt={x.isoformat()}"
        if target.is_dir() and not target.is_symlink() and all(_verified(root, x + timedelta(days=k)) for k in (-1, 0, 1)):
            shutil.rmtree(target)
            removed.append(x.isoformat())
    return removed


def run_day(
    day: date,
    root: Path,
    *,
    airports: Path,
    desnz: Path,
    routes: Path | None = None,
    local_parts: dict[date, tuple[Path, Path]] | None = None,
    approval_ref: str | None = None,
    restate: bool = False,
    partial: bool = False,
    allow_partial_archive: bool = False,
    load_priors: Path | None = None,
    shards: int = 32,
    references: dict | None = None,
    allow_code_mismatch: bool = False,
) -> dict:
    if partial and approval_ref:
        raise SafeError("a partial (single-day) run is diagnostic and cannot be published")
    root = Path(root)
    work = root / "work" / day.isoformat()
    state = DayState(work / "state.json")
    if restate and state.data.get("published"):
        # Keep the old attempt's record, start a new one. Published files stay untouched.
        old = state.data
        (work / f"state-{old['run_id']}.json").write_text(json.dumps(old, indent=1, sort_keys=True) + "\n")
        for f in work.glob("workspace.duckdb*"):
            f.unlink()
        state = DayState(work / "state.json")
        state.data = {"restated_from": old["run_id"]}
        state.save()
    elif state.data.get("published") and not restate:
        return {**state.data, "note": "already published; use restate to add a new run"}
    state.data.setdefault("day", day.isoformat())
    # A run without the layered load priors goes on (reviewed per-type priors may still supply loads) but says so, loudly:
    # here, in the result, in the pipeline manifest and in the audit bundle, so that a blocked gate 3 has an obvious reason.
    # The warning belongs to the step that loads the priors: a later call that only approves keeps what that step saw.
    if state.done("emissions"):
        state.data.setdefault("warnings", [])
    else:
        state.data["warnings"] = []
    if not state.done("emissions") and not (load_priors and Path(load_priors).is_file()):
        where = f"({load_priors})" if load_priors else "(none given)"
        state.data["warnings"].append(
            {
                "code": "NO_LOAD_PRIORS",
                "text": f"No load priors file {where}. Passenger load factors, seat counts and cargo are missing for every leg that has no reviewed per-type prior, "
                "so the allocation stays incomplete and gate 3 (MASS_BALANCE_ALLOC) will stop publication. Build the file with `airlanelog build-priors` and pass it with --load-priors.",
            }
        )
    for warning in state.data["warnings"]:
        print(f"WARNING {warning['code']}: {warning['text']}", file=sys.stderr)
    started = time.monotonic()
    if state.done("build") and not (work / "workspace.duckdb").exists():
        # The workspace was purged under the retention rules before the run finished. Redo from the build.
        for step in ("build", "emissions", "qa", "publish"):
            state.data["steps"].pop(step, None)
        state.save()
    bronze_days = [day - timedelta(days=1), day, day + timedelta(days=1)] if not partial else [day]
    if not state.done("build") and state.done("ingest") and not all(_has_bronze(root, d) for d in bronze_days):
        # The filtered Bronze of a neighbouring day was released after another run. Fetch it again from the archive.
        state.data["steps"].pop("ingest")
        state.save()

    # 1. ingest (streamed, never stored raw). The ingest itself is idempotent per day.
    if not state.done("ingest"):
        days = [day - timedelta(days=1), day, day + timedelta(days=1)] if not partial else [day]
        manifests = []
        for d in days:
            if local_parts and d in local_parts:
                m = ingest.ingest(d, list(local_parts[d]), root, "local")
            else:
                m = ingest.ingest_release(d, root, allow_partial=allow_partial_archive)
            manifests.append({
                "day": m["day"], "release_tag": m["release_tag"], "fallback": m.get("fallback"),
                "file_sha256": m["file_sha256"], "run_id": m["run_id"],
            })
        state.mark("ingest", days=manifests)

    # 2. build: Silver legs, route inference, fuel. A fresh workspace unless a finished one exists.
    db_path = work / "workspace.duckdb"
    if not state.done("build"):
        for f in work.glob("workspace.duckdb*"):
            f.unlink()
        with _connect(db_path) as db:
            qa.apply_schema(db)
            load.load_factor_set(db, factors_mod.parse(desnz))
            load.load_allocation_rules(db)
            load.load_aircraft_types(db)
            iso_sk = load.load_iso_factor(db)
            try:
                run = legs.build(db, root, day, airports, partial=partial, shards=shards, routes=routes)
                outcome = "STAGED"
            except BlockingQAError:
                run = db.execute("SELECT run_id FROM silver_star.dim_run_manifest").fetchone()[0]
                outcome = "QA_FAILED"
            # The cleaned positions now live in dated Silver partitions with their own 90-day
            # life. Drop them from the workspace and rewrite the file so no copy stays on disk.
            db.execute("DELETE FROM silver_stg.track_points_clean")
            db.execute("CHECKPOINT")
        retention.compact_database(db_path)
        state.data["run_id"] = str(run)
        state.data["iso_factor_sk"] = iso_sk
        with duckdb.connect(str(db_path), read_only=True) as db:
            commit, dirty = db.execute("SELECT git_commit_sha, code_dirty FROM silver_star.dim_run_manifest WHERE run_id=?", [run]).fetchone()
        state.data["code"] = {"commit": commit, "dirty": dirty}  # the revision the run was built from, kept in the pipeline manifest
        state.mark("build", run_id=str(run), outcome=outcome)
    run = UUID(state.data["run_id"])
    if state.data["steps"]["build"]["outcome"] == "QA_FAILED":
        return _finish(state, root, db_path, run, "QA_FAILED", started)

    with _connect(db_path) as db:
        # 3. emissions
        if not state.done("emissions"):
            if load_priors and Path(load_priors).is_file():
                loadpriors.load_parquet(db, load_priors)
                db.execute(
                    "UPDATE silver_star.dim_run_manifest SET load_priors_sha256=? WHERE run_id=?",
                    [loadpriors.sha256_file(load_priors), run],
                )
            (desnz_sk,) = db.execute(
                "SELECT factor_sk FROM silver_star.dim_factor_set WHERE standard_id=? AND basis='FUEL'", [STANDARD_ID_DESNZ]
            ).fetchone()
            (iso_sk,) = db.execute(
                "SELECT factor_sk FROM silver_star.dim_factor_set WHERE standard_id=?", [STANDARD_ID_ISO]
            ).fetchone()
            state.mark("emissions", rows=list(emissions.calculate(db, run, iso_sk, desnz_sk)))
        # 4. all 14 gates
        if not state.done("qa"):
            try:
                qa.run_qa(db, run)
            except BlockingQAError as error:
                state.mark("qa", outcome="QA_FAILED", blocked=str(error))
            else:
                state.mark("qa", outcome="QA_PASSED")
        outcome = state.data["steps"]["qa"]["outcome"]
        # 5. publish only what the gates open, and only with a human approval reference
        if outcome == "QA_PASSED" and approval_ref and not state.done("publish"):
            supersedes = state.data.get("restated_from") or publish.previous_release(root, day.isoformat(), str(run))
            accepted = codeversion.check_approval(state.data.get("code") or {}, codeversion.git_state(), allow=allow_code_mismatch)
            if accepted:
                state.data["code_override"] = accepted  # approved from another checkout on purpose, kept in the pipeline manifest
            publish.approve(db, run, approval_ref)
            exported = publish.export_gold(db, root, run)
            static = publish.build_static(db, root, run)
            override = state.data.get("code_override") or []
            publish.build_audit(db, root, run, exported, {"airports": airports, "desnz": desnz, **(references or {})}, code_override=override, warnings=state.data["warnings"])
            release = publish.write_release(db, root, run, exported, static, supersedes, code_override=override)
            state.data["published"] = True
            state.mark("publish", release=str(release.relative_to(root)))
            status = "PUBLISHED"
        elif outcome == "QA_PASSED":
            status = "AWAITING_APPROVAL" if not state.data.get("published") else "PUBLISHED"
        else:
            status = "QA_FAILED"
        if status == "QA_FAILED":
            publish.build_audit(db, root, run, {"day": day.isoformat(), "files": []}, {"airports": airports, "desnz": desnz, **(references or {})}, warnings=state.data["warnings"])
    if status in ("AWAITING_APPROVAL", "PUBLISHED"):
        state.data["bronze_released"] = release_bronze(root, day)
    return _finish(state, root, db_path, run, status, started)


def _finish(state: DayState, root: Path, db_path: Path, run: UUID, status: str, started: float) -> dict:
    state.data["status"] = status
    state.data["elapsed_s"] = round(time.monotonic() - started, 1)
    state.save()
    manifest = root / "runs" / str(run) / "pipeline_manifest.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps(state.data, indent=1, sort_keys=True) + "\n")
    gates = []
    if db_path.exists():
        with duckdb.connect(str(db_path), read_only=True) as db:
            gates = db.execute(
                "SELECT gate_id, check_name, severity, measured_value, passed FROM silver_star.fact_pipeline_qa WHERE calc_run_id=? ORDER BY 1",
                [run],
            ).fetchall()
    return {**state.data, "run_id": str(run), "gates": [list(g) for g in gates]}


def rebuild_day(day: date, root: Path, *, local_parts=None, approval_ref=None, **kwargs) -> dict:
    """Recalculate a published day from the inputs its audit bundle recorded.

    Positions are kept only a few days, so an old day is rebuilt from Bronze if it is still there
    and otherwise from a fresh download of the same adsb.lol release. The archive digest must
    match the original run. The result is a new run beside the old one (``restate``), and the
    reply lists what differs from the original: code revision, seed files, reference files and the load priors.
    A rebuild never runs without loads: ``load_priors`` must name an existing priors file.
    """
    root = Path(root)
    priors = kwargs.get("load_priors")
    if not priors or not Path(priors).is_file():
        raise SafeError(
            "a rebuild needs the load priors file (--load-priors, built by build-priors); without it every allocation would lack its loads"
        )
    records = sorted((root / "gold" / publish.RELEASES / f"dep_date={day.isoformat()}").glob("release-*.json"), key=lambda p: p.stat().st_mtime)
    if not records:
        raise SafeError("this day has no published run to rebuild, use run")
    original = json.loads(records[-1].read_text())["run_id"]
    bundle = json.loads((root / "audit" / original / "audit_bundle.json").read_text())
    manifests = {m["day"]: m for m in bundle["inputs"]["bronze_manifests"]}  # assets are parsed JSON
    for d, m in manifests.items():
        d = date.fromisoformat(d)
        if local_parts and d in local_parts:
            got = ingest.ingest(d, list(local_parts[d]), root, "local")
        elif m["release_tag"] == "local":
            raise SafeError("the original run read local archives, pass them again")
        else:
            assets = m.get("assets") or []
            urls = [a["url"] for a in assets] or ingest.release_parts(m["release_tag"])[1]
            got = ingest.ingest(d, urls, root, m["release_tag"], meta={"assets": assets, "fallback": m.get("fallback"), "tag_requested": m.get("tag_requested")})
        if got["file_sha256"] != m["file_sha256"]:
            raise SafeError(f"the archive for {d} differs from the original run, a rebuild would not be the same input")
    references = kwargs.get("references") or {}
    now_seeds = publish._seed_digests()
    differences = {
        "code": bundle["code"]["airlanelog"] != publish.__version__,
        "code_commit": bundle["code"].get("commit") != codeversion.git_state()["commit"],
        "seeds": sorted(k for k, v in now_seeds.items() if bundle["inputs"]["seed_digests"].get(k) != v),
        "reference_files": sorted(
            k
            for k, v in {"airports": kwargs["airports"], "desnz": kwargs["desnz"], **references}.items()
            if bundle["inputs"]["reference_files"].get(k) != publish.sha256_file(Path(v))
        ),
        "load_priors": bundle["inputs"].get("load_priors_sha256") != loadpriors.sha256_file(priors),
    }
    result = run_day(day, root, local_parts=local_parts, approval_ref=approval_ref, restate=True, **kwargs)
    return {**result, "rebuild": {"original_run": original, "differences": differences}}
