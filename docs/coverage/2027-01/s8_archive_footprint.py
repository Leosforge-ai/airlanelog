"""Step 8: footprint of the WHOLE adsb.lol archive of one day, before any AirLaneLog filter.

Why: the map of steps 1 to 5 is built from Silver, which holds commercial traffic only (the Pre-Bronze allowlist keeps about 29% of the
aircraft of a day). To state the coverage of the source itself, this script streams one archive day through the product's own decoder
and counts every trace per 55 km cell, altitude band, source kind and admission class. The raw day is never written to disk.

Rules kept: no hex, registration, callsign or any per-aircraft row is written or printed. The output is a table of counts on the same
equal-area grid as the maps. Military, privacy-flagged (PIA, LADD) and private aircraft count towards the footprint like any other
aircraft and are never listed; a privacy-flagged address is not looked up or undone. Classes are the product's own rejection reasons
(the first failed test) or "kept". The per-cell table stays in the scratch area and is not committed.

Heavy run: minutes of CPU at low priority, one download of about 3.4 GB, a few hundred MB of memory. Safety stops: free disk below 6 GB,
own memory above 3 GB. Run after 23:00 Berlin time, with the owner's approval. Use the product environment (no new dependency; the
compiled helper lives in the main checkout), from the worktree root:

    PYTHONDONTWRITEBYTECODE=1 POLARS_MAX_THREADS=2 OMP_NUM_THREADS=2 PYTHONPATH=<product checkout>/src:docs/coverage/2027-01 \\
      nice -n 19 ionice -c3 <product checkout>/.venv/bin/python docs/coverage/2027-01/s8_archive_footprint.py --tag TAG --day 2026-12-29 \\
      [--max-bytes 400000000]

PARTS may be given instead of --tag (local split tar parts or release URLs). --max-bytes reads only a first slice (a test run).
"""

import resource
import shutil
import sys
import tarfile
import time
from collections import Counter
from pathlib import Path

import numpy as np
import polars as pl
from common import HIGH_FT, LOW_FT, WORK, cell_of, n_cols_for_row

from airlanelog.archive import DayStream, batches
from airlanelog.traces import decisions

CLASSES = ["kept", "non_icao", "flags", "category", "type", "metadata", "callsign", "designator"]
BANDS = "GLMHU"
SRCS = ["adsb", "mlat", "tisb", "adsr", "other"]
NROWS = 360
OFFSET = np.concatenate([[0], np.cumsum(n_cols_for_row(np.arange(NROWS)))])
MIN_FREE_GB = 6.0
MAX_RSS_GB = 3.0


class Limited(DayStream):
    """A DayStream that reports end of file after max_bytes (a test slice); the tar reader then ends in a ReadError."""

    def __init__(self, parts, max_bytes):
        super().__init__(parts)
        self.max_bytes = max_bytes

    def readinto(self, buffer):
        if self.size >= self.max_bytes:
            return 0
        return super().readinto(buffer)


def src_code(s):
    s = (s or "").lower()
    for i, k in enumerate(SRCS[:-1]):
        if s.startswith(k):
            return i
    return len(SRCS) - 1


def guard(where):
    free = shutil.disk_usage("/").free / 1e9
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
    if free < MIN_FREE_GB or rss > MAX_RSS_GB:
        raise SystemExit(f"stopped cleanly at {where}: free disk {free:.1f} GB, peak memory {rss:.2f} GB (limits {MIN_FREE_GB} GB, {MAX_RSS_GB} GB)")
    return free, rss


