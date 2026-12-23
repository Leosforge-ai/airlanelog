import json
import subprocess

import duckdb
import pytest
from test_pipeline import DAY, _verified_with_priors, archives, run  # noqa: F401 - archives is a fixture

from airlanelog import codeversion, pipeline
from airlanelog.errors import SafeError

REAL_GIT_STATE = codeversion.git_state  # captured before the autouse fixture replaces it


def git(path, *args):
    subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)


def test_git_state_reports_the_commit_and_whether_the_checkout_is_dirty(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "t@example.org")
    git(repo, "config", "user.name", "t")
    (repo / "a.py").write_text("x = 1\n")
    git(repo, "add", "a.py")
    git(repo, "commit", "-q", "-m", "one")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    assert REAL_GIT_STATE(repo) == {"commit": head, "dirty": False}
    (repo / "a.py").write_text("x = 2\n")  # a tracked file changed
    assert REAL_GIT_STATE(repo) == {"commit": head, "dirty": True}
    git(repo, "checkout", "a.py")
    (repo / "new.py").write_text("y = 1\n")  # an untracked source file
    assert REAL_GIT_STATE(repo)["dirty"] is True
    (repo / ".gitignore").write_text("new.py\n.gitignore\n")  # ignored files do not count
    assert REAL_GIT_STATE(repo)["dirty"] is False
    assert REAL_GIT_STATE(tmp_path) == {"commit": None, "dirty": None}  # not a checkout


def test_approval_needs_the_same_clean_checkout_unless_overridden():
    built = {"commit": "a" * 40, "dirty": False}
    assert codeversion.check_approval(built, {"commit": "a" * 40, "dirty": False}) == []
    for current, words in (
        ({"commit": "b" * 40, "dirty": False}, "built at aaaaaaaaaaaa and the checkout is at bbbbbbbbbbbb"),
        ({"commit": "a" * 40, "dirty": True}, "current checkout is dirty"),
        ({"commit": None, "dirty": None}, "cannot be determined"),
    ):
        with pytest.raises(SafeError, match=words):
            codeversion.check_approval(built, current)
        assert codeversion.check_approval(built, current, allow=True)  # the override returns what it accepted
    with pytest.raises(SafeError, match="built from a dirty checkout"):
        codeversion.check_approval({"commit": "a" * 40, "dirty": True}, {"commit": "a" * 40, "dirty": False})
    with pytest.raises(SafeError, match="does not record the code revision"):
        codeversion.check_approval({"commit": None, "dirty": None}, {"commit": "a" * 40, "dirty": False})


def test_the_build_records_its_revision_and_a_different_checkout_cannot_approve(tmp_path, archives, monkeypatch):  # noqa: F811
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    waiting = run(tmp_path, archives)
    assert waiting["status"] == "AWAITING_APPROVAL"
    manifest = json.loads((lake / "runs" / waiting["run_id"] / "pipeline_manifest.json").read_text())
    assert manifest["code"] == {"commit": "a" * 40, "dirty": False}
    with duckdb.connect(str(lake / "work" / DAY.isoformat() / "workspace.duckdb"), read_only=True) as db:
        assert db.execute("SELECT git_commit_sha, code_dirty FROM silver_star.dim_run_manifest").fetchone() == ("a" * 40, False)
    # Approval from another revision, or from a dirty checkout, is refused and publishes nothing.
    for state, words in (({"commit": "b" * 40, "dirty": False}, "built at aaaaaaaaaaaa"), ({"commit": "a" * 40, "dirty": True}, "dirty")):
        monkeypatch.setattr(codeversion, "git_state", lambda cwd=None, state=state: dict(state))
        with pytest.raises(SafeError, match=words):
            run(tmp_path, archives, approval_ref="TICKET-1")
        assert not (lake / "gold").exists()
    # With the override the run is published and the pipeline manifest says what was accepted.
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "b" * 40, "dirty": False})
    published = run(tmp_path, archives, approval_ref="TICKET-1", allow_code_mismatch=True)
    assert published["status"] == "PUBLISHED"
    manifest = json.loads((lake / "runs" / published["run_id"] / "pipeline_manifest.json").read_text())
    assert manifest["code_override"] and "built at aaaaaaaaaaaa" in manifest["code_override"][0]
    # the same reasons are in the audit bundle and in the release record, next to the approval
    bundle = json.loads((lake / "audit" / published["run_id"] / "audit_bundle.json").read_text())
    release = json.loads(next((lake / "gold/_releases/dep_date=2026-12-18").iterdir()).read_text())
    assert bundle["code"]["override"] == manifest["code_override"] == release["code_override"]
    assert bundle["code"]["commit"] == "b" * 40 and bundle["run_manifest"]["git_commit_sha"] == "a" * 40  # approved from b, built at a


def test_a_run_built_from_a_dirty_checkout_cannot_be_approved_from_a_clean_one(tmp_path, archives, monkeypatch):  # noqa: F811
    _verified_with_priors(monkeypatch)
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "a" * 40, "dirty": True})
    assert run(tmp_path, archives)["status"] == "AWAITING_APPROVAL"
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: {"commit": "a" * 40, "dirty": False})
    with pytest.raises(SafeError, match="built from a dirty checkout"):
        run(tmp_path, archives, approval_ref="TICKET-1")


def test_the_command_line_has_the_override(tmp_path):
    from airlanelog import cli

    seen = {}

    def fake(day, root, **kwargs):
        seen.update(kwargs)
        return {"status": "AWAITING_APPROVAL"}

    from unittest import mock

    with mock.patch.object(pipeline, "run_day", fake):
        cli.main(["run", "--day", "2026-12-18", "--data-dir", str(tmp_path), "--approval-ref", "T", "--allow-code-mismatch"])
        assert seen["allow_code_mismatch"] is True
        cli.main(["run", "--day", "2026-12-18", "--data-dir", str(tmp_path)])
        assert seen["allow_code_mismatch"] is False


def test_an_ordinary_approval_records_an_empty_override(tmp_path, archives, monkeypatch):  # noqa: F811
    _verified_with_priors(monkeypatch)
    lake = tmp_path / "lake"
    run(tmp_path, archives)
    published = run(tmp_path, archives, approval_ref="TICKET-1")
    bundle = json.loads((lake / "audit" / published["run_id"] / "audit_bundle.json").read_text())
    release = json.loads(next((lake / "gold/_releases/dep_date=2026-12-18").iterdir()).read_text())
    assert bundle["code"]["override"] == [] and release["code_override"] == []
