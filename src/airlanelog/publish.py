"""Approval, local Gold export, static website files and the per-run audit bundle.

Everything written here is immutable: a file that exists is verified, never replaced. The
layout mirrors to Cloudflare R2 unchanged (same relative keys). Gold, static and audit
trees are separate from Bronze and Silver.
"""

from __future__ import annotations

import hashlib
import json
import platform
import tomllib
from datetime import UTC, date, datetime
from importlib.resources import files
from pathlib import Path
from uuid import UUID

import duckdb

from . import __version__, codeversion, disclosure, seedmethod
from .errors import SafeError
from .reference import iso14083

GOLD_VIEWS = (
    "v_agent_iata_current",
    "v_agent_icao_cmp",
    "mart_leg_emissions_current",
    "mart_route_intensity_monthly",
    "mart_iso14083_disclosure",
    "mart_defra_reconciliation",
    "mart_audit_lineage_export",
    "mart_leg_flags_current",
    "mart_emissions_by_operator_day",
    "mart_emissions_by_route_day",
    "mart_emissions_by_type_day",
    "mart_run_coverage",
    "mart_leg_route_current",
)
STATIC_ROUTE_LIMIT = 500
STATIC_LIMIT_BYTES = 5_000_000
RELEASES = "_releases"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _json(path: Path, data, *, compare: bool = True) -> str:
    """Write deterministic JSON atomically. An existing file is never replaced.

    With ``compare`` a different existing file is an error. Without it the existing file wins.
    """
    text = json.dumps(data, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    if path.exists():
        if compare and path.read_text() != text:
            raise FileExistsError(f"refusing to change published file {path}")
        return path.read_text()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text)
    tmp.rename(path)
    return text


def _status(db, run: UUID):
    row = db.execute(
        "SELECT run_status, leg_build_run_id FROM silver_star.dim_run_manifest WHERE run_id=?", [run]
    ).fetchone()
    if row is None:
        raise ValueError("unknown run")
    return row


def approve(db, run_id, approval_ref: str, approved_by: str = "H-01") -> None:
    """Approve a run that passed QA and make it the current release of its day.

    A human supplies ``approval_ref``. The previous release of the date, if any, is not
    touched: restatement adds a new run beside it.
    """
    run = UUID(str(run_id))
    if not approval_ref or not approval_ref.strip():
        raise SafeError("approval needs an approval_ref")
    status, build = _status(db, run)
    if status == "APPROVED":
        # Resume after a crash between approval and the release record: same reference, same pointer.
        row = db.execute("SELECT approval_ref FROM silver_star.run_approval WHERE calc_run_id=?", [run]).fetchone()
        (date_sk,) = db.execute(
            "SELECT DISTINCT dep_date_sk FROM silver_star.fact_flight_leg WHERE leg_build_run_id=?", [build]
        ).fetchone()
        pointer = db.execute("SELECT calc_run_id FROM silver_star.current_release WHERE dep_date_sk=?", [date_sk]).fetchone()
        if row == (approval_ref.strip(),) and pointer == (run,):
            return
        raise SafeError("this run is already approved under another reference or is no longer current")
    if status != "QA_PASSED":
        raise SafeError(f"only a QA_PASSED run can be approved, this one is {status}")
    (digest_ok,) = db.execute(
        "SELECT count(*) FROM control.qa_binding b JOIN control.run_digest d USING (calc_run_id, digest) WHERE calc_run_id=?",
        [run],
    ).fetchone()
    if not digest_ok:
        raise SafeError("run content changed after QA")
    (date_sk,) = db.execute(
        "SELECT DISTINCT dep_date_sk FROM silver_star.fact_flight_leg WHERE leg_build_run_id=?", [build]
    ).fetchone()
    db.begin()
    try:
        db.execute(
            "INSERT INTO silver_star.run_approval VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
            [run, approval_ref.strip(), approved_by, datetime.now(UTC)],
        )
        db.execute("UPDATE silver_star.dim_run_manifest SET run_status='APPROVED' WHERE run_id=?", [run])
        db.execute(
            """INSERT INTO silver_star.current_release VALUES (?, ?)
               ON CONFLICT (dep_date_sk) DO UPDATE SET calc_run_id = excluded.calc_run_id""",
            [date_sk, run],
        )
        db.commit()
    except Exception:
        db.rollback()
        raise


def _require_published(db, run: UUID) -> int:
    status, build = _status(db, run)
    (date_sk,) = db.execute(
        "SELECT DISTINCT dep_date_sk FROM silver_star.fact_flight_leg WHERE leg_build_run_id=?", [build]
    ).fetchone()
    pointer = db.execute("SELECT calc_run_id FROM silver_star.current_release WHERE dep_date_sk=?", [date_sk]).fetchone()
    if status != "APPROVED" or pointer != (run,):
        raise SafeError("only the approved current release of a day can be exported")
    return date_sk


