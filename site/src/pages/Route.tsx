import { useState } from 'react'
import { loadRoute } from '../lib/data.ts'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { ChartData } from '../components/charts.tsx'
import { ComparisonBlock, HeadlineFigure, cmpItems } from '../components/Comparison.tsx'
import { Facts, FilledIn } from '../components/parts.tsx'
import { GROUP_WORDS, Note, OceanGap, RouteSign } from '../components/ui.tsx'
import { go, link } from '../nav.tsx'
import { airlinePath, typePath } from '../lib/router.ts'
import { airportName, perPassengerKg, routeView } from '../lib/view.ts'
import { dec, int, pct } from '../lib/format.ts'
import type { Airport, Meta, OperatorCell, RouteFile, TypeCell } from '../lib/types.ts'

export default function RoutePage({ routeKey }: { routeKey: string }) {
  const resource = useResource(() => loadRoute(routeKey), routeKey)
  return (
    <main className="wide">
      <WithBase>{({ meta }) => <WithResource resource={resource}>{(route) => <RouteBody route={route} meta={meta} />}</WithResource>}</WithBase>
    </main>
  )
}

const code = (a: Airport | undefined, icao: string) => a?.iata ?? icao
const city = (a: Airport | undefined, icao: string) => a?.city ?? a?.name ?? icao

/** The route with its direction tabs: the route sign as the title, then one direction at a time. */
export function RouteBody({ route, meta, initial = 0 }: { route: RouteFile; meta: Meta; initial?: number }) {
  const [index, setIndex] = useState(initial)
  const names = route.directions.map((d) => `${airportName(route.airports[d.origin], d.origin)} → ${airportName(route.airports[d.dest], d.dest)}`)
  const [a, b] = route.directions[0] ? [route.directions[0].origin, route.directions[0].dest] : Object.keys(route.airports)
  return (
    <>
      <nav aria-label="You are here" className="mb-4 text-small">{link('/', 'All routes')}</nav>
      {a && b && (
        <RouteSign from={code(route.airports[a], a)} to={code(route.airports[b], b)} fromCity={city(route.airports[a], a)} toCity={city(route.airports[b], b)} both={route.directions.length > 1} />
      )}
      <h1 className="!mt-4 !mb-1 !text-section">{Object.values(route.airports).map((x) => airportName(x, x.icao)).join(' – ') || route.route_key}</h1>
      {route.distance_km != null && <p className="!mt-0 text-small text-ink-2">{int(route.distance_km)} km between the airports ({route.band} distance). Both directions are shown apart: wind and routing differ.</p>}
      {names.length > 1 ? (
        <div className="tabs" role="group" aria-label="Direction">
          {names.map((n, i) => <button key={n} aria-pressed={i === index} onClick={() => setIndex(i)}>{n}</button>)}
        </div>
      ) : names.length === 1 && <p className="text-small text-ink-2">Only <strong className="text-ink">{names[0]}</strong> has enough flights to be shown.</p>}
      <Direction route={route} meta={meta} index={index} />
    </>
  )
}

function items<T extends TypeCell | OperatorCell>(cells: T[], key: (c: T) => string, label: (c: T) => string, href: (c: T) => string, km: number | null, meta: Meta) {
  return cmpItems(cells, key, label, km, (c) => ({ href: href(c), onNavigate: go, fills: smallFills(c, meta) }))
}

