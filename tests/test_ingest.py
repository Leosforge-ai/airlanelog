"""Generate fictional readsb records and split a tar inside its first member."""

import gzip
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from datetime import date, timedelta

import duckdb
import polars as pl
import pytest

from airlanelog import archive, traces
from airlanelog.ingest import ingest, release_parts

DAY = date(2026, 12, 18)
TAG = "v2026.12.18-planes-readsb-prod-0"


def trace(**changes):
    info = {"flight": "DLH123  ", "tas": 230, "mach": 0.4, "oat": -15}
    return {
        "icao": "000001",
        "r": "TEST-ONLY",
        "t": "A320",
        "category": "A3",
        "dbFlags": 0,
        "timestamp": (DAY - date(1970, 1, 1)).days * 86400 + 86399,
        "trace": [
            [0, 0, 0, "ground", 10, 20, 0, 0, info, "adsb_icao"],
            [2, 0, 1, 150, 210, 30, 0, 500, None, "adsb_icao"],
        ],
        **changes,
    }


def pack(entries):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for i, entry in enumerate(entries):
            name = f"traces/00/trace_full_{i}.json"
            if isinstance(entry, tuple):
                name, entry = entry
            payload = (
                entry
                if isinstance(entry, bytes)
                else gzip.compress(json.dumps(entry).encode(), mtime=0)
            )
            member = tarfile.TarInfo(name)
            member.size = len(payload)
            tar.addfile(member, io.BytesIO(payload))
    return buf.getvalue()


def parts(tmp_path, data):
    paths = [tmp_path / "test.tar.aa", tmp_path / "test.tar.ab"]
    paths[0].write_bytes(data[:575])
    paths[1].write_bytes(data[575:])
    return paths


def synthetic_day():
    valid = trace(ownOp="FORBIDDEN-OWNER", desc="FORBIDDEN-DESC")
    valid["trace"][0][8].update(ownOp="FORBIDDEN-OWNER", desc="FORBIDDEN-DESC")
    denied = [
        trace(icao="~000002"),
        trace(icao="bad"),
        *(trace(dbFlags=flag) for flag in (1, 2, 4, 8)),
        *(trace(category=c) for c in ("A1", "A6", "A7", "B5", "C9", None)),
        trace(t="PRIVATE-JET"),
        trace(t="GLIDER"),
        trace(t=None),
        trace(dbFlags=None),
        trace(r=None),
    ]
    for flight in ("123456", None, "ZZZ123"):
        item = trace()
        item["trace"][0][8]["flight"] = flight
        denied.append(item)
    for extra in ({"dbFlags": 8}, {"category": "B1"}, {"flight": "ZZZ9"}):
        item = trace()
        item["trace"][1][8] = extra
        denied.append(item)
    for item in denied:
        if item["icao"] == "000001":
            item["icao"] = "000002"
        if item["r"]:
            item["r"] = "REJECT-ONLY"
    return pack(
        [
            *denied,
            b"invalid gzip",
            gzip.compress(b'{"broken":\n'),
            ("heatmap/trace_full_00.json", trace()),
            ("misc.json", trace()),
            valid,
        ]
    )


