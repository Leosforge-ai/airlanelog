"""Step 8 (NOT run yet): footprint of the WHOLE adsb.lol archive of one day, before any AirLaneLog filter.

Why: the map of steps 1 to 5 is built from Silver, which holds commercial traffic only (the Pre-Bronze allowlist keeps about 25% of the
aircraft of a day). To state the coverage of the source itself, count every trace of one archive day per cell, altitude band and
admission class. This is a heavy run (it streams a 3.4 GB day through the same decoder as the product, minutes of CPU, a few GB of
memory); it is meant for after 23:00 Berlin time and only with the owner's approval.

Rules kept: no raw day is stored, no hex, registration, callsign or any per-aircraft row is written or printed. The output is a small
table (row, col, band, class, positions, traces) on the same equal-area 55 km grid as the maps, classes being the product's own
rejection reasons or "kept". Private and state aircraft appear only as counts per cell.

Run with the product environment (no new dependency; the compiled helper lives in the main checkout), from the worktree root:

    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=<product checkout>/src:docs/coverage/2027-01 <product checkout>/.venv/bin/python docs/coverage/2027-01/s8_archive_footprint.py PARTS... --day 2026-12-29

PARTS are the local split tar parts (for example v2026.12.29-planes-readsb-prod-0.tar.aa and .ab) or the two release URLs.
"""

import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import polars as pl
from common import HIGH_FT, LOW_FT, WORK, cell_of, n_cols_for_row

from airlanelog.archive import DayStream, batches
from airlanelog.traces import decisions


def main(argv):
    day = argv[argv.index("--day") + 1]
    parts = [Path(a) if not a.startswith("http") else a for a in argv if a not in ("--day", day) and not a.startswith("-")]
    drops = Counter()
    positions = defaultdict(int)  # (row, col, band, class) -> points
    traces = defaultdict(int)  # (row, col, band, class) -> traces with at least one point there
    with DayStream(parts) as stream:
        for batch in batches(stream, drops):
            for trace, cls in zip(batch, decisions(batch), strict=True):
                pts = trace.trace
                lat = np.array([p.lat for p in pts], float)
                lon = np.array([p.lon for p in pts], float)
                ground = np.array([p.alt == "ground" for p in pts])
                alt = np.array([p.alt if isinstance(p.alt, (int, float)) else np.nan for p in pts], float)
                band = np.where(ground, "G", np.where(alt < LOW_FT, "L", np.where(alt < HIGH_FT, "M", np.where(alt >= HIGH_FT, "H", "U"))))
                ok = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90)
                row, col = cell_of(lat[ok], lon[ok])
                keys = list(zip(row.tolist(), col.tolist(), band[ok].tolist(), [cls] * int(ok.sum()), strict=True))
                for k in keys:
                    positions[k] += 1
                for k in set(keys):
                    traces[k] += 1
    rows = [(*k, positions[k], traces[k]) for k in positions]
    out = pl.DataFrame(rows, schema=["row", "col", "band", "cls", "positions", "traces"], orient="row")
    WORK.mkdir(exist_ok=True)
    target = WORK / f"archive_footprint_{day}.parquet"
    out.write_parquet(target, compression="zstd")
    print(f"wrote {target}: {len(rows)} cell-band-class rows, {out['positions'].sum()} positions, trace-level drops {dict(drops)}")
    _ = n_cols_for_row


if __name__ == "__main__":
    main(sys.argv[1:])
