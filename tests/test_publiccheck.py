"""The public-site check after a deploy: what a visitor gets against what was built, and the optional check that the private addresses still ask for a sign-in."""

import json
from pathlib import Path

import pytest

from airlanelog import cli, publiccheck
from airlanelog.publiccheck import (
    Response,
    check_access,
    check_public,
    expected_headers,
)

ROOT = Path(__file__).resolve().parent.parent
HEADERS = {
    "content-security-policy": "default-src 'self'; img-src 'self' data:; script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
    "referrer-policy": "no-referrer", "x-content-type-options": "nosniff", "permissions-policy": "camera=(), microphone=()",
}
HEADERS_FILE = "/*\n  " + "\n  ".join(f"{k}: {v}" for k, v in HEADERS.items()) + "\n/data/*\n  Cache-Control: no-cache\n"


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "data" / "routes").mkdir(parents=True)
    (d / "index.html").write_text('<html><script src="/assets/index-AbC123.js"></script></html>')
    (d / "assets" / "index-AbC123.js").write_text("console.log(1)")
    (d / "data" / "index.json").write_text(json.dumps({"window": {"start": "2026-12-18", "end": "2026-12-23", "days": 6, "updated_at": "2026-12-25T08:28:22+00:00"}}))
    (d / "data" / "meta.json").write_text('{"meta":1}')
    (d / "data" / "search.json").write_text('{"search":1}')
    (d / "data" / "routes" / "EDDF-EGLL.json").write_text('{"route":1}')
    (d / "favicon.svg").write_text("<svg/>")
    (d / "social-preview.png").write_bytes(b"\x89PNG-image")
    (d / "theme-init.js").write_text("/* theme */")
    (d / "_headers").write_text(HEADERS_FILE)
    return d


class Site:
    """A stand-in for the deployed site: serves the build's files with the headers, and can be told to misbehave."""

    def __init__(self, dist, *, override=None, headers=None, stale_for=0):
        self.dist, self.override, self.headers, self.stale_for, self.calls = dist, override or {}, headers if headers is not None else dict(HEADERS), stale_for, 0

    def __call__(self, url):
        path = url.split("://", 1)[1].split("/", 1)[1]
        path = "/" + path
        if path in self.override:
            return self.override[path]
        self.calls += 1
        file = self.dist / (path.lstrip("/") or "index.html")
        body = file.read_bytes() if file.is_file() else (self.dist / "index.html").read_bytes()  # the static host's fallback for page routes
        if self.calls <= self.stale_for * 20 and path in ("/", "/data/index.json"):
            body = b"an older deployment"
        return Response(200, {k: [v] for k, v in self.headers.items()}, body)


def run(dist, site, **kw):
    clock = {"t": 0.0}
    return check_public(dist, get=site, sleep=lambda s: clock.__setitem__("t", clock["t"] + s), clock=lambda: clock["t"], **kw)


def test_the_public_site_that_is_the_build_with_its_headers_and_no_cookie_passes_and_reports_the_data_date(dist):
    result = run(dist, Site(dist))
    assert result["ok"] and result["problems"] == [] and result["host"] == "airlanelog.leosforge.xyz"
    assert result["data"] == {"start": "2026-12-18", "end": "2026-12-23", "updated_at": "2026-12-25T08:28:22+00:00"}


def test_the_headers_come_from_the_headers_file_of_the_site_and_the_real_one_has_the_csp():
    real = expected_headers(ROOT / "site" / "public" / "_headers")
    assert "default-src 'self'" in real["content-security-policy"] and real["x-content-type-options"] == "nosniff" and real["referrer-policy"] == "no-referrer"
    assert "cache-control" not in real, "only the /* block counts, not the /data/* one"


def test_a_page_or_data_file_that_does_not_answer_200_fails(dist):
    site = Site(dist, override={"/data/meta.json": Response(404, {}, b"nope"), "/impressum": Response(503, {}, b""), "/favicon.svg": Response(0, {}, b"timed out")})
    problems = run(dist, site)["problems"]
    assert "/data/meta.json: HTTP 404, expected 200" in problems and "/impressum: HTTP 503, expected 200" in problems and any(p.startswith("/favicon.svg: no answer") for p in problems)


def test_a_redirect_to_a_login_is_a_failure_not_a_success(dist):
    site = Site(dist, override={"/": Response(302, {}, b"", "https://team.cloudflareaccess.com/cdn-cgi/access/login")})
    assert "/: redirects (302) to https://team.cloudflareaccess.com/cdn-cgi/access/login" in run(dist, site)["problems"]


def test_a_missing_or_changed_security_header_and_any_cookie_fail(dist):
    headers = {k: v for k, v in HEADERS.items() if k != "x-content-type-options"}
    headers["content-security-policy"] = "default-src *"
    problems = run(dist, Site(dist, headers=headers))["problems"]
    assert "/: header x-content-type-options is missing" in problems and "/: header content-security-policy differs from site/public/_headers" in problems
    cookie = Response(200, {**{k: [v] for k, v in HEADERS.items()}, "set-cookie": ["a=b"]}, (dist / "index.html").read_bytes())
    assert "/: sets a cookie" in run(dist, Site(dist, override={"/": cookie}))["problems"]