def _day(date_sk: int) -> str:
    return date(date_sk // 10000, date_sk // 100 % 100, date_sk % 100).isoformat()


def export_gold(db, root: Path, run_id) -> dict:
    """Write each Gold mart as ZSTD Parquet under gold/<mart>/dep_date=D/run-<id>.parquet."""
    run = UUID(str(run_id))
    day = _day(_require_published(db, run))
    disclosure.assert_gold_flags(db)
    block = disclosure.block(db, run)
    files_out = []
    for view in GOLD_VIEWS:
        target = root / "gold" / view / f"dep_date={day}" / f"run-{run}.parquet"
        rows = db.execute(f"SELECT count(*) FROM gold.{view}").fetchone()[0]
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".tmp")
            db.execute(f"COPY (SELECT * FROM gold.{view}) TO ? (FORMAT parquet, COMPRESSION zstd)", [str(tmp)])
            tmp.rename(target)
        have = db.execute("SELECT count(*) FROM read_parquet(?)", [str(target)]).fetchone()[0]
        if have != rows:
            raise FileExistsError(f"{target} has {have} rows but Gold now has {rows}")
        side = target.with_suffix(".disclosure.json")
        _json(side, {"file": target.name, "rows": rows, **block})
        files_out.append(
            {"path": str(target.relative_to(root)), "rows": rows, "bytes": target.stat().st_size, "sha256": sha256_file(target),
             "disclosure": str(side.relative_to(root))}
        )
    return {"day": day, "run_id": str(run), "files": files_out}


def attribution(db, run: UUID) -> list[dict]:
    data = tomllib.loads(files("airlanelog").joinpath("seeds", "attribution.toml").read_text())
    route, glec, priors = db.execute(
        "SELECT route_table_sha256, glec_source_sha256, load_priors_sha256 FROM silver_star.dim_run_manifest WHERE run_id=?", [run]
    ).fetchone()
    used = {"route_table": route is not None, "glec": glec is not None, "load_priors": priors is not None, "fuel_models": True}
    return [
        {k: s[k] for k in ("id", "licence", "text")}
        for s in data["sources"]
        if s.get("always") or used.get(s.get("when"))
    ]


def build_static(db, root: Path, run_id) -> dict:
    """Pre-aggregated JSON for a static site, from Gold only, so only open regions appear."""
    run = UUID(str(run_id))
    day = _day(_require_published(db, run))
    disclosure.assert_gold_flags(db)
    out = root / "static" / f"dt={day}" / f"run-{run}"

    def rows(sql, params=()):
        cur = db.execute(sql, list(params))
        names = [d[0] for d in cur.description]
        return [
            {n: (round(v, 3) if isinstance(v, float) else float(v) if hasattr(v, "as_tuple") else str(v) if isinstance(v, (date, datetime, UUID)) else v)
             for n, v in zip(names, r, strict=True)}
            for r in cur.fetchall()
        ]

    flags = (
        "pct_fuel_exact, pct_fuel_synonym, pct_fuel_surrogate, pct_fuel_fallback, pct_load_assumed,"
        " pct_factor_unverified, pct_endpoint_inferred, wtw_full_leg_low_kg, wtw_full_leg_high_kg,"
        " pct_grade_a, pct_grade_b, pct_grade_c, pct_grade_d, " + ", ".join(f"pct_fill_{c.lower()}" for c in disclosure.CODES)
    )
    base = (
        "legs, legs_observed_segment_only, wtw_full_leg_kg, wtw_observed_segment_only_kg, " + flags
    )
    operators = rows(f"SELECT icao_airline_code, {base} FROM gold.mart_emissions_by_operator_day ORDER BY 1")
    types = rows(
        f"SELECT doc8643_typecode, body_class, {base}, intensity_g_per_tkm_modelled, intensity_g_per_pkm_modelled"
        " FROM gold.mart_emissions_by_type_day ORDER BY 1"
    )
    all_routes = rows(
        f"SELECT origin_icao, dest_icao, {base} FROM gold.mart_emissions_by_route_day"
        " ORDER BY coalesce(wtw_full_leg_kg, 0) + coalesce(wtw_observed_segment_only_kg, 0) DESC, 1, 2"
    )
    regions = rows(
        """SELECT region, legs, pct_observed, pct_with_inferred, pct_without_neither, gate_basis,
                  threshold_pct, passed AS open FROM silver_star.fact_region_gate WHERE calc_run_id=? ORDER BY region""",
        [run],
    )
    total = rows(
        """SELECT sum(legs) AS legs, sum(legs_observed_segment_only) AS legs_observed_segment_only,
                   sum(wtw_full_leg_kg) AS wtw_full_leg_kg,
                   sum(wtw_observed_segment_only_kg) AS wtw_observed_segment_only_kg
            FROM gold.mart_emissions_by_operator_day"""
    )[0]
    factor = rows(
        "SELECT DISTINCT factor_standard, factor_version, is_factor_verified FROM gold.mart_leg_flags_current"
    )
    summary = {
        "day": day,
        "run_id": str(run),
        "totals": total,
        "totals_note": "wtw_full_leg_kg counts legs with both airports observed. wtw_observed_segment_only_kg counts legs with an inferred or missing airport, so it understates those legs. Never add them as one figure.",
        "factors": factor,
        "regions": regions,
        "routes_listed": min(len(all_routes), STATIC_ROUTE_LIMIT),
        "routes_total": len(all_routes),
        "units": "kg CO2e, well to wake, without radiative forcing",
        "load_note": "Passenger and cargo loads are priors, never measured.",
        "attribution": attribution(db, run),
    }
    block = disclosure.block(db, run)
    summary["disclosure"] = block
    written = {
        "summary.json": summary,
        "operators.json": {"day": day, "disclosure": block, "rows": operators},
        "types.json": {"day": day, "disclosure": block, "rows": types},
        "routes.json": {"day": day, "disclosure": block, "limit": STATIC_ROUTE_LIMIT, "total": len(all_routes), "rows": all_routes[:STATIC_ROUTE_LIMIT]},
    }
    disclosure.verify_static(written)
    size = 0
    for name, data in written.items():
        size += len(_json(out / name, data).encode())
    if size > STATIC_LIMIT_BYTES:
        raise ValueError(f"static files are {size} bytes, above {STATIC_LIMIT_BYTES}")
    return {"dir": str(out.relative_to(root)), "bytes": size}


