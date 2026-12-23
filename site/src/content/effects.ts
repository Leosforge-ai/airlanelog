/**
 * The measured effect of each kind of filled-in value, in short. Measured on 2026-12-18 (docs/DISCLOSURES.md is the full table):
 * none of it is a validation against measured fuel. tests/content.test.mjs checks that every code here is in that table and the other way round.
 */
export const EFFECTS: Record<string, string> = {
  INFERRED_AIRPORT: 'Hold-out on 20,541 legs with both airports known: the table named the right airport 98.4% (origin known), 98.8% (destination known) and 97.9% (neither known) of the time. The test favours complete tracks, so precision on flights that really lack an airport is not known.',
  PARTIAL_TRACK: 'Fuel is too low, nothing is extrapolated. Cutting the first 25, 100 or 400 km off complete tracks lowers a leg\'s fuel by a median 9.8%, 24.6% or 37.7%; cutting the last 25, 100 or 400 km by 2.8%, 8.1% or 19.2%. Partial legs are never added to totals of fully observed flights.',
  SYNONYM_MODEL: 'Swapping the model of a type for a neighbouring type changes a leg\'s fuel by 14.1% typically (14.6% narrow-body, 28.0% wide-body, 11.3% regional) and between -29% and +42% in single pairs, because the substitute carries its own mass. Real substitutes may be closer or farther than the tested pairs.',
  SURROGATE_MODEL: 'As for similar models. No reviewed substitute is in use.',
  DISTANCE_FALLBACK: 'No fuel number: the emissions come from a published average per tonne-km or passenger-km. Not measured. None in the published figures of this day.',
  INTERPOLATED_GAP: 'Bridging a missing stretch changes fuel by 0.20% (10% of the leg), 0.56% (20%) and 2.8% (40%) as 68th percentile of the absolute change, tested on cruise stretches only.',
  REPAIRED_POINTS: 'Up to 5% invalid speed, altitude or climb-rate readings per leg are interpolated from neighbours. Not measured separately.',
  GROUND_SPEED_AS_AIRSPEED: 'Most points carry no broadcast airspeed (about 81%), so ground speed is used and wind is not modelled. On the 44 legs with at least half observed airspeed the change was 5.8% (68th percentile); a linear extrapolation, an assumption and not a measurement, gives about 11% if all points were replaced. That sample is thin.',
  DEFAULT_MASS: 'Take-off mass is not known. The payload is the passenger load factor applied to the payload capacity where one exists, otherwise 80% of capacity; no reserve fuel. An empty and a full aircraft give the low and high value: the low is a median 10.1% below, the high 2.9% above. A load factor 10 points off the assumed one moves fuel by about 1.3%.',
  UNCONVERGED_OR_CAPPED: 'The iteration that finds the take-off mass did not settle or reached the maximum take-off mass: 0.38% of the estimates.',
  ASSUMED_SEATS: 'OpenAP\'s certified maximum is on average 19.3% above the seats airlines report (T-100, 29 types). The type average over other carriers differs from a carrier\'s own figure by 12.8% (68th percentile), from foreign operators by 14.7%, and the class average by 14.0%. Cabins of airlines that never fly to the US were not measured and may differ more.',
  DEFAULT_LOAD: 'Against the finest cells the class average misses the passenger load factor by 7.8 points (68th percentile) and the DESNZ short-haul average by 9.0 points. Cargo per departure misses by 78 kg when the median cell carries 6 kg.',
  MODELLED_LOAD: 'Passenger and cargo numbers are priors from open statistics, never measurements of one flight. Month to month inside a carrier, route and type cell the load factor varies by 6.2 points (68th percentile), a route\'s other carriers miss by 6.5, a carrier and type without the cell by 8.1.',
}
