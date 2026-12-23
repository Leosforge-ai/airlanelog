# AirLaneLog

AirLaneLog aims to estimate fuel and emissions for commercial aviation from
ADS-B tracks, with separate passenger, belly freight and freighter outputs.
M1 ingests one day of commercial tracks with a commercial admission filter.
M2 adds DuckDB schema contracts, Gold views and 14 SQL checks. M3 adds the
reference loaders (OurAirports, OpenFlights designators, DESNZ factors,
curated type list and a type-level registry). M4 adds Silver reconstruction and diagnostic fuel estimates.
Emissions and publication remain planned. The complete QA suite
currently runs on synthetic data.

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
Use a fresh database for the corrected M3 references. Earlier candidate
databases may contain invalid factor or aircraft rows.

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
sql/01_schema.sql             DuckDB tables, sentinels and retention settings
sql/02_views.sql              Silver candidates and approved Gold projections
sql/03_gates.sql              Parameterized run checks
src/airlanelog/__init__.py    Package version
src/airlanelog/archive.py     Split tar streaming and integrity checks
src/airlanelog/traces.py      Projected decoder, seed loading and Polars filter
src/airlanelog/ingest.py      One-day CLI, Silver mapping and Bronze writer
src/airlanelog/seeds/         Commercial types, operators, exclusions and priors
src/airlanelog/reference/     OurAirports, OpenFlights, DESNZ and GLEC loaders
sql/04_legs.sql               Silver and fuel fact writes
sql/05_emissions.sql          Emissions, allocation, DESNZ comparison and fallback rows
src/airlanelog/_unique.c      Duplicate-key fast path
src/airlanelog/tracks.py      Signal cleaning, resampling, splits and snapping
src/airlanelog/regions.py     Diagnostic continent grouping for gate 2
src/airlanelog/legs.py        Local window and diagnostic outputs
src/airlanelog/fuel.py        Isolated OpenAP worker and interval integration
src/airlanelog/emissions.py   Runs the M5 SQL for one staged calculation
src/airlanelog/pipeline.py    One day end to end, resumable, with approval-gated publishing
src/airlanelog/publish.py     Approval, Gold Parquet export, static JSON, audit bundle
src/airlanelog/retention.py   Purge job for expired Bronze and Silver position partitions
src/airlanelog/disclosure.py  Registry of filled-in values, Gold flag check, disclosure block
src/airlanelog/uncertainty.py Fuel uncertainty measurements and the per-leg band and grade
src/airlanelog/releases.py    adsb.lol release lookup and archive plausibility checks
src/airlanelog/archive_check.py HEAD check of the recorded adsb.lol assets
docs/DISCLOSURES.md           Every filled-in value, its flag and measured effect
src/airlanelog/cli.py         `airlanelog run` and `airlanelog purge`
tests/test_emissions.py       Allocation, RFI, fallback and Gold flag tests
tests/test_legs.py            Geometry, midnight, gaps and numerical tests
src/airlanelog/qa.py          Schema, manifest import and transactional QA
tests/test_import.py          Import isolation test
tests/test_ingest.py          Synthetic archives and ingest checks
tests/test_qa.py              Gate mutations, run isolation and Gold checks
tests/test_reference.py       Reference loaders on committed excerpts
tests/fixtures/               Small public-domain/synthetic test excerpts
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
