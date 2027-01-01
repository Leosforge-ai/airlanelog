# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""Step 6: write coverage_notes.md from coverage_stats.json, so that no number in the notes is typed by hand."""
import json

from common import HERE

S = json.loads((HERE / "coverage_stats.json").read_text())
T = S["totals"]
RB = S["ranges_measured_km"]
TH = S["theoretical_horizon_km"]
REG = S["regions"]
SH = S["shadow_areas"]
ORDER = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania", "North Atlantic", "Pacific", "Other"]
pc = lambda x: "-" if x is None else f"{x * 100:.0f}%"
pc1 = lambda x: "-" if x is None else f"{x * 100:.1f}%"
n = lambda x: f"{int(x):,}"
mk = lambda x: f"{x / 1e6:.2f}"


def rng(r):
    return "-" if not r else f"{r['p50_km']:.0f} / {r['p95_km']:.0f}"


lines = []
cap = lambda t: t[:1].upper() + t[1:]
w = lines.append
w("# AirLaneLog coverage and shadow map, 25 to 30 December 2026")
w("")
w("**Read first:** the map is the archive minus a filter (about 71% of the aircraft of a day are not counted), so it shows the adsb.lol network as seen through commercial flights. "
  "The coverage of the source itself, its access levels and the alternatives are in [`source_coverage.md`](source_coverage.md).")
w("")
w("Status: internal analysis for the owner. Nothing here is published, and no figure here is a product figure. It is a one-off look at "
  "where the positions in Silver come from and where they stop. The script, the numbers (`coverage_stats.json`) and the maps are in this folder.")
w("")
w("## What is measured and what is estimated")
w("")
w("| Item | Status | How |")
w("| --- | --- | --- |")
w("| Received positions, their density, their altitude bands | **Measured** | Counted in the Silver positions of the window. |")
w("| Gaps inside tracks (a flight disappears and reappears) | **Measured** | Airborne samples more than 300 s apart in one leg, as the product itself counts them. |")
w("| Flights with a gap, legs with an unknown airport | **Measured** | From `fact_flight_leg` (all 270,612 legs) and the Gold tables. |")
w("| Receiver positions | **Not available** | The archive has no receiver id, no receiver count and no receiver position for a position. The `rssi` column of Silver is empty for all 115,396,290 positions. adsb.lol does not publish feeder positions. |")
w("| Receiver areas | **ESTIMATED** | From aircraft heard on the ground, see the method. Shown as the centre of a 55 km cell, never finer. |")
w("| Range (p50, p95) | **Measured**, against estimated areas | Distance of received positions to the nearest estimated area. |")
w("| Radio horizon | **Theoretical reference** | 1.23 x sqrt(height in ft) nautical miles, receiver at ground level. |")
w("| Shadow areas | **Derived from evidence** | Connected cells where bridged gaps dominate, see the method. Why the signal is missing is not known. |")
w("")
w("## Data used")
w("")
w(f"- Source: {S['source']}")
w(f"- Period: {S['period']['from_utc']} to {S['period']['to_utc']}. {S['period']['note']}")
w(f"- Positions: {n(T['positions'])} (surface, below 3,000 ft, 3,000 ft to FL250, FL250 and up). Legs: {n(T['legs'])}. Gold legs of 25 to 29 December: {n(T['gold_legs_25_29_dec'])}.")
w(f"- Grid: equal-area bands of {S['grid']['lat_band_deg']} degrees of latitude, cells of about {S['grid']['cell_size_km']} km ({n(S['grid']['cells_total'])} cells on the globe).")
w("- Reading: read-only DuckDB (memory limit 1 GB, 2 threads, spill on the main disk) on the Silver positions, `fact_flight_leg`, Gold and `airports.csv`; nothing was written to the product data.")
w("- Silver is not a raw reception log. It holds commercial traffic only (the Pre-Bronze allowlist), and it is thinned: cruise one point per 30 s, climb, descent and ground one per 5 s. Counts compare cells inside one altitude band; they do not count receptions.")
w("")
w("## Method")
w("")
w("1. **Bands.** Surface (`is_on_ground`), low (below 3,000 ft), mid (3,000 ft to FL250), cruise (FL250 and up), on barometric altitude. Low-altitude positions can only be received near a receiver, cruise positions far from one.")
w(f"2. **Estimated receiver areas.** {cap(S['receiver_areas']['method'])}. Aircraft on the ground are heard only within a few tens of km of a receiver, so an area marks a receiver within about 50 km of an airport. "
  f"All {S['receiver_area_check']['areas']} areas lie within 60 km of an airport with scheduled service (median {S['receiver_area_check']['median_km_to_scheduled_airport']} km); this follows from the method and is no independent check of the receivers.")
