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
        self.urls = getattr(self, "urls", []) + [url]
        path = path.split("?")[0]  # a query string changes nothing for a static host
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
    assert "default-src 'self'" in real["content-security-policy"] and real["x-content-type-options"] == "nosniff" and real["referrer-policy"] == "same-origin"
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


PAGE = '<html><body><script src="/assets/index-AbC123.js"></script>\n</body>\n</html>\n'


def inject(page=PAGE, script=CF_INJECTION):
    return page.replace("</body>", script + "</body>")


def pages(dist, body, paths=("/", "/impressum", "/datenschutz", "/contact", "/route/EDDF-EGLL"), headers=None):
    (dist / "index.html").write_text(PAGE)
    return {p: Response(200, {k: [v] for k, v in (headers or HEADERS).items()}, body.encode() if isinstance(body, str) else body) for p in paths}


def test_cloudflares_bot_detection_script_before_the_end_of_the_page_is_ignored_and_reported(dist):
    result = run(dist, Site(dist, override=pages(dist, inject())))
    assert result["ok"], result["problems"]
    assert any("bot-detection script" in n for n in result["notes"])
    # it differs on every request: another ray id and token are the same script
    other = CF_INJECTION.replace("a6f993e7ceb24256", "0123456789abcdef").replace("MTc5ODIxOTg2OQ==", "QUJDREVGR0hJSktM")
    assert run(dist, Site(dist, override=pages(dist, inject(script=other))))["ok"]
    assert publiccheck.strip_cloudflare_injection(inject().encode()) == (PAGE.encode(), True)
    assert publiccheck.strip_cloudflare_injection(PAGE.encode()) == (PAGE.encode(), False)


def _lookalikes():
    ray = "a6f993e7ceb24256"
    return {
        "the same markers around other code": '<script>(function(){alert(1);window.__CF$cv$params={r:\'x\'};var u=\'/cdn-cgi/challenge-platform/\';})();</script>',
        "one character of the real script changed": CF_INJECTION.replace("o=\'\'}}", "o=\'x\'}}", 1),
        "an extra statement inside": CF_INJECTION.replace("(function(){", "(function(){fetch(\'//evil.example\');", 1),
        "two different ray ids": CF_INJECTION.replace(ray, "0123456789abcdef", 1),
        "a ray id that is not 16 hex digits": CF_INJECTION.replace(ray, "XYZ"),
        "another script path": CF_INJECTION.replace("scripts/jsd/main.js", "scripts/jsd/evil.js"),
        "a script tag with an attribute": CF_INJECTION.replace("<script>", '<script nonce="1">', 1),
        "a script that is not closed in place": CF_INJECTION.replace("</script>", "</script ><b>"),
    }


@pytest.mark.parametrize("name", list(_lookalikes()))
def test_a_lookalike_of_the_cloudflare_script_is_not_ignored(dist, name):
    script = _lookalikes()[name]
    result = run(dist, Site(dist, override=pages(dist, inject(script=script))), wait=0)
    assert not result["ok"] and "/: not the file just built (an older deployment or a cache is answering)" in result["problems"] and result["notes"] == []


@pytest.mark.parametrize(
    "case",
    ["two copies", "after <body>", "in the head", "other content before </body>", "content after </html>", "a second script before </body>", "a changed page", "a stale build"],
)
def test_the_real_script_in_the_wrong_place_or_with_anything_else_is_not_ignored(dist, case):
    if case == "two copies":
        body = inject(script=CF_INJECTION + CF_INJECTION)
    elif case == "after <body>":
        body = PAGE.replace("<body>", "<body>" + CF_INJECTION)
    elif case == "in the head":
        body = PAGE.replace("<html>", "<html><head>" + CF_INJECTION + "</head>")
    elif case == "other content before </body>":
        body = inject().replace("</body>", "<p>hello</p></body>")
    elif case == "content after </html>":
        body = inject() + "<!-- extra -->"
    elif case == "a second script before </body>":
        body = inject(script=CF_INJECTION + "<script>alert(1)</script>")
    elif case == "a changed page":
        body = inject().replace("index-AbC123", "index-Other9")
    else:
        body = inject().replace("<html>", "<html><!-- an older build -->")
    result = run(dist, Site(dist, override=pages(dist, body)), wait=0)
    assert not result["ok"] and "/: not the file just built (an older deployment or a cache is answering)" in result["problems"]


