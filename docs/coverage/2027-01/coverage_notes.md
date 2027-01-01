# AirLaneLog coverage and shadow map, 25 to 30 December 2026

**Read first:** the map is the archive minus a filter (about 71% of the aircraft of a day are not counted), so it shows the adsb.lol network as seen through commercial flights. The coverage of the source itself, its access levels and the alternatives are in [`source_coverage.md`](source_coverage.md).

Status: internal analysis for the owner. Nothing here is published, and no figure here is a product figure. It is a one-off look at where the positions in Silver come from and where they stop. The script, the numbers (`coverage_stats.json`) and the maps are in this folder.

## What is measured and what is estimated

| Item | Status | How |
| --- | --- | --- |
| Received positions, their density, their altitude bands | **Measured** | Counted in the Silver positions of the window. |
| Gaps inside tracks (a flight disappears and reappears) | **Measured** | Airborne samples more than 300 s apart in one leg, as the product itself counts them. |
| Flights with a gap, legs with an unknown airport | **Measured** | From `fact_flight_leg` (all 270,612 legs) and the Gold tables. |
| Receiver positions | **Not available** | The archive has no receiver id, no receiver count and no receiver position for a position. The `rssi` column of Silver is empty for all 115,396,290 positions. adsb.lol does not publish feeder positions. |
| Receiver areas | **ESTIMATED** | From aircraft heard on the ground, see the method. Shown as the centre of a 55 km cell, never finer. |
| Range (p50, p95) | **Measured**, against estimated areas | Distance of received positions to the nearest estimated area. |
| Radio horizon | **Theoretical reference** | 1.23 x sqrt(height in ft) nautical miles, receiver at ground level. |
| Shadow areas | **Derived from evidence** | Connected cells where bridged gaps dominate, see the method. Why the signal is missing is not known. |

## Data used

- Source: adsb.lol globe_history_2026 archive (trace files), after the Pre-Bronze allowlist (commercial traffic only), cleaned and thinned by the AirLaneLog Silver step (cruise one point per 30 s, climb, descent and ground one per 5 s).
- Period: 2026-12-25T00:00:00Z to 2026-12-30T17:31:52Z. Silver positions of 25 to 29 December (five full UTC days) plus the tail of 30 December that belongs to legs that departed on 29 December. Gold legs: departure dates 25 to 29 December.
- Positions: 115,396,290 (surface, below 3,000 ft, 3,000 ft to FL250, FL250 and up). Legs: 270,612. Gold legs of 25 to 29 December: 133,812.
- Grid: equal-area bands of 0.5 degrees of latitude, cells of about 55.6 km (165,016 cells on the globe).
- Reading: read-only DuckDB (memory limit 1 GB, 2 threads, spill on the main disk) on the Silver positions, `fact_flight_leg`, Gold and `airports.csv`; nothing was written to the product data.
- Silver is not a raw reception log. It holds commercial traffic only (the Pre-Bronze allowlist), and it is thinned: cruise one point per 30 s, climb, descent and ground one per 5 s. Counts compare cells inside one altitude band; they do not count receptions.

## Method

1. **Bands.** Surface (`is_on_ground`), low (below 3,000 ft), mid (3,000 ft to FL250), cruise (FL250 and up), on barometric altitude. Low-altitude positions can only be received near a receiver, cruise positions far from one.
2. **Estimated receiver areas.** A 55 km cell with at least 100 surface ADS-B positions on at least 3 days from at least 5 aircraft; neighbouring cells within 1.6 cell widths merged; one area per merged group, drawn at the cell centre of its busiest cell. Aircraft on the ground are heard only within a few tens of km of a receiver, so an area marks a receiver within about 50 km of an airport. All 287 areas lie within 60 km of an airport with scheduled service (median 21.4 km); this follows from the method and is no independent check of the receivers.
3. **Range.** Distance from the centre of a 55 km cell with received positions to the nearest estimated receiver area, weighted by the positions in the cell; positions farther than 1.35 times the theoretical horizon of the band's top altitude are counted as unanchored and left out. This is the distance to the nearest ESTIMATED area, a lower bound for the range of any one receiver.
4. **Bridged gaps.** Great-circle length of every gap inside a track (more than 300 s between airborne samples), kept only where the implied speed is 300 to 1,150 km/h and the gap is at least 150 km. 172,170 gaps were found, 119,717 were used (the rest imply a stop or an error).
5. **Shadow cells and areas.** A cell with at least 4,000 bridged km in the window, where bridged km are at least 60% of all track km (received plus bridged). Connected group of shadow cells of at least 120,000 km2; groups over 2.4 million km2 are cut into pieces of about 1.6 million km2 (k-means).
6. **Regions.** Cell centres are placed by Natural Earth country (Russia west of 60 E is Europe, east of it East Asia; Turkey and Iran are Middle East; Central Asia is South Asia; South-East Asia is in East Asia). Water within 300 km of land takes the region of the land. North Atlantic and Pacific are the open waters beyond; Indian Ocean, South Atlantic, Arctic and Antarctica are in Other.
7. **Names of shadow areas** are the nearest geographic feature to the centre of the area (a fixed list in `s3_stats.py`); they describe the place, not a cause.

