"""Single-writer, immutable local day ingestion."""

import argparse
import fcntl
import json
import re
import secrets
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import polars as pl

from . import __version__, traces
from .archive import BLOCK, DayStream, batches


def release_parts(tag: str):
    if not re.fullmatch(r"v\d{4}\.\d{2}\.\d{2}-planes-readsb-prod-\d+", tag):
        raise ValueError("invalid release tag")
    day = date.fromisoformat(tag[1:11].replace(".", "-"))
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


def write_day(stage, silver, parts, day, tag):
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
    manifest = {
        "run_id": run_id,
        "code_version": __version__,
        "pre_bronze_filter_ver": traces.FILTER_VERSION,
        "seeds": {"types": traces.TYPE_REF, "designators": traces.DESIGNATOR_REF},
        "day": day.isoformat(),
        "release_tag": tag,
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


def ingest(day: date, parts, root=Path("data"), tag="local"):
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
            return existing
        silver = root / "silver" / "aircraft"
        silver.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp) / "points"
            stage.mkdir()
            manifest = write_day(stage, silver, parts, day, tag)
            stage.rename(target)
            return manifest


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
