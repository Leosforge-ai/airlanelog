# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""Step 5: merge the numbers of steps 2 and 3 into coverage_stats.json (next to the maps)."""
import json

import numpy as np
from common import CELL_DEG, GAP_S, HERE, HIGH_FT, LOW_FT, WORK, horizon_km

p3 = json.loads((WORK / "stats_part3.json").read_text())
rg = json.loads((WORK / "ranges.json").read_text())
a = np.load(WORK / "analysis.npz")
REGIONS = ["Europe", "North America", "South America", "Africa", "Middle East", "South Asia", "East Asia", "Oceania",
           "North Atlantic", "Pacific", "Other"]
for i, name in enumerate(REGIONS):
    p3["regions"][name]["range_cruise"] = rg["range_by_region"][name].get("H")
    p3["regions"][name]["range_mid"] = rg["range_by_region"][name].get("M")
    p3["regions"][name]["range_low"] = rg["range_by_region"][name].get("L")

stats = {
    "product": "AirLaneLog",
    "period": {"from_utc": "2026-12-25T00:00:00Z", "to_utc": "2026-12-30T17:31:52Z",
               "note": "Silver positions of 25 to 29 December (five full UTC days) plus the tail of 30 December that belongs to legs "
                       "that departed on 29 December. Gold legs: departure dates 25 to 29 December."},
    "source": "adsb.lol globe_history_2026 archive (trace files), after the Pre-Bronze allowlist (commercial traffic only), "
              "cleaned and thinned by the AirLaneLog Silver step (cruise one point per 30 s, climb, descent and ground one per 5 s).",
    "grid": {"type": "equal-area latitude bands", "lat_band_deg": CELL_DEG, "cell_size_km": 55.6,
             "cells_total": int(a["lat"].size)},
    "bands": {"surface": "is_on_ground", "low": f"airborne, barometric altitude < {LOW_FT:.0f} ft",
              "mid": f"{LOW_FT:.0f} ft to FL250", "cruise": f"FL250 and up (>= {HIGH_FT:.0f} ft)"},
    "receiver_field": "none. The archive carries no receiver id, no receiver count and no receiver position per position; the rssi "
                      "column of Silver is empty for all 115,396,290 positions.",
    "receiver_areas": {
        "method": "a 55 km cell with at least {min_surface_positions} surface ADS-B positions on at least {min_days} days from at "
                  "least {min_aircraft} aircraft; neighbouring cells within 1.6 cell widths merged; one area per merged group, "
                  "drawn at the cell centre of its busiest cell".format(**rg["params"]),
        "count": len(rg["receiver_areas"]),
        "per_region": {r: rg["range_by_region"][r]["areas"] for r in REGIONS},
        "label": "ESTIMATED",
    },
    "ranges_measured_km": {
        b: {k: v for k, v in rg["range_by_band"][b].items()} for b in ("L", "M", "H")
    },
    "theoretical_horizon_km": {"L_3000ft": horizon_km(3000), "M_FL150": horizon_km(15000), "H_FL350": horizon_km(35000),
                               "formula": "1.23 x sqrt(height in ft) nautical miles, receiver at ground level"},
    "definitions": {
        "range": "Distance from the centre of a 55 km cell with received positions to the nearest estimated receiver area, weighted by "
                 "the positions in the cell; positions farther than 1.35 times the theoretical horizon of the band's top altitude "
                 "are counted as unanchored and left out. This is the distance to the nearest ESTIMATED area, a lower bound for the "
                 "range of any one receiver.",
        "bridged_km": f"great-circle length of every gap inside a track (more than {GAP_S:.0f} s between airborne samples), "
                      "kept only where the implied speed is 300 to 1,150 km/h and the gap is at least 150 km",
        "shadow_cell": "a cell with at least 4,000 bridged km in the window, where bridged km are at least 60% of all track km (received plus bridged)",
        "shadow_area": "connected group of shadow cells of at least 120,000 km2; groups over 2.4 million km2 are cut into pieces of about 1.6 million km2 (k-means)",
        "mostly_received": "received track km at least equal to bridged km",
    },
    "regions": p3["regions"],
    "shadow_areas": p3["shadow_areas"],
    "airports_scheduled_service_without_low_reception": p3["airports_scheduled_service_without_low_reception"],
    "receiver_area_check": p3["receiver_area_check"], "region_receiver_needs": p3["region_receiver_needs"],
    "airports_checked": p3["airports_checked"],
    "airports_without_low_reception_count": p3["airports_without_low_reception_count"],
    "totals": p3["totals"],
    "product_regions_unknown_airport_pct_by_day": json.loads((WORK / "unknown_by_day.json").read_text()),
}
(HERE / "coverage_stats.json").write_text(json.dumps(stats, indent=1))
print("coverage_stats.json written")
