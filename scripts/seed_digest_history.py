#!/usr/bin/env python3
"""Write src/airlanelog/seeds/seed_digest_history.toml: for every version of every seed file anywhere in git, the SHA-256 of its bytes and its method digest.

Run when the method digest is introduced or its algorithm changes, at the final revision of the change (it covers every audit bundle written before). Bundles
written after carry their method digests themselves, so the table never needs to grow. It reads every ref of the clone (`git log --all`), so another clone may add
entries for versions that only exist on its branches; it never changes an entry. Usage: python scripts/seed_digest_history.py   (repository root, full history)
"""

import contextlib
import hashlib
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from airlanelog import seedmethod

root = Path(__file__).resolve().parent.parent
seeds = root / "src" / "airlanelog" / "seeds"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, check=True).stdout


table: dict[str, dict[str, str]] = {}
for path in sorted(p for p in seeds.glob("*.toml") if p.name != seedmethod.HISTORY):
    rel = f"src/airlanelog/seeds/{path.name}"
    seen: dict[str, str] = {}
    for commit in git("log", "--all", "--format=%H", "--", rel).decode().split():
        data = git("show", f"{commit}:{rel}")
        with contextlib.suppress(Exception):  # a version that does not parse was never used by a run
            seen[hashlib.sha256(data).hexdigest()] = seedmethod.method_digest(data.decode())
    table[path.name] = seen
lines = ["# Made by scripts/seed_digest_history.py: the SHA-256 of the bytes of every version of each seed in git, and its method digest (airlanelog.seedmethod).", "# Only audit bundles written before method digests existed need it. Do not edit by hand.", ""]
for name, versions in table.items():
    lines.append(f'[versions."{name}"]')
    lines += [f'"{byte}" = "{method}"' for byte, method in sorted(versions.items())]
    lines.append("")
(seeds / seedmethod.HISTORY).write_text("\n".join(lines))
print({k: len(v) for k, v in table.items()})