def main(argv):
    day = argv[argv.index("--day") + 1]
    max_bytes = int(argv[argv.index("--max-bytes") + 1]) if "--max-bytes" in argv else None
    if "--tag" in argv:
        tag = argv[argv.index("--tag") + 1]
        year = tag.split(".")[0].lstrip("v")
        base = f"https://github.com/adsblol/globe_history_{year}/releases/download/{tag}"
        parts = [f"{base}/{tag}.tar.aa", f"{base}/{tag}.tar.ab"]
    else:
        skip = {"--day", day, "--max-bytes", str(max_bytes)}
        parts = [Path(a) if not a.startswith("http") else a for a in argv if a not in skip and not a.startswith("-")]
    t0 = time.time()
    drops = Counter()
    acc = {}  # key -> [positions, traces]   key = (((cid * 5 + band) * 5 + src) * 8 + cls)
    acc_cell = {}  # (cid * 9 + cls or 8 for all) -> traces touching the cell in any band
    n_traces = n_points = 0
    free0, _ = guard("start")
    stream = Limited(parts, max_bytes) if max_bytes else DayStream(parts)
    truncated = False
    try:
        with stream:
            for bno, batch in enumerate(batches(stream, drops)):
                classes = decisions(batch)
                cid_all, key_all, tid_all, cls_all = [], [], [], []
                for tno, (trace, cls) in enumerate(zip(batch, classes, strict=True)):
                    pts = trace.trace
                    lat = np.fromiter((p.lat for p in pts), float, len(pts))
                    lon = np.fromiter((p.lon for p in pts), float, len(pts))
                    alt = np.array([p.alt if isinstance(p.alt, (int, float)) else (-1.0 if p.alt == "ground" else np.nan) for p in pts], float)
                    band = np.where(alt == -1.0, 0, np.where(alt < LOW_FT, 1, np.where(alt < HIGH_FT, 2, np.where(alt >= HIGH_FT, 3, 4))))
                    src = np.array([src_code(p.src) for p in pts])
                    ok = np.isfinite(lat) & np.isfinite(lon) & (np.abs(lat) <= 90)
                    if not ok.any():
                        continue
                    row, col = cell_of(lat[ok], lon[ok])
                    cid = OFFSET[row] + col
                    c = CLASSES.index(cls) if cls in CLASSES else 7
                    cid_all.append(cid)
                    key_all.append(((cid * 5 + band[ok]) * 5 + src[ok]) * 8 + c)
                    tid_all.append(np.full(cid.size, tno))
                    cls_all.append(np.full(cid.size, c))
                    n_traces += 1
                if not cid_all:
                    continue
                cid = np.concatenate(cid_all)
                key = np.concatenate(key_all)
                tid = np.concatenate(tid_all)
                cl = np.concatenate(cls_all)
                n_points += cid.size
                uk, cnt = np.unique(key, return_counts=True)
                for k, v in zip(uk.tolist(), cnt.tolist(), strict=True):
                    a = acc.setdefault(k, [0, 0])
                    a[0] += v
                pair = np.unique(np.c_[tid, key], axis=0)  # one row per (trace, key)
                uk2, cnt2 = np.unique(pair[:, 1], return_counts=True)
                for k, v in zip(uk2.tolist(), cnt2.tolist(), strict=True):
                    acc[k][1] += v
                pc = np.unique(np.c_[tid, cid, cl], axis=0)  # aircraft per cell, any band, per class and all classes
                for cc, c in zip(pc[:, 1].tolist(), pc[:, 2].tolist(), strict=True):
                    acc_cell[cc * 9 + c] = acc_cell.get(cc * 9 + c, 0) + 1
                pa = np.unique(np.c_[tid, cid], axis=0)
                for cc in pa[:, 1].tolist():
                    acc_cell[cc * 9 + 8] = acc_cell.get(cc * 9 + 8, 0) + 1
                if bno % 20 == 0:
                    free, rss = guard(f"batch {bno}")
                    print(f"[{time.time() - t0:6.0f}s] batch {bno}: {stream.size / 1e6:,.0f} MB read, {n_traces:,} traces, {n_points:,} positions, "
                          f"free disk {free:.1f} GB, peak memory {rss:.2f} GB", flush=True)
    except (tarfile.ReadError, EOFError) as e:
        if not max_bytes:
            raise
        truncated = True
        print(f"slice ended as expected ({type(e).__name__})", flush=True)
    rows = []
    for k, (p, t) in acc.items():
        c = k % 8
        k //= 8
        s = k % 5
        k //= 5
        b = k % 5
        cid = k // 5
        rows.append((int(cid), BANDS[b], SRCS[s], CLASSES[c], p, t))
    out = pl.DataFrame(rows, schema=["cid", "band", "src", "cls", "positions", "traces"], orient="row")
    cells = pl.DataFrame([(k // 9, "all" if k % 9 == 8 else CLASSES[k % 9], v) for k, v in acc_cell.items()], schema=["cid", "cls", "aircraft"], orient="row")
    WORK.mkdir(exist_ok=True)
    suffix = f"{day}_slice" if max_bytes else day
    out.write_parquet(WORK / f"archive_footprint_{suffix}.parquet", compression="zstd")
    cells.write_parquet(WORK / f"archive_footprint_cells_{suffix}.parquet", compression="zstd")
    free1, rss = guard("end")
    print(f"done in {time.time() - t0:.0f}s{' (slice)' if truncated else ''}: {n_traces:,} traces, {n_points:,} positions, {len(rows):,} count rows, "
          f"trace-level drops {dict(drops)}, free disk {free0:.1f} -> {free1:.1f} GB, peak memory {rss:.2f} GB")


if __name__ == "__main__":
    main(sys.argv[1:])
