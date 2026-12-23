"""Check, without downloading, that the adsb.lol archives we depend on still exist unchanged.

One HEAD request per asset recorded in ``manifests/ingest/dt=*.json``, comparing the content length
with the size we recorded. A missing or changed asset is a problem. Run it regularly (for example
monthly): adsb.lol makes no promise to keep or leave its archives as they are.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .ingest import release_parts


def head(url: str) -> tuple[int, int | None]:
    """(HTTP status, Content-Length) of a URL after redirects. A 404 is a result, not an error."""
    try:
        with urlopen(Request(url, method="HEAD"), timeout=60) as response:
            length = response.headers.get("Content-Length")
            return response.status, int(length) if length is not None else None
    except HTTPError as error:
        return error.code, None
    except URLError:
        return 0, None


def check_archives(root: Path, probe=None) -> dict:
    """Compare every recorded asset with what the server reports now."""
    probe = probe or head
    checked, problems = 0, []
    for path in sorted((Path(root) / "manifests" / "ingest").glob("dt=*.json")):
        manifest = json.loads(path.read_text())
        assets = manifest.get("assets") or []
        if assets:
            expected = [(a["name"], a["url"], a["size"]) for a in assets]
        else:
            # Older manifests kept only the total size, so the parts are compared as a sum.
            urls = release_parts(manifest["release_tag"])[1]
            expected = [(u.rsplit("/", 1)[-1], u, None) for u in urls]
        total = 0
        for name, url, size in expected:
            checked += 1
            status, length = probe(url)
            if status != 200:
                if size is None and status == 404:
                    continue  # a single-part day has no .ab
                problems.append({"day": manifest["day"], "asset": name, "problem": "MISSING", "status": status})
            elif size is not None and length != size:
                problems.append({"day": manifest["day"], "asset": name, "problem": "CHANGED", "recorded": size, "now": length})
            else:
                total += length or 0
        if not assets and total != manifest["byte_size"]:
            problems.append({"day": manifest["day"], "asset": "all parts", "problem": "CHANGED", "recorded": manifest["byte_size"], "now": total})
    return {"checked": checked, "problems": problems, "ok": not problems}
