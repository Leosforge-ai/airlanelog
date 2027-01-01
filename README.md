# AirLaneLog

**Licence:** [PolyForm Noncommercial 1.0.0](LICENSE) (SPDX `PolyForm-Noncommercial-1.0.0`) · **Data credits:** [NOTICE](NOTICE) · **Security:** [SECURITY.md](SECURITY.md) · **Contributing:** [CONTRIBUTING.md](CONTRIBUTING.md)

**Live site:** https://airlanelog.leosforge.xyz · [Contact](https://airlanelog.leosforge.xyz/contact)

A portfolio project: open ADS-B data in, estimates of fuel and CO2e per flight out, with every filled-in value flagged. The numbers are estimates with stated uncertainty, not measurements, and not for operational, safety or reporting use. Best effort, self-hosted, no uptime guarantee.

AirLaneLog aims to estimate fuel and emissions for commercial aviation from
ADS-B tracks, with separate passenger, belly freight and freighter outputs.
The pipeline (`airlanelog run --day D`) ingests a day with a commercial admission filter, rebuilds legs and fuel with OpenAP,
infers missing airports from a callsign route table, resolves passenger and cargo loads in layers from open statistics,
allocates emissions, runs 14 QA gates and, only after a human approval reference, publishes Gold Parquet, static website files and an audit bundle.
Every filled-in value is flagged and disclosed (see [DISCLOSURES](docs/DISCLOSURES.md)). The pipeline, the route-window export and the
public site (airlanelog.leosforge.xyz, public since 2026-12-25) are built; days are approved by a human, one at a time or in a batch (see Daily operation below).
The test suite runs on synthetic data.

## Daily operation

Each morning, from the checkout at the revision that will be approved (clean working tree):

```
make daily-prepare                      # newest day whose next-day archive exists, run to AWAITING_APPROVAL, summary in $DAILY_DATA_DIR/daily/<day>/summary.md
make daily-prepare THROUGH=2026-12-30   # catch up several days in order
make daily-publish DAYS="2026-12-24 2026-12-25" REF=TICKET-1   # approve, window, site data, check, purge, deploy, public check
```

`prepare` exits 3 when the archive is not there yet, 4 when a day failed a blocking check (the summary names the gate), 5 when there is nothing to do. `publish` stops at the first failing step and says which; run the same command again after fixing it. After the deploy it checks the public site as a visitor sees it (`airlanelog check-public`: pages and data answer 200, the security headers of `site/public/_headers`, no cookie, the files are the build just made, with the data date shown) and rolls back if that fails; it also warns, without rolling back, if a `pages.dev` address no longer asks for a Cloudflare Access sign-in (`airlanelog check-access`). Needs `site/node_modules`, a built `site/.env.production.local` and a wrangler login for the deploy; add `--no-deploy` (call the command directly) to stop after the purge. Automatic approval is off and not implemented: see `seeds/daily.toml`.

## Local checks

With Python 3.12+, uv, a C compiler, DuckDB spatial and Make installed, run `make test`. uv installs the
locked environment and runs pytest and Ruff. No cloud settings are needed.
Only the fuel worker may import OpenAP. pandas is transitive through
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

A repeated day and tag requires the same admission version and seed digests. Local parts are streamed
again to compare the combined SHA-256 and changed inputs fail. Remote
release tags are treated as immutable. Duplicate JSON keys in any object,
including escaped equivalents, reject the member as `corrupt_json`.
A different tag for a published day fails. To compare changed inputs, use a
separate root. Keep the restricted `silver/aircraft/` mapping with its root
to preserve aircraft keys. Keys are independent between roots.

