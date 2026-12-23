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
    for flight in ("123456", None, "XZZ123"):
        item = trace()
        item["trace"][0][8]["flight"] = flight
        denied.append(item)
    for extra in ({"dbFlags": 8}, {"category": "B1"}, {"flight": "XZZ9"}):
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
    import tomllib
    from importlib.resources import files

    m = ingest(DAY, parts(tmp_path, pack([trace()])), tmp_path / "out")
    for name in ("types", "designators"):
        raw = files("airlanelog").joinpath("seeds", name + ".toml").read_bytes()
        assert m["seeds"][name] == {
            "version": tomllib.loads(raw.decode())["version"],
            "sha256": hashlib.sha256(raw).hexdigest(),
        }


@pytest.mark.parametrize("tag", ["local", TAG])
def test_changed_local_parts(tmp_path, tag):
    root = tmp_path / "out"
    files = parts(tmp_path, pack([trace()]))
    original = ingest(DAY, files, root, tag)
    files[1].write_bytes(files[1].read_bytes() + b"\x00")
    with pytest.raises(ValueError, match="different input"):
        ingest(DAY, files, root, tag)
    assert json.loads(next(root.rglob("_manifest.json")).read_text()) == original


def test_duplicate_keys_reject_whole_member(tmp_path):
    text = json.dumps(trace())
    bad = [
        text.replace('"dbFlags":', '"dbFlags":1,"dbFlags":'),
        text.replace('"flight":', r'"fl\u0069ght":"DENY","flight":'),
        text.replace('"t":', '"extra":{"x":1,"x":1},"t":'),
    ]
    good = trace(desc='}"x":"x",{')
    data = pack([*(gzip.compress(item.encode()) for item in bad), good])
    result = ingest(DAY, parts(tmp_path, data), tmp_path / "out")
    assert result["dropped"] == {"corrupt_json": 3}
    assert result["kept_points"] == 2


def test_trailing_data_aborts_after_staging(tmp_path):
    data = pack([trace()] * 512) + b"extra"
    root = tmp_path / "out"
    with pytest.raises(tarfile.ReadError):
        ingest(DAY, parts(tmp_path, data), root)
    assert not list(root.rglob("*.parquet"))
    assert not list(root.rglob("*.json"))


@pytest.mark.parametrize("status", [200, 206])
def test_http_incomplete(tmp_path, monkeypatch, status):
    data = pack([trace()])
    response = io.BytesIO(data)
    response.status = status
    response.headers = {"Content-Length": str(len(data) + 1)}
    monkeypatch.setattr(archive, "urlopen", lambda *a, **kw: response)
    with pytest.raises(OSError, match="incomplete"):
        ingest(DAY, release_parts(TAG)[1], tmp_path, TAG)
    assert not list(tmp_path.rglob("_manifest.json"))


def test_multibatch_snapshot_category_and_changed_registration(tmp_path):
    first = trace(category=None)
    first["trace"][0][8]["category"] = "A4"
    data = pack([first] * 512 + [trace(r="TEST-CHANGED")])
    root = tmp_path / "out"
    m = ingest(DAY, parts(tmp_path, data), root)
    assert (m["kept_aircraft"], m["bronze_written_records"], m["kept_points"]) == (
        2,
        513,
        1026,
    )
    files = sorted((root / "bronze").rglob("*.parquet"))
    assert [f.name for f in files] == ["part-00000.parquet", "part-00001.parquet"]
    assert [pl.read_parquet(f).height for f in files] == [1024, 2]
    silver = pl.read_parquet(root / "silver/aircraft/*.parquet")
    assert silver["aircraft_sk"].n_unique() == 2
    assert silver["icao24"].n_unique() == 1


def test_writer_lock_covers_stream(tmp_path, monkeypatch):
    import fcntl

    original = archive.chunks

    def observed(parts, info=None):
        with (
            (tmp_path / ".ingest.lock").open("a") as other,
            pytest.raises(BlockingIOError),
        ):
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield from original(parts, info)

    monkeypatch.setattr(archive, "chunks", observed)
    ingest(DAY, parts(tmp_path, pack([trace()])), tmp_path)
    with (tmp_path / ".ingest.lock").open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)


@pytest.mark.parametrize("entries", [[trace()], [trace(), trace(category="A1")]])
def test_manifest_contract(entries, tmp_path):
    from airlanelog.qa import apply_schema, load_manifest

    root = tmp_path / "out"
    m = ingest(DAY, parts(tmp_path, pack(entries)), root)
    with duckdb.connect() as db:
        apply_schema(db)
        load_manifest(db, next(root.rglob("_manifest.json")))
        assert db.execute("""
            SELECT run_id::VARCHAR,day,kept_points,dropped,seeds->'types'->>'sha256'
            FROM bronze.ingestion_manifest
        """).fetchone() == (
            m["run_id"],
            DAY,
            m["kept_points"],
            m["dropped"],
            m["seeds"]["types"]["sha256"],
        )


