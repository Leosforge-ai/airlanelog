"""What has to be true of the public site after a deploy, and the optional check that the private addresses still ask for a sign-in.

The site is public on ``airlanelog.leosforge.xyz``. After a deploy ``check_public`` fetches it the way a visitor does (no cookies, no redirects followed) and says
what is wrong: a page or data file that does not answer 200, a security header that is missing or differs from ``site/public/_headers``, any ``Set-Cookie``, a build
or data file that is not the one just built (so an old deployment, or a cache, is not mistaken for the new one), or a redirect (for example to a login). It waits
for the new build to arrive, because a custom domain takes a few seconds to follow a deploy. A failure here is what triggers the rollback of ``airlanelog daily publish``.

``check_access`` is the old wall check, now optional: the ``pages.dev`` addresses (the project address and each deployment's) are meant to stay behind Cloudflare
Access. If one does not, that is a warning for the operator, never a rollback, because the public site does not depend on it.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

PUBLIC_HOST = "airlanelog.leosforge.xyz"
ACCESS_HOSTS = ["airlanelog.pages.dev"]
ACCESS_PATHS = ["/", "/impressum", "/data/index.json"]
TIMEOUT = 20


@dataclass
class Response:
    status: int
    headers: dict[str, list[str]]  # lower-case name -> every value
    body: bytes
    location: str | None = None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect is an answer to report, not to follow
        return None


def fetch(url: str) -> Response:
    """One GET without cookies, without following redirects, and without compression (so the bytes can be compared with the build)."""
    request = urllib.request.Request(url, headers={"User-Agent": "airlanelog-publiccheck/1", "Accept-Encoding": "identity"})
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            return _response(response.status, response.headers, response.read())
    except urllib.error.HTTPError as error:
        return _response(error.code, error.headers, error.read() if error.fp else b"")
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return Response(0, {}, str(getattr(error, "reason", error)).encode()[:200])


def _response(status: int, headers, body: bytes) -> Response:
    out: dict[str, list[str]] = {}
    for key, value in headers.items():
        out.setdefault(key.lower(), []).append(value)
    return Response(status, out, body, (out.get("location") or [None])[0])


def expected_headers(headers_file: Path) -> dict[str, str]:
    """The headers every page must carry: the ``/*`` block of ``site/public/_headers`` (the CSP among them)."""
    out: dict[str, str] = {}
    inside = False
    for line in Path(headers_file).read_text().splitlines():
        if line and not line[0].isspace():
            inside = line.strip() == "/*"
            continue
        if inside and ":" in line:
            name, value = line.strip().split(":", 1)
            out[name.strip().lower()] = value.strip()
    if "content-security-policy" not in out:
        raise ValueError("site/public/_headers has no Content-Security-Policy for /*")
    return out


def _sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


# Cloudflare's bot detection on the zone (Bot Fight Mode / JavaScript detections) appends one inline script to every HTML answer, just before </body>.
# It is not part of the build, it differs on every request, and the site's CSP (script-src 'self') blocks it. Only this one script is removed before an HTML
# page is compared, and only when ALL of this holds: it is the complete, literal text of the script as Cloudflare sent it on 2026-12-25 (the only things that may
# differ are the ray id, 16 hex digits, which appears twice and must be the same both times, and the base64 timestamp token), it is a single script, and it
# stands directly before the final </body></html> of the page. A script with other statements, another path, a second copy, a changed template or any other
# place is not recognised, so the page differs from the build and the check fails. If Cloudflare changes its script the check fails too (safe); update _CF_PIECES
# from a real answer then, after looking at what the new script does.
_CF_PIECES = ('<script>(function(){function c(){var b=a.contentDocument||(a.contentWindow&&a.contentWindow.document);if(b){var d=b.createElement(\'script\');d.innerHTML="window.__CF$cv$params={r:\'', "',t:'", "'};var l=window.parent.location,o;try{o=new URL(l.origin).origin}catch(e){try{o=new URL(new URL(l.href).origin).origin}catch(e){o=''}}var u='/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=", '\',a=document.createElement(\'script\');a.src=o?new URL(u,o).href:u;document.getElementsByTagName(\'head\')[0].appendChild(a);";b.getElementsByTagName(\'head\')[0].appendChild(d)}}if(document.body){var a=document.createElement(\'iframe\');a.height=1;a.width=1;a.style.position=\'absolute\';a.style.top=0;a.style.left=0;a.style.border=\'none\';a.style.visibility=\'hidden\';document.body.appendChild(a);if(\'loading\'!==document.readyState)c();else if(window.addEventListener)document.addEventListener(\'DOMContentLoaded\',c);else{var e=document.onreadystatechange||function(){};document.onreadystatechange=function(b){e(b);\'loading\'!==document.readyState&&(document.onreadystatechange=e,c())}}}})();</script>')
_CF_INJECTION = re.compile(
    (re.escape(_CF_PIECES[0]) + r"(?P<ray>[0-9a-f]{16})" + re.escape(_CF_PIECES[1]) + r"[A-Za-z0-9+/]{8,64}={0,2}" + re.escape(_CF_PIECES[2]) + r"(?P=ray)"
     + re.escape(_CF_PIECES[3]) + r"(?=</body>\s*</html>\s*\Z)").encode()
)


def strip_cloudflare_injection(body: bytes) -> tuple[bytes, bool]:
    """The HTML without Cloudflare's bot-detection script, and whether it was there."""
    out, n = _CF_INJECTION.subn(b"", body, count=1)
    return out, bool(n)


# Cloudflare Web Analytics (automatic setup of the Pages project) adds its beacon to every HTML answer. The text below is what Cloudflare added to the
# SeaLaneLog site on 2026-12-25: a comment, one external script with exactly these attributes, the same comment, in this order. Only the site token, 32 hex
# characters, may differ. It is ignored only as a single copy standing directly before the final </body></html> of the page (after Cloudflare's bot-detection script
# is taken out, which stands between the two). Any other attribute, host, token shape, place or second copy is not recognised and fails the comparison. The
# CSP allows exactly this script host (see site/public/_headers). If Cloudflare changes the text the check fails (safe); look at the new text, then update this.
_BEACON_PIECES = (
    "<!-- Cloudflare Pages Analytics --><script defer src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{\"token\": \"",
    "\"}'></script><!-- Cloudflare Pages Analytics -->",
)
_BEACON = re.compile((re.escape(_BEACON_PIECES[0]) + r"[0-9a-f]{32}" + re.escape(_BEACON_PIECES[1]) + r"(?=</body>\s*</html>\s*\Z)").encode())


def strip_web_analytics_beacon(body: bytes) -> tuple[bytes, bool]:
    """The HTML without the Cloudflare Web Analytics beacon, and whether it was there. Call it after ``strip_cloudflare_injection``."""
    out, n = _BEACON.subn(b"", body, count=1)
    return out, bool(n)


def _once(host: str, dist: Path, expected: dict[str, str], get: Callable[[str], Response], notes: set[str] | None = None) -> list[str]:
    """Every problem found in one pass over the site. ``notes`` collects things worth knowing that are not problems."""
    problems: list[str] = []
    notes = notes if notes is not None else set()
    built_index = (dist / "index.html").read_bytes()
    asset = re.search(rb'/assets/index-[A-Za-z0-9_-]+\.js', built_index)
    built_data = (dist / "data" / "index.json").read_bytes()
    routes = sorted((dist / "data" / "routes").glob("*.json"))
    pages = [
        ("/", built_index), ("/impressum", built_index), ("/datenschutz", built_index), ("/contact", built_index),
        ("/data/index.json", built_data), ("/data/meta.json", (dist / "data" / "meta.json").read_bytes()), ("/data/search.json", (dist / "data" / "search.json").read_bytes()),
        ("/favicon.svg", (dist / "favicon.svg").read_bytes()), ("/social-preview.png", (dist / "social-preview.png").read_bytes()),
        ("/theme-init.js", (dist / "theme-init.js").read_bytes()),
    ]
    if routes:  # a route page is index.html for every key (the static host's fallback); the data file of the same key has to be there too
        pages += [(f"/route/{routes[0].stem}", built_index), (f"/data/routes/{routes[0].name}", routes[0].read_bytes())]
    if asset:
        pages.append((asset.group(0).decode(), (dist / asset.group(0).decode().lstrip("/")).read_bytes()))
    else:
        problems.append("the built index.html names no /assets/index-*.js")
    for path, built in pages:
        r = get(f"https://{host}{path}")
        if r.status == 0:
            problems.append(f"{path}: no answer ({r.body.decode(errors='replace')})")
            continue
        if 300 <= r.status < 400:
            problems.append(f"{path}: redirects ({r.status}) to {r.location}")
            continue
        if r.status != 200:
            problems.append(f"{path}: HTTP {r.status}, expected 200")
            continue
        body = r.body
        if built is built_index:
            body, injected = strip_cloudflare_injection(body)
            body, beacon = strip_web_analytics_beacon(body)
            if beacon:
                notes.add("Cloudflare Web Analytics adds its beacon script to every HTML page; the CSP allows exactly that host, and it is ignored in the comparison")
            if injected:
                notes.add("Cloudflare appends its bot-detection script to every HTML page (a zone setting); the CSP blocks it, and it is ignored in the comparison")
        if _sha(body) != _sha(built):
            problems.append(f"{path}: not the file just built (an older deployment or a cache is answering)")
        if "set-cookie" in r.headers:
            problems.append(f"{path}: sets a cookie")
        for name, want in expected.items():
            got = r.headers.get(name)
            if not got:
                problems.append(f"{path}: header {name} is missing")
            elif got[0].strip() != want:
                problems.append(f"{path}: header {name} differs from site/public/_headers")
    return problems


def data_date(dist: Path) -> dict:
    """The date range and update time of the data that was built, for the report."""
    window = json.loads((dist / "data" / "index.json").read_text())["window"]
    return {"start": window["start"], "end": window["end"], "updated_at": window.get("updated_at")}


def check_public(
    dist: Path, *, host: str = PUBLIC_HOST, headers_file: Path | None = None, get: Callable[[str], Response] | None = None, wait: float = 90.0, interval: float = 5.0,
    sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
) -> dict:
    """Fetch the public site and compare it with the build. Repeats for up to ``wait`` seconds while the answer is not yet the new build; any other problem
    is final at once. Returns ``{"ok", "problems", "data", "host", "waited"}``."""
    dist, get = Path(dist), get or fetch
    expected = expected_headers(headers_file or dist / "_headers")
    start = clock()
    while True:
        notes: set[str] = set()
        problems = _once(host, dist, expected, get, notes)
        waiting = problems and all("not the file just built" in p for p in problems)
        if not problems or not waiting or clock() - start >= wait:
            return {"ok": not problems, "problems": problems, "host": host, "data": data_date(dist), "waited": round(clock() - start, 1), "notes": sorted(notes)}
        sleep(interval)


def check_access(hosts: list[str], *, paths: list[str] = ACCESS_PATHS, get: Callable[[str], Response] | None = None) -> list[str]:
    """Warnings for every address that does not answer 302 to Cloudflare Access without a cookie. An empty list means they all still ask for a sign-in."""
    get = get or fetch
    warnings = []
    for host in hosts:
        for path in paths:
            r = get(f"https://{host}{path}")
            if r.status == 302 and r.location and re.match(r"https://[a-z0-9.-]*\.cloudflareaccess\.com/", r.location):
                continue
            warnings.append(f"{host}{path} no longer asks for a sign-in (HTTP {r.status}); it was meant to stay behind Cloudflare Access")
    return warnings
