/**
 * Every figure type of the site and the filled-in values that can affect it. A figure is drawn through <Figure id=...>
 * (components/Figure.tsx), which looks the id up here and puts the disclosure of these kinds, with their share of legs
 * on the published day, next to the figure. tests/figures.test.mjs checks that every kind exists in the disclosure
 * block of the data, that every figure used on a page is registered, and that none is left out.
 */

/** What shapes the fuel and so every emission figure. */
export const FUEL_KINDS = [
  'INFERRED_AIRPORT', 'PARTIAL_TRACK', 'SYNONYM_MODEL', 'SURROGATE_MODEL', 'DISTANCE_FALLBACK', 'INTERPOLATED_GAP',
  'REPAIRED_POINTS', 'GROUND_SPEED_AS_AIRSPEED', 'DEFAULT_MASS', 'UNCONVERGED_OR_CAPPED', 'MODELLED_LOAD', 'FUEL_CALIBRATED', 'NOT_COMPARABLE', 'OCEAN_GAP',
] as const
/** Per-passenger and per-tonne figures also depend on seats, the loads that are averages and the load cells set aside for a broader one. */
export const INTENSITY_KINDS = [...FUEL_KINDS, 'ASSUMED_SEATS', 'DEFAULT_LOAD', 'LOAD_CELL_SKIPPED'] as const

export interface FigureSpec {
  title: string
  /** Kinds of filled-in values that can change the figure, shown with their share of legs. */
  kinds: readonly string[]
  /** The figure shows emissions that come from the fuel model, so the statement that it is not validated against measured fuel goes with it. */
  fuelModel: boolean
  /** The figure shows the rule for flights without a transport distance (intensities). */
  intensityRules?: boolean
  /** The figure is built from the airport of each leg. */
  airports?: boolean
}

export const FIGURES: Record<string, FigureSpec> = {
  'kpi-totals': { title: 'Emissions of the day', kinds: FUEL_KINDS, fuelModel: true },
  'table-routes': { title: 'Routes by emissions', kinds: FUEL_KINDS, fuelModel: true, airports: true },
  'table-airports': { title: 'Airports by emissions', kinds: FUEL_KINDS, fuelModel: true, airports: true },
  'table-operators': { title: 'Airlines by emissions', kinds: FUEL_KINDS, fuelModel: true },
  'table-types': { title: 'Aircraft types by emissions and intensity', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'table-legs': { title: 'Single flights, anonymous', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'chart-body-class': { title: 'Emissions by aircraft class', kinds: FUEL_KINDS, fuelModel: true },
  'chart-top-types': { title: 'Aircraft types with the most emissions', kinds: FUEL_KINDS, fuelModel: true },
  'chart-intensity-pkm': { title: 'Distribution of emissions per passenger-km', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'chart-intensity-tkm': { title: 'Distribution of emissions per tonne-km', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'chart-grades': { title: 'Quality grades', kinds: FUEL_KINDS, fuelModel: true },
  'chart-hours': { title: 'Flights and emissions by hour of the day', kinds: FUEL_KINDS, fuelModel: true },
  'chart-uncertainty': { title: 'Fuel uncertainty per flight', kinds: FUEL_KINDS, fuelModel: true },
  'chart-filled-in': { title: 'What is filled in', kinds: FUEL_KINDS, fuelModel: false },
  'chart-days': { title: 'Emissions per published day', kinds: FUEL_KINDS, fuelModel: true },
  'coverage-regions': { title: 'Which regions are open', kinds: ['INFERRED_AIRPORT'], fuelModel: false, airports: true },
}