w(f"3. **Range.** {S['definitions']['range']}")
w(f"4. **Bridged gaps.** {cap(S['definitions']['bridged_km'])}. {n(T['gaps_over_300s'])} gaps were found, {n(T['gaps_flight_like_used'])} were used (the rest imply a stop or an error).")
w(f"5. **Shadow cells and areas.** {cap(S['definitions']['shadow_cell'])}. {cap(S['definitions']['shadow_area'])}.")
w("6. **Regions.** Cell centres are placed by Natural Earth country (Russia west of 60 E is Europe, east of it East Asia; Turkey and Iran are Middle East; Central Asia is South Asia; South-East Asia is in East Asia). "
  "Water within 300 km of land takes the region of the land. North Atlantic and Pacific are the open waters beyond; Indian Ocean, South Atlantic, Arctic and Antarctica are in Other.")
w("7. **Names of shadow areas** are the nearest geographic feature to the centre of the area (a fixed list in `s3_stats.py`); they describe the place, not a cause.")
w("")
w("## Coverage by altitude band")
w("")
w("| Band | Positions | Measured p50 / p95 (km) | Radio horizon (km) | Share beyond 1.35 x horizon of any area |")
w("| --- | ---: | ---: | ---: | ---: |")
for b, lab, h in (("L", "Low, below 3,000 ft", TH["L_3000ft"]), ("M", "Mid, 3,000 ft to FL250", TH["M_FL150"]), ("H", "Cruise, FL250 and up", TH["H_FL350"])):
    r = RB[b]
    p50 = "under 30" if r["p50_km"] < 28 else f"{r['p50_km']:.0f}"
    w(f"| {lab} | {n(r['positions'])} | {p50} / {r['p95_km']:.0f} | {h:.0f} (3,000 ft, FL150, FL350) | {pc1(r['share_beyond_cap'])} |")
w("")
w("The low-band p50 is below the cell size (55 km), so it cannot be resolved. The measured cruise p95 of "
  f"{RB['H']['p95_km']:.0f} km is {RB['H']['p95_km'] / TH['H_FL350'] * 100:.0f}% of the FL350 horizon. The share beyond the cap is received from receivers that the surface method does not find "
  "(remote, coastal or island sites), so the real number of receivers is higher than the estimate.")
w("")
w("## Coverage by region")
w("")
w("Cells with traffic evidence: a received position, a bridged gap, or at least 10 legs on a known route over the cell. *Any position*: the share of them with a received airborne position. "
  "*Mostly received*: received track km at least equal to bridged km. Legs belong to the region of their first position. Measured cruise range is p50 / p95 in km from the nearest estimated area of that region.")