def test_business_state_and_non_airline_traces_never_pass(tmp_path):
    types = [
        "BE40",
        "C25A",
        "C25B",
        "C25C",
        "C525",
        "C550",
        "C560",
        "C56X",
        "C680",
        "C68A",
        "C700",
        "CL30",
        "CL35",
        "CL60",
        "E35L",
        "E50P",
        "E545",
        "E550",
        "E55P",
        "F2TH",
        "F900",
        "FA7X",
        "FA8X",
        "GL5T",
        "GL7T",
        "GLEX",
        "GLF4",
        "GLF5",
        "GLF6",
        "H25B",
        "HDJT",
        "LJ45",
        "PC24",
        "C208",
        "DHC6",
        "E110",
        "SW4",
        "B190",
        "A225",
        "IL76",
        "AN32",
    ]
    operators = [
        "AIO",
        "AXZ",
        "BRS",
        "FLB",
        "HVK",
        "IAM",
        "KIN",
        "UAY",
        "RSD",
        "DME",
        "EJA",
        "XOJ",
        "XSR",
        "BCC",
        "WTJ",
        "DEA",
        "CEO",
        "EVC",
        "AAQ",
        "BIH",
        "HFR",
        "HTH",
        "JBA",
        "USH",
        "SMW",
        "CHW",
        "MAC",
        "XEL",
        "AAA",
        "NWA",
        "COA",
        "AWE",
        "USA",
        "MON",
        "AAF",
        "BZD",
        "SAZ",
        "TYW",
        "IGS",
        "CAT",
        "CWC",
        "TNT",
        "DHL",
        "SIL",
        "TDR",
    ]
    entries = [trace(t=t) for t in types]
    for code in operators:
        a = trace()
        a["trace"][0][8]["flight"] = code + "123"
        entries.append(a)
    root = tmp_path / "out"
    m = ingest(DAY, parts(tmp_path, pack(entries)), root)
    assert m["dropped"] == {"type": len(types), "designator": len(operators)}
    assert m["kept_aircraft"] == 0
    assert not list(root.rglob("*.parquet"))


def test_obsolete_allowlist_day_is_not_reused(tmp_path, monkeypatch):
    files = parts(tmp_path, pack([trace()]))
    root = tmp_path / "out"
    ingest(DAY, files, root)
    monkeypatch.setattr(traces, "TYPE_REF", {"version": "replacement"})
    with pytest.raises(ValueError, match="different admission rules"):
        ingest(DAY, files, root)


def test_restored_operator_identities(tmp_path):
    entries = []
    for code in [
        "CSH",
        "SDM",
        "CUA",
        "GCR",
        "KNE",
        "TGW",
        "PDT",
        "ANE",
        "WIF",
        "PBD",
        "ASH",
        "TOM",
        "HBH",
        "CHB",
        "KZR",
        "VOE",
        "CQN",
        "TWB",
        "EDW",
        "TUI",
        "JZR",
        "MSC",
        "BCS",
        "CKS",
        "CYZ",
        "CAO",
        "CKK",
        "SRR",
        "ABR",
        "SQC",
    ]:
        a = trace()
        a["trace"][0][8]["flight"] = code + "123"
        entries.append(a)
    assert ingest(DAY, parts(tmp_path, pack(entries)), tmp_path / "out")[
        "bronze_written_records"
    ] == len(entries)


def test_duplicate_scanners_agree_on_nested_json(monkeypatch):
    """Fixed-seed differential corpus includes nested duplicates and escaped names."""
    import random

    import msgspec

    rng = random.Random(38491)
    fast = traces.unique

    def nested(depth):
        if not depth:
            return json.dumps(
                rng.choice([None, 1, '{}\\", :', "é", 'key: "x"']), ensure_ascii=False
            )
        if rng.random() < 0.25:
            return "[" + ",".join(nested(depth - 1) for _ in range(2)) + "]"
        names = ['"a"', '"b"', '"é"', '"{}"', r'"\u0061"', r'"a\"b"']
        return (
            "{"
            + ",".join(
                rng.choice(names) + ":" + nested(depth - 1)
                for _ in range(rng.randrange(1, 4))
            )
            + "}"
        )

    def accepts(payload):
        try:
            traces.decode(payload)
        except msgspec.DecodeError:
            return False
        return True

    prefix = json.dumps(trace()).removesuffix("}") + ',"other":'
    cases = [nested(rng.randint(1, 5)) for _ in range(400)]
    cases.extend(
        [
            '{"x":0,"x":1}',
            r'{"b":0,"\u0062":1}',
            json.dumps(dict.fromkeys(map(str, range(530)))),
            '{"k":' * 70 + "0" + "}" * 70,
        ]
    )
    seen = set()
    for case in cases:
        payload = (prefix + case + "}").encode()
        # Escaped keys and large objects deliberately ask for the Python path.
        seen.add(fast(payload))
        monkeypatch.setattr(traces, "unique", fast)
        actual = accepts(payload)
        monkeypatch.setattr(traces, "unique", lambda _: None)
        assert actual == accepts(payload)
    assert seen == {True, False, None}