def _seed_digests() -> dict:
    out = {}
    for path in sorted(files("airlanelog").joinpath("seeds").iterdir()):
        if path.name.endswith(".toml"):
            out[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def build_audit(db, root: Path, run_id, exported: dict, reference_files: dict | None = None, code_override: list[str] | None = None, warnings: list[dict] | None = None) -> dict:
    """Write audit/<run>/audit_bundle.json, ATTRIBUTION.md and SHA256SUMS."""
    import polars

    run = UUID(str(run_id))
    status, build = _status(db, run)
    day = exported["day"]
    manifest = db.execute("SELECT * FROM silver_star.dim_run_manifest WHERE run_id=?", [run])
    cols = [d[0] for d in manifest.description]
    manifest_row = {k: (str(v) if v is not None else None) for k, v in zip(cols, manifest.fetchone(), strict=True)}

    def table(sql, params=()):
        cur = db.execute(sql, list(params))
        names = [d[0] for d in cur.description]
        return [{n: (str(v) if isinstance(v, (UUID, date, datetime)) else float(v) if hasattr(v, "as_tuple") else v) for n, v in zip(names, r, strict=True)} for r in cur.fetchall()]

    approval = table("SELECT approval_ref, approved_by, approved_at FROM silver_star.run_approval WHERE calc_run_id=?", [run])
    counts = {
        "fact_flight_leg": db.execute("SELECT count(*) FROM silver_star.fact_flight_leg WHERE leg_build_run_id=?", [build]).fetchone()[0],
    }
    for t in ("fact_leg_fuel_estimate", "fact_leg_emissions_allocation", "fact_leg_emissions_defra_cmp", "fact_leg_fallback_status"):
        counts[t] = db.execute(f"SELECT count(*) FROM silver_star.{t} WHERE calc_run_id=?", [run]).fetchone()[0]
    reference = {k: sha256_file(Path(v)) if Path(v).is_file() else None for k, v in (reference_files or {}).items()}
    bundle = {
        "bundle_version": 1,
        "run_id": str(run),
        "day": day,
        "status": status,
        "approval": approval,
        "run_manifest": manifest_row,
        "code": {"airlanelog": __version__, **codeversion.git_state(), "override": list(code_override or []), "python": platform.python_version(),
                 "duckdb": duckdb.__version__, "polars": polars.__version__},
        "inputs": {
            "bronze_manifests": table(
                "SELECT day, release_tag, file_sha256, byte_size, source_name, license_id, kept_aircraft, kept_points,"
                " coverage_hours_present, raw_stream_records_total, bronze_written_records, seeds::VARCHAR AS seeds,"
                " tag_requested, fallback, repository, assets::VARCHAR AS assets, archive_quality::VARCHAR AS archive_quality"
                " FROM bronze.ingestion_manifest ORDER BY day"
            ),
            "airport_snapshots": table("SELECT sha256, byte_size FROM silver_star.airport_source ORDER BY 1"),
            "route_table_sha256": manifest_row.get("route_table_sha256"),
            "glec_source_sha256": manifest_row.get("glec_source_sha256"),
            "load_priors_sha256": manifest_row.get("load_priors_sha256"),
            "factor_verification": iso14083.verification_record() if manifest_row.get("primary_factor_sk") == str(iso14083.ISO_FACTOR_SK) else None,
            "reference_files": reference,
            "seed_digests": _seed_digests(),
            # what the seeds mean (explanation texts and comments left out): this is what a route window compares (airlanelog.seedmethod)
            "seed_method_digests": seedmethod.current_method_digests(),
        },
        "gates": table("SELECT gate_id, check_name, severity, measured_value, comparison, threshold, passed FROM silver_star.fact_pipeline_qa WHERE calc_run_id=? ORDER BY gate_id", [run]),
        "region_gate": table(
            "SELECT region, legs, unknown_observed, unknown_with_inferred, pct_observed, pct_with_inferred, pct_without_neither,"
            " neither_inferred_legs, include_neither, threshold_pct, gate_basis, passed FROM silver_star.fact_region_gate WHERE calc_run_id=? ORDER BY region",
            [run],
        ),
        "warnings": list(warnings or []),
        "withheld": disclosure.withheld(db, run),
        "load_cell_rule": disclosure.load_cell_rule(db, run),
        "fuel_models": disclosure.fuel_models(db, run),
        "ocean_gap": disclosure.ocean_gap(db, run),
        "row_counts": counts,
        "exports": exported["files"],
        "attribution": attribution(db, run),
        "how_to_rebuild": (
            "airlanelog rebuild --day " + day + ": re-ingests the release tags and checks the file_sha256 values "
            "listed under inputs.bronze_manifests, then recalculates with the current code and reference files "
            "and reports which seeds, references, load priors and code revision differ from this run. Pass the load priors file "
            "with --load-priors (the rebuild refuses to run without it)."
        ),
    }
    for m in bundle["inputs"]["bronze_manifests"]:
        for key in ("assets", "archive_quality", "seeds"):
            if isinstance(m.get(key), str):
                m[key] = json.loads(m[key])
    out = root / "audit" / str(run)
    _json(out / "audit_bundle.json", bundle, compare=False)
    text = "# Attribution\n\n" + "\n".join(f"- **{a['id']}** ({a['licence']}): {a['text']}" for a in bundle["attribution"]) + "\n"
    attr = out / "ATTRIBUTION.md"
    if not attr.exists():
        attr.write_text(text)
    sums = "".join(f"{sha256_file(out / n)}  {n}\n" for n in ("audit_bundle.json", "ATTRIBUTION.md"))
    sf = out / "SHA256SUMS"
    if not sf.exists():
        sf.write_text(sums)
    return {"dir": str(out.relative_to(root))}


def write_release(db, root: Path, run_id, exported: dict, static: dict, supersedes: str | None, code_override: list[str] | None = None) -> Path:
    """Append-only release record per run; readers find the current run by the newest record."""
    run = UUID(str(run_id))
    (approval,) = db.execute("SELECT approval_ref FROM silver_star.run_approval WHERE calc_run_id=?", [run]).fetchone()
    (digest,) = db.execute("SELECT digest FROM control.qa_binding WHERE calc_run_id=?", [run]).fetchone()
    record = {
        "run_id": str(run),
        "day": exported["day"],
        "supersedes_run_id": supersedes,
        "approval_ref": approval,
        "run_digest": digest,
        "audit_bundle_sha256": sha256_file(root / "audit" / str(run) / "audit_bundle.json"),
        "files": exported["files"],
        "static": static,
        # Why the approval came from a dirty or different checkout, empty when it did not (airlanelog.codeversion).
        "code_override": list(code_override or []),
    }
    path = root / "gold" / RELEASES / f"dep_date={exported['day']}" / f"release-{run}.json"
    _json(path, record)
    return path


def previous_release(root: Path, day: str, exclude: str) -> str | None:
    """The run id this day's newest earlier release record names, for restatement lineage."""
    records = sorted((root / "gold" / RELEASES / f"dep_date={day}").glob("release-*.json"), key=lambda p: p.stat().st_mtime)
    ids = [json.loads(p.read_text())["run_id"] for p in records]
    ids = [i for i in ids if i != exclude]
    return ids[-1] if ids else None
