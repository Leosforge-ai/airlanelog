# AirLaneLog milestones

Mark a milestone done only after its checks pass and Claude approves the final branch.

| Milestone | Status | Exit criteria |
| --- | --- | --- |
| M0 Foundation | Review pending | Locked uv package, licence and source register, import isolation test and Ruff pass. |
| M1 Pre-Bronze filter and ingest | Planned | Stream synthetic split archives without raw storage. Test every exclusion, missing fields, corrupt records, mixed ground altitude and reconciled drop counts. |
| M2 Schema and 14 QA gates | Planned | Exercise all [14 gates](docs/ARCHITECTURE.md) on valid and corrupted fixtures. Verify sentinels, blank disclosure and Gold identity boundaries. |
| M3 Reference data loaders | Planned | Verify source terms, versions, hashes, commercial type and designator lists, airport data and official factor references. |
| M4 Legs and fuel | Planned | Stitch across midnight without duplicates. Test airspeed, convergence, gap handling and separate taxi fuel. |
| M5 Emissions and allocation | Planned | Verify mass balance, isolated DESNZ comparison and fallback, and combustion-only RFI. |
| M6 Three-day real run | Planned | Stream three consecutive days locally, verify the central departure day with both neighbours and pass blocking QA. |
| M7 Outputs, CLI and audit bundle | Planned | Reproduce an approved run from versioned inputs, manifests, code revision and credits. Test restatement without overwrites. |
| M8 Cloud and public site | Planned | Validate R2 access isolation, publication rights, brand availability, privacy and legal review before launch. |

The measured one-day storage lower bound is 0.50 GiB Bronze, 0.36 GiB Silver
points and about 6 MB for legs plus Gold combined per day. Recheck at M6.
Iceberg/Basin Catalog, D1 and Modal remain deferred options.
