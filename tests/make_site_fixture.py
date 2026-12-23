"""Regenerate site/tests/fixtures/published from the synthetic release of tests/test_sitedata.py: python tests/make_site_fixture.py"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_sitedata import ROOT, build_release

from airlanelog import sitedata

with tempfile.TemporaryDirectory() as tmp:
    root = build_release(Path(tmp))
    out = ROOT / "site/tests/fixtures/published"
    shutil.rmtree(out, ignore_errors=True)
    sitedata.export_site_data(root, out)
    print("wrote", out)
