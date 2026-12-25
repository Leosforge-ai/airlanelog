import { useState } from 'react'
import { WithBase, useResource, WithResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { go, link } from '../nav.tsx'
import { loadDay } from '../lib/data.ts'
import { routePath } from '../lib/router.ts'
import { airportName, searchRoutes } from '../lib/view.ts'
import { dayRange, int, regionName, tonnes, updatedAt } from '../lib/format.ts'
import type { DayFile, Meta, SearchFile } from '../lib/types.ts'
import { PRODUCT_NAME } from '../brand.ts'
import { Note, RouteSign } from '../components/ui.tsx'

export default function Home() {
  return (
    <main className="wide">
      <header className="mb-8">
        <h1 className="!mb-3"><span className="sr-only">{PRODUCT_NAME}: </span>How much CO2e does a flight on your route cause?</h1>
        <p className="lead !mt-0">
          {PRODUCT_NAME} rebuilds airline flights from the positions that aircraft broadcast openly and estimates the fuel and CO2e of each, then compares aircraft types and airlines <strong className="text-ink">on the same route</strong>.
          Every figure is an estimate from a model, and everything that had to be filled in is shown next to it.
        </p>
      </header>
      <WithBase>{({ meta, search, index }) => {
        const busiest = [...new Map(search.routes.map((r) => [r.key, r])).values()].slice(0, 8)
        const ap = (icao: string) => search.airports.find((x) => x.icao === icao)
        return (
          <>
            <RouteSearch search={search} />
            <p className="text-small text-ink-2">
              {int(index.routes)} routes have enough flights to be shown: at least {meta.window.rules.min_flights} flights on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} different aircraft, in the data of {dayRange(meta.window.start, meta.window.end)}.
              Smaller routes are not shown: one day, one aircraft or a handful of flights would say more about that flight than about the route.
            </p>
            <p className="text-small text-ink-2" data-testid="data-range">
              <strong className="text-ink">Data: {dayRange(meta.window.start, meta.window.end)}</strong> ({meta.window.included_days.length} of the last {meta.window.days} days{meta.window.missing_days.length > 0 && <>; {meta.window.missing_days.length} left out, see {link('/coverage#days', 'which and why')}</>}). Last updated {updatedAt(meta.window.updated_at)}.
            </p>
            <Note title="Read this first.">
              These are modelled estimates. The fuel model was checked against what US airlines report per flight hour, not against measured fuel of single flights. Do not use the figures as a certified emissions report or for navigation.
            </Note>

            <h2>Busiest routes seen</h2>
            <ul className="!list-none !p-0 grid gap-2 sm:grid-cols-2">{busiest.map((r) => {
              const a = ap(r.origin)
              const b = ap(r.dest)
              return (
                <li key={r.key} className="!m-0 !max-w-none">
                  <a href={routePath(r.key)} onClick={(e) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; e.preventDefault(); go(routePath(r.key)) }}
                    className="flex min-h-14 items-center gap-3 rounded-[var(--radius-card)] border border-line bg-surface px-3 py-2 no-underline text-ink hover:border-line-strong hover:text-ink">
                    <RouteSign size="small" from={a?.iata ?? r.origin} to={b?.iata ?? r.dest} both />
                    <span className="min-w-0 leading-tight">
                      <span className="block font-bold">{a ? (a.city ?? a.name) : r.origin} – {b ? (b.city ?? b.name) : r.dest}</span>
                      <span className="block text-caption text-ink-3">{int(r.flights)} flights · ({r.key})</span>
                    </span>
                  </a>
                </li>
              )
            })}</ul>

            <h2>More</h2>
            <dl className="m-0 grid gap-x-6 gap-y-3 sm:grid-cols-[13rem_1fr]">
              <dt className="font-bold">{link('/types', 'Aircraft types')}</dt><dd className="m-0 text-ink-2">Which types emit less per passenger-km at a given distance, and which are not compared and why.</dd>
              <dt className="font-bold">{link('/airlines', 'Airlines')}</dt><dd className="m-0 text-ink-2">With the aircraft they fly, because most of what separates airlines on a route is the aircraft.</dd>
              <dt className="font-bold">{link('/coverage', 'Data quality and coverage')}</dt><dd className="m-0 text-ink-2">Which regions are covered on which day, what is filled in, how the fuel model was checked and what is not modelled.</dd>
            </dl>
            <DayTotals meta={meta} last={index.days[index.days.length - 1].day} />
          </>
        )
      }}</WithBase>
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
    <section aria-labelledby="search-h" className="card !p-5 sm:!p-7 border-line-strong">
      <h2 id="search-h" className="!mt-0 !mb-4">Find a route</h2>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-small font-bold">From<input className="search mt-1" type="search" value={from} onChange={(e) => setFrom(e.target.value)} placeholder="FRA, Frankfurt, Heathrow…" aria-label="From: airport code, city or name" /></label>
        <label className="text-small font-bold">To<input className="search mt-1" type="search" value={to} onChange={(e) => setTo(e.target.value)} placeholder="JFK, New York…" aria-label="To: airport code, city or name" /></label>
      </div>
      <p className="!mb-0 mt-3 text-small text-ink-2">Both directions of a pair are one route page. With only one box filled, every route from or to a match is listed.</p>
      <div aria-live="polite">
        {typed && hits.length === 0 && <p className="!mb-0 mt-4 font-semibold">No route with enough flights matches. Try an airport code, or check that both ends are in a region that is covered (see {link('/coverage', 'coverage')}).</p>}
        {hits.length > 0 && (
          <ul className="!list-none !p-0 !mb-0 mt-4 border-t border-line">{hits.map((h) => {
            const a = search.airports.find((x) => x.icao === h.from)
            const b = search.airports.find((x) => x.icao === h.to)
            return (
              <li key={h.key} className="!m-0 !max-w-none flex flex-wrap items-baseline justify-between gap-x-4 border-b border-line py-2.5">
                <span className="font-bold">{link(routePath(h.key), `${airportName(a ? { ...a, continent: '' } : undefined, h.from)} ⇄ ${airportName(b ? { ...b, continent: '' } : undefined, h.to)}`)}</span>
                <span className="text-small text-ink-2">{int(h.flights)} flights seen on up to {h.days} days</span>
              </li>
            )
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
          <div className="mt-14"><Figure id="day-totals" level={2}>
            <p className="!mt-0 text-small text-ink-2">{day.day}, the last day of the window.</p>
            <div className="kpi">
              <div className="panel"><b>{int(day.legs)}</b><span>flights in the covered regions: {open.map((r) => regionName(r.region)).join(', ')}</span></div>
              <div className="panel"><b>{tonnes(day.totals.wtw_full_leg_kg)}</b><span>CO2e (estimate, well to wake) of the fully observed flights; {int(day.totals.legs_observed_segment_only)} flights seen only in part are not added</span></div>
              <div className="panel"><b>{closed.length}</b><span>regions not covered that day because too many flights lack a known airport ({closed.map((r) => regionName(r.region)).join(', ')}). {link('/coverage', 'Why')}</span></div>
            </div>
          </Figure></div>
          <p className="text-small text-ink-2">Totals are context: the comparisons above use {meta.window.included_days.length} days of flights, not one.</p>
        </>
      )
    }}</WithResource>
  )
}