## Coverage by altitude band

| Band | Positions | Measured p50 / p95 (km) | Radio horizon (km) | Share beyond 1.35 x horizon of any area |
| --- | ---: | ---: | ---: | ---: |
| Low, below 3,000 ft | 10,226,620 | under 30 / 117 | 125 (3,000 ft, FL150, FL350) | 6.2% |
| Mid, 3,000 ft to FL250 | 45,809,937 | 59 / 197 | 279 (3,000 ft, FL150, FL350) | 4.1% |
| Cruise, FL250 and up | 48,558,786 | 130 / 361 | 426 (3,000 ft, FL150, FL350) | 3.5% |

The low-band p50 is below the cell size (55 km), so it cannot be resolved. The measured cruise p95 of 361 km is 85% of the FL350 horizon. The share beyond the cap is received from receivers that the surface method does not find (remote, coastal or island sites), so the real number of receivers is higher than the estimate.

## Coverage by region

Cells with traffic evidence: a received position, a bridged gap, or at least 10 legs on a known route over the cell. *Any position*: the share of them with a received airborne position. *Mostly received*: received track km at least equal to bridged km. Legs belong to the region of their first position. Measured cruise range is p50 / p95 in km from the nearest estimated area of that region.

| Region | Cells with evidence | Any position | Mostly received | Airborne positions | Legs leaving | Legs with a gap | Unknown airport | Receiver areas | Cruise range (km) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Europe | 5,386 | 65% | 56% | 24,657,549 | 46,458 | 25% | 13% | 93 | 113 / 294 |
| North America | 12,765 | 54% | 45% | 56,357,899 | 117,733 | 20% | 8% | 124 | 127 / 318 |
| South America | 6,845 | 44% | 29% | 2,765,881 | 11,371 | 58% | 34% | 9 | 248 / 607 |
| Africa | 8,719 | 9% | 6% | 898,583 | 4,679 | 44% | 47% | 3 | 241 / 467 |
| Middle East | 2,239 | 35% | 18% | 4,639,808 | 17,231 | 61% | 45% | 14 | 167 / 418 |
| South Asia | 3,553 | 28% | 17% | 2,424,173 | 10,884 | 46% | 56% | 4 | 302 / 612 |
| East Asia | 12,406 | 17% | 10% | 10,645,993 | 56,723 | 55% | 59% | 20 | 166 / 331 |
| Oceania | 5,725 | 36% | 29% | 1,785,713 | 3,859 | 49% | 14% | 17 | 229 / 503 |
| North Atlantic | 8,846 | 7% | 3% | 241,151 | 602 | 49% | 56% | 2 | 275 / 575 |
| Pacific | 24,613 | 3% | 1% | 139,036 | 858 | 25% | 58% | 1 | 130 / 285 |
| Other | 9,872 | 2% | 1% | 39,557 | 214 | 62% | 89% | 0 | - |

All regions: 34.6% of legs have a gap (93,680 of 270,612), 26.3% have an airport that neither the track nor the callsign table gives, 10.9% have an inferred airport. 164,526 thousand km of track were bridged against 303,402 thousand km received.

Ocean regions have few legs that leave from inside them, so their legs column is small. Bridged gaps passing through them:

| Region | Legs with a bridged gap through it | Share of all legs | Bridged km (millions) | Received km (millions) |
| --- | ---: | ---: | ---: | ---: |
| North Atlantic | 11,842 | 4% | 22.17 | 1.35 |
| Pacific | 14,129 | 5% | 24.12 | 0.64 |
| Other | 5,730 | 2% | 6.25 | 0.25 |

