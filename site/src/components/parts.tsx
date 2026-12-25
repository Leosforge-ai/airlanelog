import type { ReactNode } from 'react'
import type { Cell, Group, Meta } from '../lib/types.ts'
import { GROUPS, fillPhrases } from '../lib/view.ts'
import { dec, int, pct } from '../lib/format.ts'

/** A group is a symbol and words together; colour carries nothing. */
export function GroupBadge({ group }: { group: Group | null }) {
  if (!group) return <span className="muted">not compared</span>
  const g = GROUPS[group]
  return <span className="badge" title={`${g.text} than the route as a whole`}><span aria-hidden="true">{g.symbol}</span> {g.text}</span>
}

export const LAYER_WORDS: Record<string, string> = {
  CARRIER_ROUTE_TYPE: 'the airline’s own figures on this route and type (US statistics)',
  ROUTE: 'the average of all airlines on the route (Eurostat)',
  CARRIER_TYPE: 'the airline’s average for this type',
  COUNTRY: 'the national average',
  CLASS_DISTANCE_DEFAULT: 'an average for the aircraft class and distance',
  DESNZ_HAUL: 'a general average for the distance (DESNZ)',
  TYPE_ALL_CARRIERS: 'the average of all carriers for this type',
  REVIEWED_TYPE: 'a reviewed figure for the type',
}
export const SEAT_WORDS: Record<string, string> = {
  OPENAP_MAX: 'the maximum of the aircraft model library (more than most cabins hold)',
  'BTS_T100:CARRIER_ROUTE_TYPE': 'seats the airline reports on this route and type (US statistics)',
  'BTS_T100:CARRIER_TYPE': 'seats the airline reports for this type (US statistics)',
  'BTS_T100:TYPE_ALL_CARRIERS': 'a US average for the type over all airlines',
  'BTS_T100:TYPE_ALL_CARRIERS_NON_US': 'a US average for the type, used outside the United States',
  'BTS_T100:CLASS_DISTANCE_DEFAULT': 'an average for the aircraft class',
}

const share = (m: Record<string, number>, words: Record<string, string>) =>
  Object.entries(m).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${pct(v, 0)} ${words[k] ?? k}`).join('; ')

/** The numbers of a cell: how many flights, how they spread, and how uncertain the method is. */
export function Facts({ cell, unit = 'g' }: { cell: Cell; unit?: string }) {
  const g = cell.g_per_pkm
  return (
    <p style={{ margin: '0.2rem 0' }}>
      <strong>{cell.flights.toLocaleString('en-GB')}</strong> flights on <strong>{cell.days}</strong> days by <strong>{cell.aircraft}</strong> different aircraft
      {cell.compared && g.median != null ? <>. Median <strong>{dec(g.median, 0)} {unit}</strong> CO2e per passenger-km (an estimate); the middle half of the flights lie between {dec(g.p25, 0)} and {dec(g.p75, 0)}.
        The method itself is uncertain by about ±{dec(cell.method_band_pct, 0)}% for each flight, and that does not shrink with more flights.</> : <>. Not enough comparable, fully observed flights for a median.</>}
    </p>
  )
}

/** Everything that is filled in for a cell, with its share of the flights, written next to the figure. */
export function FilledIn({ cell, meta, heading = 'Filled in' }: { cell: Cell; meta: Meta; heading?: string }) {
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const rows = fillPhrases(cell, titles)
  return (
    <details className="disclosure-strip" open>
      <summary>{heading}: {rows.length} kinds, and what the loads come from</summary>
      <ul>
        {rows.map((r) => (
          <li key={r.code} title={meta.kinds.find((k) => k.code === r.code)?.text}><span>{r.title}</span><span>{pct(r.pct)}</span></li>
        ))}
        {cell.pct_partial_legs != null && cell.pct_partial_legs > 0 && <li><span>Flights seen only in part (kept out of the medians)</span><span>{pct(cell.pct_partial_legs)}</span></li>}
        {cell.ocean_gap_share_pct?.median != null && (
          <li><span>Part of the distance filled in over the ocean (median of the flights; 95th percentile {dec(cell.ocean_gap_share_pct.p95, 0)}%)</span><span>{pct(cell.ocean_gap_share_pct.median, 0)}</span></li>
        )}
      </ul>
      {Object.keys(cell.load_layers).length > 0 && <p className="general"><strong>Passenger load:</strong> {share(cell.load_layers, LAYER_WORDS)}.</p>}
      {Object.keys(cell.seat_basis).length > 0 && <p className="general"><strong>Seats:</strong> {share(cell.seat_basis, SEAT_WORDS)}.</p>}
    </details>
  )
}

export function Box({ title, children }: { title: string; children: ReactNode }) {
  return <section className="panel" style={{ margin: '1rem 0' }}><h3 style={{ marginTop: 0 }}>{title}</h3>{children}</section>
}

export { int }
