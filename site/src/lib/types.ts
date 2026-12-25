/** The shapes of the files that `airlanelog site-data` writes (schema 2). docs/ARCHITECTURE.md describes each file; tests/test_sitedata.py writes and checks them. */

export interface Spread { median: number | null; p25: number | null; p75: number | null }

export interface Airport { icao: string; iata: string | null; name: string; city: string | null; country: string; continent?: string; lat?: number; lon?: number }

/** One cell of the route window: a route, a route by aircraft type or a route by airline. Only cells that pass the display rule exist. */
export interface Cell {
  flights: number
  days: number
  aircraft: number
  flights_compared: number
  /** False when the comparable, fully observed flights alone do not meet the rule: the totals are there, the medians are not. */
  compared: boolean
  co2e_per_flight_kg: Spread
  g_per_pkm: Spread
  g_per_tkm: Spread
  total_co2e_kg: number | null
  method_band_pct: number | null
  pct_partial_legs: number | null
  pct_not_comparable: number | null
  /** Share in percent of the flights of the cell that carry each kind of filled-in value; kinds with none are left out. */
  fills: Record<string, number>
  load_layers: Record<string, number>
  seat_basis: Record<string, number>
  ocean_gap_share_pct?: { median: number | null; p95: number | null }
}

export type Group = 'lower' | 'same' | 'higher'

export interface TypeCell extends Cell { type: string; name: string | null; group: Group | null; vs_route_pct: number | null; not_compared_reason: string | null }
export interface OperatorCell extends Cell { operator: string; name: string | null; group: Group | null; vs_route_pct: number | null; not_compared_reason: string | null }

export interface Direction { origin: string; dest: string; route: Cell; types: TypeCell[]; operators: OperatorCell[] }

export interface RouteFile {
  schema: 2
  route_key: string
  distance_km: number | null
  band: Band | null
  airports: Record<string, Airport>
  directions: Direction[]
}

export type Band = 'short' | 'medium' | 'long'

export interface SearchFile {
  schema: 2
  airports: Pick<Airport, 'icao' | 'iata' | 'name' | 'city' | 'country'>[]
  routes: { key: string; origin: string; dest: string; flights: number; days: number; compared: boolean }[]
}

export interface BandFigures {
  flights: number
  days: number
  aircraft: number
  routes: number
  g_per_pkm: Spread
  co2e_per_flight_kg: number | null
  method_band_pct: number | null
  pct_partial_legs: number | null
  /** Intercontinental cells only: the median share of the distance of the flights that was filled in over the ocean. */
  ocean_gap_share_pct?: number | null
}

export interface RankBand extends Spread { method_band_pct: number | null; flights: number; days: number; aircraft: number; ocean_gap_share_pct?: number | null }
export interface RankRow {
  code: string
  name: string | null
  body_class?: string | null
  flights: number
  not_ranked_reason: string | null
  bands: Partial<Record<Band, RankBand>>
  /** The same figures worked out per region by the exporter (never filtered from the global ones in the browser). */
  regions: Record<string, Partial<Record<Band, RankBand>>>
}
export interface RankFile { schema: 2; rows: RankRow[] }

export interface EntityFile {
  schema: 2
  code: string
  name: string | null
  body_class?: string | null
  flights: number
  pct_not_comparable: number | null
  not_ranked_reason: string | null
  bands: Partial<Record<Band, BandFigures>>
  regions: Record<string, Partial<Record<Band, BandFigures>>>
  fills: Record<string, number>
  routes: { route_key: string; origin: string; dest: string; flights: number; g_per_pkm_median: number | null }[]
  /** Types the airline flies on its shown routes, each meeting the display rule on its own; no counts (they would let a smaller group be computed back). */
  type_mix: { type: string; name: string | null }[]
}

export interface RegionGate {
  region: string
  legs: number
  open: boolean
  limit_pct: number
  pct_observed: number | null
  pct_with_inferred: number | null
  legs_to_resolve_to_open: number
}

export interface DayFile {
  schema: 2
  day: string
  run_id: string
  supersedes_run_id: string | null
  legs: number
  totals: { wtw_full_leg_kg: number | null; wtw_observed_segment_only_kg: number | null; legs_observed_segment_only: number }
  regions: RegionGate[]
  kinds: Record<string, number>
  ocean_gap: { legs: number; legs_with_gap?: number; median_share_pct?: number | null; p95_share_pct?: number | null; legs_not_comparable?: number } | null
  withheld: number | null
}

export interface Kind { code: string; title: string; text: string; window_pct: number }

export interface Meta {
  schema: 2
  /** The regions of the filter that have figures, with how many types and airlines each shows. */
  regions: { region: string; label: string; types: number; airlines: number }[]
  window: {
    /** First and last day of the window, the published days in it, the days left out with the reason, and when the newest day was published (UTC, ISO). */
    start: string
    end: string
    days: number
    included_days: string[]
    missing_days: { day: string; reason: string }[]
    updated_at: string | null
    runs: { day: string; run_id: string }[]
    method_sha256: string
    rules: { min_flights: number; min_days: number; min_aircraft: number }
    group_threshold_pct: number
    band_limits_km: [number, number]
    cells_shown: Record<string, number>
    cells_suppressed: Record<string, { cells: number; complementary: number }>
    disclosure: string[]
    legs: number
  }
  kinds: Kind[]
  general: string[]
  intensity_rules: string[]
  uncertainty: { text: string[]; grades: { grade: string; meaning: string; legs: number; pct: number | null }[] }
  factor_verification: {
    status: string
    verified_by?: string
    verified_on?: string
    seed_version: string
    seed_sha256: string
    constants: { name: string; value: number | string; unit: string; method: string; sources: { document: string; edition: string; locator: string }[]; caveat?: string }[]
  } | null
  fuel_models: { source: string; types: { type: string; scale: number; comparable: boolean; uncertainty_pct: number; sibling_model: string | null; evidence: string; legs: number }[] } | null
  load_cell_rule: Record<string, unknown> | null
  ocean_gap: { legs: number } | null
  sources: { day: string; release_tag: string; fallback: string | null }[]
  source_notes: string[]
  attribution: { id: string; licence: string; text: string }[]
  factors: { factor_standard: string; factor_version: string; is_factor_verified: boolean }[]
}

export interface SiteIndex {
  schema: 2
  window: { start: string; end: string; days: number; updated_at: string | null }
  days: { day: string; run_id: string; legs: number }[]
  routes: number
  files: number
  bytes: number
}
