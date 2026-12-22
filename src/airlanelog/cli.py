"""Command line entry point: ``python -m airlanelog.cli`` or the ``airlanelog`` script.

  airlanelog run --day 2026-12-18 --data-dir data --airports data/reference/airports.csv \\
      --desnz data/reference/desnz-2026-flat.xlsx --routes data/reference/vrs/routes.csv.gz
  airlanelog run --day 2026-12-18 ... --approval-ref TICKET-123   # publish a run that passed QA
  airlanelog purge --data-dir data             # dry run
  airlanelog purge --data-dir data --execute   # delete expired partitions
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .errors import SafeError


def _parts(values):
    out = {}
    for day, aa, ab in values or []:
        out[date.fromisoformat(day)] = (Path(aa), Path(ab))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="airlanelog", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one departure day end to end (idempotent, resumable)")
    run.add_argument("--day", type=date.fromisoformat, required=True, help="UTC departure day D")
    run.add_argument("--data-dir", type=Path, default=Path("data"))
    run.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
    run.add_argument("--desnz", type=Path, default=Path("data/reference/desnz-2026-flat.xlsx"))
    run.add_argument("--routes", type=Path, default=None, help="pinned VRS routes.csv.gz, enables route inference")
    run.add_argument("--glec-pdf", type=Path, default=None, help="owner GLEC PDF, hashed into the audit bundle")
    run.add_argument("--local-parts", nargs=3, action="append", metavar=("DAY", "TAR_AA", "TAR_AB"),
                     help="read a day from local split archives instead of the release (repeatable)")
    run.add_argument("--approval-ref", help="human approval reference, required to publish a run that passed QA")
    run.add_argument("--restate", action="store_true", help="add a new run beside an already published day")
    run.add_argument("--partial", action="store_true", help="diagnostic: one day only, no neighbours")

    purge = sub.add_parser("purge", help="delete expired Bronze (30 d) and Silver position (90 d) partitions")
    purge.add_argument("--data-dir", type=Path, default=Path("data"))
    purge.add_argument("--execute", action="store_true", help="actually delete, the default is a dry run")
    purge.add_argument("--today", type=date.fromisoformat, default=None)
    purge.add_argument("--bronze-days", type=int, default=30)
    purge.add_argument("--silver-position-days", type=int, default=90)

    args = parser.parse_args(argv)
    try:
        if args.command == "purge":
            from .retention import RetentionConfig
            from .retention import purge as do_purge

            result = do_purge(
                args.data_dir,
                args.today,
                config=RetentionConfig(args.bronze_days, args.silver_position_days),
                dry_run=not args.execute,
            )
        else:
            from .pipeline import run_day

            result = run_day(
                args.day,
                args.data_dir,
                airports=args.airports,
                desnz=args.desnz,
                routes=args.routes,
                local_parts=_parts(args.local_parts),
                approval_ref=args.approval_ref,
                restate=args.restate,
                partial=args.partial,
                references={"glec_pdf": args.glec_pdf} if args.glec_pdf else None,
            )
    except SafeError as error:
        print(f"airlanelog {args.command} refused: {error}", file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - never echo provider payloads or paths
        print(f"airlanelog {args.command} failed ({type(error).__name__}); details are withheld.", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1, sort_keys=True, default=str))
    # A purge that had to skip something still ran, but it must not look clean.
    return 1 if result.get("skipped") else 0


if __name__ == "__main__":
    raise SystemExit(main())