def test_a_file_that_is_not_the_one_just_built_fails_after_waiting_for_it(dist):
    site = Site(dist, stale_for=10_000)
    result = run(dist, site, wait=30, interval=5)
    assert not result["ok"] and result["waited"] >= 30 and "/: not the file just built (an older deployment or a cache is answering)" in result["problems"]
    assert "/data/index.json: not the file just built (an older deployment or a cache is answering)" in result["problems"], "the data date of an old deployment is caught too"


def test_a_new_build_that_arrives_late_is_waited_for(dist):
    site = Site(dist, stale_for=1)
    result = run(dist, site, wait=60, interval=5)
    assert result["ok"] and 0 < result["waited"] < 60


def test_a_problem_that_waiting_cannot_fix_is_reported_at_once(dist):
    site = Site(dist, override={"/data/meta.json": Response(404, {}, b"")})
    result = run(dist, site, wait=60, interval=5)
    assert not result["ok"] and result["waited"] == 0


def test_the_private_addresses_are_expected_behind_access_and_a_change_is_only_a_warning(dist):
    gate = Response(302, {}, b"", "https://team.cloudflareaccess.com/cdn-cgi/access/login/x")
    assert check_access(["airlanelog.pages.dev", "abc12345.airlanelog.pages.dev"], get=lambda url: gate) == []
    warnings = check_access(["abc12345.airlanelog.pages.dev"], get=lambda url: Response(200, {}, b"<html>"))
    assert len(warnings) == 3 and "abc12345.airlanelog.pages.dev/ no longer asks for a sign-in (HTTP 200)" in warnings[0]
    assert check_access(["x.airlanelog.pages.dev"], get=lambda url: Response(302, {}, b"", "https://evil.example/login"))[0].endswith("stay behind Cloudflare Access")


def test_the_command_line_exits_1_for_a_failed_public_check_and_0_for_the_access_warning(dist, monkeypatch, capsys):
    monkeypatch.setattr(publiccheck, "fetch", Site(dist, override={"/data/index.json": Response(404, {}, b"")}))
    monkeypatch.setattr(publiccheck.time, "sleep", lambda s: None)
    assert cli.main(["check-public", "--dist", str(dist), "--wait", "0"]) == 1
    assert "/data/index.json: HTTP 404" in capsys.readouterr().out
    monkeypatch.setattr(publiccheck, "fetch", Site(dist))
    assert cli.main(["check-public", "--dist", str(dist), "--wait", "0"]) == 0
    capsys.readouterr()
    monkeypatch.setattr(publiccheck, "fetch", lambda url: Response(200, {}, b""))
    assert cli.main(["check-access", "abc12345.airlanelog.pages.dev"]) == 0
    assert "WARNING airlanelog.pages.dev/ no longer asks for a sign-in" in capsys.readouterr().err


# The script Cloudflare's bot detection appended to the HTML of airlanelog.leosforge.xyz on 2026-12-25 (the first real public check failed on it).
CF_INJECTION = '<script>(function(){function c(){var b=a.contentDocument||(a.contentWindow&&a.contentWindow.document);if(b){var d=b.createElement(\'script\');d.innerHTML="window.__CF$cv$params={r:\'a6f993e7ceb24256\',t:\'MTc5ODIxOTg2OQ==\'};var l=window.parent.location,o;try{o=new URL(l.origin).origin}catch(e){try{o=new URL(new URL(l.href).origin).origin}catch(e){o=\'\'}}var u=\'/cdn-cgi/challenge-platform/scripts/jsd/main.js?ray=a6f993e7ceb24256\',a=document.createElement(\'script\');a.src=o?new URL(u,o).href:u;document.getElementsByTagName(\'head\')[0].appendChild(a);";b.getElementsByTagName(\'head\')[0].appendChild(d)}}if(document.body){var a=document.createElement(\'iframe\');a.height=1;a.width=1;a.style.position=\'absolute\';a.style.top=0;a.style.left=0;a.style.border=\'none\';a.style.visibility=\'hidden\';document.body.appendChild(a);if(\'loading\'!==document.readyState)c();else if(window.addEventListener)document.addEventListener(\'DOMContentLoaded\',c);else{var e=document.onreadystatechange||function(){};document.onreadystatechange=function(b){e(b);\'loading\'!==document.readyState&&(document.onreadystatechange=e,c())}}}})();</script>'


def test_cloudflares_bot_detection_script_before_body_end_is_ignored_and_reported_anything_else_still_fails(dist):
    page = '<html><body><script src="/assets/index-AbC123.js"></script></body></html>'
    (dist / "index.html").write_text(page)
    injected = page.replace("</body>", CF_INJECTION + "</body>").encode()
    html = {p: Response(200, {k: [v] for k, v in HEADERS.items()}, injected) for p in ("/", "/impressum", "/datenschutz", "/route/EDDF-EGLL")}
    result = run(dist, Site(dist, override=html))
    assert result["ok"], result["problems"]
    assert any("bot-detection script" in n for n in result["notes"])
    # the same script anywhere else, another inline script, or a changed page is still a failure
    for body in (page.replace("<body>", "<body>" + CF_INJECTION), page.replace("</body>", "<script>alert(1)</script></body>"), injected.decode().replace("index-AbC123", "index-Old999")):
        bad = {p: Response(200, {k: [v] for k, v in HEADERS.items()}, body.encode()) for p in html}
        assert not run(dist, Site(dist, override=bad), wait=0)["ok"]
    assert publiccheck.strip_cloudflare_injection(injected) == (page.encode(), True)