def test_the_script_is_ignored_only_on_html_pages_and_does_not_hide_a_missing_header_or_a_cookie(dist):
    # on a data file or the program file the same text is a difference
    (dist / "data" / "meta.json").write_text('{"meta":1}')
    data = Response(200, {k: [v] for k, v in HEADERS.items()}, b'{"meta":1}' + CF_INJECTION.encode())
    assert "/data/meta.json: not the file just built (an older deployment or a cache is answering)" in run(dist, Site(dist, override={**pages(dist, inject()), "/data/meta.json": data}), wait=0)["problems"]
    asset = Response(200, {k: [v] for k, v in HEADERS.items()}, b"console.log(1)" + CF_INJECTION.encode())
    assert any(p.startswith("/assets/index-AbC123.js: not the file") for p in run(dist, Site(dist, override={**pages(dist, inject()), "/assets/index-AbC123.js": asset}), wait=0)["problems"])
    # a header that is missing, or a cookie, still fails while the injection is ignored
    no_header = {k: v for k, v in HEADERS.items() if k != "referrer-policy"}
    assert "/: header referrer-policy is missing" in run(dist, Site(dist, override=pages(dist, inject(), headers=no_header)), wait=0)["problems"]
    cookie = {p: Response(200, {**{k: [v] for k, v in HEADERS.items()}, "set-cookie": ["__cf_bm=1"]}, inject().encode()) for p in ("/",)}
    result = run(dist, Site(dist, override={**pages(dist, inject()), **cookie}), wait=0)
    assert "/: sets a cookie" in result["problems"] and not result["ok"]


def test_the_note_about_the_cloudflare_script_reaches_the_publish_report(dist):
    assert run(dist, Site(dist, override=pages(dist, inject())))["notes"] == [
        "Cloudflare appends its bot-detection script to every HTML page (a zone setting); the CSP blocks it, and it is ignored in the comparison"
    ]


# The Web Analytics beacon as Cloudflare's automatic setup injects it (the token is a made-up one). With manual setup and a consent banner it must never be served.
TOKEN = "0123456789abcdef0123456789abcdef"
BEACON = f"<!-- Cloudflare Pages Analytics --><script defer src='https://static.cloudflareinsights.com/beacon.min.js' data-cf-beacon='{{\"token\": \"{TOKEN}\"}}'></script><!-- Cloudflare Pages Analytics -->"
BEACON_PROBLEM = "/: the served page carries the Web Analytics beacon: automatic setup is still on in Cloudflare and injects it before any consent (switch it off; the site loads the beacon itself after Accept)"


@pytest.mark.parametrize("where", ["before the bot script", "alone", "twice", "in the head", "after the bot script"])
def test_an_injected_web_analytics_beacon_fails_the_check_with_its_own_message(dist, where):
    body = {
        "before the bot script": PAGE.replace("</body>", BEACON + CF_INJECTION + "</body>"),
        "alone": PAGE.replace("</body>", BEACON + "</body>"),
        "twice": PAGE.replace("</body>", BEACON + BEACON + CF_INJECTION + "</body>"),
        "in the head": PAGE.replace("<html>", "<html><head>" + BEACON + "</head>"),
        "after the bot script": PAGE.replace("</body>", CF_INJECTION + BEACON + "</body>"),
    }[where]
    result = run(dist, Site(dist, override=pages(dist, body)), wait=0)
    assert not result["ok"]
    assert BEACON_PROBLEM in result["problems"]


def test_a_page_without_the_beacon_passes_and_the_beacon_is_not_a_note(dist):
    result = run(dist, Site(dist, override=pages(dist, inject())))
    assert result["ok"], result["problems"]
    assert not any("Web Analytics" in n for n in result["notes"])


def test_the_beacon_on_a_data_file_is_a_difference_too(dist):
    (dist / "data" / "meta.json").write_text('{"meta":1}')
    data = Response(200, {k: [v] for k, v in HEADERS.items()}, b'{"meta":1}' + BEACON.encode())
    assert "/data/meta.json: not the file just built (an older deployment or a cache is answering)" in run(dist, Site(dist, override={**pages(dist, inject()), "/data/meta.json": data}), wait=0)["problems"]

