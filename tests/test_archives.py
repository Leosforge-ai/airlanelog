"""adsb.lol release lookup, per-asset manifest, archive quality and the availability check (no network)."""

import hashlib
import json
from datetime import timedelta

import pytest
from test_ingest import DAY, pack, parts, trace

from airlanelog import archive_check, cli, ingest, releases
from airlanelog.errors import SafeError


def api(tag_assets: dict):
    """A fake GitHub API: {url_fragment: release json or None}."""
    calls = []

    def fetch(url):
        calls.append(url)
        for fragment, release in tag_assets.items():
            if url.endswith(fragment):
                return release
        return None

    fetch.calls = calls
    return fetch


def release(tag, names, size=3_000_000_000, digest=None):
    return {
        "assets": [
            {"name": n, "size": size, "digest": digest, "browser_download_url": f"https://example.invalid/{tag}/{n}"}
            for n in names
        ]
    }


def test_release_lookup_prefers_prod_then_prod_0tmp_then_staging_and_records_the_fallback():
    day = DAY
    prod = releases.tag_for(day, "prod-0")
    tmp = releases.tag_for(day, "prod-0tmp")
    staging = releases.tag_for(day, "staging-0")
    only_prod = api({prod: release(prod, [prod + ".tar.aa", prod + ".tar.ab"])})
    found = releases.resolve_release(day, only_prod)
    assert (found["tag_used"], found["fallback"], found["tag_requested"]) == (prod, None, prod)
    assert [a["name"] for a in found["assets"]] == [prod + ".tar.aa", prod + ".tar.ab"]
    only_tmp = api({tmp: release(tmp, [tmp + ".tar.aa"]), staging: release(staging, [staging + ".tar.aa"])})
    found = releases.resolve_release(day, only_tmp)
    assert (found["tag_used"], found["fallback"]) == (tmp, "prod-0tmp")
    only_staging = api({staging: release(staging, [staging + ".tar.aa"])})
    found = releases.resolve_release(day, only_staging)
    assert (found["tag_used"], found["fallback"]) == (staging, "staging-0")
    with pytest.raises(SafeError, match="no adsb.lol release"):
        releases.resolve_release(day, api({}))


def test_a_late_december_day_is_also_looked_up_in_the_next_years_repository():
    day = DAY.replace(month=12, day=31)
    tag = releases.tag_for(day, "prod-0")
    fetch = api({"globe_history_2027/releases/tags/" + tag: release(tag, [tag + ".tar.aa"])})
    found = releases.resolve_release(day, fetch)
    assert found["repository"] == "adsblol/globe_history_2027"
    assert any("globe_history_2026" in u for u in fetch.calls)


def test_single_tar_days_digests_and_broken_part_lists():
    tag = releases.tag_for(DAY, "prod-0")
    one = releases.resolve_release(DAY, api({tag: release(tag, [tag + ".tar"], digest="sha256:" + "ab" * 32)}))
    assert one["assets"][0]["github_sha256"] == "ab" * 32
    with pytest.raises(SafeError, match="missing or unordered"):
        releases.resolve_release(DAY, api({tag: release(tag, [tag + ".tar.aa", tag + ".tar.ac"])}))
    with pytest.raises(SafeError, match="no archive asset"):
        releases.resolve_release(DAY, api({tag: release(tag, ["notes.txt"])}))


