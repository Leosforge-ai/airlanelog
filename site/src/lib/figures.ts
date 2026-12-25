/**
 * Every figure type of the site and the filled-in values that can affect it. A figure is drawn through <Figure id=...>
 * (components/Figure.tsx), which looks the id up here and puts the disclosure of these kinds, with their share of the flights
 * of the window, next to the figure. tests/figures.test.mjs checks that every kind is documented in docs/DISCLOSURES.md, that
 * every figure used on a page is registered and none is left out, and that the kinds of the route comparison are all in.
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
  /** Kinds of filled-in values that can change the figure, shown with their share of flights. */
  kinds: readonly string[]
  /** The figure shows emissions that come from the fuel model, so the statement about how it was checked goes with it. */
  fuelModel: boolean
  /** The figure shows the rule for flights without a transport distance (intensities). */
  intensityRules?: boolean
}

export const FIGURES: Record<string, FigureSpec> = {
  'route-headline': { title: 'CO2e per passenger on this route', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'route-types': { title: 'By aircraft type', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'route-airlines': { title: 'By airline (operated by)', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'rank-types': { title: 'Aircraft types by CO2e per passenger-km', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'rank-airlines': { title: 'Airlines by CO2e per passenger-km', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'entity-bands': { title: 'By distance band', kinds: INTENSITY_KINDS, fuelModel: true, intensityRules: true },
  'coverage-days': { title: 'Which regions are open on which day', kinds: ['INFERRED_AIRPORT', 'PARTIAL_TRACK'], fuelModel: false },
  'coverage-filled-in': { title: 'What is filled in', kinds: INTENSITY_KINDS, fuelModel: false },
  'day-totals': { title: 'Totals of the last day, as context', kinds: FUEL_KINDS, fuelModel: true },
}