function Direction({ route, meta, index }: { route: RouteFile; meta: Meta; index: number }) {
  const view = routeView(route, index)
  const h = view.headline
  const km = route.distance_km
  const threshold = meta.window.group_threshold_pct
  const { origin, dest } = view.direction
  const routeAxis = km ? perPassengerKg(h.g_per_pkm.median, km) : h.g_per_pkm.median
  const unit = km ? 'kg CO2e per passenger, one way (estimate)' : 'g CO2e per passenger-km (estimate)'
  const unitShort = km ? 'kg' : 'g/pkm'
  const types = items(view.compared, (t) => t.type, (t) => t.name ?? t.type, (t) => typePath(t.type), km, meta)
  const airlines = items(view.airlines, (o) => o.operator, (o) => o.name ?? o.operator, (o) => airlinePath(o.operator), km, meta)
  return (
    <>
      <Figure id="route-headline" level={2}>
        {view.perPassengerKg != null ? (
          <HeadlineFigure
            prefix="About" value={Math.round(view.perPassengerKg)} unit="kg CO2e per passenger" suffix="(an estimate)" stats={false}
            qualifier={<>
              Median over the flights seen; the middle half of the flights lie between {dec(perPassengerKg(h.g_per_pkm.p25, km), 0)} and {dec(perPassengerKg(h.g_per_pkm.p75, km), 0)} kg.
              Well to wake, without non-CO2 effects. Worked out as {dec(h.g_per_pkm.median, 0)} g per passenger-km times the distance.
            </>}
            p25={perPassengerKg(h.g_per_pkm.p25, km)} p75={perPassengerKg(h.g_per_pkm.p75, km)} bandPct={h.method_band_pct}
            facts={<Facts cell={h} />}
          >
            <FilledIn cell={h} meta={meta} />
          </HeadlineFigure>
        ) : (
          <div className="card">
            <p className="!m-0">
              <strong>No figure per passenger on this direction:</strong> {h.flights_compared} of its {h.flights} flights are comparable and fully observed, and a figure needs {meta.window.rules.min_flights} such flights
              on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} aircraft. The others were seen only in part, or their aircraft type could not be checked. {link('/coverage', 'Why')}
            </p>
            <div className="mt-3 text-small text-ink-2"><Facts cell={h} /></div>
            <FilledIn cell={h} meta={meta} />
          </div>
        )}
      </Figure>

      {h.ocean_gap_share_pct?.median != null && (
        <OceanGap title="Part of this route is modelled, not seen" from={code(route.airports[origin], origin)} to={code(route.airports[dest], dest)}
          medianPct={h.ocean_gap_share_pct.median} p95Pct={h.ocean_gap_share_pct.p95}>
          <p>
            No positions were received for about <strong className="text-ink">{pct(h.ocean_gap_share_pct.median, 0)}</strong> of the distance of the typical flight on this route (up to {pct(h.ocean_gap_share_pct.p95, 0)} for one in twenty), mostly over the ocean.
            That stretch is filled in as a straight flight at the speeds before and after it, <strong className="text-ink">without wind or the real ocean track</strong>, and the uncertainty is widened for it. A flight with more than 80% filled in is not compared. {link('/coverage#not-modelled', 'What is not modelled')}
          </p>
        </OceanGap>
      )}

      <div className="mt-14">
        <Figure id="route-types" level={2} strip={false}>
          <p className="!mt-0">
            The aircraft type is the main thing that differs between flights on a route. Each type is compared with the route as a whole:
            {' '}<strong>clearly lower</strong> or <strong>clearly higher</strong> means more than {threshold}% away from the route median, <strong>about the same</strong> means within {threshold}%, because the uncertainty of the method is of that size. These are groups, not a ranking.
            {view.typeSpreadPct != null && <> On this direction the highest type estimate is {dec(view.typeSpreadPct, 0)}% above the lowest.</>}
          </p>
          {view.compared.length && routeAxis != null ? (
            <>
              <ComparisonBlock items={types} routeMedian={routeAxis} thresholdPct={threshold} unit={unit} unitShort={unitShort}
                label={`CO2e per passenger by aircraft type, ${origin} to ${dest}`} />
              <ChartData caption="Aircraft types on this route, from the lowest to the highest estimate" head={['Type', 'Flights', 'Days', 'Aircraft', 'g/pkm median', 'p25', 'p75', 'Method ±%', 'Against the route']}
                rows={view.compared.map((t) => [t.name ?? t.type, t.flights, t.days, t.aircraft, dec(t.g_per_pkm.median, 0), dec(t.g_per_pkm.p25, 0), dec(t.g_per_pkm.p75, 0), dec(t.method_band_pct, 0), `${t.group ? GROUP_WORDS[t.group].short : ''} ${t.vs_route_pct != null ? `(${t.vs_route_pct > 0 ? '+' : ''}${dec(t.vs_route_pct, 0)}%)` : ''}`])} />
            </>
          ) : <p>No aircraft type has enough comparable flights on this direction to be shown.</p>}
          {view.notCompared.length > 0 && (
            <section className="mt-6 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4 sm:p-5" aria-labelledby="types-apart">
              <h3 id="types-apart" className="!m-0 !text-small font-bold">Types on this route that are not compared</h3>
              <p className="!mt-1 !mb-2 text-small text-ink-2">They fly here and are in the totals, but no figure is compared: {meta.window.rules.min_flights} comparable, fully observed flights on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} aircraft are needed, or the fuel model could not be checked for the type.</p>
              <ul className="!list-none !p-0 !m-0">{view.notCompared.map((t) => (
                <li key={t.type} className="!my-0 py-2 border-t border-line text-small"><strong>{link(typePath(t.type), t.name ?? t.type)}</strong>: {t.flights} flights. <span className="text-ink-2">{t.not_compared_reason}</span></li>
              ))}</ul>
            </section>
          )}
        </Figure>
      </div>

      <div className="mt-14">
        <Figure id="route-airlines" level={2} strip={false}>
          <p className="!mt-0 text-ink-2">The airline is the one whose callsign the flight used, which may not be the airline that sold the seat.</p>
          <Note title="Read the airlines together with the types.">
            On routes with two or more airlines, about 96% of the difference between airlines came from the aircraft types they fly (measured on one day, 18 December, before this version).
            In Europe every airline on a route gets the same passenger load (the route average of all airlines) and the average seat count of the type, so how full an airline&rsquo;s aircraft are, or how many seats it fits, cannot show.
          </Note>
          {view.airlines.length && routeAxis != null ? (
            <>
              <ComparisonBlock compact items={airlines} routeMedian={routeAxis} thresholdPct={threshold} unit={unit} unitShort={unitShort}
                label={`CO2e per passenger by airline, ${origin} to ${dest}`} />
              <ChartData caption="Operated by, from the lowest to the highest estimate" head={['Airline', 'Flights', 'Days', 'Aircraft', 'g/pkm median', 'p25', 'p75', 'Method ±%', 'Against the route']}
                rows={view.airlines.map((o) => [o.name ?? o.operator, o.flights, o.days, o.aircraft, dec(o.g_per_pkm.median, 0), dec(o.g_per_pkm.p25, 0), dec(o.g_per_pkm.p75, 0), dec(o.method_band_pct, 0), `${o.group ? GROUP_WORDS[o.group].short : ''} ${o.vs_route_pct != null ? `(${o.vs_route_pct > 0 ? '+' : ''}${dec(o.vs_route_pct, 0)}%)` : ''}`])} />
            </>
          ) : <p>No airline has enough comparable flights on this direction to be shown.</p>}
          {view.airlinesNotCompared.length > 0 && <p className="text-small text-ink-2">Not compared (too few comparable flights): {view.airlinesNotCompared.map((o) => `${o.name ?? o.operator} (${o.flights})`).join(', ')}.</p>}
        </Figure>
      </div>
    </>
  )
}

/** The four largest filled-in shares of a row, leaving out the kinds assumed for every flight of the window, written out next to the row, never only in a footnote. */
function smallFills(cell: TypeCell | OperatorCell, meta: Meta): string {
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const universal = new Set(meta.kinds.filter((k) => k.window_pct >= 99.95).map((k) => k.code))
  const top = Object.entries(cell.fills).filter(([k]) => !universal.has(k)).sort((a, b) => b[1] - a[1]).slice(0, 4)
  const parts = top.map(([k, v]) => `${(titles[k] ?? k).toLowerCase()} ${pct(v, 0)}`)
  if (cell.pct_partial_legs) parts.push(`partial flights ${pct(cell.pct_partial_legs, 0)}`)
  if (cell.ocean_gap_share_pct?.median != null) parts.push(`ocean gap ${pct(cell.ocean_gap_share_pct.median, 0)}`)
  return parts.join(', ') || 'nothing beyond what every flight assumes'
}