def test_quality_flags_small_archives_and_missing_trace_folders():
    big = 3_500_000_000
    good = releases.quality(big, 256, [big] * 5)
    assert good["ok"] and good["reasons"] == []
    short = releases.quality(270_000_000, 256, [big] * 5)
    assert not short["ok"] and "SMALLER_THAN_HALF_OF_RECENT_DAYS" in short["reasons"] and "BELOW_ABSOLUTE_FLOOR" in short["reasons"]
    assert releases.quality(big, 210, [big] * 5)["reasons"] == ["MISSING_TRACE_FOLDERS"]
    assert "SMALLER_THAN_HALF_OF_RECENT_DAYS" not in releases.quality(big // 3, 256, [big] * 2)["reasons"]  # too few days to compare


def fake_resolve(tmp_path, tag_used, fallback, digest_ok=True):
    archive = parts(tmp_path, pack([trace()]))

    def resolve(day):
        assets = []
        for p in archive:
            data = p.read_bytes()
            assets.append({"name": p.name, "size": len(data), "url": p,
                           "github_sha256": hashlib.sha256(data).hexdigest() if digest_ok else "0" * 64})
        return {"tag_requested": releases.tag_for(day, "prod-0"), "tag_used": tag_used, "fallback": fallback,
                "repository": "adsblol/globe_history_2026", "assets": assets}

    return resolve


def test_the_day_manifest_records_tag_assets_digests_and_quality(tmp_path):
    tag = releases.tag_for(DAY, "prod-0tmp")
    root = tmp_path / "lake"
    m = ingest.ingest_release(DAY, root, allow_partial=True, resolve=fake_resolve(tmp_path, tag, "prod-0tmp"))
    assert (m["release_tag"], m["tag_requested"], m["fallback"]) == (tag, releases.tag_for(DAY, "prod-0"), "prod-0tmp")
    assert [a["name"] for a in m["assets"]] == ["test.tar.aa", "test.tar.ab"]
    for a in m["assets"]:
        data = (tmp_path / a["name"]).read_bytes()
        assert a["sha256"] == a["github_sha256"] == hashlib.sha256(data).hexdigest() and a["size"] == len(data)
    assert m["fetched_at_utc"] and m["archive_quality"]["trace_folders"] == 1
    durable = json.loads((root / "manifests/ingest" / f"dt={DAY}.json").read_text())
    assert durable["assets"] == m["assets"]
    # A second call needs no network and does not resolve again.
    assert ingest.ingest_release(DAY, root, resolve=lambda day: pytest.fail("no lookup expected"))["run_id"] == m["run_id"]


def test_a_part_that_does_not_match_githubs_digest_is_refused(tmp_path):
    tag = releases.tag_for(DAY, "prod-0")
    with pytest.raises(SafeError, match="digest GitHub publishes"):
        ingest.ingest_release(DAY, tmp_path / "lake", allow_partial=True, resolve=fake_resolve(tmp_path, tag, None, digest_ok=False))
    assert not (tmp_path / "lake" / "bronze" / f"dt={DAY}").exists()


def test_a_partial_archive_is_refused_unless_allowed(tmp_path):
    tag = releases.tag_for(DAY, "prod-0")
    with pytest.raises(SafeError, match="looks partial"):
        ingest.ingest_release(DAY, tmp_path / "lake", resolve=fake_resolve(tmp_path, tag, None))
    assert not (tmp_path / "lake" / "bronze" / f"dt={DAY}").exists()
    m = ingest.ingest_release(DAY, tmp_path / "lake", allow_partial=True, resolve=fake_resolve(tmp_path, tag, None))
    assert m["archive_quality"]["ok"] is False and "MISSING_TRACE_FOLDERS" in m["archive_quality"]["reasons"]


def write_manifest(root, day, assets, size=None, tag="v2026.12.18-planes-readsb-prod-0"):
    path = root / "manifests/ingest" / f"dt={day}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"day": str(day), "release_tag": tag, "byte_size": size or sum(a["size"] for a in assets), "assets": assets}))


def test_check_archives_reports_missing_and_changed_assets_without_downloading(tmp_path):
    root = tmp_path / "lake"
    write_manifest(root, DAY, [{"name": "a.tar.aa", "url": "https://x.invalid/a", "size": 100}, {"name": "a.tar.ab", "url": "https://x.invalid/b", "size": 50}])
    write_manifest(root, DAY - timedelta(days=1), [{"name": "b.tar", "url": "https://x.invalid/c", "size": 10}])
    seen = []

    def probe(url):
        seen.append(url)
        return {"https://x.invalid/a": (200, 100), "https://x.invalid/b": (200, 49), "https://x.invalid/c": (404, None)}[url]

    result = archive_check.check_archives(root, probe)
    assert len(seen) == 3 and result["checked"] == 3 and not result["ok"]
    assert {(p["asset"], p["problem"]) for p in result["problems"]} == {("a.tar.ab", "CHANGED"), ("b.tar", "MISSING")}
    clean = archive_check.check_archives(root, lambda url: (200, {"https://x.invalid/a": 100, "https://x.invalid/b": 50, "https://x.invalid/c": 10}[url]))
    assert clean == {"checked": 3, "problems": [], "ok": True}


def test_legacy_manifests_without_assets_are_checked_as_a_sum(tmp_path):
    root = tmp_path / "lake"
    path = root / "manifests/ingest/dt=2026-12-18.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"day": "2026-12-18", "release_tag": "v2026.12.18-planes-readsb-prod-0", "byte_size": 300}))
    ok = archive_check.check_archives(root, lambda url: (200, 100) if url.endswith(".aa") else (200, 200))
    assert ok["ok"] and ok["checked"] == 2
    bad = archive_check.check_archives(root, lambda url: (200, 100) if url.endswith(".aa") else (404, None))
    assert not bad["ok"]


def test_the_check_command_exits_non_zero_on_a_problem(tmp_path, monkeypatch, capsys):
    root = tmp_path / "lake"
    write_manifest(root, DAY, [{"name": "a", "url": "https://x.invalid/a", "size": 5}])
    monkeypatch.setattr(archive_check, "head", lambda url: (200, 5))
    assert cli.main(["check-archives", "--data-dir", str(root)]) == 0
    monkeypatch.setattr(archive_check, "head", lambda url: (404, None))
    assert cli.main(["check-archives", "--data-dir", str(root)]) == 1
    assert "MISSING" in capsys.readouterr().out
    assert cli.main(["check-archives", "--data-dir", str(tmp_path / "nothing")]) == 0  # nothing recorded, nothing to check


def test_the_real_http_layer_reads_status_and_length_from_a_head_request(monkeypatch):
    import io
    import types

    class Fake(io.BytesIO):
        status = 200
        headers = types.MappingProxyType({"Content-Length": "1234"})

        def __enter__(self):
            return self

    captured = {}

    def fake_urlopen(request, timeout):
        captured["method"] = request.get_method()
        return Fake()

    monkeypatch.setattr(archive_check, "urlopen", fake_urlopen)
    assert archive_check.head("https://x.invalid/a") == (200, 1234) and captured["method"] == "HEAD"
