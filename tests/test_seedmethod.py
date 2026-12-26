# ruff: noqa: F811, F401
"""The method digest of a seed counts what the file means, not its explanation texts or layout; a window compares runs by it."""

import hashlib
import json
from datetime import timedelta
from importlib.resources import files

import pytest
from test_pipeline import _verified_with_priors, archives, run
from test_route_window import D0, cell_legs, publish
from windowfixture import AIRLINES_DAT, AIRPORTS_CSV, build_root

from airlanelog import routewindow, seedmethod, sitedata
from airlanelog.errors import SafeError

BASE = """
version = "t-1"
[[type]]
code = "A21N"
scale = 0.84
comparable = true
unc_pct = 20.0
evidence = "Checked against Form 41, ratio 0.84."
carriers = ["AAL", "DAL"]
[[type]]
code = "A20N"
scale = 1.0
comparable = false
unc_pct = 30.0
evidence = "none"
reason = "Runs on another model."
"""


def digest(text):
    return seedmethod.method_digest(text)


def test_a_text_only_edit_keeps_the_digest():
    base = digest(BASE)
    assert digest(BASE.replace("Runs on another model.", "Flown on the A320 model; no airline report allows a check.")) == base, "wording of a reason"
    assert digest(BASE.replace("Checked against Form 41, ratio 0.84.", "A longer explanation, with 0.99 in it.")) == base, "wording of the evidence, numbers in it or not"
    assert digest("# a new comment\n" + BASE.replace("\n[[type]]\n", "\n# about this type\n\n\n[[type]]\n")) == base, "comments and blank lines"
    assert digest(BASE.replace('code = "A21N"\nscale = 0.84', 'scale = 0.84\ncode = "A21N"')) == base, "the order of the keys of a table"
    assert digest(BASE.replace('evidence = "none"\nreason = "Runs on another model."\n', "")) == base, "a text key added or removed"
    assert digest(BASE.replace('evidence = "none"\n', 'evidence = "none"\nreason = "x"\n').replace('reason = "Runs on another model."\n', "")) == base


def test_a_number_a_switch_a_list_or_any_other_key_changes_the_digest():
    base = digest(BASE)
    for change in (
        BASE.replace("scale = 0.84", "scale = 0.85"),
        BASE.replace("unc_pct = 30.0", "unc_pct = 31.0"),
        BASE.replace("comparable = false", "comparable = true"),
        BASE.replace('carriers = ["AAL", "DAL"]', 'carriers = ["AAL"]'),
        BASE.replace('code = "A21N"', 'code = "A21X"'),
        BASE.replace('version = "t-1"', 'version = "t-2"'),
        BASE + '\n[[type]]\ncode = "B38M"\nscale = 1.0\n',
        BASE.replace("[[type]]\ncode = \"A20N\"", "[[type]]\nnotes = \"x\"\ncode = \"A20N\""),  # a key that is not a text key counts, whatever it is called
    ):
        assert digest(change) != base, change
    assert digest("a = 1\nb = 2") == digest("b = 2\na = 1")
    assert digest("a = 1") != digest("a = 1.0"), "an integer is not a float"
    assert digest("a = 1979-05-27") != digest('a = "1979-05-27"'), "a date is not a string that looks like one"
    assert digest("a = 1979-05-27T07:32:00Z") != digest("a = 1979-05-27T07:33:00Z")


def test_a_key_called_like_a_text_key_that_holds_data_still_counts():
    """Only a string under `reason` or `evidence` is an explanation. A number, a list or a table under the same name is data, wherever it stands."""
    for a, b in (
        ("reason = 1", "reason = 2"),
        ("evidence = [1]", "evidence = [2]"),
        ("reason = { scale = 0.5 }", "reason = { scale = 0.6 }"),
        ("[t]\nevidence = 1.5", "[t]\nevidence = 1.6"),
        ("[[x]]\n[x.reason]\nscale = 1", "[[x]]\n[x.reason]\nscale = 2"),
        ("reason = true", "reason = false"),
    ):
        assert digest(a) != digest(b), (a, b)
    # while a string there is dropped at any depth
    assert digest('[[x]]\nn = 1\n[x.sub]\nreason = "a"') == digest('[[x]]\nn = 1\n[x.sub]\nreason = "b"')
    assert digest('reason = "a"\nn = 1') != digest('reason = 1\nn = 1'), "a string and a number under the name are not the same"