class PagesSite(Site):
    """Serves like Cloudflare Pages with the seo-pages build: a page's own .html file, app.html for /route/*, and 404.html with 404 for the rest."""

    def __init__(self, dist, *, unknown_status=404, **kw):
        super().__init__(dist, **kw)
        self.unknown_status = unknown_status

    def __call__(self, url):
        path = "/" + url.split("://", 1)[1].split("/", 1)[1].split("?")[0]
        rel = path.lstrip("/")
        for candidate in (rel or "index.html", f"{rel}.html"):
            if rel and (self.dist / candidate).is_file() or not rel:
                return Response(200, {k: [v] for k, v in self.headers.items()}, (self.dist / candidate).read_bytes())
        if path.startswith("/route/"):
            return Response(200, {k: [v] for k, v in self.headers.items()}, (self.dist / "app.html").read_bytes())
        return Response(self.unknown_status, {k: [v] for k, v in self.headers.items()}, (self.dist / "404.html").read_bytes())


@pytest.fixture
def seo_dist(dist):
    for name in ("impressum", "datenschutz", "contact"):
        (dist / f"{name}.html").write_text(f'<html><title>{name}</title><script src="/assets/index-AbC123.js"></script></html>')
    (dist / "app.html").write_text('<html><title>shell</title><script src="/assets/index-AbC123.js"></script></html>')
    (dist / "404.html").write_text('<html><meta name="robots" content="noindex"><script src="/assets/index-AbC123.js"></script></html>')
    return dist


def test_a_build_with_page_files_is_compared_page_by_page_and_unknown_paths_must_answer_404(seo_dist):
    assert run(seo_dist, PagesSite(seo_dist))["problems"] == []
    # the host still serving index.html for every page (an old deployment) is caught
    stale = run(seo_dist, Site(seo_dist), wait=0)
    assert any(p.startswith("/impressum: not the file just built") for p in stale["problems"])
    assert any(p.startswith("/route/EDDF-EGLL: not the file just built") for p in stale["problems"])
    # unknown paths answered with 200 (404.html missing on the host, or a catch-all rewrite) are a problem
    soft = run(seo_dist, PagesSite(seo_dist, unknown_status=200), wait=0)
    assert any("expected 404" in p for p in soft["problems"])


# --- edge-cache staleness on unchanged static files (25 December: new _headers, three unchanged files still carried the old headers from Cloudflare's cache) ---

OLD = {"content-security-policy": "default-src 'self'; script-src 'self'", "referrer-policy": "no-referrer", "x-content-type-options": "nosniff", "permissions-policy": "camera=(), microphone=()"}


class StaleEdge(Site):
    """The new build is served, but the plain address of some static files answers from the cache with old headers (``stale_polls`` times, or for ever);
    an address with a query string nobody asked for before gets the right headers, as on Cloudflare."""

    def __init__(self, dist, stale_paths=("/favicon.svg", "/social-preview.png", "/theme-init.js"), stale_polls=10**9, fresh_also_stale=(), **kw):
        super().__init__(dist, **kw)
        self.stale_paths, self.stale_polls, self.fresh_also_stale, self.plain = set(stale_paths), stale_polls, set(fresh_also_stale), {}

    def __call__(self, url):
        r = super().__call__(url)
        path = "/" + url.split("://", 1)[1].split("/", 1)[1].split("?")[0]
        fresh = "?" in url
        if path in self.override:
            return r
        if path in self.fresh_also_stale:
            return Response(r.status, {k: [v] for k, v in OLD.items()}, r.body)
        if path in self.stale_paths and not fresh:
            self.plain[path] = self.plain.get(path, 0) + 1
            if self.plain[path] <= self.stale_polls:
                return Response(r.status, {k: [v] for k, v in OLD.items()}, r.body)
        return r


def test_old_headers_on_unchanged_files_from_the_edge_cache_are_a_warning_and_never_a_failure(dist):
    site = StaleEdge(dist)
    result = run(dist, site, wait=15, interval=5)
    assert result["ok"] and result["problems"] == [], result["problems"]
    assert len(result["warnings"]) == 3 and all("served from the edge cache with old headers" in w and "a fresh request gets the right ones" in w for w in result["warnings"])
    assert {w.split(":")[0] for w in result["warnings"]} == {"/favicon.svg", "/social-preview.png", "/theme-init.js"}
    assert result["waited"] >= 15, "it waited for the cache to clear before giving up"
    fresh = [u for u in site.urls if "?airlanelog-check=" in u]
    assert fresh and all(u.startswith("https://airlanelog.leosforge.xyz/") for u in fresh), "a cache-busting query string is used to look"
    assert len(set(fresh)) == len(fresh), "a new query string every time, so no cache can answer"