Product regions (share of legs with an unknown airport on each day, from the daily summaries): 12-25: AF 58.7%, AS 59.9%, EU 12.6%, NA 8.0%, OC 15.9%, SA 37.7%; 12-26: AF 56.8%, AS 60.4%, EU 11.6%, NA 10.6%, OC 15.5%, SA 40.5%; 12-27: AF 54.4%, AS 60.7%, EU 11.3%, NA 9.0%, OC 14.1%, SA 37.8%; 12-28: AF 57.0%, AS 60.7%, EU 10.7%, NA 8.2%, OC 14.5%, SA 35.7%; 12-29: AF 56.4%, AS 60.5%, EU 10.3%, NA 7.9%, OC 16.2%, SA 36.6%. Oceania was closed on 29 December at 16.2%, Asia, Africa and South America were closed on all five days.

## The largest shadow areas

Twelve areas, ranked by bridged km. *Legs* are legs with a bridged gap through the area; the *unknown airport* share of those legs compares with 26% for all legs. *Gap share* is the part of those legs' distance that had to be filled in (whole legs, not only the part in the area). *Starts/ends in the air* count tracks first or last seen above 5,000 ft within one cell of the area (a flight that appears or vanishes there).

| # | Area | Size (km2) | Bridged / received km (millions) | Legs | Share of all legs | Unknown airport | Gap share | Starts / ends in the air |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Syria, Iraq, SE Turkey | 1,657,000 | 9.50 / 0.47 | 8,033 | 3.0% | 27% | 37% | 2,224 / 2,499 |
| 2 | Central-eastern China | 1,499,000 | 8.83 / 0.33 | 14,613 | 5.4% | 63% | 41% | 11,045 / 9,838 |
| 3 | Arabian Sea, west India | 2,337,000 | 8.70 / 0.21 | 6,889 | 2.5% | 30% | 41% | 4,111 / 3,989 |
| 4 | South China Sea | 1,975,000 | 8.32 / 0.17 | 8,212 | 3.0% | 26% | 42% | 1,963 / 2,034 |
| 5 | Sumatra, Java Sea, Borneo | 1,555,000 | 5.18 / 0.14 | 6,856 | 2.5% | 27% | 42% | 1,477 / 1,465 |
| 6 | Kurils and NW Pacific | 1,651,000 | 4.67 / 0.03 | 2,279 | 0.8% | 15% | 41% | 75 / 15 |
| 7 | Mid-Atlantic tracks | 1,836,000 | 4.59 / 0.00 | 4,008 | 1.5% | 6% | 36% | 0 / 0 |
| 8 | Bay of Bengal, Myanmar | 1,406,000 | 4.50 / 0.12 | 5,714 | 2.1% | 31% | 40% | 821 / 1,140 |
| 9 | Bahamas to Bermuda | 1,354,000 | 4.19 / 0.08 | 4,075 | 1.5% | 22% | 39% | 1,028 / 963 |
| 10 | Newfoundland offshore | 1,422,000 | 4.05 / 0.19 | 3,847 | 1.4% | 6% | 35% | 74 / 60 |
| 11 | East China Sea, Ryukyu | 912,000 | 3.95 / 0.12 | 5,097 | 1.9% | 21% | 40% | 1,599 / 2,598 |
| 12 | West of Ireland | 1,382,000 | 3.73 / 0.06 | 5,118 | 1.9% | 6% | 36% | 100 / 30 |

Why we think traffic exists there: in every area, flights were received on both sides and the product had to bridge the gap with a straight chord at a plausible speed (300 to 1,150 km/h). Where Gold has the legs (open regions only), the same legs are gap-filled in the fuel estimate:

| # | Area | Gold legs through it | Gap-filled | Not comparable | Partial track | Ocean gap |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | Syria, Iraq, SE Turkey | 26 | 26 | 4 | 8 | 1 |
| 5 | Sumatra, Java Sea, Borneo | 1 | 1 | 1 | 0 | 0 |
| 7 | Mid-Atlantic tracks | 2,805 | 2,805 | 1,039 | 184 | 2,805 |
| 9 | Bahamas to Bermuda | 3,173 | 3,173 | 387 | 1,036 | 520 |
| 10 | Newfoundland offshore | 2,622 | 2,622 | 892 | 135 | 2,596 |
| 12 | West of Ireland | 3,574 | 3,574 | 1,236 | 237 | 3,278 |

