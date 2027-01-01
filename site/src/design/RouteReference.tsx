import { useState, type ReactNode } from 'react'
import { ComparisonBlock, HeadlineFigure, NotCompared, cmpItems } from '../components/Comparison.tsx'
import { Disclosure, FilledInLabel, Note, OceanGap, PageHeader, RouteSign, Section, type FillRow } from '../components/ui.tsx'
import type { AirportData, CellData, KindData, RouteData, WindowData } from './types.ts'

/**
 * The reference route page of the design system: the order, hierarchy and components a route page uses. It takes a published route file
 * and the method block's kinds and window, so the route page of the route-comparison branch can render it with its own data
 * (RouteBody in pages/Route.tsx). Words are those of that branch.
 */

const LOAD_WORDS: Record<string, string> = {
  CARRIER_ROUTE_TYPE: 'the airline’s own figures on this route and type (US statistics)',
  ROUTE: 'the average of all airlines on the route (Eurostat)',
  CARRIER_TYPE: 'the airline’s average for this type',
  COUNTRY: 'the national average',
  CLASS_DISTANCE_DEFAULT: 'an average for the aircraft class and distance',
  DESNZ_HAUL: 'a general average for the distance (DESNZ)',
  TYPE_ALL_CARRIERS: 'the average of all carriers for this type',
  REVIEWED_TYPE: 'a reviewed figure for the type',
}
const SEAT_WORDS: Record<string, string> = {
  TYPE_SEAT_PRIOR: 'the manufacturer’s typical seat count for the type',
  OPENAP_MAX: 'an assumed maximum seat count for the type (older runs)',
  'BTS_T100:CARRIER_ROUTE_TYPE': 'seats the airline reports on this route and type (US statistics)',
  'BTS_T100:CARRIER_TYPE': 'seats the airline reports for this type (US statistics)',
  'BTS_T100:TYPE_ALL_CARRIERS': 'a US average for the type over all airlines',
  'BTS_T100:TYPE_ALL_CARRIERS_NON_US': 'a US average for the type, used outside the United States',
  'BTS_T100:CLASS_DISTANCE_DEFAULT': 'an average for the aircraft class',
}
const shares = (m: Record<string, number>, words: Record<string, string>) =>
  Object.entries(m).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${Math.round(v)}% ${words[k] ?? k}`).join('; ')

const city = (a: AirportData | undefined, icao: string) => a?.city ?? a?.name ?? icao
const code = (a: AirportData | undefined, icao: string) => a?.iata ?? icao
const kg = (gPerPkm: number | null, km: number | null) => (gPerPkm == null || km == null ? null : (gPerPkm * km) / 1000)

/** The kinds assumed for every flight of the window: part of the method, listed apart from what is filled in. */
export const universalKinds = (kinds: KindData[]) => new Set(kinds.filter((k) => k.window_pct >= 99.95).map((k) => k.code))

/** The filled-in shares of a cell as label rows, plus the partial flights and the ocean gap. */
export function fillRows(cell: CellData, kinds: KindData[]): { rows: FillRow[]; extra: FillRow[] } {
  const k = Object.fromEntries(kinds.map((x) => [x.code, x]))
  const rows = Object.entries(cell.fills).map(([c, p]) => ({ code: c, title: k[c]?.title ?? c, text: k[c]?.text, pct: p }))
  const extra: FillRow[] = []
  if (cell.pct_partial_legs) extra.push({ code: 'PARTIAL_LEGS', title: 'Flights seen only in part (kept out of the medians)', pct: cell.pct_partial_legs })
  return { rows, extra }
}

function smallFills(cell: CellData, kinds: KindData[]): string | undefined {
  const k = Object.fromEntries(kinds.map((x) => [x.code, x.title]))
  const top = Object.entries(cell.fills).filter(([, v]) => v < 99.5).sort((a, b) => b[1] - a[1]).slice(0, 3)
  return top.length ? top.map(([c, v]) => `${(k[c] ?? c).toLowerCase()} ${Math.round(v)}%`).join(', ') : undefined
}

export function RouteReference({ route, kinds, window, trail, linkType, linkAirline, onNavigate, initial = 0 }: {
  route: RouteData
  kinds: KindData[]
  window: WindowData
  trail?: ReactNode
  linkType?: (type: string) => string
  linkAirline?: (operator: string) => string
  onNavigate?: (href: string) => void
  initial?: number
}) {
  const [index, setIndex] = useState(initial)
  const d = route.directions[Math.min(index, route.directions.length - 1)]
  const [a, b] = route.directions[0] ? [route.directions[0].origin, route.directions[0].dest] : Object.keys(route.airports)
  const A = route.airports[a]
  const B = route.airports[b]
  const O = route.airports[d.origin]
  const D = route.airports[d.dest]
  const km = route.distance_km
  const t = window.group_threshold_pct
  const h = d.route
  const perPax = h.compared ? kg(h.g_per_pkm.median, km) : null
  const types = cmpItems(d.types, (c) => c.type, (c) => c.name ?? c.type, km, (c) => ({ href: linkType?.(c.type), onNavigate, fills: smallFills(c, kinds) }))
  const airlines = cmpItems(d.operators, (c) => c.operator, (c) => c.name ?? c.operator, km, (c) => ({ href: linkAirline?.(c.operator), onNavigate }))
  const medians = types.map((x) => x.median)
  const spread = medians.length > 1 ? Math.round(100 * (Math.max(...medians) / Math.min(...medians) - 1)) : null
  const unit = km ? 'kg CO2e per passenger, one way (estimate)' : 'g CO2e per passenger-km (estimate)'
  const routeAxis = km ? (kg(h.g_per_pkm.median, km) as number) : (h.g_per_pkm.median as number)
  const { rows, extra } = fillRows(h, kinds)
  const gap = h.ocean_gap_share_pct?.median
  const notTypes = d.types.filter((x) => !x.compared)
  const notAirlines = d.operators.filter((x) => !x.compared)

  return (
    <>
      <PageHeader
        trail={trail}
        title={<span className="sr-only">{city(A, a)} and {city(B, b)}</span>}
      >
        <div className="-mt-1"><RouteSign from={code(A, a)} to={code(B, b)} fromCity={city(A, a)} toCity={city(B, b)} both={route.directions.length > 1} /></div>
        <p className="!mt-4 !mb-0 text-small text-ink-2">
          {km != null && <><strong className="text-ink">{Math.round(km).toLocaleString('en-GB')} km</strong> between the airports · </>}
          {window.days} days of flights to {window.end}. Each direction is shown on its own: wind and routing differ.
        </p>
      </PageHeader>

      {route.directions.length > 1 && (
        <div className="tabs !mt-0" role="group" aria-label="Direction">
          {route.directions.map((x, i) => (
            <button key={x.origin} aria-pressed={i === index} onClick={() => setIndex(i)}>
              {code(route.airports[x.origin], x.origin)} to {code(route.airports[x.dest], x.dest)}
            </button>
          ))}
        </div>
      )}

      <h2 className="!mt-0 !mb-3 text-section">From {city(O, d.origin)} to {city(D, d.dest)}</h2>
      {perPax != null ? (
        <HeadlineFigure
          value={perPax}
          unit={<>kg CO2e per passenger, one way</>}
          qualifier={<>An estimate for the typical flight: the median of the flights seen, well to wake, without non-CO2 effects. Worked out as {Math.round(h.g_per_pkm.median as number)} g per passenger-km times {Math.round(km as number)} km.</>}
          p25={kg(h.g_per_pkm.p25, km)}
          p75={kg(h.g_per_pkm.p75, km)}
          bandPct={h.method_band_pct}
          facts={[[h.flights.toLocaleString('en-GB'), 'flights'], [h.days, 'days'], [h.aircraft, 'different aircraft']]}
        >
          <FilledInLabel rows={rows} extra={extra} universal={universalKinds(kinds)} />
        </HeadlineFigure>
      ) : (
        <Note title="No figure per passenger for this direction">Too few comparable, fully observed flights: at least {window.rules.min_flights} on {window.rules.min_days} days by {window.rules.min_aircraft} aircraft are needed.</Note>
      )}

      {gap != null && <OceanGap from={code(O, d.origin)} to={code(D, d.dest)} medianPct={gap} p95Pct={h.ocean_gap_share_pct?.p95} />}

      <Section id="types" title="Which aircraft type makes the difference"
        intro={<>The aircraft type is the main thing that differs between flights on a route. Each type is compared with the route as a whole; within {t}% counts as about the same, because the method is uncertain by about that much. These are groups, not a ranking.{spread != null ? ` Here the highest type estimate is ${spread}% above the lowest.` : ''}</>}>
        <ComparisonBlock items={types} routeMedian={routeAxis} thresholdPct={t} unit={unit} unitShort={km ? 'kg' : 'g/pkm'}
          label={`CO2e per passenger by aircraft type, ${code(O, d.origin)} to ${code(D, d.dest)}`}
          empty={<p className="text-small text-ink-2">No aircraft type has enough comparable flights on this direction to be shown.</p>} />
        <NotCompared title="Flying here, not compared"
          intro={`They are in the totals, but get no comparison: ${window.rules.min_flights} comparable, fully observed flights on ${window.rules.min_days} days by ${window.rules.min_aircraft} aircraft are needed, or the fuel model could not be checked for the type.`}
          items={notTypes.map((x) => ({ key: x.type, label: x.name ?? x.type, flights: x.flights, reason: x.not_compared_reason ?? 'Too few comparable flights.' }))} />
      </Section>

      <Section id="airlines" title="Operated by"
        intro="The airline whose callsign the flight used, which may not be the airline that sold the seat.">
        <Note title="Read the airlines together with the aircraft types">
          On routes with two or more airlines, about 96% of the difference between airlines came from the aircraft types they fly (measured on one day, 18 December).
          In Europe every airline on a route gets the same passenger load and the average seat count of the type, so how full an airline’s aircraft are cannot show.
        </Note>
        <ComparisonBlock compact items={airlines} routeMedian={routeAxis} thresholdPct={t} unit={unit} unitShort={km ? 'kg' : 'g/pkm'}
          label={`CO2e per passenger by airline, ${code(O, d.origin)} to ${code(D, d.dest)}`}
          empty={<p className="text-small text-ink-2">No airline has enough comparable flights on this direction to be shown.</p>} />
        <NotCompared title="Airlines not compared"
          items={notAirlines.map((x) => ({ key: x.operator, label: x.name ?? x.operator, flights: x.flights, reason: x.not_compared_reason ?? 'Too few comparable flights.' }))} />
      </Section>

      <Section id="how" title="How this was estimated">
        <Disclosure summary="Passenger load and seats behind the figure">
          {Object.keys(h.load_layers).length > 0 && <p><strong className="text-ink">Passenger load:</strong> {shares(h.load_layers, LOAD_WORDS)}.</p>}
          {Object.keys(h.seat_basis).length > 0 && <p><strong className="text-ink">Seats:</strong> {shares(h.seat_basis, SEAT_WORDS)}.</p>}
        </Disclosure>
        <Disclosure summary="From positions to CO2e per passenger">
          <p>
            Each flight is rebuilt from the positions aircraft broadcast openly (ADS-B, via adsb.lol). Its fuel is modelled with OpenAP for the aircraft type,
            scaled to published fuel statistics where those exist, and turned into CO2e from the well to the exhaust. The CO2e is shared between passengers and freight
            by mass, then divided by the assumed passengers. Loads are averages from open statistics, never measurements of a flight.
          </p>
          <p>
            Only routes, types and airlines with at least {window.rules.min_flights} comparable flights on {window.rules.min_days} days by {window.rules.min_aircraft} different aircraft are shown.
          </p>
        </Disclosure>
      </Section>
    </>
  )
}
