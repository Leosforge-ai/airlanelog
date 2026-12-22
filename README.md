# AirLaneLog

AirLaneLog aims to estimate fuel and emissions for commercial aviation from
ADS-B tracks, with separate passenger, belly freight and freighter outputs.
M0 provides a versioned Python package and an import test. Ingestion, models,
QA gates, CLI and publication are planned.

## Local checks

With Python 3.12+, uv and Make installed, run `make test`. uv installs the
locked environment and runs pytest and Ruff. No cloud settings are needed.
Only the future fuel module may import OpenAP. pandas is transitive through
OpenAP. The package import must leave pandas and PyArrow unloaded.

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
tests/test_import.py          Import isolation test
docs/
  ARCHITECTURE.md             Storage, trace screening, schema and QA design
  DATA_SOURCES.md             Attribution and verification register
  METHODOLOGY.md              Planned physics and allocation
  COMPLIANCE_GERMANY.md       Pre-launch review checklist
  ORCA_HANDOFF.md             Local milestone workflow
```

## Planned storage and privacy

Stream raw adsb.lol days without storing them. Apply the commercial trace
filter before writing any data. Use DuckDB and Hive-partitioned ZSTD Parquet
locally, with Cloudflare R2 later. Silver retains accepted aircraft identifiers.
Gold uses a stable aircraft key for aggregation and omits registration and
`icao24`. See [architecture](docs/ARCHITECTURE.md) for the full rules.

Published per-leg data derived from adsb.lol is under ODbL-1.0. See
[NOTICE](NOTICE) and [source credits](docs/DATA_SOURCES.md).
