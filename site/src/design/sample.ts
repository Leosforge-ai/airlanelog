/**
 * Sample data for the design reference pages (/design and /design/route): two real routes of the published route window
 * (six days to 23 December 2026), trimmed to the fields the route page uses. No identifiers: routes, aircraft types and airlines only.
 * The shapes are those of lib/types.ts on the route-comparison branch (RouteFile, Kind); see design/types.ts.
 */
import type { SampleData } from './types.ts'

export const SAMPLE: SampleData = 
{
 "window": {
  "end": "2026-12-23",
  "days": 6,
  "rules": {
   "min_aircraft": 2,
   "min_days": 3,
   "min_flights": 10
  },
  "group_threshold_pct": 15.0
 },
 "kinds": [
  {
   "code": "INFERRED_AIRPORT",
   "title": "Airport taken from a route table",
   "text": "One end of this flight was not seen on the ground by the receivers. The airport comes from a public table of airline routes, matched to the callsign and checked against the flight path. It can be wrong.",
   "window_pct": 5.8
  },
  {
   "code": "PARTIAL_TRACK",
   "title": "Fuel covers only the part of the flight we saw",
   "text": "Take-off or landing was not observed, so the fuel counts only the observed part of the flight and is too low. These flights are never added to the totals of fully observed flights.",
   "window_pct": 5.8
  },
  {
   "code": "SYNONYM_MODEL",
   "title": "Fuel from a similar aircraft model",
   "text": "No performance model exists for this exact aircraft type, so the model of a similar type chosen by the OpenAP library was used.",
   "window_pct": 36.8
  },
  {
   "code": "SURROGATE_MODEL",
   "title": "Fuel from a reviewed substitute model",
   "text": "No sound model exists for this aircraft type, so the model of a reviewed sibling type was used (with a cited ratio where the type is a newer version of it).",
   "window_pct": 8.8
  },
  {
   "code": "DISTANCE_FALLBACK",
   "title": "Emissions from a distance factor",
   "text": "No fuel estimate was possible, so emissions come from a published average per tonne-kilometre or passenger-kilometre.",
   "window_pct": 0.0
  },
  {
   "code": "INTERPOLATED_GAP",
   "title": "Gaps in the track were bridged",
   "text": "The receivers lost the aircraft for a while. The missing part was filled with a straight, level flight between the last and next position.",
   "window_pct": 34.1
  },
  {
   "code": "REPAIRED_POINTS",
   "title": "Invalid position data was repaired",
   "text": "Some speed, altitude or climb-rate readings were missing or impossible and were interpolated from their neighbours.",
   "window_pct": 31.4
  },
  {
   "code": "GROUND_SPEED_AS_AIRSPEED",
   "title": "Ground speed used as airspeed",
   "text": "The aircraft did not broadcast its airspeed for all or part of the flight, so ground speed was used. Wind is not modelled, so headwinds and tailwinds change the real fuel burn.",
   "window_pct": 100.0
  },
  {
   "code": "DEFAULT_MASS",
   "title": "Aircraft mass assumed",
   "text": "Take-off mass is not known. The model assumes a payload and no extra reserve fuel: the flight's modelled passenger load factor applied to the payload capacity where one exists (fuel_load_source RESOLVED_LOAD_FACTOR), otherwise a typical 80 percent of capacity. The range between an empty and a full aircraft is shown as the low and high estimate.",
   "window_pct": 100.0
  },
  {
   "code": "UNCONVERGED_OR_CAPPED",
   "title": "Mass estimate did not settle",
   "text": "The iteration that finds the take-off mass did not converge or hit the maximum take-off mass, so this fuel figure is less reliable.",
   "window_pct": 0.0
  },
  {
   "code": "ASSUMED_SEATS",
   "title": "Seat count is an assumed figure",
   "text": "No reported seats per flight exist for this aircraft type and operator. The seat count is the maximum from the aircraft model library (more than most cabins hold), a US average for the type used outside the United States, or an average for the aircraft class. Passenger numbers and per-passenger figures can be off.",
   "window_pct": 29.0
  },
  {
   "code": "DEFAULT_LOAD",
   "title": "Load comes from an average, not from this operator or route",
   "text": "No published load figure exists for this operator or route. The passenger load factor, cargo or payload is an average for the aircraft class and distance (or a national average). Per-passenger and per-tonne figures built on it are defaults.",
   "window_pct": 39.0
  },
  {
   "code": "MODELLED_LOAD",
   "title": "Passengers and cargo are assumed",
   "text": "Passenger and cargo numbers are typical values, not measurements. Any per-passenger or per-tonne-kilometre figure is modelled. Where a passenger load factor exists for the flight, the fuel estimate also uses it as the payload, so the fuel depends on this assumption.",
   "window_pct": 100.0
  },
  {
   "code": "LOAD_CELL_SKIPPED",
   "title": "A narrower load figure was set aside",
   "text": "The load figure for this operator and route came from too few flights, or its passenger load factor was implausibly low for scheduled service, so the next broader average was used instead. The flight's load source says which cell was skipped and why.",
   "window_pct": 1.2
  },
  {
   "code": "FUEL_CALIBRATED",
   "title": "Fuel scaled to published fuel statistics",
   "text": "The fuel model of this aircraft type was compared with the fuel that US airlines report per flight hour, found too high or too low, and the fuel flow in cruise and descent (not in climb, not on the ground) is multiplied by the ratio found (shown in the data of the type); for a newer version of a type the model of the older type times a cited ratio is used. The ratio comes from US airlines' reports and is assumed to hold for other airlines.",
   "window_pct": 15.3
  },
  {
   "code": "NOT_COMPARABLE",
   "title": "Fuel model not validated: keep out of comparisons",
   "text": "The fuel model of this aircraft type could not be validated against published fuel statistics, or is the model of another aircraft, or more than 80 percent of the flight over the ocean was filled in. The flight counts in totals with a wider uncertainty, and must not be ranked or compared.",
   "window_pct": 10.1
  },
  {
   "code": "OCEAN_GAP",
   "title": "Part of the flight over the ocean was filled in",
   "text": "No positions were received for part of this flight between Europe and North America (mostly over the ocean). That stretch is filled in with a straight great-circle flight at the speeds before and after it, without wind or the real routing. The share of the distance is given (ocean_gap_share_pct); the uncertainty grows with it, and above the limit stated in the data the flight is marked not comparable.",
   "window_pct": 3.1
  }
 ],
 "routes": {
  "KLAS-KLAX": {
   "route_key": "KLAS-KLAX",
   "distance_km": 380.0,
   "band": "short",
   "airports": {
    "KLAS": {
     "icao": "KLAS",
     "iata": "LAS",
     "name": "Harry Reid International Airport",
     "city": "Las Vegas",
     "country": "US"
    },
    "KLAX": {
     "icao": "KLAX",
     "iata": "LAX",
     "name": "Los Angeles International Airport",
     "city": "Los Angeles",
     "country": "US"
    }
   },
   "directions": [
    {
     "origin": "KLAS",
     "dest": "KLAX",
     "route": {
      "flights": 123,
      "days": 6,
      "aircraft": 110,
      "compared": true,
      "g_per_pkm": {
       "median": 160.6,
       "p25": 136.3,
       "p75": 184.2
      },
      "method_band_pct": 11.0,
      "pct_partial_legs": 0.0,
      "fills": {
       "DEFAULT_MASS": 100.0,
       "FUEL_CALIBRATED": 10.6,
       "GROUND_SPEED_AS_AIRSPEED": 100.0,
       "INTERPOLATED_GAP": 2.4,
       "LOAD_CELL_SKIPPED": 0.8,
       "MODELLED_LOAD": 100.0,
       "NOT_COMPARABLE": 4.9,
       "REPAIRED_POINTS": 2.4,
       "SURROGATE_MODEL": 9.8,
       "SYNONYM_MODEL": 26.8
      },
      "load_layers": {
       "CARRIER_ROUTE_TYPE": 94.3,
       "CARRIER_TYPE": 5.7
      },
      "seat_basis": {
       "BTS_T100:CARRIER_ROUTE_TYPE": 95.1,
       "BTS_T100:CARRIER_TYPE": 4.9
      }
     },
     "types": [
      {
       "flights": 26,
       "days": 6,
       "aircraft": 19,
       "compared": true,
       "g_per_pkm": {
        "median": 150.3,
        "p25": 144.3,
        "p75": 156.5
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B738",
       "name": "Boeing 737-800",
       "group": "same",
       "vs_route_pct": -6.4,
       "not_compared_reason": null
      },
      {
       "flights": 23,
       "days": 6,
       "aircraft": 22,
       "compared": true,
       "g_per_pkm": {
        "median": 177.2,
        "p25": 173.1,
        "p75": 185.5
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 4.3,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 4.3
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B737",
       "name": "Boeing 737-700",
       "group": "same",
       "vs_route_pct": 10.3,
       "not_compared_reason": null
      },
      {
       "flights": 20,
       "days": 6,
       "aircraft": 17,
       "compared": true,
       "g_per_pkm": {
        "median": 209.0,
        "p25": 206.1,
        "p75": 213.2
       },
       "method_band_pct": 15.8,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 5.0,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 5.0,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "E75L",
       "name": "Embraer E175",
       "group": "higher",
       "vs_route_pct": 30.1,
       "not_compared_reason": null
      },
      {
       "flights": 14,
       "days": 6,
       "aircraft": 13,
       "compared": true,
       "g_per_pkm": {
        "median": 134.3,
        "p25": 128.9,
        "p75": 161.7
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 7.1,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 7.1
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "A321",
       "name": "Airbus A321",
       "group": "same",
       "vs_route_pct": -16.4,
       "not_compared_reason": null
      },
      {
       "flights": 11,
       "days": 5,
       "aircraft": 11,
       "compared": true,
       "g_per_pkm": {
        "median": 120.4,
        "p25": 119.3,
        "p75": 122.1
       },
       "method_band_pct": 18.3,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B38M",
       "name": "Boeing 737 MAX 8",
       "group": "lower",
       "vs_route_pct": -25.1,
       "not_compared_reason": null
      },
      {
       "flights": 10,
       "days": 6,
       "aircraft": 10,
       "compared": true,
       "g_per_pkm": {
        "median": 159.7,
        "p25": 152.1,
        "p75": 160.7
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B739",
       "name": "Boeing 737-900",
       "group": "same",
       "vs_route_pct": -0.6,
       "not_compared_reason": null
      }
     ],
     "operators": [
      {
       "flights": 34,
       "days": 6,
       "aircraft": 33,
       "compared": true,
       "g_per_pkm": {
        "median": 173.4,
        "p25": 154.7,
        "p75": 182.4
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 2.9,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 2.9,
        "SYNONYM_MODEL": 17.6
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "SWA",
       "name": "Southwest Airlines",
       "group": "same",
       "vs_route_pct": 7.9,
       "not_compared_reason": null
      },
      {
       "flights": 26,
       "days": 6,
       "aircraft": 19,
       "compared": true,
       "g_per_pkm": {
        "median": 145.7,
        "p25": 135.3,
        "p75": 150.6
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 7.7,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "LOAD_CELL_SKIPPED": 3.8,
        "MODELLED_LOAD": 100.0,
        "SURROGATE_MODEL": 3.8
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 76.9,
        "CARRIER_TYPE": 23.1
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 80.8,
        "BTS_T100:CARRIER_TYPE": 19.2
       },
       "operator": "DAL",
       "name": "Delta Air Lines",
       "group": "same",
       "vs_route_pct": -9.3,
       "not_compared_reason": null
      },
      {
       "flights": 21,
       "days": 6,
       "aircraft": 18,
       "compared": true,
       "g_per_pkm": {
        "median": 209.0,
        "p25": 206.1,
        "p75": 213.2
       },
       "method_band_pct": 15.8,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 4.8,
        "MODELLED_LOAD": 100.0,
        "NOT_COMPARABLE": 4.8,
        "REPAIRED_POINTS": 4.8,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 95.2,
        "CARRIER_TYPE": 4.8
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 95.2,
        "BTS_T100:CARRIER_TYPE": 4.8
       },
       "operator": "SKW",
       "name": "SkyWest",
       "group": "higher",
       "vs_route_pct": 30.1,
       "not_compared_reason": null
      },
      {
       "flights": 17,
       "days": 6,
       "aircraft": 17,
       "compared": true,
       "g_per_pkm": {
        "median": 160.0,
        "p25": 153.1,
        "p75": 163.4
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "SYNONYM_MODEL": 5.9
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "UAL",
       "name": "United Airlines",
       "group": "same",
       "vs_route_pct": -0.4,
       "not_compared_reason": null
      },
      {
       "flights": 13,
       "days": 5,
       "aircraft": 11,
       "compared": false,
       "g_per_pkm": {
        "median": null,
        "p25": null,
        "p75": null
       },
       "method_band_pct": null,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 61.5,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 7.7,
        "MODELLED_LOAD": 100.0,
        "NOT_COMPARABLE": 38.5,
        "REPAIRED_POINTS": 7.7,
        "SURROGATE_MODEL": 61.5
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "FFT",
       "name": "Frontier Airlines",
       "group": null,
       "vs_route_pct": null,
       "not_compared_reason": "Fewer than 10 comparable, fully observed flights on 3 days by 2 aircraft."
      },
      {
       "flights": 12,
       "days": 6,
       "aircraft": 12,
       "compared": true,
       "g_per_pkm": {
        "median": 135.2,
        "p25": 120.5,
        "p75": 170.3
       },
       "method_band_pct": 18.3,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 25.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "SURROGATE_MODEL": 25.0,
        "SYNONYM_MODEL": 41.7
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "AAL",
       "name": "American Airlines",
       "group": "same",
       "vs_route_pct": -15.8,
       "not_compared_reason": null
      }
     ]
    },
    {
     "origin": "KLAX",
     "dest": "KLAS",
     "route": {
      "flights": 118,
      "days": 6,
      "aircraft": 102,
      "compared": true,
      "g_per_pkm": {
       "median": 183.1,
       "p25": 155.8,
       "p75": 211.5
      },
      "method_band_pct": 11.0,
      "pct_partial_legs": 0.0,
      "fills": {
       "ASSUMED_SEATS": 0.8,
       "DEFAULT_LOAD": 0.8,
       "DEFAULT_MASS": 100.0,
       "FUEL_CALIBRATED": 10.2,
       "GROUND_SPEED_AS_AIRSPEED": 100.0,
       "INTERPOLATED_GAP": 2.5,
       "MODELLED_LOAD": 100.0,
       "NOT_COMPARABLE": 4.2,
       "REPAIRED_POINTS": 2.5,
       "SURROGATE_MODEL": 9.3,
       "SYNONYM_MODEL": 25.4
      },
      "load_layers": {
       "CARRIER_ROUTE_TYPE": 94.9,
       "CARRIER_TYPE": 4.2,
       "TYPE_ALL_CARRIERS": 0.8
      },
      "seat_basis": {
       "BTS_T100:CARRIER_ROUTE_TYPE": 94.9,
       "BTS_T100:CARRIER_TYPE": 4.2,
       "TYPE_SEAT_PRIOR": 0.8
      }
     },
     "types": [
      {
       "flights": 26,
       "days": 6,
       "aircraft": 23,
       "compared": true,
       "g_per_pkm": {
        "median": 204.0,
        "p25": 195.3,
        "p75": 219.1
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B737",
       "name": "Boeing 737-700",
       "group": "same",
       "vs_route_pct": 11.4,
       "not_compared_reason": null
      },
      {
       "flights": 23,
       "days": 6,
       "aircraft": 16,
       "compared": true,
       "g_per_pkm": {
        "median": 170.6,
        "p25": 157.1,
        "p75": 184.1
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 4.3,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 4.3
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B738",
       "name": "Boeing 737-800",
       "group": "same",
       "vs_route_pct": -6.8,
       "not_compared_reason": null
      },
      {
       "flights": 19,
       "days": 6,
       "aircraft": 16,
       "compared": true,
       "g_per_pkm": {
        "median": 237.1,
        "p25": 218.6,
        "p75": 241.4
       },
       "method_band_pct": 15.8,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 5.3,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 5.3,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "E75L",
       "name": "Embraer E175",
       "group": "higher",
       "vs_route_pct": 29.5,
       "not_compared_reason": null
      },
      {
       "flights": 15,
       "days": 5,
       "aircraft": 13,
       "compared": true,
       "g_per_pkm": {
        "median": 157.9,
        "p25": 146.5,
        "p75": 163.6
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "A321",
       "name": "Airbus A321",
       "group": "same",
       "vs_route_pct": -13.8,
       "not_compared_reason": null
      },
      {
       "flights": 10,
       "days": 4,
       "aircraft": 10,
       "compared": true,
       "g_per_pkm": {
        "median": 137.7,
        "p25": 133.6,
        "p75": 142.7
       },
       "method_band_pct": 18.3,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B38M",
       "name": "Boeing 737 MAX 8",
       "group": "same",
       "vs_route_pct": -24.8,
       "not_compared_reason": null
      }
     ],
     "operators": [
      {
       "flights": 34,
       "days": 6,
       "aircraft": 31,
       "compared": true,
       "g_per_pkm": {
        "median": 200.4,
        "p25": 183.0,
        "p75": 214.8
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "SYNONYM_MODEL": 17.6
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "SWA",
       "name": "Southwest Airlines",
       "group": "same",
       "vs_route_pct": 9.5,
       "not_compared_reason": null
      },
      {
       "flights": 25,
       "days": 6,
       "aircraft": 17,
       "compared": true,
       "g_per_pkm": {
        "median": 161.5,
        "p25": 156.0,
        "p75": 168.3
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 4.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 8.0,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 8.0,
        "SURROGATE_MODEL": 4.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 80.0,
        "CARRIER_TYPE": 20.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 80.0,
        "BTS_T100:CARRIER_TYPE": 20.0
       },
       "operator": "DAL",
       "name": "Delta Air Lines",
       "group": "same",
       "vs_route_pct": -11.8,
       "not_compared_reason": null
      },
      {
       "flights": 19,
       "days": 6,
       "aircraft": 16,
       "compared": true,
       "g_per_pkm": {
        "median": 237.1,
        "p25": 218.6,
        "p75": 241.4
       },
       "method_band_pct": 15.8,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 5.3,
        "MODELLED_LOAD": 100.0,
        "REPAIRED_POINTS": 5.3,
        "SYNONYM_MODEL": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "SKW",
       "name": "SkyWest",
       "group": "higher",
       "vs_route_pct": 29.5,
       "not_compared_reason": null
      },
      {
       "flights": 15,
       "days": 6,
       "aircraft": 15,
       "compared": true,
       "g_per_pkm": {
        "median": 182.7,
        "p25": 178.3,
        "p75": 184.7
       },
       "method_band_pct": 11.0,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "UAL",
       "name": "United Airlines",
       "group": "same",
       "vs_route_pct": -0.2,
       "not_compared_reason": null
      },
      {
       "flights": 13,
       "days": 6,
       "aircraft": 11,
       "compared": false,
       "g_per_pkm": {
        "median": null,
        "p25": null,
        "p75": null
       },
       "method_band_pct": null,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 53.8,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "MODELLED_LOAD": 100.0,
        "NOT_COMPARABLE": 38.5,
        "SURROGATE_MODEL": 53.8
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "operator": "FFT",
       "name": "Frontier Airlines",
       "group": null,
       "vs_route_pct": null,
       "not_compared_reason": "Fewer than 10 comparable, fully observed flights on 3 days by 2 aircraft."
      }
     ]
    }
   ]
  },
  "EGLL-KLAX": {
   "route_key": "EGLL-KLAX",
   "distance_km": 8760.0,
   "band": "long",
   "airports": {
    "EGLL": {
     "icao": "EGLL",
     "iata": "LHR",
     "name": "London Heathrow Airport",
     "city": "London",
     "country": "GB"
    },
    "KLAX": {
     "icao": "KLAX",
     "iata": "LAX",
     "name": "Los Angeles International Airport",
     "city": "Los Angeles",
     "country": "US"
    }
   },
   "directions": [
    {
     "origin": "EGLL",
     "dest": "KLAX",
     "route": {
      "flights": 32,
      "days": 6,
      "aircraft": 28,
      "compared": true,
      "g_per_pkm": {
       "median": 92.3,
       "p25": 86.9,
       "p75": 94.8
      },
      "method_band_pct": 13.9,
      "pct_partial_legs": 0.0,
      "fills": {
       "DEFAULT_MASS": 100.0,
       "FUEL_CALIBRATED": 100.0,
       "GROUND_SPEED_AS_AIRSPEED": 100.0,
       "INTERPOLATED_GAP": 100.0,
       "MODELLED_LOAD": 100.0,
       "OCEAN_GAP": 100.0,
       "REPAIRED_POINTS": 100.0,
       "SYNONYM_MODEL": 3.1
      },
      "load_layers": {
       "CARRIER_ROUTE_TYPE": 96.9,
       "CARRIER_TYPE": 3.1
      },
      "seat_basis": {
       "BTS_T100:CARRIER_ROUTE_TYPE": 96.9,
       "BTS_T100:CARRIER_TYPE": 3.1
      },
      "ocean_gap_share_pct": {
       "median": 54.6,
       "p95": 60.2
      }
     },
     "types": [
      {
       "flights": 20,
       "days": 6,
       "aircraft": 17,
       "compared": true,
       "g_per_pkm": {
        "median": 94.1,
        "p25": 92.3,
        "p75": 95.8
       },
       "method_band_pct": 13.6,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 100.0,
        "MODELLED_LOAD": 100.0,
        "OCEAN_GAP": 100.0,
        "REPAIRED_POINTS": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B77W",
       "name": "Boeing 777-300ER",
       "group": "same",
       "vs_route_pct": 2.0,
       "not_compared_reason": null
      }
     ],
     "operators": [
      {
       "flights": 15,
       "days": 6,
       "aircraft": 13,
       "compared": true,
       "g_per_pkm": {
        "median": 94.6,
        "p25": 93.2,
        "p75": 96.4
       },
       "method_band_pct": 13.6,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 100.0,
        "MODELLED_LOAD": 100.0,
        "OCEAN_GAP": 100.0,
        "REPAIRED_POINTS": 100.0,
        "SYNONYM_MODEL": 6.7
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 93.3,
        "CARRIER_TYPE": 6.7
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 93.3,
        "BTS_T100:CARRIER_TYPE": 6.7
       },
       "operator": "BAW",
       "name": "British Airways",
       "group": "same",
       "vs_route_pct": 2.5,
       "not_compared_reason": null
      }
     ]
    },
    {
     "origin": "KLAX",
     "dest": "EGLL",
     "route": {
      "flights": 35,
      "days": 6,
      "aircraft": 30,
      "compared": true,
      "g_per_pkm": {
       "median": 91.6,
       "p25": 82.9,
       "p75": 94.9
      },
      "method_band_pct": 14.3,
      "pct_partial_legs": 0.0,
      "fills": {
       "DEFAULT_MASS": 100.0,
       "FUEL_CALIBRATED": 100.0,
       "GROUND_SPEED_AS_AIRSPEED": 100.0,
       "INTERPOLATED_GAP": 100.0,
       "MODELLED_LOAD": 100.0,
       "OCEAN_GAP": 100.0,
       "REPAIRED_POINTS": 100.0,
       "SYNONYM_MODEL": 8.6
      },
      "load_layers": {
       "CARRIER_ROUTE_TYPE": 91.4,
       "CARRIER_TYPE": 8.6
      },
      "seat_basis": {
       "BTS_T100:CARRIER_ROUTE_TYPE": 91.4,
       "BTS_T100:CARRIER_TYPE": 8.6
      },
      "ocean_gap_share_pct": {
       "median": 51.4,
       "p95": 62.7
      }
     },
     "types": [
      {
       "flights": 19,
       "days": 6,
       "aircraft": 14,
       "compared": true,
       "g_per_pkm": {
        "median": 93.6,
        "p25": 91.6,
        "p75": 95.0
       },
       "method_band_pct": 13.1,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 100.0,
        "MODELLED_LOAD": 100.0,
        "OCEAN_GAP": 100.0,
        "REPAIRED_POINTS": 100.0
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 100.0
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 100.0
       },
       "type": "B77W",
       "name": "Boeing 777-300ER",
       "group": "same",
       "vs_route_pct": 2.2,
       "not_compared_reason": null
      }
     ],
     "operators": [
      {
       "flights": 17,
       "days": 6,
       "aircraft": 14,
       "compared": true,
       "g_per_pkm": {
        "median": 95.0,
        "p25": 93.1,
        "p75": 97.6
       },
       "method_band_pct": 13.1,
       "pct_partial_legs": 0.0,
       "fills": {
        "DEFAULT_MASS": 100.0,
        "FUEL_CALIBRATED": 100.0,
        "GROUND_SPEED_AS_AIRSPEED": 100.0,
        "INTERPOLATED_GAP": 100.0,
        "MODELLED_LOAD": 100.0,
        "OCEAN_GAP": 100.0,
        "REPAIRED_POINTS": 100.0,
        "SYNONYM_MODEL": 17.6
       },
       "load_layers": {
        "CARRIER_ROUTE_TYPE": 82.4,
        "CARRIER_TYPE": 17.6
       },
       "seat_basis": {
        "BTS_T100:CARRIER_ROUTE_TYPE": 82.4,
        "BTS_T100:CARRIER_TYPE": 17.6
       },
       "operator": "BAW",
       "name": "British Airways",
       "group": "same",
       "vs_route_pct": 3.7,
       "not_compared_reason": null
      }
     ]
    }
   ]
  }
 }
}
