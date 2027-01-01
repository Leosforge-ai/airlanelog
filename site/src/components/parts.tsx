import type { ReactNode } from 'react'
import type { Cell, Group, Meta } from '../lib/types.ts'
import { GroupSymbol, Meter } from './ui.tsx'
import { ALL_REGIONS, GROUPS, fillPhrases } from '../lib/view.ts'
import { dec, int, pct } from '../lib/format.ts'

/** A group is a symbol and words together; colour carries nothing. */
export function GroupBadge({ group }: { group: Group | null }) {
  if (!group) return <span className="muted">not compared</span>
  const g = GROUPS[group]
  return <span className="badge" title={`${g.text} than the route as a whole`}><GroupSymbol group={group} /> {g.text}</span>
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
  TYPE_SEAT_PRIOR: 'the manufacturer’s typical seat count for the type (not the airline’s own layout)',
  OPENAP_MAX: 'an assumed maximum seat count for the type (runs published before 2027-01)',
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
    <p className="!m-0">
      <strong>{cell.flights.toLocaleString('en-GB')}</strong> flights on <strong>{cell.days}</strong> days by <strong>{cell.aircraft}</strong> different aircraft
      {cell.compared && g.median != null ? <>. Median <strong>{dec(g.median, 0)} {unit}</strong> CO2e per passenger-km (an estimate); the middle half of the flights lie between {dec(g.p25, 0)} and {dec(g.p75, 0)}.
        The method itself is uncertain by about ±{dec(cell.method_band_pct, 0)}% for each flight, and that does not shrink with more flights.</> : <>. Not enough comparable, fully observed flights for a median.</>}
    </p>
  )
}

/**
 * Everything that is filled in for a cell, with its share of the flights, written next to the figure. Set like a facts label: the kinds assumed for
 * every flight of the window (part of the method) apart from what is filled in for these flights, each with a bar so that 100% and 2% look different.
 */
export function FilledIn({ cell, meta, heading = 'Filled in' }: { cell: Cell; meta: Meta; heading?: string }) {
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const rows = fillPhrases(cell, titles)
  const universal = new Set(meta.kinds.filter((k) => k.window_pct >= 99.95).map((k) => k.code))
  const every = rows.filter((r) => universal.has(r.code))
  const some = rows.filter((r) => !universal.has(r.code))
  const item = (title: ReactNode, value: number, text?: string, key?: string, digits = 1) => (
    <li key={key} title={text}><span>{title}</span><Meter pct={value} label={`${pct(value, digits)} of the flights`} text={pct(value, digits)} /></li>
  )
  return (
    <details className="disclosure-strip" open>
      <summary>{heading}: {rows.length} kinds, and what the loads come from</summary>
      {every.length > 0 && (
        <p className="general">
          <strong className="text-ink">Assumed for every flight of the site</strong>, part of the method and not gaps in the data:{' '}
          {every.map((r, i) => <span key={r.code} title={meta.kinds.find((k) => k.code === r.code)?.text}>{i ? '; ' : ''}{r.title.charAt(0).toLowerCase() + r.title.slice(1)} <strong className="text-ink tabular-nums">{pct(r.pct)}</strong></span>)}.
        </p>
      )}
      <p className="general !mb-0"><strong className="text-ink">Filled in here</strong>: share of these flights</p>
      <ul>
        {some.map((r) => item(r.title, r.pct, meta.kinds.find((k) => k.code === r.code)?.text, r.code))}
        {cell.pct_partial_legs != null && cell.pct_partial_legs > 0 && item('Flights seen only in part (kept out of the medians)', cell.pct_partial_legs, undefined, 'partial')}
        {cell.ocean_gap_share_pct?.median != null && item(`Part of the distance filled in over the ocean (median of the flights; 95th percentile ${dec(cell.ocean_gap_share_pct.p95, 0)}%)`, cell.ocean_gap_share_pct.median, undefined, 'ocean', 0)}
        {!some.length && !cell.pct_partial_legs && cell.ocean_gap_share_pct?.median == null && <li><span>Nothing beyond what is assumed for every flight of the site</span><span /></li>}
      </ul>
      {Object.keys(cell.load_layers).length > 0 && <p className="general"><strong>Passenger load:</strong> {share(cell.load_layers, LAYER_WORDS)}.</p>}
      {Object.keys(cell.seat_basis).length > 0 && <p className="general"><strong>Seats:</strong> {share(cell.seat_basis, SEAT_WORDS)}.</p>}
    </details>
  )
}

export function Box({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card my-6"><h3 className="!mt-0 !mb-2">{title}</h3><div className="text-small text-ink-2 [&_p]:my-2 [&_strong]:text-ink">{children}</div></section>
}

export { int }

/**
 * The region filter of the type and airline pages. Words and a mark, not colour: the pressed option has a tick and a heavier weight (see .tabs in styles.css),
 * and each option says how many types or airlines it shows. Only regions that have figures are offered.
 */
export function RegionFilter({ regions, kind, value, onChange }: { regions: Meta['regions']; kind: 'type' | 'airline'; value: string; onChange: (region: string) => void }) {
  return (
    <div className="tabs" role="group" aria-label="Region">
      <button aria-pressed={value === ALL_REGIONS} onClick={() => onChange(ALL_REGIONS)}>All regions</button>
      {regions.filter((r) => (kind === 'type' ? r.types : r.airlines) > 0).map((r) => (
        <button key={r.region} aria-pressed={value === r.region} onClick={() => onChange(r.region)}>{r.label} ({kind === 'type' ? r.types : r.airlines})</button>
      ))}
    </div>
  )
}
