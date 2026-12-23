import Figure from '../components/Figure.tsx'
import { WithDay } from '../DataContext.tsx'
import { link } from '../nav.tsx'
import { int, pct, regionName, tonnes } from '../lib/format.ts'
import { PRODUCT_NAME } from '../brand.ts'

export default function Home() {
  return (
    <main className="wide">
      <h1>{PRODUCT_NAME}: modelled fuel and emissions of airline flights</h1>
      <p className="banner" role="note">
        <strong>Private preview.</strong> The figures are model estimates from open data, with every filled-in value declared next to them. The fuel model is{' '}
        <strong>not validated against measured fuel</strong>. Do not use them as a certified emissions report or for navigation.
      </p>
      <p>
        {PRODUCT_NAME} reads the positions that aircraft broadcast openly (ADS-B, via adsb.lol), rebuilds each airline flight, models its fuel burn with the OpenAP model and turns it into
        emissions: kilograms of CO2e from the well to the exhaust (&ldquo;well to wake&rdquo;), split into passengers and freight by the equal-mass rule of ISO 14083, with the range between an empty and a full aircraft.
        Per passenger-kilometre and per tonne-kilometre figures use loads that are <em>priors</em> from open statistics, never measurements of a flight.
      </p>

      <WithDay>
        {(data, index) => {
          const t = data.analysis.totals
          const open = data.summary.regions.filter((r) => r.open).map((r) => regionName(r.region))
          const closed = data.summary.regions.filter((r) => !r.open)
          return (
            <>
              <h2>The published {index.days.length === 1 ? 'day' : 'days'}: {index.days.map((d) => d.day).join(', ')}</h2>
              <Figure id="kpi-totals">
                <div className="kpi">
                  <div className="panel"><b>{int(t.legs)}</b><span>flights (legs) in the open regions: {open.join(' and ')}</span></div>
                  <div className="panel"><b>{tonnes(t.full_leg_kg)}</b><span>CO2e, well to wake, of {int(t.legs - t.partial_legs)} fully observed flights. Range empty to full aircraft: {tonnes(t.full_leg_low_kg)} to {tonnes(t.full_leg_high_kg)}</span></div>
                  <div className="panel"><b>{tonnes(t.partial_kg)}</b><span>CO2e of {int(t.partial_legs)} flights seen only in part ({pct((100 * t.partial_legs) / t.legs)} of legs). Too low by construction, never added to the figure on the left</span></div>
                </div>
              </Figure>
              <h2>What it measures</h2>
              <ul>
                <li>Modelled fuel and CO2e per flight, route, airport, aircraft type and airline for <strong>{open.join(' and ')}</strong>, the regions where at most {closed[0]?.threshold_pct ?? 15}% of the flights lack a known airport.</li>
                <li>Emissions per passenger-kilometre and per tonne-kilometre, with the load behind each one declared.</li>
                <li>A quality grade per flight (A to D) that says what was filled in, and the range from an empty to a full aircraft.</li>
              </ul>
              <h2>What it does not measure</h2>
              <ul>
                <li>Actual fuel, actual passengers or actual cargo. Fuel and loads are modelled and <strong>not validated against measured fuel</strong>.</li>
                <li>Non-CO2 effects of flying (radiative forcing). They are left out of every figure.</li>
                <li>Flights in the closed regions ({closed.map((r) => regionName(r.region)).join(', ')}): too many flights there lack a known airport. See {link('/analysis#coverage', 'coverage')}.</li>
                <li>Private, business and military flights, helicopters and ground traffic: they are filtered out before anything is stored.</li>
                <li>Flights whose positions look spoofed or jammed: they get no fuel estimate and are not in the totals.</li>
              </ul>
              <h2>Where to go</h2>
              <ul>
                <li>{link('/data', 'Data')}: routes, airports, airlines, aircraft types and anonymous single flights.</li>
                <li>{link('/analysis', 'Analysis')}: dashboards, how much of the world is covered and why not more, and what forecasts would need.</li>
                <li>{link('/methodology', 'Methodology')} and {link('/disclosures', 'Disclosures')}: how each number is made, and every value that is filled in.</li>
              </ul>
              <h2>Live aircraft map</h2>
              <div className="placeholder" role="note">
                A live map of aircraft positions is not part of this site. It would need its own permission from the data provider and its own privacy review. Nothing here loads or stores live positions.
              </div>
            </>
          )
        }}
      </WithDay>
    </main>
  )
}
