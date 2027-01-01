# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""Step 9: write source_coverage.md (the coverage of the adsb.lol source itself) from coverage_stats.json and source_stats.json.

Numbers come from the two JSON files. The facts about adsb.lol and other providers are public statements quoted from the pages named
in the text, read on 2027-01-01; a fact taken only from a search result and not from the page itself is marked "(search result)".
"""

import json

from common import HERE

C = json.loads((HERE / "coverage_stats.json").read_text())
S = json.loads((HERE / "source_stats.json").read_text())
R = C["regions"]
W = S["allowlist_window_25_29_dec"]
D = W["dropped_share_by_reason"]
TH = S["thinning_29_dec"]
pc = lambda x: f"{x * 100:.0f}%"
pc1 = lambda x: f"{x * 100:.1f}%"
days = [d for d in S["allowlist_per_day"] if "2026-12-25" <= d["day"] <= "2026-12-29"]
lo, hi = min(d["kept_share"] for d in days), max(d["kept_share"] for d in days)
allday = S["allowlist_per_day"]
th = TH["points_by_band_and_source"]
tot_b = sum(v["bronze"] for k, v in th.items() if k in "GLMHU")
tot_s = sum(v["silver"] for k, v in th.items() if k in "GLMHU")
reach = {r["rank"]: r for r in S["shadow_reach_from_land"]}
out = []
w = out.append

w("# Coverage of the source: adsb.lol, 25 to 30 December 2026")
w("")
w("The owner's question: *if we also got the live stream, or paid for data, which areas would and would not be covered?* "
  "This note answers it for the source (adsb.lol) and for the alternatives, from public statements and from what is on disk. "
  "Nothing here is a product figure. Read 2027-01-01.")
w("")
w("## 1. Is our map the whole archive? No: it is the archive minus a filter")
w("")
w("The positions behind the map are the Silver positions of AirLaneLog. Between the archive and Silver the code path drops or thins data in the steps below "
  "(`src/airlanelog/archive.py`, `traces.py`, `ingest.py`, `tracks.py`). Shares are measured from the ingest manifests of the product (every day on disk) "
  "and from Bronze against Silver for 29 December. The raw archive is never stored, so what the dropped aircraft did cannot be measured from disk.")
w("")
w("| Step | What it drops or thins | Share | How measured |")
w("| --- | --- | ---: | --- |")
w("| 0. Archive itself | Only what the adsb.lol receivers heard and readsb wrote to its trace files. The `heatmap/` folder (the replay point cloud) is skipped by the product. How densely readsb writes points into a trace file is not stated on the pages read. | unknown | not measurable from disk |")
w(f"| 1. Whole-trace allowlist (Pre-Bronze, version 3) | A trace is kept only if it passes every test below; the first failed test is counted. Aircraft of the archive counted: **{W['kept_share'] * 100:.0f}%** "
  f"(25 to 29 Dec; {lo * 100:.0f}% to {hi * 100:.0f}% on single days; {S['allowlist_per_day'][0]['day']} to {S['allowlist_per_day'][-1]['day']} {min(d['kept_share'] for d in allday) * 100:.0f}% to {max(d['kept_share'] for d in allday) * 100:.0f}%). | "
  f"{(1 - W['kept_share']) * 100:.0f}% of aircraft | `manifests/ingest/dt=*.json`: {W['aircraft_in_archive']:,} aircraft in the archive, {W['aircraft_kept']:,} kept |")
labels = {"category": "category missing or not A2 to A5: general aviation (A1), rotorcraft, gliders, drones, ground vehicles, high-performance (A6), or no category at all",
          "type": "ICAO aircraft type not on the curated commercial type list (for example business jets and many turboprops)",
          "non_icao": "address is not a plain 6-digit ICAO hex (a leading `~`: TIS-B and ADS-R relayed targets without an ICAO address)",
          "designator": "callsign starts with an airline designator that is not on the allowlist",
          "flags": "database flags: military, interesting, privacy (PIA) or LADD addresses (`dbFlags & 15`), all dropped and never inspected further",
          "callsign": "callsign missing or not of the form designator + number"}
for k, v in D.items():
    w(f"|  1.{list(D).index(k) + 1}  test `{k}` | {labels[k]} | {pc1(v)} of aircraft | same manifests |")
w(f"| 2. Silver cleaning and thinning | Duplicate timestamps, speed jumps over 700 kt, then resampling: cruise (above 10,000 ft) one point per 30 s, climb, descent and ground one per 5 s. "
  f"Of the Bronze points of 29 Dec, Silver holds **{tot_s / tot_b * 100:.0f}%**: cruise {pc(th['H']['silver_share'])}, mid {pc(th['M']['silver_share'])}, low {pc(th['L']['silver_share'])}, surface {pc(th['G']['silver_share'])}; "
  f"MLAT {pc(th['src_mlat']['silver_share'])}, TIS-B {pc(th['src_tisb']['silver_share'])}. | {(1 - tot_s / tot_b) * 100:.0f}% of points | Bronze against Silver, 29 Dec UTC |")
c = TH["cells"]
w(f"| 2b. Effect of that thinning on the footprint | Occupied 55 km cells of 29 Dec that exist in Bronze but not in Silver: airborne {c['airborne']['cells_only_in_bronze']} of {c['airborne']['cells_in_bronze']:,} "
  f"({pc1(c['airborne']['share_lost'])}), cruise {pc1(c['cruise_fl250']['share_lost'])}, low level {pc1(c['low_3000ft']['share_lost'])}. Densities fall, the footprint hardly changes. | {pc1(c['airborne']['share_lost'])} of cells | same |")
w(f"| 3. Leg stitching | Aircraft with positions on 29 Dec: {TH['aircraft_bronze']:,} in Bronze, {TH['aircraft_silver']:,} in Silver. | {pc1(1 - TH['aircraft_silver'] / TH['aircraft_bronze'])} of aircraft | same |")
w("| 4. The analysis of this folder | Adds no filter on region or altitude. Positions without altitude (2,649) stay out of the bands; only flight-like gaps count as bridged (implied speed 300 to 1,150 km/h, at least 150 km). | tiny | `coverage_stats.json` |")
w("")
w("**Plain statement: the map is the archive minus the allowlist (about 71% of the aircraft records of a day are not counted), with the remaining positions thinned to about "
  f"{tot_s / tot_b * 100:.0f}%.** The thinning costs under 1% of the occupied cells. The allowlist is the step that matters, and its effect by region is not measurable from disk: "
  "the counts per reason exist, the positions of the dropped aircraft do not. Two directions are clear: "
  "(a) at cruise, airliners dominate, so the footprint of the map at FL250 and up should be close to the network's own footprint wherever airliners fly; "
  "(b) low-level reception, general-aviation areas, helicopters, and traffic of operators or types that the lists do not know (relevant in regions with many small or unlisted operators) are under-counted, "
  "so the map is a **lower bound** of what the network hears and cannot show where the network hears only small aircraft.")
w("")
w("**What a full answer needs:** one archive day streamed once, every trace counted per cell, band and admission class, with no identity stored. "
  "The script is prepared and tested on a synthetic three-trace tar, and has not been run on real data: `s8_archive_footprint.py`. It downloads a 3.4 GB day and decodes all traces "
  "(minutes of CPU, a few GB of memory), so it belongs after 23:00 Berlin time and needs the owner's approval. Until then no unfiltered map of the source can be drawn from what is on disk.")
w("")
w("## 2. Access levels of adsb.lol (public pages, read 2027-01-01)")
w("")
w("| Level | What it gives | Limits and conditions | Page |")
w("| --- | --- | --- | --- |")
w("| Daily archive | One release per day of \"the whole sky\": gzip JSON from readsb, `traces/` (one file per aircraft per day) and `heatmap/` (replay point cloud). Per point: signal quality fields (nic, nac_p, sil, rc, rssi) and the source `adsb`, `mlat` or `tisb`. Three instances are published (`readsb-prod-0`, `prod-1`, `staging-0`); prod powers the site, staging is the fallback. The repository says the data includes adsb.lol feeders and friends, FlyItalyADSB and TheAirTraffic.com; there are two prod replicas and one staging replica. | Free download from GitHub releases, ODbL-1.0 (the repository also carries CC0-1.0 for contributed data). Released once a day, so not live. The pages state the rssi field exists per point; in the Silver positions it is empty, so the product's copy carries no per-receiver signal data. | https://www.adsb.lol/docs/open-data/historical ; https://github.com/adsblol/globe_history_2026 |")
w("| Live API, no key | The same positions as the map, as JSON. | 500 requests per day per IP, ODbL-1.0. | https://www.adsb.lol/docs/open-data/free-adsb-api ; https://www.adsb.lol/docs/open-data/api |")
w("| Free keys | Anonymous key (30 days, 500/day), adhoc key (1,000/day, request form). | As listed. | https://www.adsb.lol/docs/open-data/api |")
w("| Feeder key (feeding the network) | 7,200 requests and 2 GB per day, plus the raw `re-api` (the readsb API of the entire network, stated as unfiltered and unmodified; the whole-world snapshot `?all` twice a minute; the continuous BEAST and MLAT outputs are paused). `re-api` answers only from the feeder's own station IP. | \"Personal, non-commercial use only. Commercial use needs a sponsorship.\" Feeding needs BEAST output on port 30005 from an own receiver; contributed data is waived to CC0. | https://www.adsb.lol/docs/feeders-only/re-api ; https://www.adsb.lol/sponsor ; https://www.adsb.lol/docs/get-started/introduction |")
w("| Sponsor plans | Requests per day rise with price; \"center\" adds a whole-world query in one request, \"oceanic\" a custom format and a real-time firehose. | EUR 20 / 50 / 99 / 499 / 999 per month (6,000 / 7,200 / 18,000 / 96,000 / 360,000 requests per day; data 2 / 2 / 20 / 100 / 500 GB per day; the EUR 50 tier is included with a feeder key). Billed in USD at EUR 1 = USD 1.20. | https://www.adsb.lol/sponsor |")
w("| Licence | API and archive: ODbL-1.0 (\"use the data freely, but keep derived databases open under the same licence\"). Data sent to the feed is waived to CC0. Accuracy and availability are not guaranteed. | Attribution and share-alike for derived databases apply to the product: the owner's check H-01. | https://www.adsb.lol/docs/privacy-license ; https://www.adsb.lol/docs/open-data/use-cases |")
w("")
w("**Does coverage differ between the archive and the live stream?** The pages say they are the same feed: the live page states that its numbers \"come from the same feed that powers the map, with no filtering\", "
  "the unfiltered page says \"nothing is filtered; everything we receive is published\" for \"the map, the API or the daily archive\", and `re-api` is \"the readsb API of our entire network, unfiltered and unmodified\". "
  "MLAT positions and TIS-B positions are in both and tagged `mlat` and `tisb` in the archive. **Nothing on the pages says that the live stream sees more than the archive or the reverse.** "
  "What the pages do not say: how densely readsb writes points into trace files, whether the contributors named by the repository (FlyItalyADSB, TheAirTraffic.com) are also in the live map, and whether `prod-1` or `staging-0` differ from `prod-0` in coverage (the product reads `prod-0` and checks archive size and folder count before use). "
  "**Satellite-relayed positions: no page of adsb.lol mentions satellite data at all**; the network is volunteer ground receivers plus MLAT computed from them. "
  "A feeder gets the same feed as everyone else plus quota and `re-api`; an own antenna adds coverage only around its own site (about 300 to 430 km at cruise height in open terrain, measured p95 of the network here: "
  f"{C['ranges_measured_km']['H']['p95_km']:.0f} km, theoretical FL350 horizon {C['theoretical_horizon_km']['H_FL350']:.0f} km).")
w("")
w("## 3. What adsb.lol publishes about its network")
w("")
w("- **Live numbers** (https://www.adsb.lol/live, read 2027-01-01): about 9,800 aircraft at once, 1,320 on the ground, roughly 290,000 messages per second and 126,000 positions per second at the moment of reading; the archive is stated as 5,943 GB over 1,436 days. "
  "The about page (https://www.adsb.lol/about) gives 14,043 contributing connections.")
w("- **Coverage statement** (https://www.adsb.lol/docs/open-data/coverage, updated 2026-12-04): \"coverage follows the receivers\"; a missing point means \"not seen in this feed\", not \"not there\"; the FAQ says coverage is \"denser near people and busy airspace, and thinner over oceans and remote areas\".")
w("- **No public coverage map or feeder map with positions.** The pages point to the live map and live numbers. `my.adsb.lol` shows only a feeder's own station, with a location that \"can be off by several hundreds kilometers\"; the MLAT map (`mlat.adsb.lol`) is for feeders and hides stations that use the privacy flag. "
  "I opened neither and took no feeder position; the estimated receiver areas of the map come from the data itself, at 55 km.")
w("- **Other data**: ACARS, VDL2 and HFDL (an HF link \"that covers the oceans where VHF does not reach\") can be sent to and read from adsb.lol; these are message feeds, and the page does not say that they carry aircraft positions for the archive (https://www.adsb.lol/docs/open-data/aircraft-data-links). Unverified as a supplement for oceanic shadows.")
w("")
w("## 4. Market context: what other sources would add")
w("")
w("Only public statements. *Page* = the page text was read on 2027-01-01; *search* = only a search-result summary, page not read; *not verified* = no public source found. "
  "Vendor statements are marketing claims and several are years old.")
w("")
w("| Source | Coverage type | What it says about coverage | Access condition | Public price | Basis |")
w("| --- | --- | --- | --- | --- | --- |")
w("| adsb.lol | Terrestrial, volunteer receivers, MLAT | As section 3 | Free archive and API; feeder key; sponsor plans | Yes, sponsor page | Page |")
w("| Other community networks: airplanes.live, adsb.fi, ADS-B Exchange | Terrestrial, volunteer receivers, MLAT | ADS-B Exchange calls itself the largest co-op of feeders (page). Feeder counts for airplanes.live and adsb.fi are 2023 forum figures (about 939 MLAT feeders and 1,714 feeders) and out of date. Whether they hear other regions than adsb.lol: unknown. | Feed an antenna; free community APIs for non-commercial use; ADS-B Exchange needs a commercial agreement for commercial use | ADS-B Exchange commercial price not public; airplanes.live and adsb.fi API terms not verified | ADS-B Exchange page; others search |")
w("| OpenSky Network | Terrestrial research network (and research data) | Crowd-sourced receivers, \"over 6000 registered receivers\" in the summaries found; a 2017 comparison found less coverage than FlightAware and Flightradar24 | Free for academic and governmental research (a data agreement), commercial licences sold separately | Commercial price not public | Search (the OpenSky page returned 404) |")
w("| Flightradar24 | Terrestrial (a blog says over 55,000 receivers, older posts 7,000 to 25,000) plus satellite ADS-B from several providers (Aireon, Spire named), plus radar in North America and Australia | Own blog: \"In Europe our ADS-B coverage is approximately 99%\" with good coverage in the US, Canada, Mexico, the Caribbean, Brazil, Russia, the Middle East, India, Japan, Thailand, Malaysia, Indonesia, Australia and New Zealand (an undated post from the 7,000-receiver era). Satellite positions are shown only where there is no terrestrial coverage, with latency of up to 10 minutes. About Syria: coverage limited, receivers hard to maintain, MLAT impossible (search result). | Host a receiver (free business plan for hosts); paid API and data services | API plans exist; public list not verified (a third-party page lists USD 9, 99 and 900 per month); enterprise data by agreement | Pages: how we track, satellite post; rest search |")
w("| FlightAware | Terrestrial (its own claim: over 41,000 receivers, search result) plus Aireon space-based ADS-B as a paid layer | FlightAware Global Platinum includes Aireon at USD 295 per month (business-aviation subscription, search result); Firehose (streaming data) offers Aireon as an optional layer | Feed a PiAware or FlightFeeder; Firehose by licence agreement | Firehose price by quote; AeroAPI per query (search result) | Page: Aireon; rest search |")
w("| RadarBox / AirNav | Terrestrial plus satellite | Own blog 2021: coverage above 90% in China, \"almost all airline routes covered by either ground-based ADS-B or satellite-based ADS-B\" (search result, page returned 403). FlightAware lists China outside four cities among areas lacking significant coverage (search result). The two statements conflict. | Paid plans and API; a pricing page exists | Page exists, not read | Search |")
w("| Aireon (via FlightAware, Flightradar24 and others) | Satellite: ADS-B receivers on the 66 Iridium NEXT satellites | \"Live positions, even over polar and oceanic regions\"; claims coverage of the 70% of airspace without ground surveillance (search result) | Commercial subscription through resellers | Aireon direct: not public | Page: FlightAware Aireon |")
w("| Spire Aviation | Satellite: over 100 nanosatellites, fused with ground data | \"Tracking aircraft even while they cross oceans, deserts, and mountains\"; 15-minute data cycles and over 150,000 flights a day are vendor figures (search result) | Demo and commercial contract | Not public | Page: Spire blog; rest search |")
w("| HFDL and ACARS message feeds (aircraft data links) | Terrestrial radio (HF reaches oceans) | adsb.lol collects them; whether they carry positions useful here: not verified | Feed a decoder | Free to send | Page |")
w("")
w("All satellite sources receive only ADS-B-equipped aircraft, as stated by Flightradar24; a flight that does not broadcast ADS-B is not seen from space either.")
w("")
w("## 5. Coverage by region")
w("")
w("The adsb.lol column is measured (through commercial flights, so a lower bound). *Covered*: at least half of the cells with traffic evidence have a received position; *partly*: a quarter to a half; *not covered*: under a quarter. "
  "The live column is the same feed (section 2); an own antenna adds a circle of about 360 to 430 km around its site. The last two columns are public claims, not measurements; *unknown* means no public statement was found.")
w("")
w("| Region | adsb.lol archive today (measured) | adsb.lol live, as feeder | Other terrestrial networks (claims) | Satellite ADS-B (claims) |")
w("| --- | --- | --- | --- | --- |")
cls = lambda x: "covered" if x >= 0.5 else ("partly" if x >= 0.25 else "not covered")
oth = {"Europe": "covered (Flightradar24: about 99%, old claim)", "North America": "covered (Flightradar24: good; radar added)",
       "South America": "partly: Brazil good (Flightradar24, old claim), rest unknown", "Africa": "unknown: no African country in the Flightradar24 list; no public map found",
       "Middle East": "partly: good in the Gulf (Flightradar24), Syria limited, jamming and airspace closures", "South Asia": "partly: India good (Flightradar24, old claim), rest unknown",
       "East Asia": "partly and disputed: Japan, Thailand, Malaysia, Indonesia good; China restricted for foreign receivers (2021 reports), RadarBox claims above 90%, FlightAware lists gaps",
       "Oceania": "covered in Australia and New Zealand (Flightradar24, old claim)", "North Atlantic": "not possible beyond the edges (open water over 426 km from land)",
       "Pacific": "not possible beyond islands and the rims (open water)"}
sat = {r: "covered, also oceans and poles (vendor claim)" for r in oth}
for r in ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania", "North Atlantic", "Pacific"]:
    d = R[r]
    x = d["share_cells_with_any_position"]
    w(f"| {r} | {cls(x)} ({pc(x)} of {d['cells_with_traffic_evidence']:,} cells; {d['receiver_areas']} estimated receiver areas) | same feed; own antenna adds local range | {oth[r]} | {sat[r]} |")
w("")
w("## 6. Which of the 12 shadows are dark on every terrestrial network, and which only on this one")
w("")
w(f"*Reach from land* = share of the area's bridged track km that lies within the radio horizon of a ground receiver on land "
  f"(FL350, {S['horizon_fl350_km']} km; measured network p95 {S['measured_p95_km']} km). Land is taken from Natural Earth at 55 km cell resolution, so small islands are missed and ships and rigs are not counted. "
  f"Over the twelve areas, {pc(S['shadows_total']['bridged_km_beyond_any_land_receiver'])} of the bridged km lie beyond any land receiver; **{pc(1 - S['shadows_total']['bridged_km_beyond_any_land_receiver'])} could be heard by a ground receiver on land.**")
w("")
w("| # | Area | Within horizon of land | Beyond land | Dark on | Why, from the sources |")
w("| ---: | --- | ---: | ---: | --- | --- |")
why = {1: ("this network, and weak on others", "Land. Flightradar24 says receivers are hard to maintain in Syria and MLAT is impossible there (search result); airspace closures and GNSS interference are documented for the region (Flightradar24 pages). Iraq: no statement found."),
       2: ("community networks", "Land. Reports from 2021 say China cracked down on foreign ADS-B receivers (search results); RadarBox claims above 90% through local and satellite data, FlightAware lists gaps; the claims conflict."),
       3: ("this network (west India, Oman); open water in part", "Mostly within reach of the Indian and Omani coast. Delhi has no low or surface position in the window at all. Why adsb.lol has few stations there: not stated."),
       4: ("this network; contested coasts", "Reachable from Vietnam, Hainan, the Philippines and Borneo. Flightradar24 names Thailand, Malaysia, Indonesia as good; the archive shows almost nothing here."),
       5: ("this network", "Islands and coasts of Indonesia and Malaysia are within reach; Flightradar24 names both as good (old claim)."),
       6: ("partly every terrestrial network", "About a third lies beyond the horizon of any land; the rest is reachable from Japan, Sakhalin and Kamchatka."),
       7: ("every terrestrial network", "No land within 426 km of any part: the centre is about 900 km from land. Only satellite ADS-B, or HF and other non-ADS-B sources, can see it."),
       8: ("this network", "Reachable from the Myanmar, Bangladesh, Indian and Andaman coasts; a fifth lies beyond."),
       9: ("partly every terrestrial network", "Islands (Bahamas, Bermuda, Caribbean) reach some of it; about 40% is open water."),
       10: ("this network, partly", "Newfoundland and Labrador reach most of it; a receiver there closes 28% alone (notes, section on closing shadows)."),
       11: ("this network", "Japan, Taiwan and the Chinese coast lie within reach."),
       12: ("every terrestrial network for most of it", "80% is beyond any land; Ireland, Iceland and the Faroes reach only the rim.")}
for rank in range(1, 13):
    r = reach[rank]
    dk, ex = why[rank]
    w(f"| {rank} | {r['name']} | {pc(r['bridged_km_within_fl350_horizon_of_land'])} | {pc(r['bridged_km_beyond_any_land_receiver'])} | {dk} | {ex} |")
w("")
w("Deserts are not among the twelve. Africa as a whole is almost dark in the archive (9% of cells with traffic evidence have a position); "
  "the sources found do not say whether other terrestrial networks hear it, so the Sahara and Central Africa are marked unknown in the region table.")
w("")
w("## 7. What is published, what is measured, what is unknown")
w("")
w("| Published by the sources | Measured here | Unknown or not verified |")
w("| --- | --- | --- |")
w("| Archive and live are the same unfiltered feed; both carry ADS-B, MLAT, TIS-B; archive tags the source per point; licence ODbL-1.0; access levels and prices of adsb.lol; about 14,000 connections and 9,800 aircraft at once; coverage \"follows the receivers\"; no satellite data mentioned. | "
  "What the map shows through commercial flights: density, shadows, estimated receiver areas, ranges; the share lost per step between archive and Silver; the share of each shadow within reach of land. | "
  "The footprint of the unfiltered archive (needs `s8`); receiver counts and positions of adsb.lol; how readsb thins trace files; whether live differs from the archive in any region; other networks' real coverage (claims only); prices of Aireon, Spire, FlightAware Firehose, OpenSky commercial licences, ADS-B Exchange commercial use. |")
w("")
w("## 8. Limits")
w("")
w("- The map is a lower bound of the network's footprint; its dropped aircraft are not recoverable from disk.")
w("- \"Within reach of land\" is geometry (radio horizon to the nearest land cell of Natural Earth at 55 km), not a statement that a receiver exists or is allowed there.")
w("- Vendor claims about other networks are marketing statements, several are old or from search summaries; none was checked against data.")
w("- OpenSky's own page could not be read (404); RadarBox's (403). No account, payment or key was used; pages were read as text only.")
w("- The six-day window is short and over the year-end holidays; a gap here may be an outage.")
(HERE / "source_coverage.md").write_text("\n".join(out) + "\n")
print("source_coverage.md written,", len(out), "lines")
