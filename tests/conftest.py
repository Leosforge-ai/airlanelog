import pytest

from airlanelog import codeversion

CLEAN = {"commit": "a" * 40, "dirty": False}


@pytest.fixture(autouse=True)
def fixed_checkout(monkeypatch):
    """Tests must not depend on the state of the checkout they run in. Tests of the check itself change this."""
    monkeypatch.setattr(codeversion, "git_state", lambda cwd=None: dict(CLEAN))