What it costs the product: the Asian and Middle Eastern areas lie on busy legs of regions that the unknown-airport gate keeps closed (29 December: Asia, which includes the Middle East, 60.5% unknown), so the cost there is **flights that never reach Gold**; in the areas 1 to 5 and 8 more than a quarter of the legs through them have an airport that is not known. The North Atlantic areas sit inside an open region: every transatlantic leg is gap-filled, so the cost there is **uncertainty and withheld legs** (comparable share falls when more than 80% of a leg is filled in; 4,174 Gold legs carry an ocean gap).

### What would close the three most valuable shadows

Chosen by flights affected among the areas a receiver can reach: the areas ranked 2, 4 and 1 above. Sites are 55 km cell centres on land from a greedy cover of the bridged km with the measured cruise p95 range (361 km); a real site needs a volunteer or partner there. One receiver is never enough.

- **2. Central-eastern China.** 14,613 legs. One receiver at 35.2 N 114.2 E closes 29% of the bridged km; four sites (35.2 N 114.2 E (East Asia, +29 points); 25.2 N 115.6 E (East Asia, +28 points); 23.8 N 109.8 E (East Asia, +14 points); 30.8 N 115.7 E (East Asia, +13 points)) close 84%, 4 sites close 80%. Another route: a second data source with receivers in that airspace.
- **4. South China Sea.** 8,212 legs. One receiver at 15.2 N 108.3 E closes 23% of the bridged km; four sites (15.2 N 108.3 E (East Asia, +23 points); 19.8 N 110.7 E (East Asia, +15 points); 16.2 N 119.8 E (East Asia, +12 points); 23.2 N 115.6 E (East Asia, +9 points)) close 59%, 9 sites close 80%. Another route: a second data source with receivers in that airspace.
- **1. Syria, Iraq, SE Turkey.** 8,033 legs. One receiver at 30.2 N 44.9 E closes 24% of the bridged km; four sites (30.2 N 44.9 E (Middle East, +24 points); 41.2 N 35.3 E (Middle East, +22 points); 40.8 N 46.9 E (Middle East, +16 points); 36.8 N 40.6 E (Middle East, +12 points)) close 74%, 5 sites close 80%. Another route: a second data source with receivers in that airspace.
- **Mid-Atlantic tracks and the other ocean areas.** No land lies within the measured range of the centre of the mid-Atlantic area, so no ground receiver closes it; a receiver in Iceland reaches only the edge of the area west of Ireland (7.5% of its bridged km; Ireland adds a few points). Closing it needs a source of aircraft positions that does not depend on land, for example space-based ADS-B data. It would turn the 100% gap-filled transatlantic legs into observed legs.

### South America and Africa

No earlier receiver analysis for South America was found in `docs`, `PROGRESS.md`, the spike folder or the project notes, so the number below is new. Only the gate figures of the M6 table (observed unknown airports of 78.0% in South America on 18 December) are older. Receivers needed to close the shadow-dominated cells of a whole region, counted with the same greedy cover (land cells, cruise p95 range):

| Region | Shadow-dominated area (km2) | Receivers for 50% of the bridged km | For 80% | Share closed by 60 receivers |
| --- | ---: | ---: | ---: | ---: |
| South America | 15,003,000 | 12 | 28 | 98% |
| Africa | 25,278,000 | 17 | 41 | 91% |

These counts assume receivers on a ground grid at the measured range; terrain, antenna height and the receivers that exist but were not found would change them. Read them as an order of magnitude.

## Major airports with scheduled traffic and no reception

Of 1,146 large airports with scheduled service and an IATA code, 562 have at least 10 callsigns on them in the VRS route table and fewer than 100 surface or low-level positions within 80 km in the window. The 15 with the most callsigns:

