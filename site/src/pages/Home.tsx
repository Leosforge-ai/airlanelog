import { useState } from 'react'
import { WithBase, useResource, WithResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { link } from '../nav.tsx'
import { loadDay } from '../lib/data.ts'
import { routePath } from '../lib/router.ts'
import { airportName, searchRoutes } from '../lib/view.ts'
import { int, regionName, tonnes } from '../lib/format.ts'
import type { DayFile, Meta, SearchFile } from '../lib/types.ts'
import { PRODUCT_NAME } from '../brand.ts'

export default function Home() {
  return (
    <main className="wide">
      <h1>{PRODUCT_NAME}: how much CO2e does a flight on your route cause?</h1>
      <p>
        {PRODUCT_NAME} rebuilds airline flights from the positions that aircraft broadcast openly and estimates the fuel and CO2e of each, then compares aircraft types and airlines <strong>on the same route</strong>.
        Every figure is an estimate from a model, and everything that had to be filled in is shown next to it.
      </p>
      <p className="banner" role="note">
        <strong>Private preview.</strong> The fuel model was checked against what US airlines report per flight hour, not against measured fuel of single flights. Do not use the figures as a certified emissions report or for navigation.
      </p>
      <WithBase>{({ meta, search, index }) => (
        <>
          <RouteSearch search={search} />
          <p className="muted">
            {int(index.routes)} routes have enough flights to be shown: at least {meta.window.rules.min_flights} flights on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} different aircraft, in the {meta.window.days} days to {meta.window.end}.
            Smaller routes are not shown: one day, one aircraft or a handful of flights would say more about that flight than about the route.
          </p>
          <h2>Busiest routes seen</h2>
          <ul>{[...new Map(search.routes.map((r) => [r.key, r])).values()].slice(0, 8).map((r) => {
            const a = search.airports.find((x) => x.icao === r.origin)
            const b = search.airports.find((x) => x.icao === r.dest)
            return <li key={r.key}>{link(routePath(r.key), `${a ? (a.city ?? a.name) : r.origin} – ${b ? (b.city ?? b.name) : r.dest}`)} <span className="muted">({r.key})</span></li>
          })}</ul>
          <h2>More</h2>
          <ul>
            <li>{link('/types', 'Aircraft types')}: which types emit less per passenger-km at a given distance, and which are not compared and why.</li>
            <li>{link('/airlines', 'Airlines')}: with the aircraft they fly, because most of what separates airlines on a route is the aircraft.</li>
            <li>{link('/coverage', 'Data quality and coverage')}: which regions are covered on which day, what is filled in, how the fuel model was checked and what is not modelled.</li>
          </ul>
          <DayTotals meta={meta} last={index.days[index.days.length - 1].day} />
        </>
      )}</WithBase>
    </main>
  )
}

/** Two boxes, from and to, in any order: an airport code, a city or a name. One box alone lists every route from or to a match. */
export function RouteSearch({ search, initial = ['', ''] }: { search: SearchFile; initial?: [string, string] }) {
  const [from, setFrom] = useState(initial[0])
  const [to, setTo] = useState(initial[1])
  const hits = from.trim().length >= 2 || to.trim().length >= 2 ? searchRoutes(search, from, to) : []
  const typed = from.trim().length >= 2 || to.trim().length >= 2
  return (
    <section aria-labelledby="search-h">
      <h2 id="search-h">Find a route</h2>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem' }}>
        <label>From <br /><input className="search" type="search" value={from} onChange={(e) => setFrom(e.target.value)} placeholder="FRA, Frankfurt, Heathrow…" aria-label="From: airport code, city or name" /></label>
        <label>To <br /><input className="search" type="search" value={to} onChange={(e) => setTo(e.target.value)} placeholder="JFK, New York…" aria-label="To: airport code, city or name" /></label>
      </div>
      <p className="muted" style={{ fontSize: '0.9rem' }}>Both directions of a pair are one route page. With only one box filled, every route from or to a match is listed.</p>
      <div aria-live="polite">
        {typed && hits.length === 0 && <p>No route with enough flights matches. Try an airport code, or check that both ends are in a region that is covered (see {link('/coverage', 'coverage')}).</p>}
        {hits.length > 0 && (
          <ul>{hits.map((h) => {
            const a = search.airports.find((x) => x.icao === h.from)
            const b = search.airports.find((x) => x.icao === h.to)
            return <li key={h.key}>{link(routePath(h.key), `${airportName(a ? { ...a, continent: '' } : undefined, h.from)} ⇄ ${airportName(b ? { ...b, continent: '' } : undefined, h.to)}`)} <span className="muted">{int(h.flights)} flights seen on up to {h.days} days</span></li>
          })}</ul>
        )}
      </div>
    </section>
  )
}

function DayTotals({ meta, last }: { meta: Meta; last: string }) {
  const resource = useResource(() => loadDay(last), last)
  return (
    <WithResource resource={resource}>{(day: DayFile) => {
      const open = day.regions.filter((r) => r.open)
      const closed = day.regions.filter((r) => !r.open)
      return (
        <>
          <h2>Context: the last day, {day.day}</h2>
          <Figure id="day-totals">
            <div className="kpi">
              <div className="panel"><b>{int(day.legs)}</b><span>flights in the covered regions: {open.map((r) => regionName(r.region)).join(', ')}</span></div>
              <div className="panel"><b>{tonnes(day.totals.wtw_full_leg_kg)}</b><span>CO2e (estimate, well to wake) of the fully observed flights; {int(day.totals.legs_observed_segment_only)} flights seen only in part are not added</span></div>
              <div className="panel"><b>{closed.length}</b><span>regions not covered that day because too many flights lack a known airport ({closed.map((r) => regionName(r.region)).join(', ')}). {link('/coverage', 'Why')}</span></div>
            </div>
          </Figure>
          <p className="muted">Totals are context: the comparisons above use {meta.window.days} days of flights, not one.</p>
        </>
      )
    }}</WithResource>
  )
}