The [commercial lists](docs/DATA_SOURCES.md#commercial-admission-lists) have limited coverage.
The filter requires a valid header, category evidence and at least one airline
callsign. It rejects a whole trace on any disallowed snapshot. Corrupt trace
members count as drops. Transport failures and truncated archives abort the
run. The CLI does not download raw files to disk.

## Reference data

Use `apply_schema(db)` before calling `airlanelog.reference.load`.
`load_airports(db, path)` preserves ICAO keys across refreshes.
`load_aircraft_types(db)` stores unverified model priors outside the
airframe dimension. `load_factor_set(db, factors.parse(path))` uses
`airlanelog.reference.factors` to read the revised DESNZ workbook.

## Local build for legs and fuel

Install the spatial extension for the locked DuckDB version locally before
running the tests. The builder only loads an already installed extension.
Save the example as a Python script. Keep the `if __name__ == "__main__":`
guard around the call to `build` so spawned workers cannot re-enter it. Supply
three ingested days, the M3 airport CSV and a new DuckDB workspace per day.

```python
from datetime import date
from pathlib import Path
import duckdb
from airlanelog.legs import build

if __name__ == "__main__":
    with duckdb.connect("data/staging.duckdb") as db:
        build(db, Path("data"), date(2026, 12, 18),
              Path("data/reference/airports.csv"))
```

`partial=True` selects only the central day for diagnostics. Staged Hive
Parquet lives under `data/runs/<uuid>/`. Inspect `control.fuel_qa` even
if the builder raises `BlockingQAError`. No M4 run publishes Gold.
Use this query to inspect regional coverage in the same workspace.

```sql
SELECT region, legs, unknown_legs, gate2_pct, both_airports_pct
FROM control.gate2_by_region ORDER BY region;
```

Only `GLOBAL` determines the gate. The other rows partition the same
population, including unknown airports. No endpoint inference is applied.
An OpenAP estimate can use an exact or built-in synonym model. Inspect
`openap_match_mode` and the component codes in the fuel fact. The load,
model-substitute and OD-calibration tables ship empty.

## Local QA

The QA module reads package resources. The repository's `sql/` link points to them. For an empty local database use the following
setup. Substitute a published day when importing a manifest.

```python
from pathlib import Path
import duckdb
from airlanelog.qa import apply_schema, load_manifest, run_qa

db = duckdb.connect()
apply_schema(db)
load_manifest(db, Path("data/bronze/dt=2026-12-18/_manifest.json"))
```

The manifest supplies gates 9 and 14. A full run also requires the Silver
build and calculation facts. See [the synthetic fixture](tests/test_qa.py)
for a working example, or run `uv run --locked pytest tests/test_qa.py`.
Call `run_qa(db, run_id)` once per staged calculation, outside another
transaction. It commits 14 rows to `silver_star.fact_pipeline_qa` and sets
`QA_PASSED` or `QA_FAILED`. Blocking failures then raise `BlockingQAError`.
Approval and selection for Gold are separate steps. See
[the gate definitions](docs/ARCHITECTURE.md#4-qa-gates).

## Repository layout

```text
README.md, PROGRESS.md        Overview, milestones and measured results
SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md   Reporting, contribution and conduct notes
.github/workflows, .gitleaks.toml            Secret scan on every push and pull request
AGENTS.md, ROSTER.md          Engineering and privacy rules, roles and review
LICENSE, NOTICE               PolyForm Noncommercial 1.0.0, separate ODbL-1.0 data notice
.env.example, .gitignore      Empty future R2 settings, files kept out of Git
pyproject.toml, uv.lock       Package and locked dependencies
Makefile                      `make test`: pytest and ruff; `make purge` (dry run) and `make purge-execute`
setup.py                      Builds the duplicate-key C extension
sql                           Link to src/airlanelog/sql
src/airlanelog/
  cli.py                      `airlanelog run`, `rebuild`, `purge`, `check-archives`, `build-priors`, `daily prepare|publish`
  daily.py                    Daily operation: prepare a day for approval, the morning summary, publish steps in order
  pipeline.py                 One day end to end, resumable, approval-gated publishing
  archive.py, releases.py, archive_check.py   adsb.lol split tar streaming, release lookup, archive checks
  traces.py, _unique.c        Whole-trace admission (pre-Bronze filter), duplicate-key fast path
  ingest.py                   Day ingestion, Silver identity map, Bronze writer
  tracks.py, legs.py, regions.py   Cleaning, resampling, splits, snapping, legs, gate 2 regions
  routeinfer.py               Airport inference from the callsign route table
  fuel.py                     Isolated OpenAP worker
  loadpriors.py               Layered passenger and cargo priors: build and resolve
  emissions.py, qa.py         Emissions and allocation SQL, schema and the 14 gates
  disclosure.py, uncertainty.py   Filled-in value registry, Gold flag check, fuel uncertainty band
  publish.py, retention.py    Approval, Gold and static export, audit bundle, purge
  sitedata.py                 Static data of the public site from the published releases (`airlanelog site-data`)
  routewindow.py              Route cells over several published days with the display rule (`airlanelog route-window`)
  footprint.py                Measurement harness for Silver position storage variants
  reference/                  OurAirports, OpenFlights, DESNZ, GLEC, ISO 14083, routes and load file loaders
  seeds/                      Reviewed lists, factors and rules as TOML (hash-recorded per run)
  sql/                        01 schema, 02 views, 03 gates, 04 legs, 05 emissions, 06 load priors
tests/                        One test module per source module, small synthetic fixtures in tests/fixtures/
site/                         The public site: React, Vite, Tailwind, node tests (`make site-preview`)
docs/
  ARCHITECTURE.md             Storage, trace screening, schema, QA gates and pipeline design
  METHODOLOGY.md              Physics, allocation, uncertainty and load priors
  DISCLOSURES.md              Every filled-in value, its flag and measured effect
  DATA_SOURCES.md             Attribution and verification register
  COMPLIANCE_GERMANY.md       Pre-launch review checklist
  OWNER_CHECKLIST.md          Open items for the owner
```

## Storage and privacy

Stream raw adsb.lol days without storing them. Apply the commercial trace
filter before writing any data. Use DuckDB and Hive-partitioned ZSTD Parquet
locally, with Cloudflare R2 later. Silver retains accepted aircraft identifiers.
Gold uses a stable aircraft key for aggregation and omits registration and
`icao24`. See [architecture](docs/ARCHITECTURE.md) for the full rules.

Published per-leg data derived from adsb.lol is under ODbL-1.0. See
[NOTICE](NOTICE) and [source credits](docs/DATA_SOURCES.md).

## Data sources and licences

| Source | Used for | Licence |
| --- | --- | --- |
| [adsb.lol](https://github.com/adsblol/globe_history_2026) | Flight tracks (streamed, never stored raw) | ODbL-1.0; published per-leg data stays ODbL-1.0 |
| [OpenFlights](https://openflights.org/data.php) | Airline designators | ODbL-1.0 |
| [OurAirports](https://ourairports.com/data/) | Airports | Public domain |
| [DESNZ / DEFRA conversion factors](https://www.gov.uk/government/collections/government-conversion-factors-for-company-reporting) | Comparison factors | OGL-UK-3.0 |
| [OpenAP](https://github.com/junzis/openap) | Fuel flow model (dependency, nothing bundled) | LGPL-3.0, data GPL-3.0 |
| FAA JO 7360.1 / JO 7340.2, FAA Aircraft Characteristics Database, BTS T-100 | Type and operator codes, MTOW priors, seats and loads | US government publications |

The GLEC Framework and ISO 14083 are cited only; no text or table from them is in this repository. Full register: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md). Notices: [NOTICE](NOTICE).

## How it is built with AI agents

Implementation is done by AI coding agents under written rules ([AGENTS.md](AGENTS.md), [ROSTER.md](ROSTER.md)); [PROGRESS.md](PROGRESS.md) records each milestone and how it was verified. A separate reviewer checks every pull request, tests are the gate, and licences, privacy rules and every release stay with the maintainer. Commits made with an assistant carry a `Co-Authored-By` trailer. Calculations are deterministic SQL and Python, never done by a language model.

## Licence

Code: PolyForm Noncommercial 1.0.0. You can read, run and learn from it and use it for noncommercial purposes; commercial use needs written permission (contact@leosforge.xyz). Data derived from adsb.lol and OpenFlights is ODbL-1.0 and stays so; see [NOTICE](NOTICE).
