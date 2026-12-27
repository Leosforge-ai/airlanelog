"""Command line entry point: ``python -m airlanelog.cli`` or the ``airlanelog`` script.

  airlanelog run --day 2026-12-18 --data-dir data --airports data/reference/airports.csv \\
      --desnz data/reference/desnz-2026-flat.xlsx --routes data/reference/vrs/routes.csv.gz
  airlanelog run --day 2026-12-18 ... --approval-ref TICKET-123   # publish a run that passed QA
  airlanelog rebuild --day 2026-12-18 ...      # recalculate a published day as a new run
  airlanelog check-archives --data-dir data   # HEAD each recorded adsb.lol asset, no downloads
  airlanelog purge --data-dir data             # dry run
  airlanelog purge --data-dir data --execute   # delete expired partitions
  airlanelog daily prepare [--day D | --through D]   # run the day(s) to AWAITING_APPROVAL and write the morning summary
  airlanelog daily publish --day D [D ...] --approval-ref REF   # approve, window, site data, check, purge, deploy, public check
  airlanelog check-public [--dist site/dist]    # the public site as a visitor sees it, against the build
  airlanelog check-access [HOST ...]            # warn if the pages.dev addresses stopped asking for a sign-in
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


def _daily(args) -> int:
    from . import daily

    if args.daily_command == "prepare":
        result = daily.prepare(
            args.data_dir, day=args.day, through=args.through, start=args.start, airports=args.airports, desnz=args.desnz, routes=args.routes, load_priors=args.load_priors,
            references={"glec_pdf": args.glec_pdf} if args.glec_pdf else None,
        )
        print(json.dumps(result, indent=1, sort_keys=True, default=str))
        for item in result["days"]:
            if item.get("summary"):
                print(f"\n{item['day']}: {item['status']}. Summary: {item['summary']}", file=sys.stderr)
        if result.get("text"):
            print(result["text"], file=sys.stderr)
        return result["code"]
    steps = daily.real_steps(root=args.data_dir, repo=Path.cwd(), airports=args.airports, desnz=args.desnz, airlines=args.airlines, routes=args.routes, load_priors=args.load_priors)
    result = daily.publish(args.data_dir, args.day, args.approval_ref, steps, deploy=not args.no_deploy)
    print(json.dumps(result, indent=1, sort_keys=True, default=str))
    for w in result.get("check_warnings", []):
        print(f"WARNING public check: {w}", file=sys.stderr)
    for step in result.get("steps", []):
        if step.get("warning"):
            print(f"WARNING {step['step']}: {step['warning']}", file=sys.stderr)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="airlanelog", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one departure day end to end (idempotent, resumable)")
    rebuild = sub.add_parser("rebuild", help="recalculate a published day from its recorded inputs, as a new run")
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
    run.add_argument("--load-priors", type=Path, default=Path("data/reference/loads/load_priors.parquet"),
                     help="layered load priors built by build-priors, loads stay missing if the file is absent")
    run.add_argument("--allow-partial-archive", action="store_true", help="keep an adsb.lol archive that looks cut short")
    run.add_argument("--allow-code-mismatch", action="store_true", help="approve even if the checkout is dirty or is not the revision the run was built from (recorded)")
    priors = sub.add_parser("build-priors", help="build the layered load priors Parquet from the pinned reference files")
    priors.add_argument("--reference-dir", type=Path, default=Path("data/reference/loads"))
    priors.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
    priors.add_argument("--airlines", type=Path, default=Path("data/reference/airlines.dat"))
    priors.add_argument("--out", type=Path, default=Path("data/reference/loads/load_priors.parquet"))
    site = sub.add_parser("site-data", help="write the static data of the public site from the published releases (Gold and static files only)")
    site.add_argument("--data-dir", type=Path, default=Path("data"))
    site.add_argument("--out", type=Path, default=Path("site/public/data"))
    site.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"), help="OurAirports snapshot for airport names and positions")
    site.add_argument("--airlines", type=Path, default=Path("data/reference/airlines.dat"), help="OpenFlights airlines.dat for airline names")
    site.add_argument("--end", help="end day of the route window (default: the latest window)")
    site.add_argument("--days", type=int, help="length of the route window (needed when one end day has windows of several lengths)")
    window = sub.add_parser("route-window", help="combine the published days of a window into route cells, with the display rule (R3)")
    window.add_argument("--data-dir", type=Path, default=Path("data"))
    window.add_argument("--end", type=date.fromisoformat, required=True, help="last day of the window")
    window.add_argument("--days", type=int, default=7, help="days in the window")
    check = sub.add_parser("check-archives", help="HEAD every recorded adsb.lol asset and compare sizes, no downloads")
    check.add_argument("--data-dir", type=Path, default=Path("data"))
    for name, arg_type, default, help_text in (
        ("--day", date.fromisoformat, None, "UTC departure day D of the published run"),
        ("--data-dir", Path, Path("data"), None),
        ("--airports", Path, Path("data/reference/airports.csv"), None),
        ("--desnz", Path, Path("data/reference/desnz-2026-flat.xlsx"), None),
        ("--routes", Path, None, "pinned VRS routes.csv.gz"),
        ("--glec-pdf", Path, None, "owner GLEC PDF, hashed into the audit bundle"),
        ("--load-priors", Path, Path("data/reference/loads/load_priors.parquet"), "layered load priors built by build-priors, required (the rebuild fails if the file is missing)"),
        ("--approval-ref", str, None, "human approval reference to publish the new run"),
    ):
        rebuild.add_argument(name, type=arg_type, default=default, help=help_text, required=name == "--day")
    rebuild.add_argument("--allow-code-mismatch", action="store_true", help="approve even if the checkout is dirty or differs from the build (recorded)")
    rebuild.add_argument("--local-parts", nargs=3, action="append", metavar=("DAY", "TAR_AA", "TAR_AB"),
                         help="read a day from local split archives instead of the release (repeatable)")

    daily = sub.add_parser("daily", help="daily operation: prepare a day for approval, publish approved days (R5)")
    daily_sub = daily.add_subparsers(dest="daily_command", required=True)
    for name, text in (("prepare", "run the newest available day (or --day, or every day up to --through) to AWAITING_APPROVAL and write the summary"),
                       ("publish", "approve the named prepared days with one reference, then window, site data, check, purge, deploy and public check")):
        d = daily_sub.add_parser(name, help=text)
        d.add_argument("--data-dir", type=Path, default=Path("data/candidate-2026-12-18"), help="the standard data directory")
        d.add_argument("--airports", type=Path, default=Path("data/reference/airports.csv"))
        d.add_argument("--desnz", type=Path, default=Path("data/reference/desnz-2026-flat.xlsx"))
        d.add_argument("--routes", type=Path, default=Path("data/reference/vrs/routes.csv.gz"))
        d.add_argument("--load-priors", type=Path, default=Path("data/reference/loads/load_priors.parquet"))
        if name == "prepare":
            d.add_argument("--day", type=date.fromisoformat, help="prepare this day")
            d.add_argument("--through", type=date.fromisoformat, help="prepare every day without a published run from --from (default: after the newest published day) up to this day, in order")
            d.add_argument("--from", dest="start", type=date.fromisoformat, help="first day of a --through batch")
            d.add_argument("--glec-pdf", type=Path, default=None)
        else:
            d.add_argument("--day", type=date.fromisoformat, nargs="+", required=True, help="the prepared days to approve, with one reference")
            d.add_argument("--approval-ref", required=True, help="the human approval reference")
            d.add_argument("--airlines", type=Path, default=Path("data/reference/airlines.dat"))
            d.add_argument("--no-deploy", action="store_true", help="stop after the purge: approve, window, site data, check, purge")
    public = sub.add_parser("check-public", help="fetch the public site as a visitor and compare it with site/dist: 200, headers, no cookie, the file just built (exit 1 if not)")
    public.add_argument("--dist", type=Path, default=Path("site/dist"))
    public.add_argument("--host", default=None, help="default: airlanelog.leosforge.xyz")
    public.add_argument("--wait", type=float, default=90.0, help="seconds to wait for the new build to arrive")
    access = sub.add_parser("check-access", help="warn if a pages.dev address no longer asks for a Cloudflare Access sign-in (never fails the run)")
    access.add_argument("hosts", nargs="*", help="deployment addresses; the project address airlanelog.pages.dev is always checked")
    purge = sub.add_parser("purge", help="delete expired Bronze (7 d default, 30 at most) and Silver position (7 d default, 90 at most) partitions")
    purge.add_argument("--data-dir", type=Path, default=Path("data"))
    purge.add_argument("--execute", action="store_true", help="actually delete, the default is a dry run")
    purge.add_argument("--today", type=date.fromisoformat, default=None)
    purge.add_argument("--bronze-days", type=int, default=7, help="at most 30")
    purge.add_argument("--silver-position-days", type=int, default=7, help="at most 90")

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
        elif args.command == "daily":
            return _daily(args)
        elif args.command == "check-public":
            from . import publiccheck

            result = publiccheck.check_public(args.dist, host=args.host or publiccheck.PUBLIC_HOST, headers_file=args.dist / "_headers", wait=args.wait)
            print(json.dumps(result, indent=1, sort_keys=True))
            for w in result.get("warnings", []):
                print(f"WARNING {w}", file=sys.stderr)
            if not result["ok"]:
                print("airlanelog check-public: the public site is NOT as built; roll back (see README)", file=sys.stderr)
            return 0 if result["ok"] else 1
        elif args.command == "check-access":
            from . import publiccheck

            warnings = publiccheck.check_access([*publiccheck.ACCESS_HOSTS, *args.hosts])
            for w in warnings:
                print(f"WARNING {w}", file=sys.stderr)
            print(json.dumps({"warnings": warnings}, indent=1))
            return 0
        elif args.command == "build-priors":
            from .loadpriors import build_file

            result = build_file(args.reference_dir, args.airports, args.airlines, args.out)
        elif args.command == "site-data":
            from .sitedata import export_site_data

            result = export_site_data(args.data_dir, args.out, args.airports, args.airlines, args.end, args.days)
        elif args.command == "route-window":
            from .routewindow import build as build_window

            result = build_window(args.data_dir, args.end, args.days)
        elif args.command == "check-archives":
            from .archive_check import check_archives

            result = check_archives(args.data_dir)
            print(json.dumps(result, indent=1, sort_keys=True))
            return 0 if result["ok"] else 1
        elif args.command == "rebuild":
            from .pipeline import rebuild_day

            result = rebuild_day(
                args.day,
                args.data_dir,
                airports=args.airports,
                desnz=args.desnz,
                routes=args.routes,
                local_parts=_parts(args.local_parts),
                approval_ref=args.approval_ref,
                allow_code_mismatch=args.allow_code_mismatch,
                references={"glec_pdf": args.glec_pdf} if args.glec_pdf else None,
                load_priors=args.load_priors,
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
                allow_partial_archive=args.allow_partial_archive,
                allow_code_mismatch=args.allow_code_mismatch,
                load_priors=args.load_priors,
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