def test_old_headers_that_clear_while_waiting_end_without_a_warning(dist):
    result = run(dist, StaleEdge(dist, stale_polls=2), wait=60, interval=5)
    assert result["ok"] and result["warnings"] == [] and result["problems"] == [] and 0 < result["waited"] < 60


def test_wrong_headers_that_a_fresh_request_also_gets_are_a_real_failure(dist):
    result = run(dist, StaleEdge(dist, fresh_also_stale=("/favicon.svg",)), wait=0)
    assert not result["ok"] and "/favicon.svg: header content-security-policy differs from site/public/_headers" in result["problems"]
    assert not any("/favicon.svg" in w for w in result["warnings"]), "this one is not cache staleness"
    assert any("/social-preview.png" in w for w in result["warnings"]), "the others stay warnings"


def test_stale_headers_do_not_hide_a_stale_body_a_cookie_or_a_missing_page(dist):
    cookie = Response(200, {**{k: [v] for k, v in OLD.items()}, "set-cookie": ["a=b"]}, (dist / "favicon.svg").read_bytes())
    assert "/favicon.svg: sets a cookie" in run(dist, StaleEdge(dist, override={"/favicon.svg": cookie}), wait=0)["problems"]
    body = Response(200, {k: [v] for k, v in OLD.items()}, b"<svg>an older file</svg>")
    result = run(dist, StaleEdge(dist, override={"/favicon.svg": body}), wait=0)
    assert not result["ok"] and "/favicon.svg: not the file just built (an older deployment or a cache is answering)" in result["problems"]
    gone = Response(404, {}, b"")
    assert "/theme-init.js: HTTP 404, expected 200" in run(dist, StaleEdge(dist, override={"/theme-init.js": gone}), wait=0)["problems"]


def test_the_command_line_exits_0_with_a_warning_for_stale_headers(dist, monkeypatch, capsys):
    monkeypatch.setattr(publiccheck, "fetch", StaleEdge(dist))
    monkeypatch.setattr(publiccheck.time, "sleep", lambda s: None)
    assert cli.main(["check-public", "--dist", str(dist), "--wait", "0"]) == 0
    captured = capsys.readouterr()
    assert "WARNING /favicon.svg: served from the edge cache with old headers" in captured.err and '"ok": true' in captured.out


def test_a_fresh_answer_with_the_wrong_body_does_not_make_old_headers_a_warning(dist):
    """Review: the headers of a wrong file prove nothing, so a fresh answer is accepted only if it is the built file too."""

    class WrongFresh(StaleEdge):
        def __call__(self, url):
            r = super().__call__(url)
            if "?airlanelog-check=" in url and url.split("?")[0].endswith("/favicon.svg"):
                return Response(200, {k: [v] for k, v in HEADERS.items()}, b"<svg>another file</svg>")
            return r

    result = run(dist, WrongFresh(dist), wait=0)
    assert not result["ok"] and "/favicon.svg: header content-security-policy differs from site/public/_headers" in result["problems"]


def test_an_old_deployment_with_old_headers_is_waited_for_and_judged_by_the_new_one(dist):
    """Review: while the old deployment still answers, only the body problem counts (it is waited for); the new build then passes with its right headers."""

    class Lagging(Site):
        def __init__(self, dist, **kw):
            super().__init__(dist, **kw)
            self.passes = 0

        def __call__(self, url):
            r = super().__call__(url)
            if url.rstrip("/").endswith("leosforge.xyz"):
                self.passes += 1
            if self.passes <= 2:
                return Response(200, {k: [v] for k, v in OLD.items()}, b"an older deployment")
            return r

    first = run(dist, Lagging(dist), wait=0)
    assert not first["ok"] and all("not the file just built" in p for p in first["problems"]), first["problems"]
    later = run(dist, Lagging(dist), wait=60, interval=5)
    assert later["ok"] and later["problems"] == [] and later["waited"] > 0