def test_the_text_keys_are_the_two_the_code_only_copies_into_texts():
    assert seedmethod.TEXT_KEYS == {"reason", "evidence"}


def test_every_seed_has_a_method_digest_and_the_table_knows_every_version_of_the_method_seeds_up_to_now():
    current = seedmethod.current_method_digests()
    seeds = files("airlanelog").joinpath("seeds")
    assert set(current) == {p.name for p in seeds.iterdir() if p.name.endswith(".toml") and p.name != seedmethod.HISTORY}
    table = seedmethod.history()
    for name in routewindow.rules()["method_seeds"]:
        byte = hashlib.sha256(seeds.joinpath(name).read_bytes()).hexdigest()
        assert table[name][byte] == current[name], f"the current {name} is in the table and maps to its method digest"
        assert len(table[name]) >= 1 and all(len(k) == 64 and len(v) == 64 for k, v in table[name].items())
    # the edit that made the owner ask for this: fuel_models.toml before the `reason` lines is a different file with the same method digest
    versions = table["fuel_models.toml"]
    assert set(table) >= set(seedmethod.current_method_digests()), "every seed is in the table"
    assert all(_bytes_digest(n) in table[n] for n in current), "the current file of every seed is in the table (regenerate it at the final revision)"
    assert len(versions) >= 2 and len({m for m in versions.values() if m == current["fuel_models.toml"]}) == 1
    assert sum(1 for m in versions.values() if m == current["fuel_models.toml"]) >= 2, "an older byte digest that means the same as the current file"


def test_an_older_bundle_is_read_through_the_table_and_a_new_one_by_its_own_method_digests():
    names = ["fuel_models.toml", "intensity.toml"]
    current = seedmethod.current_method_digests()
    table = seedmethod.history()
    older = next(b for b, m in table["fuel_models.toml"].items() if m == current["fuel_models.toml"] and b != hashlib.sha256(files("airlanelog").joinpath("seeds", "fuel_models.toml").read_bytes()).hexdigest())
    legacy = {"seed_digests": {"fuel_models.toml": older, "intensity.toml": "0" * 64}}
    got = seedmethod.method_digests_of(legacy, names)
    assert got["fuel_models.toml"] == current["fuel_models.toml"], "an old byte digest is looked up"
    assert got["intensity.toml"] == "0" * 64 and got["intensity.toml"] != current["intensity.toml"], "a byte digest that is not in the table stays as it is and so mismatches"
    new = {"seed_digests": {"fuel_models.toml": "1" * 64, "intensity.toml": "2" * 64}, "seed_method_digests": {"fuel_models.toml": "a" * 64, "intensity.toml": "b" * 64}}
    assert seedmethod.method_digests_of(new, names) == {"fuel_models.toml": "a" * 64, "intensity.toml": "b" * 64}
    partial = {"seed_digests": {"fuel_models.toml": older, "intensity.toml": "0" * 64}, "seed_method_digests": {"fuel_models.toml": "a" * 64}}
    assert seedmethod.method_digests_of(partial, names)["fuel_models.toml"] == current["fuel_models.toml"], "an incomplete list is not trusted"


def _bytes_digest(name):
    return hashlib.sha256(files("airlanelog").joinpath("seeds", name).read_bytes()).hexdigest()


