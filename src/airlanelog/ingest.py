"""Single-writer, immutable local day ingestion."""

import argparse
import fcntl
import json
import secrets
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import polars as pl

from . import __version__, releases, traces
from .archive import BLOCK, DayStream, batches
from .errors import SafeError


def release_parts(tag: str):
    day = releases.day_of_tag(tag)  # raises on a tag that is not an adsb.lol day release
    base = (
        f"https://github.com/adsblol/globe_history_{day.year}/releases/download/{tag}"
    )
    return day, [f"{base}/{tag}.tar.{suffix}" for suffix in ("aa", "ab")]


def aircraft_index(silver):
    index = {}
    for path in silver.glob("*.parquet"):
        for icao, registration, sk in pl.read_parquet(path).iter_rows():
            index[icao, registration] = sk
    return index


def write_day(stage, silver, parts, day, tag, meta=None, enforce=False, held=()):
    index = aircraft_index(silver)
    assigned = set(index.values())
    additions = []
    drops = Counter()
    kept = point_count = 0
    hours = set()
    aircraft = set()
    run_id = str(uuid4())
    with DayStream(parts) as stream:
        for n, batch in enumerate(batches(stream, drops)):
            records = []
            for a, reason in zip(batch, traces.decisions(batch), strict=True):
                if reason != "kept":
                    drops[reason] += 1
                    continue
                identity = a.icao.lower(), a.r.strip().upper()
                if identity not in index:
                    sk = secrets.randbits(63)
                    while not sk or sk in assigned:
                        sk = secrets.randbits(63)
                    index[identity] = sk
                    assigned.add(sk)
                    additions.append((*identity, sk))
                sk = index[identity]
                aircraft.add(sk)
                kept += 1
                records.extend(traces.rows(a, sk))
            if records:
                frame = traces.points(records)
                hours.update((frame["ts_epoch_ms"] // 3_600_000).unique().to_list())
                frame.write_parquet(stage / f"part-{n:05}.parquet", compression="zstd")
                point_count += len(records)
    total = stream.trace_count
    if not total:
        raise ValueError("no trace members")
    if total != kept + sum(drops.values()):
        raise RuntimeError("trace counts do not reconcile")
    meta = meta or {}
    quality = releases.quality(stream.size, len(stream.folders), list(held))
    if enforce and not quality["ok"]:
        raise SafeError("the archive looks partial (" + ", ".join(quality["reasons"]) + "), use --allow-partial-archive to keep it")
    announced = {a["name"]: a for a in meta.get("assets", [])}
    assets = []
    for part in stream.assets:
        known = announced.get(part["name"], {})
        if known.get("github_sha256") and known["github_sha256"] != part["sha256"]:
            raise SafeError("a downloaded part does not match the digest GitHub publishes")
        if known.get("size") and known["size"] != part["size"]:
            raise SafeError("a downloaded part has another size than the release lists")
        assets.append({**part, "github_sha256": known.get("github_sha256"),
                       "url": str(known["url"]) if known.get("url") else None})
    manifest = {
        "run_id": run_id,
        "code_version": __version__,
        "pre_bronze_filter_ver": traces.FILTER_VERSION,
        "seeds": {"types": traces.TYPE_REF, "designators": traces.DESIGNATOR_REF},
        "day": day.isoformat(),
        "release_tag": tag,
        "tag_requested": meta.get("tag_requested", tag),
        "fallback": meta.get("fallback"),
        "repository": meta.get("repository"),
        "assets": assets,
        "archive_quality": quality,
        "source_name": "adsb.lol",
        "license_id": "ODbL-1.0",
        "file_sha256": stream.digest.hexdigest(),
        "byte_size": stream.size,
        "raw_stream_records_total": total,
        "bronze_written_records": kept,
        "dropped": dict(drops),
        "kept_points": point_count,
        "kept_aircraft": len(aircraft),
        "coverage_hours_present": sum(
            h // 24 == (day - date(1970, 1, 1)).days for h in hours
        ),
        "fetched_at_utc": datetime.now(UTC).isoformat(),
    }
    (stage / "_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    # Publish identities first. A crash here leaves reusable Silver keys only.
    if additions:
        with TemporaryDirectory(dir=silver) as tmp:
            mapping = Path(tmp) / "aircraft.parquet"
            pl.DataFrame(
                additions,
                schema=["icao24", "registration", "aircraft_sk"],
                orient="row",
            ).write_parquet(mapping, compression="zstd")
            mapping.rename(silver / f"{run_id}.parquet")
    return manifest


def _durable_copy(root: Path, manifest: dict) -> None:
    """Keep the day manifest after Bronze expires: it says what to re-download and how to check it."""
    target = root / "manifests" / "ingest" / f"dt={manifest['day']}.json"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(manifest, indent=2) + "\n")
        tmp.rename(target)


def ingest(day: date, parts, root=Path("data"), tag="local", *, meta=None, enforce_quality=False):
    """Return the existing run for a published day. Never append or overwrite."""
    if tag != "local" and release_parts(tag)[0] != day:
        raise ValueError("tag date mismatch")
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".ingest.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        target = root / "bronze" / f"dt={day.isoformat()}"
        if target.exists():
            existing = json.loads((target / "_manifest.json").read_text())
            if existing["release_tag"] != tag:
                raise ValueError("day already published under another tag")
            if existing.get(
                "pre_bronze_filter_ver"
            ) != traces.FILTER_VERSION or existing.get("seeds") != {
                "types": traces.TYPE_REF,
                "designators": traces.DESIGNATOR_REF,
            }:
                raise ValueError("published day uses different admission rules")
            if tag == "local" or all(isinstance(part, Path) for part in parts):
                with DayStream(parts) as stream:
                    while stream.read(BLOCK):
                        pass
                    if stream.digest.hexdigest() != existing["file_sha256"]:
                        raise ValueError("published day has different input bytes")
            _durable_copy(root, existing)
            return existing
        silver = root / "silver" / "aircraft"
        silver.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "points"
            stage.mkdir()
            manifest = write_day(stage, silver, parts, day, tag, meta, enforce_quality, releases.held_sizes(root))
            stage.rename(target)
            _durable_copy(root, manifest)
            return manifest


def ingest_release(day: date, root=Path("data"), *, allow_partial=False, resolve=releases.resolve_release):
    """Ingest a day from adsb.lol: prod-0, then prod-0tmp, then staging-0, all recorded.

    A day already in Bronze is returned without any network access. A day whose archive looks
    cut short (too small, trace folders missing) is refused unless ``allow_partial``.
    """
    root = Path(root)
    existing = root / "bronze" / f"dt={day.isoformat()}" / "_manifest.json"
    if existing.exists():
        manifest = json.loads(existing.read_text())
        _durable_copy(root, manifest)
        return manifest
    found = resolve(day)
    urls = [a["url"] for a in found["assets"]]
    return ingest(day, urls, root, found["tag_used"], meta=found, enforce_quality=not allow_partial)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--release")
    source.add_argument("--parts", nargs=2, type=Path, metavar=("TAR_AA", "TAR_AB"))
    parser.add_argument("--day", type=date.fromisoformat)
    parser.add_argument("--tag", help="optional release provenance for local --parts")
    args = parser.parse_args()
    if args.tag and not args.parts:
        parser.error("--tag requires --parts")
    if bool(args.day) != bool(args.parts):
        parser.error("--day is required only with --parts")
    try:
        day, parts = (
            release_parts(args.release) if args.release else (args.day, args.parts)
        )
        result = ingest(day, parts, args.data_dir, args.release or args.tag or "local")
    except Exception as error:  # noqa: BLE001 - sanitise all CLI failures
        # Never echo provider payloads, member names or decoder errors to logs.
        parser.exit(
            1,
            f"Ingest failed ({type(error).__name__}). Check source, date and destination.\n",
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
