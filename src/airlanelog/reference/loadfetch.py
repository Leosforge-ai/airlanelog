"""One-time download of the open load-factor reference files (never part of a pipeline run).

``python -m airlanelog.reference.loadfetch bts --dest data/reference/loads`` fetches a file once, prints its
SHA-256 and size, and the digest is then pinned in ``seeds/load_sources.toml``. The loaders refuse any file
whose digest differs. Nothing here runs during ``airlanelog run``. Files are large and stay out of git.
"""

from __future__ import annotations

import argparse
import hashlib
import http.cookiejar
import re
import urllib.parse
import urllib.request
from pathlib import Path

BTS_FORM = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=FMG&QO_fu146_anzr=Nv4%20Pn44vr45"
BTS_LOOKUP = "https://www.transtats.bts.gov/Download_Lookup.asp?Y11x72="
BTS_FIELDS = (
    "UNIQUE_CARRIER", "CARRIER", "ORIGIN", "DEST", "AIRCRAFT_TYPE", "AIRCRAFT_CONFIG", "CLASS", "YEAR", "MONTH",
    "DEPARTURES_PERFORMED", "SEATS", "PASSENGERS", "FREIGHT", "MAIL", "PAYLOAD", "DISTANCE",
)
UA = {"User-Agent": "airlanelog/0.2 reference download (one time)"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def fetch_bts_year(dest: Path, year: int) -> Path:
    """The T-100 Segment (All Carriers) of a whole year, as the zip the TranStats form returns."""
    opener = _opener()
    html = opener.open(urllib.request.Request(BTS_FORM, headers=UA), timeout=120).read().decode("utf-8", "ignore")
    form = {m[0]: m[1] for m in re.findall(r'name="(__[A-Z]+)"[^>]*value="([^"]*)"', html)}
    form.update({"cboGeography": "All", "cboYear": str(year), "cboPeriod": "All", "chkDownloadZip": "on", "btnDownload": "Download"})
    form.update({f: "on" for f in BTS_FIELDS})
    body = urllib.parse.urlencode(form).encode()
    request = urllib.request.Request(BTS_FORM, data=body, headers={**UA, "Referer": BTS_FORM})
    data = opener.open(request, timeout=900).read()
    if data[:2] != b"PK":
        raise RuntimeError("TranStats did not return a zip")
    out = Path(dest) / f"bts_t100_segment_{year}.zip"
    out.write_bytes(data)
    return out


def fetch_url(url: str, out: Path) -> Path:
    request = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(request, timeout=900) as response, Path(out).open("wb") as f:
        while block := response.read(1 << 20):
            f.write(block)
    return Path(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m airlanelog.reference.loadfetch", description=__doc__)
    parser.add_argument("what", choices=["bts", "bts-lookup", "url"])
    parser.add_argument("--dest", type=Path, default=Path("data/reference/loads"))
    parser.add_argument("--year", type=int, action="append")
    parser.add_argument("--url")
    parser.add_argument("--name")
    args = parser.parse_args(argv)
    args.dest.mkdir(parents=True, exist_ok=True)
    paths = []
    if args.what == "bts":
        paths = [fetch_bts_year(args.dest, y) for y in args.year or []]
    elif args.what == "bts-lookup":
        for token, name in (("Y_NVePeNSg_glcR", "bts_l_aircraft_type.csv"), ("Y_NVePeNSg_PbaSVT", "bts_l_aircraft_config.csv")):
            paths.append(fetch_url(BTS_LOOKUP + token, args.dest / name))
    else:
        paths = [fetch_url(args.url, args.dest / args.name)]
    for p in paths:
        print(p.name, p.stat().st_size, sha256_file(p))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