def test_days_built_before_and_after_a_text_only_edit_form_one_window_and_a_changed_number_does_not(tmp_path):
    current = seedmethod.current_method_digests()
    table = seedmethod.history()["fuel_models.toml"]
    older = next(b for b, m in table.items() if m == current["fuel_models.toml"] and b != _bytes_digest("fuel_models.toml"))
    for i, byte in enumerate((older, _bytes_digest("fuel_models.toml"))):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        publish(tmp_path, day, run, cell_legs(day, run, 12, 3), seeds={"fuel_models.toml": byte})
    manifest = routewindow.build(tmp_path, D0 + timedelta(days=1), 2)
    assert [r["day"] for r in manifest["runs"]] == [D0.isoformat(), (D0 + timedelta(days=1)).isoformat()]
    # a version of the file whose numbers differ is a different method
    other = tmp_path / "other"
    other_digest = hashlib.sha256(b"a changed number").hexdigest()
    for i, byte in enumerate((older, other_digest)):
        day, run = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        publish(other, day, run, cell_legs(day, run, 12, 3), seeds={"fuel_models.toml": byte})
    with pytest.raises(SafeError, match=r"different methods \(seed fuel_models.toml\)"):
        routewindow.build(other, D0 + timedelta(days=1), 2)
    left = routewindow.build(other, D0 + timedelta(days=1), 2, allow_missing=True)
    assert [r["day"] for r in left["runs"]] == [(D0 + timedelta(days=1)).isoformat()] and "seed fuel_models.toml" in left["missing_days"][0]["reason"]


def test_a_published_run_records_both_digests_in_its_audit_bundle(tmp_path, archives, monkeypatch):
    _verified_with_priors(monkeypatch)
    result = run(tmp_path, archives, approval_ref="TICKET-1")
    assert result["status"] == "PUBLISHED"
    inputs = json.loads((tmp_path / "lake" / "audit" / result["run_id"] / "audit_bundle.json").read_text())["inputs"]
    assert inputs["seed_method_digests"] == seedmethod.current_method_digests()
    assert set(inputs["seed_method_digests"]) <= set(inputs["seed_digests"]), "the byte digests of the same files are still recorded"
    assert inputs["seed_digests"]["fuel_models.toml"] == _bytes_digest("fuel_models.toml")


def test_a_window_written_with_the_old_form_of_the_method_is_replaced_not_refused_and_the_old_one_is_kept(tmp_path):
    for i in range(2):
        day, run_id = D0 + timedelta(days=i), f"{i:08d}-0000-4000-8000-000000000000"
        publish(tmp_path, day, run_id, cell_legs(day, run_id, 12, 3))
    end = D0 + timedelta(days=1)
    first = routewindow.build(tmp_path, end, 2)
    path = tmp_path / "gold" / routewindow.MART / f"end={end.isoformat()}" / "window=2" / "manifest.json"
    old = json.loads(path.read_text())
    path.write_text(json.dumps({**old, "method_sha256": "0" * 64}))  # what a window written before the method digests would carry
    with pytest.raises(SafeError, match="exists with a different window"):
        routewindow.build(tmp_path, end, 2)
    again = routewindow.build(tmp_path, end, 2, replace_changed=True)
    assert again["method_sha256"] == first["method_sha256"]
    kept = list((tmp_path / "gold" / routewindow.MART / "_replaced").glob("end=*/window=2-*"))
    assert len(kept) == 1 and (kept[0] / "mart_route_window.parquet").is_file()


def test_an_empty_window_stops_the_export_with_a_clear_message_and_writes_nothing(tmp_path):
    import windowfixture

    source = build_root(tmp_path / "src", restated_day=None)
    block = json.loads(next((source / "static").glob("dt=*/run-*/summary.json")).read_text())["disclosure"]
    root, run = tmp_path / "lake", f"{0:08d}-0000-4000-8000-000000000000"
    windowfixture.publish_run(root, D0, run, None, windowfixture.day_legs(D0, run, 0)[:3], block)  # three flights: under display rule A
    manifest = routewindow.build(root, D0 + timedelta(days=2), 3, allow_missing=True)
    assert manifest["cells_shown"] == 0
    (tmp_path / "airports.csv").write_text(AIRPORTS_CSV)
    (tmp_path / "airlines.dat").write_text(AIRLINES_DAT)
    out = tmp_path / "site"
    with pytest.raises(SafeError) as error:
        sitedata.export_site_data(root, out, tmp_path / "airports.csv", tmp_path / "airlines.dat", None, 3)
    text = str(error.value)
    assert "has no cell that meets display rule A, so there is nothing to export" in text and "2026-12-18" in text and "keeps showing the previous window" in text
    assert "1 day(s) in it" in text and "InvalidInput" not in text and "fix the days that were left out first" in text
    assert not out.exists(), "nothing was written"
