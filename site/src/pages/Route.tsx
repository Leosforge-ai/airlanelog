import { useState } from 'react'
import { loadRoute } from '../lib/data.ts'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { RangeChart, RangeLegend, ChartData, type RangeRow } from '../components/charts.tsx'
import { Box, Facts, FilledIn, GroupBadge } from '../components/parts.tsx'
import { link } from '../nav.tsx'
import { airlinePath, typePath } from '../lib/router.ts'
import { airportName, perPassengerKg, routeView } from '../lib/view.ts'
import { dec, int, pct } from '../lib/format.ts'
import type { Meta, OperatorCell, RouteFile, TypeCell } from '../lib/types.ts'

export default function RoutePage({ routeKey }: { routeKey: string }) {
  const resource = useResource(() => loadRoute(routeKey), routeKey)
  return (
    <main className="wide">
      <WithBase>{({ meta }) => <WithResource resource={resource}>{(route) => <RouteBody route={route} meta={meta} />}</WithResource>}</WithBase>
    </main>
  )
}

/** The route with its direction tabs. */
export function RouteBody({ route, meta, initial = 0 }: { route: RouteFile; meta: Meta; initial?: number }) {
  const [index, setIndex] = useState(initial)
  const names = route.directions.map((d) => `${airportName(route.airports[d.origin], d.origin)} → ${airportName(route.airports[d.dest], d.dest)}`)
  return (
    <>
      <p className="muted" style={{ margin: 0 }}>{link('/', 'All routes')}</p>
      <h1>{Object.values(route.airports).map((a) => airportName(a, a.icao)).join(' – ') || route.route_key}</h1>
      {route.distance_km != null && <p className="muted">{int(route.distance_km)} km between the airports ({route.band} distance). Both directions are shown apart: wind and routing differ.</p>}
      <div className="tabs" role="group" aria-label="Direction">
        {names.map((n, i) => <button key={n} aria-pressed={i === index} onClick={() => setIndex(i)}>{n}</button>)}
      </div>
      <Direction route={route} meta={meta} index={index} />
    </>
  )
}

function rows<T extends TypeCell | OperatorCell>(cells: T[], label: (c: T) => string, distanceKm: number | null): RangeRow[] {
  return cells.map((c) => ({
    label: label(c), median: c.g_per_pkm.median ?? 0, p25: c.g_per_pkm.p25, p75: c.g_per_pkm.p75, bandPct: c.method_band_pct, group: c.group,
    text: `${dec(c.g_per_pkm.median, 0)} g/pkm${distanceKm ? `, ${dec(perPassengerKg(c.g_per_pkm.median, distanceKm), 0)} kg` : ''}`,
  }))
}

