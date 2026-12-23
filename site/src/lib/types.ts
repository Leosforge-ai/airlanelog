/** The shapes of the files under /data/. They are written by `airlanelog site-data` (src/airlanelog/sitedata.py) from the published release. */

export interface DayEntry {
  day: string
  run_id: string
  audit_bundle_sha256: string
  run_digest: string
  legs: number
  bytes: Record<string, number>
}
export interface SiteIndex {
  schema: number
  days: DayEntry[]
}

export interface Kind {
  code: string
  title: string
  text: string
  legs: number
  pct: number | null
}
export interface Grade {
  grade: string
  meaning: string
  legs: number
  pct: number | null
}
export interface Source {
  day: string
  release_tag: string
  tag_requested: string
  fallback: string | null
}
export interface VerificationSource {
  document: string
  edition: string
  locator: string
}
export interface VerificationConstant {
  name: string
  value: number
  unit: string
  method: string
  caveat: string | null
  sources: VerificationSource[]
}
export interface FactorVerification {
  status: string
  verified_by: string | null
  verified_on: string | null
  constants: VerificationConstant[]
  problems: string[]
  seed_version: string
  seed_sha256: string
}
export interface Disclosure {
  version: string
  legs: number
  general: string[]
  intensity_rules: string[]
  kinds: Kind[]
  uncertainty: { text: string[]; grades: Grade[] }
  factor_verification: FactorVerification | null
  sources: Source[]
  source_notes: string[]
}

export interface Attribution {
  id: string
  licence: string
  text: string
}
export interface RegionGate {
  region: string
  legs: number
  open: boolean
  threshold_pct: number
  gate_basis: string
  pct_observed: number
  pct_with_inferred: number
  pct_without_neither: number
}
export interface Totals {
  legs: number
  legs_observed_segment_only: number
  wtw_full_leg_kg: number
  wtw_observed_segment_only_kg: number
}
export interface Summary {
  day: string
  run_id: string
  totals: Totals
  totals_note: string
  units: string
  load_note: string
  factors: { factor_standard: string; factor_version: string; is_factor_verified: boolean }[]
  regions: RegionGate[]
  routes_listed: number
  routes_total: number
  attribution: Attribution[]
  disclosure: Disclosure
}

/** One aggregate row (route, operator or type). Percentages are shares of the legs of the row. */
export interface AggregateRow {
  legs: number
  legs_observed_segment_only: number
  wtw_full_leg_kg: number | null
  wtw_full_leg_low_kg: number | null
  wtw_full_leg_high_kg: number | null
  wtw_observed_segment_only_kg: number | null
  pct_grade_a: number
  pct_grade_b: number
  pct_grade_c: number
  pct_grade_d: number
  pct_endpoint_inferred: number
  [fill: `pct_fill_${string}`]: number
}
export interface RouteRow extends AggregateRow {
  origin_icao: string
  dest_icao: string
}
export interface OperatorRow extends AggregateRow {
  icao_airline_code: string
}
export interface TypeRow extends AggregateRow {
  doc8643_typecode: string
  body_class: string | null
  intensity_g_per_pkm_modelled: number | null
  intensity_g_per_tkm_modelled: number | null
}
export interface Listing<T> {
  day: string
  rows: T[]
  total?: number
  limit?: number
  disclosure: Disclosure
}

export interface AirportRow {
  icao: string
  name: string | null
  country: string | null
  continent: string | null
  dep_legs: number
  dep_partial_legs: number
  dep_full_leg_kg: number
  dep_full_leg_low_kg: number
  dep_full_leg_high_kg: number
  arr_legs: number
  arr_partial_legs: number
  arr_full_leg_kg: number
}
export interface CoverageRegion {
  region: string
  legs: number
  open: boolean
  limit_pct: number
  basis: string
  unknown_observed_legs: number
  unknown_with_inferred_legs: number
  pct_observed: number
  pct_with_inferred: number
  inferred_by_route_table_legs: number
  legs_to_resolve_to_open: number
}
export interface Coverage {
  regions: CoverageRegion[]
  basis: string
}
export interface Analysis {
  totals: {
    legs: number
    partial_legs: number
    full_leg_kg: number
    full_leg_low_kg: number
    full_leg_high_kg: number
    partial_kg: number
    operators: number
    types: number
    routes: number
  }
  by_body_class: { body_class: string; legs: number; full_leg_kg: number; low_kg: number; high_kg: number; partial_legs: number; partial_kg: number }[]
  /** Flights and exact CO2e of fully observed flights by hour of departure (UTC), summed over all flights: the hour is not in the per-leg file. */
  by_hour: { hour: number; legs: number; full_leg_kg: number }[]
}

/** Per-leg columns: one array per field, row i is one leg. No identifier, airport or time of day; CO2e rounded to two significant digits. */
export interface LegsFile {
  n: number
  dictionaries: { grade: string[]; coverage: string[]; kinds: string[]; load_layer: string[]; fuel_class: string[]; null_reason: string[] }
  columns: {
    wtw_kg: (number | null)[]
    low_kg: (number | null)[]
    high_kg: (number | null)[]
    grade: number[]
    coverage: number[]
    kinds: number[]
    load_layer: (number | null)[]
    fuel_class: (number | null)[]
    g_per_pkm: (number | null)[]
    g_per_tkm: (number | null)[]
    null_reason: (number | null)[]
    fuel_unc_pct: (number | null)[]
  }
}

export interface DayData {
  entry: DayEntry
  summary: Summary
  routes: Listing<RouteRow>
  operators: Listing<OperatorRow>
  types: Listing<TypeRow>
  airports: { day: string; rows: AirportRow[] }
  coverage: Coverage
  analysis: Analysis
  legs: LegsFile
}