| Airport | Country | Callsigns on the route table | Surface and low positions within 80 km |
| --- | --- | ---: | ---: |
| DEL Indira Gandhi International Airport | IN | 6,659 | 0 |
| PVG Shanghai Pudong International Airport | CN | 5,154 | 0 |
| HER Heraklion International Nikos Kazantzakis Airport | GR | 3,937 | 0 |
| CAN Guangzhou Baiyun International Airport | CN | 3,676 | 15 |
| RHO Rhodes International Airport "Diagoras" | GR | 3,518 | 0 |
| HRG Hurghada International Airport | EG | 3,514 | 0 |
| PEK Beijing Capital International Airport | CN | 2,892 | 0 |
| ADB Adnan Menderes International Airport | TR | 2,881 | 0 |
| RAK Marrakesh Menara Airport | MA | 2,804 | 0 |
| BEG Belgrade Nikola Tesla Airport | RS | 2,777 | 0 |
| BOG El Dorado International Airport | CO | 2,752 | 0 |
| TFU Chengdu Tianfu International Airport | CN | 2,559 | 0 |
| CKG Chongqing Jiangbei International Airport | CN | 2,537 | 0 |
| JED King Abdulaziz International Airport | SA | 2,503 | 0 |
| HGH Hangzhou Xiaoshan International Airport | CN | 2,353 | 0 |

## Limits

- **Five holiday days.** 25 to 30 December has less traffic than a normal week, and one window cannot tell a permanent gap from a receiver that was off during these days.
- **Cause unknown.** A shadow is where the product does not receive. Missing receivers, terrain, restricted or jammed airspace and the Pre-Bronze filter all look the same here.
- **Commercial traffic only,** after the allowlist. Aircraft that fail the trace checks never reach Silver, and in regions with poor data this lowers the apparent coverage.
- **Receiver areas are a lower bound.** Several receivers at a busy airport are one area. Receivers away from airports (remote, coastal, island) are not found; 3.5% of cruise positions lie beyond 1.35 x the horizon of every area, which shows that they exist. No area is placed more precisely than a 55 km cell.
- **Ranges are distances to the nearest estimated area.** With overlapping receivers the range of any single receiver is larger than shown. The cell size limits every distance to about 28 km.
- **Chords are not routes.** A bridged gap is drawn as a great circle between the last and next position; real tracks, especially the North Atlantic Tracks, bend away from it by tens to hundreds of km. Shadow outlines are therefore soft at the edges.
- **Gaps filtered.** 30% of the gaps were left out (implied speed below 300 or above 1,150 km/h, or shorter than 150 km).
- **Approximate counts.** Aircraft and days per cell use approximate distinct counts (HyperLogLog), so a cell close to a threshold can flip between two runs of step 1; the area count stayed at 287 in both runs.
- **Regions from cell centres.** A leg belongs to the region of its first position; bridged km belong to the cell they cross.
- **Gold counts** exist only for regions that are open; closed regions have no Gold legs, so their cost is read from `fact_flight_leg`.

## Reproduce

All scripts declare their dependencies inline and run with `uv run --no-project`; none of them is a dependency of the product. Scratch data goes to `$COVERAGE_WORK` (default `~/lharaujo/airlanelog-coverage-work`, outside every repository); the data and brand-kit paths can be set with `AIRLANELOG_DATA`, `AIRLANELOG_REF` and `LEOSFORGE_BRAND_KIT`.

```sh
cd docs/coverage/2027-01
uv run --no-project s1_aggregate.py   # DuckDB (1 GB, 2 threads) over Silver positions: cells, legs, gaps
uv run --no-project s2_analyse.py     # regions, receiver areas, ranges, shadow cells
uv run --no-project s3_stats.py       # shadow areas, region table, airports, what would close them
uv run --no-project s5_finalise.py    # coverage_stats.json
uv run --no-project s4_render.py      # maps: master (PNG, PDF), 1200x1200 and 1080x1350, light and dark
uv run --no-project s6_notes.py       # this file
uv run --no-project s7_source.py      # source_stats.json: what is dropped between the archive and the map, reach of the shadows from land
uv run --no-project s9_source_notes.py  # source_coverage.md: coverage of the source itself, access levels, market context
# s8_archive_footprint.py streams one raw archive day (run on 29 December 2026 after 23:00 Berlin time, with the owner's approval; nothing is stored)
uv run --no-project s10_unfiltered.py   # source_unfiltered_stats.json: whole archive against commercial flights, shadows, low level
uv run --no-project s4_render.py both archive   # whole-archive master and 1200x1200 crop
```

Credits: positions from the adsb.lol archive (ODbL-1.0), cleaned by AirLaneLog; Natural Earth (public domain) for land, coast and borders; Host Grotesk (SIL OFL 1.1) from the Leosforge brand kit, used for all text because Atkinson Hyperlegible Next has only a slashed zero. The shadow and receiver layers are a derived database of the archive: not for public release before the ODbL share-alike check of the owner.