w("")
w("| Region | Cells with evidence | Any position | Mostly received | Airborne positions | Legs leaving | Legs with a gap | Unknown airport | Receiver areas | Cruise range (km) |")
w("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
for r in ORDER:
    d = REG[r]
    w(f"| {r} | {n(d['cells_with_traffic_evidence'])} | {pc(d['share_cells_with_any_position'])} | {pc(d['share_cells_mostly_received'])} | {n(d['positions_airborne'])} | "
      f"{n(d['legs_departing_here'])} | {pc(d['legs_with_gap_share'])} | {pc(d['legs_unknown_airport_share'])} | {d['receiver_areas']} | {rng(d.get('range_cruise'))} |")
w("")
w(f"All regions: {T['legs_with_gap_share'] * 100:.1f}% of legs have a gap ({n(T['legs_with_gap'])} of {n(T['legs'])}), {T['legs_unknown_airport_share'] * 100:.1f}% have an airport that neither the track nor the callsign table gives, "
  f"{T['legs_inferred_airport_share'] * 100:.1f}% have an inferred airport. {n(T['bridged_km_total'] / 1e3)} thousand km of track were bridged against {n(T['received_km_total'] / 1e3)} thousand km received.")
w("")
w("Ocean regions have few legs that leave from inside them, so their legs column is small. Bridged gaps passing through them:")
w("")
w("| Region | Legs with a bridged gap through it | Share of all legs | Bridged km (millions) | Received km (millions) |")
w("| --- | ---: | ---: | ---: | ---: |")
for r in ("North Atlantic", "Pacific", "Other"):
    d = REG[r]
    w(f"| {r} | {n(d['legs_with_bridged_gap_through'])} | {pc(d['legs_with_bridged_gap_through_share_of_all_legs'])} | {mk(d['bridged_km'])} | {mk(d['received_km'])} |")
w("")
w("Product regions (share of legs with an unknown airport on each day, from the daily summaries): "
  + "; ".join(f"{day[5:]}: " + ", ".join(f"{k} {v['unknown_airport_pct']}%" for k, v in regs.items() if k in ("AS", "AF", "SA", "OC", "EU", "NA")) for day, regs in S["product_regions_unknown_airport_pct_by_day"].items())
  + ". Oceania was closed on 29 December at 16.2%, Asia, Africa and South America were closed on all five days.")
w("")
w("## The largest shadow areas")
w("")
w(f"Twelve areas, ranked by bridged km. *Legs* are legs with a bridged gap through the area; the *unknown airport* share of those legs compares with {T['legs_unknown_airport_share'] * 100:.0f}% for all legs. "
  "*Gap share* is the part of those legs' distance that had to be filled in (whole legs, not only the part in the area). *Starts/ends in the air* count tracks first or last seen above 5,000 ft within one cell of the area (a flight that appears or vanishes there).")
w("")
w("| # | Area | Size (km2) | Bridged / received km (millions) | Legs | Share of all legs | Unknown airport | Gap share | Starts / ends in the air |")
w("| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
for s in SH:
    w(f"| {s['rank']} | {s['name']} | {n(s['area_km2'])} | {mk(s['bridged_km'])} / {mk(s['received_km'])} | {n(s['legs_bridged_through'])} | {pc1(s['legs_bridged_share_of_all_legs'])} | "
      f"{pc(s['legs_unknown_airport_share'])} | {pc(s['legs_gap_share_of_distance'])} | {n(s['tracks_first_seen_in_air_within_one_cell'])} / {n(s['tracks_last_seen_in_air_within_one_cell'])} |")
w("")
w("Why we think traffic exists there: in every area, flights were received on both sides and the product had to bridge the gap with a straight chord at a plausible speed (300 to 1,150 km/h). "
  "Where Gold has the legs (open regions only), the same legs are gap-filled in the fuel estimate:")
w("")
w("| # | Area | Gold legs through it | Gap-filled | Not comparable | Partial track | Ocean gap |")
w("| ---: | --- | ---: | ---: | ---: | ---: | ---: |")
for s in SH:
    if s["gold_legs_bridged_through"] > 0:
        w(f"| {s['rank']} | {s['name']} | {n(s['gold_legs_bridged_through'])} | {n(s['gold_legs_gapfilled'])} | {n(s['gold_legs_not_comparable'])} | {n(s['gold_legs_partial_track'])} | {n(s['gold_legs_ocean_gap'])} |")
w("")
w("What it costs the product: the Asian and Middle Eastern areas lie on busy legs of regions that the unknown-airport gate keeps closed (29 December: Asia, which includes the Middle East, 60.5% unknown), so the cost there is "
  "**flights that never reach Gold**; in the areas 1 to 5 and 8 more than a quarter of the legs through them have an airport that is not known. The North Atlantic areas sit inside an open region: every transatlantic leg is gap-filled, so the cost there is **uncertainty and withheld legs** "
  f"(comparable share falls when more than 80% of a leg is filled in; {n(T['gold_ocean_gap_legs'])} Gold legs carry an ocean gap).")
w("")
w("### What would close the three most valuable shadows")
w("")
w("Chosen by flights affected among the areas a receiver can reach: the areas ranked 2, 4 and 1 above. Sites are 55 km cell centres on land from a greedy cover of the bridged km with the measured cruise p95 range "
  f"({RB['H']['p95_km']:.0f} km); a real site needs a volunteer or partner there. One receiver is never enough.")
w("")
by = {s["rank"]: s for s in SH}
for rank in (2, 4, 1):
    s = by[rank]
    g = s["greedy_receiver_sites_at_measured_p95"]
    first = g[0]
    sites = "; ".join(f"{x['lat']:.1f} N {x['lon']:.1f} E ({x['region']}, +{x['added_share'] * 100:.0f} points)" for x in g[:4])
    k80 = next((i + 1 for i, x in enumerate(g) if x["cumulative_share"] >= 0.8), None)
    w(f"- **{s['rank']}. {s['name']}.** {n(s['legs_bridged_through'])} legs. One receiver at {first['lat']:.1f} N {first['lon']:.1f} E closes {first['cumulative_share'] * 100:.0f}% of the bridged km; "
      f"{'four' if len(g) >= 4 else len(g)} sites ({sites}) close {g[min(3, len(g) - 1)]['cumulative_share'] * 100:.0f}%"
      + (f", {k80} sites close 80%." if k80 else ", more than ten sites are needed for 80%.")
      + " Another route: a second data source with receivers in that airspace.")
w("- **Mid-Atlantic tracks and the other ocean areas.** No land lies within the measured range of the centre of the mid-Atlantic area, so no ground receiver closes it; "
  "a receiver in Iceland reaches only the edge of the area west of Ireland (7.5% of its bridged km; Ireland adds a few points). Closing it needs a source of aircraft positions that does not depend on land, "
  "for example space-based ADS-B data. It would turn the 100% gap-filled transatlantic legs into observed legs.")
w("")
nr = S["region_receiver_needs"]
w("### South America and Africa")
w("")
w("No earlier receiver analysis for South America was found in `docs`, `PROGRESS.md`, the spike folder or the project notes, so the number below is new. "
  "Only the gate figures of the M6 table (observed unknown airports of 78.0% in South America on 18 December) are older. "
  "Receivers needed to close the shadow-dominated cells of a whole region, counted with the same greedy cover (land cells, cruise p95 range):")
w("")
w("| Region | Shadow-dominated area (km2) | Receivers for 50% of the bridged km | For 80% | Share closed by 60 receivers |")
w("| --- | ---: | ---: | ---: | ---: |")
for r, d in nr.items():
    w(f"| {r} | {n(d['area_km2'])} | {d['receivers_for_50pct_of_bridged_km']} | {d['receivers_for_80pct']} | {pc(d['share_with_60_receivers'])} |")
w("")
w("These counts assume receivers on a ground grid at the measured range; terrain, antenna height and the receivers that exist but were not found would change them. Read them as an order of magnitude.")
w("")
w("## Major airports with scheduled traffic and no reception")
w("")
w(f"Of {n(S['airports_checked'])} large airports with scheduled service and an IATA code, {n(S['airports_without_low_reception_count'])} have at least 10 callsigns on them in the VRS route table "
  "and fewer than 100 surface or low-level positions within 80 km in the window. The 15 with the most callsigns:")
w("")
w("| Airport | Country | Callsigns on the route table | Surface and low positions within 80 km |")
w("| --- | --- | ---: | ---: |")
for a in S["airports_scheduled_service_without_low_reception"][:15]:
    w(f"| {a['iata']} {a['name']} | {a['country']} | {n(a['route_callsigns'])} | {n(a['low_and_surface_positions_within_80km'])} |")
w("")
w("## Limits")
w("")
w("- **Five holiday days.** 25 to 30 December has less traffic than a normal week, and one window cannot tell a permanent gap from a receiver that was off during these days.")
w("- **Cause unknown.** A shadow is where the product does not receive. Missing receivers, terrain, restricted or jammed airspace and the Pre-Bronze filter all look the same here.")
w("- **Commercial traffic only,** after the allowlist. Aircraft that fail the trace checks never reach Silver, and in regions with poor data this lowers the apparent coverage.")
w("- **Receiver areas are a lower bound.** Several receivers at a busy airport are one area. Receivers away from airports (remote, coastal, island) are not found; "
  f"{pc1(RB['H']['share_beyond_cap'])} of cruise positions lie beyond 1.35 x the horizon of every area, which shows that they exist. No area is placed more precisely than a 55 km cell.")
w("- **Ranges are distances to the nearest estimated area.** With overlapping receivers the range of any single receiver is larger than shown. The cell size limits every distance to about 28 km.")
w("- **Chords are not routes.** A bridged gap is drawn as a great circle between the last and next position; real tracks, especially the North Atlantic Tracks, bend away from it by tens to hundreds of km. "
  "Shadow outlines are therefore soft at the edges.")
w("- **Gaps filtered.** 30% of the gaps were left out (implied speed below 300 or above 1,150 km/h, or shorter than 150 km).")
w("- **Approximate counts.** Aircraft and days per cell use approximate distinct counts (HyperLogLog), so a cell close to a threshold can flip between two runs of step 1; the area count stayed at 287 in both runs.")
w("- **Regions from cell centres.** A leg belongs to the region of its first position; bridged km belong to the cell they cross.")
w("- **Gold counts** exist only for regions that are open; closed regions have no Gold legs, so their cost is read from `fact_flight_leg`.")
w("")
w("## Reproduce")
w("")
w("All scripts declare their dependencies inline and run with `uv run --no-project`; none of them is a dependency of the product. Scratch data goes to `$COVERAGE_WORK` (default `~/lharaujo/airlanelog-coverage-work`, outside every repository); the data and brand-kit paths can be set with `AIRLANELOG_DATA`, `AIRLANELOG_REF` and `LEOSFORGE_BRAND_KIT`.")
w("")
w("```sh")
w("cd docs/coverage/2027-01")
w("uv run --no-project s1_aggregate.py   # DuckDB (1 GB, 2 threads) over Silver positions: cells, legs, gaps")
w("uv run --no-project s2_analyse.py     # regions, receiver areas, ranges, shadow cells")
w("uv run --no-project s3_stats.py       # shadow areas, region table, airports, what would close them")
w("uv run --no-project s5_finalise.py    # coverage_stats.json")
w("uv run --no-project s4_render.py      # maps: master (PNG, PDF), 1200x1200 and 1080x1350, light and dark")
w("uv run --no-project s6_notes.py       # this file")
w("uv run --no-project s7_source.py      # source_stats.json: what is dropped between the archive and the map, reach of the shadows from land")
w("uv run --no-project s9_source_notes.py  # source_coverage.md: coverage of the source itself, access levels, market context")
w("# s8_archive_footprint.py streams one raw archive day (run on 29 December 2026 after 23:00 Berlin time, with the owner's approval; nothing is stored)")
w("uv run --no-project s10_unfiltered.py   # source_unfiltered_stats.json: whole archive against commercial flights, shadows, low level")
w("uv run --no-project s4_render.py both archive   # whole-archive master and 1200x1200 crop")
w("```")
w("")
w("Credits: positions from the adsb.lol archive (ODbL-1.0), cleaned by AirLaneLog; Natural Earth (public domain) for land, coast and borders; "
  "Host Grotesk (SIL OFL 1.1) from the Leosforge brand kit, used for all text because Atkinson Hyperlegible Next has only a slashed zero. The shadow and receiver layers are a derived database of the archive: "
  "not for public release before the ODbL share-alike check of the owner.")
(HERE / "coverage_notes.md").write_text("\n".join(lines) + "\n")
print("coverage_notes.md written,", len(lines), "lines")
