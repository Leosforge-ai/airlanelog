# AirLaneLog

AirLaneLog aims to estimate fuel and emissions for commercial aviation from
ADS-B tracks, with separate passenger, belly freight and freighter outputs.
M1 ingests one day of commercial tracks with provisional seed lists.
Leg reconstruction, fuel and emissions models, the full QA suite and
publication are planned.

## Local checks

With Python 3.12+, uv and Make installed, run `make test`. uv installs the
locked environment and runs pytest and Ruff. No cloud settings are needed.
Only the future fuel module may import OpenAP. pandas is transitive through
OpenAP. The package import must leave pandas and PyArrow unloaded.

## Ingest one day

Use Python 3.12+ on a POSIX host with local file locking. Supply two existing
byte-split parts in order, or stream a release directly from GitHub.

```sh
uv run --locked python -m airlanelog.ingest --day 2026-12-18 --parts /path/day.tar.aa /path/day.tar.ab
uv run --locked python -m airlanelog.ingest --release v2026.12.18-planes-readsb-prod-0
```

These are alternatives. For local parts, add `--tag` with the original release
tag if known. Otherwise the manifest records `local`. Use `--data-dir` to
change the default `data/` root. Each successful day produces
`bronze/dt=YYYY-MM-DD/part-*.parquet` for accepted points and
`_manifest.json` for the whole-stream SHA-256, byte count, run and version
information, trace counts, point count and first-match drop counters.
Days without accepted points have only a manifest. The CLI prints the manifest.

A repeated day and tag reuses the first manifest. Local parts are streamed
again to compare the combined SHA-256 and changed inputs fail. Remote
release tags are treated as immutable. Duplicate JSON keys in any object,
including escaped equivalents, reject the member as `corrupt_json`.
A different tag for a published day fails. To compare changed inputs, use a
separate root. Keep the restricted `silver/aircraft/` mapping with its root
to preserve aircraft keys. Keys are independent between roots.

The [seed lists](docs/DATA_SOURCES.md#m1-seed-lists) have limited coverage.
The filter requires a valid header, category evidence and at least one airline
callsign. It rejects a whole trace on any disallowed snapshot. Corrupt trace
members count as drops. Transport failures and truncated archives abort the
run. The CLI does not download raw files to disk.

## Repository layout

```text
README.md                     Overview and setup
PROGRESS.md                   M0–M8 milestones
AGENTS.md                     Engineering and privacy rules
ROSTER.md                     Implementation and review roles
LICENSE                       PolyForm Noncommercial 1.0.0
NOTICE                        Separate ODbL-1.0 data notice
.env.example                  Empty future R2 settings
.gitignore                    Local files excluded from Git
pyproject.toml                Package and development dependencies
uv.lock                       Resolved Python dependencies
Makefile                      Local checks
src/airlanelog/__init__.py    Package version
src/airlanelog/archive.py     Split tar streaming and integrity checks
src/airlanelog/traces.py      Projected decoder, seed lists and Polars filter
src/airlanelog/ingest.py      One-day CLI, Silver mapping and Bronze writer
tests/test_import.py          Import isolation test
tests/test_ingest.py          Synthetic archives and ingest checks
docs/
  ARCHITECTURE.md             Storage, trace screening, schema and QA design
  DATA_SOURCES.md             Attribution and verification register
  METHODOLOGY.md              Planned physics and allocation
  COMPLIANCE_GERMANY.md       Pre-launch review checklist
  ORCA_HANDOFF.md             Local milestone workflow
```

## Storage and privacy

Stream raw adsb.lol days without storing them. Apply the commercial trace
filter before writing any data. Use DuckDB and Hive-partitioned ZSTD Parquet
locally, with Cloudflare R2 later. Silver retains accepted aircraft identifiers.
Gold uses a stable aircraft key for aggregation and omits registration and
`icao24`. See [architecture](docs/ARCHITECTURE.md) for the full rules.

Published per-leg data derived from adsb.lol is under ODbL-1.0. See
[NOTICE](NOTICE) and [source credits](docs/DATA_SOURCES.md).
