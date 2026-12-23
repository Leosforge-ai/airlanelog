"""Find the adsb.lol release of a day and check that the archive is complete.

adsb.lol promises no availability. A day can be missing, short, or published under another tag:
``-prod-0`` normally, ``-prod-0tmp`` for 2025-05-28 to 2025-06-10 and ``-staging-0`` as the documented
fallback when prod looks short. Late December days also live in the next year's repository.
Every lookup is recorded in the day manifest, so a fallback is never silent.
"""

from __future__ import annotations

import json
import re
import statistics
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from .errors import SafeError

SUFFIXES = ("prod-0", "prod-0tmp", "staging-0")
EXPECTED_TRACE_FOLDERS = 256
# A day below half the median of the days already held, or below this floor, looks cut short.
MIN_RELATIVE_SIZE = 0.5
MIN_ABSOLUTE_BYTES = 400_000_000
TRAILING_DAYS = 14
UA = {"User-Agent": "airlanelog/0.2 (+https://github.com/; archive check)", "Accept": "application/vnd.github+json"}


def tag_for(day: date, suffix: str) -> str:
    return f"v{day:%Y.%m.%d}-planes-readsb-{suffix}"


def day_of_tag(tag: str) -> date:
    m = re.fullmatch(r"v(\d{4})\.(\d{2})\.(\d{2})-planes-readsb-(?:prod-\d+|prod-0tmp|staging-\d+)", tag)
    if not m:
        raise ValueError("invalid release tag")
    return date(int(m[1]), int(m[2]), int(m[3]))


def fetch_json(url: str):
    """GET a GitHub API document. A 404 means the release does not exist."""
    try:
        with urlopen(Request(url, headers=UA), timeout=60) as response:
            return json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def resolve_release(day: date, fetch=fetch_json) -> dict:
    """The first release found in the order prod-0, prod-0tmp, staging-0.

    Returns the tag asked for, the tag used, the fallback name (None for prod-0) and every asset
    with its size and the GitHub digest where one exists.
    """
    for suffix in SUFFIXES:
        tag = tag_for(day, suffix)
        for year in (day.year, day.year + 1):
            release = fetch(f"https://api.github.com/repos/adsblol/globe_history_{year}/releases/tags/{tag}")
            if not release:
                continue
            assets = [
                {
                    "name": a["name"],
                    "size": a["size"],
                    "github_sha256": (a.get("digest") or "").removeprefix("sha256:") or None,
                    "url": a["browser_download_url"],
                }
                for a in release.get("assets", [])
                if a["name"].startswith(tag) and re.search(r"\.tar(\.[a-z]{2})?$", a["name"])
            ]
            if not assets:
                raise SafeError(f"release {tag} has no archive asset")
            assets.sort(key=lambda a: a["name"])
            if len(assets) > 1:
                letters = [a["name"][-2:] for a in assets]
                if letters != [chr(97 + i // 26) + chr(97 + i % 26) for i in range(len(letters))]:
                    raise SafeError(f"release {tag} has missing or unordered parts")
            return {
                "tag_requested": tag_for(day, SUFFIXES[0]),
                "tag_used": tag,
                "fallback": None if suffix == SUFFIXES[0] else suffix,
                "repository": f"adsblol/globe_history_{year}",
                "assets": assets,
            }
    raise SafeError(f"no adsb.lol release found for {day} (tried {', '.join(SUFFIXES)})")


def quality(size: int, folders: int, held_sizes: list[int]) -> dict:
    """Judge a streamed archive. ``held_sizes`` are the sizes of days already ingested."""
    recent = held_sizes[-TRAILING_DAYS:]
    median = statistics.median(recent) if len(recent) >= 3 else None
    reasons = []
    if median is not None and size < MIN_RELATIVE_SIZE * median:
        reasons.append("SMALLER_THAN_HALF_OF_RECENT_DAYS")
    if size < MIN_ABSOLUTE_BYTES:
        reasons.append("BELOW_ABSOLUTE_FLOOR")
    if folders < EXPECTED_TRACE_FOLDERS:
        reasons.append("MISSING_TRACE_FOLDERS")
    return {
        "size_bytes": size,
        "median_recent_bytes": median,
        "trace_folders": folders,
        "expected_trace_folders": EXPECTED_TRACE_FOLDERS,
        "ok": not reasons,
        "reasons": reasons,
    }


def held_sizes(root: Path) -> list[int]:
    out = []
    for path in sorted((Path(root) / "manifests" / "ingest").glob("dt=*.json")):
        try:
            out.append(int(json.loads(path.read_text())["byte_size"]))
        except (OSError, ValueError, KeyError):
            continue
    return out
