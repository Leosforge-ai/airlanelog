import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { link } from '../nav.tsx'
import { loadDay } from '../lib/data.ts'
import { dayRange, dec, int, longDay, pct, regionName, updatedAt } from '../lib/format.ts'
import type { DayFile, Meta, SiteIndex } from '../lib/types.ts'

export default function Coverage() {
  return (
    <main className="wide">
      <h1>Data quality and coverage</h1>
      <p className="lead">
        What the site covers, what had to be filled in and how much, how the fuel model was checked, and what it does not model. Written to be read before trusting a figure.
      </p>
      <WithBase>{({ index, meta }) => <Body index={index} meta={meta} />}</WithBase>
    </main>
  )
}

function Body({ index, meta }: { index: SiteIndex; meta: Meta }) {
  const resource = useResource(() => Promise.all(index.days.map((d) => loadDay(d.day))), index.days.map((d) => d.day).join())
  return <WithResource resource={resource}>{(days) => <Sections days={days} meta={meta} />}</WithResource>
}

export function Sections({ days, meta }: { days: DayFile[]; meta: Meta }) {
  const regions = [...new Set(days.flatMap((d) => d.regions.map((r) => r.region)))].sort()
  const w = meta.window
  const suppressed = Object.entries(w.cells_suppressed)
  return (
    <>
      <h2 id="days">Which days are in the data</h2>
      <p>
        The comparisons use the days from {longDay(w.start)} to {longDay(w.end)} that were published: {dayRange(w.start, w.end)}, {w.included_days.length} of {w.days} days. Last updated {updatedAt(w.updated_at)}.
        A day that was not approved, or failed a check, is left out and does not hold the other days back.
      </p>
      <div className="table-wrap" role="region" aria-label="Days of the window" tabIndex={0}>
        <table className="data">
          <caption>Days of the window and whether they are in the data</caption>
          <thead><tr><th scope="col">Day</th><th scope="col">In the data</th><th scope="col">Why not</th></tr></thead>
          <tbody>
            {[...w.included_days.map((d) => ({ day: d, reason: null as string | null })), ...w.missing_days.map((m) => ({ day: m.day, reason: m.reason }))].sort((a, b) => a.day.localeCompare(b.day)).map((d) => (
              <tr key={d.day}><td className="left">{longDay(d.day)}</td><td>{d.reason ? '✖ left out' : '✔ included'}</td><td className="left">{d.reason ?? ''}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      <h2 id="regions">Which regions are covered, on which day</h2>
      <p>
        A region is covered on a day when at most 15% of its flights lack a known airport (airports taken from the public route table count as known and are flagged). Flights between Europe and North America are a region of their own with the same limit.
        Where too many airports are unknown the region is not published that day, because routes and airports would be wrong too often. The same limit applies everywhere; nothing was loosened for any region.
      </p>
      <Figure id="coverage-days" open>
        <div className="table-wrap" role="region" aria-label="Regions by day" tabIndex={0}>
          <table className="data">
            <caption>Share of flights without a known airport, by region and day. Covered means 15% or less.</caption>
            <thead><tr><th scope="col">Region</th>{days.map((d) => <th key={d.day} scope="col">{d.day.slice(5)}</th>)}</tr></thead>
            <tbody>
              {regions.map((r) => (
                <tr key={r}>
                  <td className="left">{regionName(r)}</td>
                  {days.map((d) => {
                    const g = d.regions.find((x) => x.region === r)
                    return <td key={d.day}>{g ? <>{g.open ? '✔ covered' : '✖ not covered'}<br />{pct(g.pct_with_inferred)} of {int(g.legs)}</> : 'no flights'}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted">✔ covered, ✖ not covered. The share counts flights without a known airport after the route table has filled in what it could.</p>
      </Figure>
      <p>{link('/methodology#airports', 'How missing airports are filled in')}. Closed regions need these many flights to get a known airport on the last day to open:</p>
      <ul>{days[days.length - 1].regions.filter((r) => !r.open).map((r) => <li key={r.region}>{regionName(r.region)}: {int(r.legs_to_resolve_to_open)} of {int(r.legs)} flights ({pct(r.pct_with_inferred)} unknown, limit {r.limit_pct}%).</li>)}</ul>

      <h2 id="shown">What is shown, and what is held back</h2>
      <p>
        The comparison covers {dayRange(w.start, w.end)} ({w.included_days.length} published days, {int(w.legs)} flights in covered regions with known airports). A route, a route by aircraft type or a route by airline is shown only with at least {w.rules.min_flights} flights on {w.rules.min_days} days by {w.rules.min_aircraft} different aircraft.
        Shown: {Object.entries(w.cells_shown).map(([k, v]) => `${int(v)} ${k === 'ROUTE' ? 'routes' : k === 'ROUTE_TYPE' ? 'route-by-type cells' : 'route-by-airline cells'}`).join(', ')}.
        Held back: {suppressed.map(([k, v]) => `${int(v.cells)} ${k === 'ROUTE' ? 'routes' : k === 'ROUTE_TYPE' ? 'route-by-type cells' : 'route-by-airline cells'}`).join(', ')}
        (some only because their remainder would have let a small cell be worked out).
      </p>

      <h2 id="filled-in">What is filled in, and how much</h2>
      <Figure id="coverage-filled-in" open>
        <div className="table-wrap" role="region" aria-label="Filled-in values" tabIndex={0}>
          <table className="data">
            <caption>Share of the {int(w.legs)} flights of the window that carry each kind of filled-in value</caption>
            <thead><tr><th scope="col">Kind</th><th scope="col">Share</th></tr></thead>
            <tbody>{[...meta.kinds].sort((a, b) => b.window_pct - a.window_pct).map((k) => <tr key={k.code}><td className="left">{link(`/disclosures#${k.code}`, k.title)}</td><td>{k.window_pct === 0 ? 'none' : pct(k.window_pct)}</td></tr>)}</tbody>
          </table>
        </div>
      </Figure>

      <h2 id="fuel-check">How the fuel model was checked against US fuel reports, and where it was not</h2>
      <p>
        The model estimates fuel from the flight path. It was compared, type by type, with the fuel US airlines report per hour in the air (US DOT Form 41, schedules P-5.1 and P-5.2, October 2025 to September 2026), judged against each airline&rsquo;s own well-modelled reference types so that fuel used on the ground cancels.
        <strong> Where the model was within about 8% (Boeing 737 and MAX, Airbus A319, A320, A321, Embraer E175) it is used as it is.</strong> Where it was clearly off, the type is corrected by a ratio taken from the same figures; where it could not be checked, or runs on another aircraft&rsquo;s model, it is marked not comparable.
      </p>
      <ul>
        <li><strong>The ratios come from US airlines&rsquo; reports</strong> and are assumed to hold for other airlines; the figures are averages per flight hour, not measured fuel of single flights.</li>
        <li>Only types that US airlines fly could be checked at all. Types flown by one airline only cannot be told apart from that airline&rsquo;s habits.</li>
        <li>In Europe every airline on a route gets the same passenger load (the route average of all airlines) and the average seat count of the type, so airline differences there are differences of aircraft, not of how full they are or how many seats they fit. In North America the airline&rsquo;s own reported load is used where it exists.</li>
      </ul>
      {meta.fuel_models && (
        <details className="disclosure-strip" open>
          <summary>Types treated by the check, with the flights of the last day</summary>
          <ul>
            {meta.fuel_models.types.map((t) => (
              <li key={t.type}>
                <span>{link(`/type/${t.type}`, t.type)}: {t.sibling_model ? `runs on the ${t.sibling_model} model times ${dec(t.scale, 2)}` : t.scale !== 1 ? 'fuel flow in cruise and descent scaled' : 'not corrected'}; {t.comparable ? 'compared' : 'not comparable'}; uncertainty ±{dec(t.uncertainty_pct, 0)}%</span>
                <span>{int(t.legs)} flights</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      <h2 id="not-modelled">What is not modelled</h2>
      <ul>
        <li><strong>Wind.</strong> No wind is modelled. Ground speed stands in for airspeed where airspeed was not broadcast, and tailwinds and headwinds change the real fuel.</li>
        <li><strong>The real routing over the ocean.</strong> Where no positions were received (mostly the North Atlantic) the track is a straight flight between the last and next position, at constant height. The share is shown for every transatlantic route.</li>
        <li><strong>Reserve fuel, tankering and ground fuel</strong> beyond a taxi allowance, and non-CO2 effects of flying (radiative forcing).</li>
        <li><strong>Passengers and cargo of single flights.</strong> Loads are averages from open statistics.</li>
        <li><strong>Flights in regions that are not covered</strong>, private, military and general aviation flights, and flights whose positions look spoofed or jammed.</li>
      </ul>
    </>
  )
}