def test_stream_filter_and_privacy(tmp_path, monkeypatch, capsys):
    data = synthetic_day()
    day, urls = release_parts(TAG)
    calls = []

    class Response(io.BytesIO):
        status = 200

        def __init__(self, content):
            super().__init__(content)
            self.headers = {"Content-Length": str(len(content))}

    def open_part(url, timeout):
        calls.append(url)
        return Response(data[:575] if url.endswith(".aa") else data[575:])

    monkeypatch.setattr(archive, "urlopen", open_part)
    m = ingest(day, urls, tmp_path, TAG)
    assert calls == urls
    assert m["file_sha256"] == hashlib.sha256(data).hexdigest()
    assert m["byte_size"] == len(data)
    assert m["dropped"] == {
        "non_icao": 2,
        "flags": 5,
        "category": 7,
        "type": 3,
        "metadata": 2,
        "callsign": 2,
        "designator": 2,
        "corrupt_gzip": 1,
        "corrupt_json": 1,
    }
    assert (
        m["raw_stream_records_total"]
        == m["bronze_written_records"] + sum(m["dropped"].values())
        == 26
    )
    assert m["bronze_written_records"] == m["kept_aircraft"] == 1
    assert m["kept_points"] == 2
    partition = tmp_path / "bronze" / f"dt={DAY}"
    assert json.loads((partition / "_manifest.json").read_text()) == m
    bronze = pl.read_parquet(partition / "*.parquet")
    silver = pl.read_parquet(tmp_path / "silver/aircraft/*.parquet")
    assert silver.select("icao24", "registration").rows() == [("000001", "TEST-ONLY")]
    assert "icao24" not in bronze and "registration" not in bronze
    assert bronze["aircraft_sk"].to_list() == [silver["aircraft_sk"].item()] * 2
    assert bronze["is_on_ground"].to_list() == [True, False]
    assert bronze["alt_baro_ft"].to_list() == [None, 150]
    assert m["coverage_hours_present"] == 1
    midnight = (DAY - date(1970, 1, 1)).days * 86400000
    assert bronze["ts_epoch_ms"].to_list() == [midnight + 86399000, midnight + 86401000]
    assert bronze.select("tas", "mach", "oat").row(0) == (230, 0.4, -15)
    captured = capsys.readouterr()
    output = captured.out + captured.err + json.dumps(m)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert path.suffix in {".lock", ".json", ".parquet"}
            if path.suffix == ".parquet":
                output += pl.read_parquet(path).write_json()
                output += str(pl.read_parquet_metadata(path))
                codecs = duckdb.sql(
                    "SELECT DISTINCT compression FROM parquet_metadata(?)",
                    params=[str(path)],
                ).fetchall()
                assert codecs == [("ZSTD",)]
    for token in ("REJECT-ONLY", "FORBIDDEN", "ownOp", "desc", '"000002"'):
        assert token not in output


def test_local_cli_rerun_and_key_reuse(tmp_path):
    data = pack([trace()])
    files = parts(tmp_path, data)
    root = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "airlanelog.ingest",
            "--day",
            str(DAY),
            "--parts",
            *files,
            "--data-dir",
            root,
        ],
        capture_output=True,
        check=True,
    )
    first = json.loads(result.stdout)
    assert ingest(DAY, files, root) == first
    assert pl.read_parquet(root / "bronze/*/*.parquet").height == 2
    second = ingest(DAY + timedelta(days=1), files, root)
    assert first["run_id"] != second["run_id"]
    assert (
        first["file_sha256"]
        == second["file_sha256"]
        == hashlib.sha256(data).hexdigest()
    )
    assert pl.read_parquet(root / "bronze/*/*.parquet")["aircraft_sk"].n_unique() == 1
    assert pl.read_parquet(root / "silver/aircraft/*.parquet").height == 1
    with pytest.raises(ValueError, match="already published"):
        ingest(DAY, files, root, TAG)


def test_failed_stream_does_not_publish(tmp_path):
    files = parts(tmp_path, pack([trace()]))
    files[1].unlink()
    root = tmp_path / "out"
    with pytest.raises(FileNotFoundError):
        ingest(DAY, files, root)
    assert not list(root.rglob("*.parquet"))
    assert not list(root.rglob("*.json"))


def test_allowed_categories_and_high_flag():
    decoded = [
        traces.decode(json.dumps(trace(category=c, dbFlags=16)))
        for c in ("A2", "A3", "A4", "A5")
    ]
    assert traces.decisions(decoded) == ["kept"] * 4


def test_truncated_archive_cannot_publish_partial_day(tmp_path):
    data = pack([trace()])
    files = parts(tmp_path, data[:1024])
    with pytest.raises(tarfile.ReadError):
        ingest(DAY, files, tmp_path / "out")
    assert not list(tmp_path.rglob("_manifest.json"))


def test_bad_numeric_member_does_not_poison_batch(tmp_path):
    data = pack([trace(timestamp=1e100), trace(dbFlags=2**80), trace()])
    result = ingest(DAY, parts(tmp_path, data), tmp_path / "out")
    assert result["dropped"] == {"corrupt_json": 2}
    assert result["kept_points"] == 2


def test_seed_provenance(tmp_path):
    from importlib.resources import files

    m = ingest(DAY, parts(tmp_path, pack([trace()])), tmp_path / "out")
    for name in ("types", "designators"):
        raw = files("airlanelog").joinpath("seeds", name + ".toml").read_bytes()
        assert m["seeds"][name] == {
            "version": "seed-1",
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
