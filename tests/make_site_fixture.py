"""Regenerate site/tests/fixtures/published from the synthetic window of tests/windowfixture.py: python tests/make_site_fixture.py"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from windowfixture import AIRLINES_DAT, AIRPORTS_CSV, build_gap_window, build_root

from airlanelog import sitedata

ROOT = Path(__file__).resolve().parent.parent
with tempfile.TemporaryDirectory() as tmp:
    root = build_root(Path(tmp))
    build_gap_window(root)
    (Path(tmp) / "airports.csv").write_text(AIRPORTS_CSV)
    (Path(tmp) / "airlines.dat").write_text(AIRLINES_DAT)
    out = ROOT / "site/tests/fixtures/published"
    shutil.rmtree(out, ignore_errors=True)
    sitedata.export_site_data(root, out, Path(tmp) / "airports.csv", Path(tmp) / "airlines.dat")
    print("wrote", out)
