"""The code revision a run was built from, and the check that approval comes from the same checkout."""

import subprocess
from pathlib import Path

from .errors import SafeError

HERE = Path(__file__).resolve().parent


def git_state(cwd: Path | None = None) -> dict:
    """``{"commit": sha, "dirty": bool}`` of the checkout this code runs from, ``None`` for both outside a git checkout.

    Untracked files that are not ignored count as dirty: a new source file changes what the code does.
    """

    def git(*args):
        return subprocess.run(["git", *args], cwd=cwd or HERE, capture_output=True, text=True, timeout=10, check=True).stdout.strip()

    try:
        return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain"))}
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "dirty": None}


def approval_problems(built: dict, current: dict) -> list[str]:
    """Why approving a run built at ``built`` from the checkout ``current`` would not be approving what was tested."""
    problems = []
    if built.get("commit") is None:
        problems.append("the run does not record the code revision it was built from")
    elif built.get("dirty"):
        problems.append(f"the run was built from a dirty checkout (based on {built['commit'][:12]})")
    if current.get("commit") is None:
        problems.append("the revision of the current checkout cannot be determined")
    elif current.get("dirty"):
        problems.append(f"the current checkout is dirty (based on {current['commit'][:12]})")
    if built.get("commit") and current.get("commit") and built["commit"] != current["commit"]:
        problems.append(f"the run was built at {built['commit'][:12]} and the checkout is at {current['commit'][:12]}")
    return problems


def check_approval(built: dict, current: dict, *, allow: bool = False) -> list[str]:
    """Raise unless approval comes from the checkout the run was built from. Returns the problems an override accepted."""
    problems = approval_problems(built, current)
    if problems and not allow:
        raise SafeError("refusing to approve: " + "; ".join(problems) + ". Check out the revision of the build, or pass --allow-code-mismatch to approve anyway (recorded).")
    return problems