function Direction({ route, meta, index }: { route: RouteFile; meta: Meta; index: number }) {
  const view = routeView(route, index)
  const h = view.headline
  const threshold = meta.window.group_threshold_pct
  return (
    <>
      <Figure id="route-headline" open>
        <div className="panel">
          {view.perPassengerKg != null ? (
            <>
              <p style={{ fontSize: '1.9rem', fontWeight: 700, margin: 0 }}>About {dec(view.perPassengerKg, 0)} kg CO2e per passenger <span style={{ fontSize: '1rem', fontWeight: 400 }}>(an estimate)</span></p>
              <p className="muted" style={{ margin: '0.2rem 0' }}>
                Median over the flights seen; the middle half of the flights lie between {dec(perPassengerKg(h.g_per_pkm.p25, route.distance_km), 0)} and {dec(perPassengerKg(h.g_per_pkm.p75, route.distance_km), 0)} kg.
                Well to wake, without non-CO2 effects. Worked out as {dec(h.g_per_pkm.median, 0)} g per passenger-km times the distance.
              </p>
            </>
          ) : (
            <p>
              No figure per passenger on this direction: {h.flights_compared} of its {h.flights} flights are comparable and fully observed, and a figure needs {meta.window.rules.min_flights} such flights
              on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} aircraft. The others were seen only in part, or their aircraft type could not be checked. {link('/coverage', 'Why')}
            </p>
          )}
          <Facts cell={h} />
        </div>
        <FilledIn cell={h} meta={meta} />
      </Figure>

      {h.ocean_gap_share_pct?.median != null && (
        <Box title="Part of this route is modelled, not seen">
          <p>
            No positions were received for about <strong>{pct(h.ocean_gap_share_pct.median, 0)}</strong> of the distance of the typical flight on this route (up to {pct(h.ocean_gap_share_pct.p95, 0)} for one in twenty), mostly over the ocean.
            That stretch is filled in as a straight flight at the speeds before and after it, <strong>without wind or the real ocean track</strong>, and the uncertainty is widened for it. A flight with more than 80% filled in is not compared. {link('/coverage#not-modelled', 'What is not modelled')}
          </p>
        </Box>
      )}

      <Figure id="route-types">
        <h2 style={{ marginTop: 0 }}>Aircraft types on this route</h2>
        <p>
          The aircraft type is the main thing that differs between flights on a route. Each type is compared with the route as a whole:
          {' '}<strong>clearly lower</strong> or <strong>clearly higher</strong> means more than {threshold}% away from the route median, <strong>about the same</strong> means within {threshold}%, because the uncertainty of the method is of that size. These are groups, not a ranking.
        </p>
        {view.compared.length ? (
          <>
            <RangeChart rows={rows(view.compared, (t) => t.name ?? t.type, route.distance_km)} label={`CO2e per passenger-km by aircraft type, ${view.direction.origin} to ${view.direction.dest}`} unit="g CO2e per passenger-km (estimate)" />
            <RangeLegend />
            <div className="table-wrap" role="region" aria-label="Aircraft types on this route" tabIndex={0}>
              <table className="data">
                <caption>Aircraft types on this route, from the lowest to the highest estimate</caption>
                <thead><tr><th scope="col">Type</th><th scope="col">Flights, days, aircraft</th><th scope="col">g/pkm (middle half)</th><th scope="col">Against the route</th><th scope="col">Filled in</th></tr></thead>
                <tbody>
                  {view.compared.map((t) => (
                    <tr key={t.type}>
                      <td className="left">{link(typePath(t.type), t.name ?? t.type)}</td>
                      <td>{t.flights} / {t.days} / {t.aircraft}</td>
                      <td>{dec(t.g_per_pkm.median, 0)} ({dec(t.g_per_pkm.p25, 0)}–{dec(t.g_per_pkm.p75, 0)}) ±{dec(t.method_band_pct, 0)}%</td>
                      <td><GroupBadge group={t.group} />{t.vs_route_pct != null && <> ({t.vs_route_pct > 0 ? '+' : ''}{dec(t.vs_route_pct, 0)}%)</>}</td>
                      <td className="left"><SmallFills cell={t} meta={meta} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {view.typeSpreadPct != null && <p>On this direction the highest type estimate is {dec(view.typeSpreadPct, 0)}% above the lowest.</p>}
            <ChartData caption="CO2e per passenger-km by aircraft type" head={['Type', 'Median', 'p25', 'p75', 'Method band %', 'Group']}
              rows={view.compared.map((t) => [t.type, t.g_per_pkm.median ?? '', t.g_per_pkm.p25 ?? '', t.g_per_pkm.p75 ?? '', t.method_band_pct ?? '', t.group ?? ''])} />
          </>
        ) : <p>No aircraft type has enough comparable flights on this direction to be shown.</p>}
        {view.notCompared.length > 0 && (
          <Box title="Types on this route that are not compared">
            <p>They fly here and are in the totals, but no figure is compared: {meta.window.rules.min_flights} comparable, fully observed flights on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} aircraft are needed, or the fuel model could not be checked for the type.</p>
            <ul>{view.notCompared.map((t) => <li key={t.type}><strong>{link(typePath(t.type), t.name ?? t.type)}</strong>: {t.flights} flights. {t.not_compared_reason}</li>)}</ul>
          </Box>
        )}
      </Figure>

      <Figure id="route-airlines">
        <h2 style={{ marginTop: 0 }}>Airlines on this route</h2>
        <p className="banner" role="note">
          <strong>Read the airlines together with the types.</strong> On routes with two or more airlines, about 96% of the difference between airlines came from the aircraft types they fly (measured on one day, 18 December, before this version).
          In Europe every airline on a route gets the same passenger load (the route average of all airlines) and the average seat count of the type, so how full an airline&rsquo;s aircraft are, or how many seats it fits, cannot show.
          The airline is the one whose callsign the flight used, which may not be the airline that sold the seat.
        </p>
        {view.airlines.length ? (
          <>
            <RangeChart rows={rows(view.airlines, (o) => o.name ?? o.operator, route.distance_km)} label={`CO2e per passenger-km by airline, ${view.direction.origin} to ${view.direction.dest}`} unit="g CO2e per passenger-km (estimate)" />
            <div className="table-wrap" role="region" aria-label="Airlines on this route" tabIndex={0}>
              <table className="data">
                <caption>Operated by, from the lowest to the highest estimate</caption>
                <thead><tr><th scope="col">Airline</th><th scope="col">Flights, days, aircraft</th><th scope="col">g/pkm (middle half)</th><th scope="col">Against the route</th><th scope="col">Filled in</th></tr></thead>
                <tbody>
                  {view.airlines.map((o) => (
                    <tr key={o.operator}>
                      <td className="left">{link(airlinePath(o.operator), o.name ?? o.operator)}</td>
                      <td>{o.flights} / {o.days} / {o.aircraft}</td>
                      <td>{dec(o.g_per_pkm.median, 0)} ({dec(o.g_per_pkm.p25, 0)}–{dec(o.g_per_pkm.p75, 0)}) ±{dec(o.method_band_pct, 0)}%</td>
                      <td><GroupBadge group={o.group} />{o.vs_route_pct != null && <> ({o.vs_route_pct > 0 ? '+' : ''}{dec(o.vs_route_pct, 0)}%)</>}</td>
                      <td className="left"><SmallFills cell={o} meta={meta} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : <p>No airline has enough comparable flights on this direction to be shown.</p>}
        {view.airlinesNotCompared.length > 0 && <p className="muted">Not compared (too few comparable flights): {view.airlinesNotCompared.map((o) => `${o.name ?? o.operator} (${o.flights})`).join(', ')}.</p>}
      </Figure>
    </>
  )
}

/** The three or four largest filled-in shares of a row, written out: next to the figure, never only in a footnote. */
function SmallFills({ cell, meta }: { cell: TypeCell | OperatorCell; meta: Meta }) {
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const top = Object.entries(cell.fills).filter(([k]) => k !== 'MODELLED_LOAD').sort((a, b) => b[1] - a[1]).slice(0, 4)
  const parts = top.map(([k, v]) => `${titles[k] ?? k} ${pct(v, 0)}`)
  if (cell.pct_partial_legs) parts.push(`partial flights ${pct(cell.pct_partial_legs, 0)}`)
  if (cell.ocean_gap_share_pct?.median != null) parts.push(`ocean gap ${pct(cell.ocean_gap_share_pct.median, 0)}`)
  return <span style={{ fontSize: '0.8rem' }}>{parts.join('; ') || 'nothing beyond the modelled load'}</span>
}
