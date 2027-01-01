import { PRODUCT_NAME } from '../brand.ts'

interface Entry { name: string; use: string; licence: string; licenceHref?: string; credit: string; href?: string }

const ODBL = 'https://opendatacommons.org/licenses/odbl/1-0/'

/** The register of sources and their licences, consistent with docs/DATA_SOURCES.md. GLEC is cited by document, version and page only. */
export const ENTRIES: { group: string; rows: Entry[] }[] = [
  { group: 'Flight data', rows: [
    { name: 'adsb.lol globe_history', use: 'Positions that aircraft broadcast openly (ADS-B): the basis of every flight.', licence: 'ODbL-1.0', licenceHref: ODBL, href: 'https://github.com/adsblol/globe_history_2026',
      credit: 'Flight tracks derived from adsb.lol, licensed under ODbL-1.0 (https://opendatacommons.org/licenses/odbl/1-0/). Published per-leg data derived from adsb.lol stays under ODbL-1.0, separately from the AirLaneLog code licence.' },
    { name: 'VRS standing data (routes)', use: 'Public callsign route table: an airport not seen on the ground is taken from it, and flagged.', licence: 'CC0-1.0', href: 'https://github.com/vradarserver/standing-data', credit: 'Route data: VRS standing-data (CC0), via vrs-standing-data.adsb.lol. Airports taken from this table are inferred and flagged.' },
    { name: 'OurAirports', use: 'Airport positions, names and codes.', licence: 'Public domain', href: 'https://ourairports.com/data/', credit: 'Airport data from OurAirports (public domain).' },
    { name: 'OpenFlights', use: 'Airline designators for the list of admitted airlines.', licence: 'ODbL-1.0', licenceHref: ODBL, href: 'https://openflights.org/data.php', credit: 'Airline designators from OpenFlights, licensed under ODbL-1.0.' },
  ] },
  { group: 'Fuel model', rows: [
    { name: 'OpenAP 2.6.2', use: 'Aircraft performance and fuel flow model.', licence: 'LGPL-3.0 (code), GPL-3.0 (data folder, not copied into this project)', href: 'https://pypi.org/project/openap/2.6.2/', credit: 'Fuel flow modelled with OpenAP 2.6.2. Upstream copyright and licence notices apply.' },
  ] },
  { group: 'Emission factors', rows: [
    { name: 'ICAO CORSIA documents', use: 'Combustion CO2 per kg of fuel (3.16) and the life-cycle value (89 g CO2e per MJ): ICAO Environment At a Glance leaflets 9 and 3, ICAO document 07 (7th edition, November 2025) and the ICAO life cycle assessment supporting document (version 9). UK SI 2021/534 article 28(5)(a) repeats the CO2 factor.', licence: 'Publications cited, not reproduced', credit: 'Primary fuel constants follow ICAO CORSIA documents and the ISO 14083 approach (ISO 14083 itself was not read). The project owner verified them on 2026-12-23; the record with its sources and caveats is in the disclosure block.' },
    { name: 'GLEC Framework v3.3 (Smart Freight Centre)', use: 'The owner checked the lower heating value of jet kerosene against printed page 87 of the framework. Cited by document, version and page only; no table of it is reproduced here. A commercial release needs written permission from Smart Freight Centre.', licence: 'Publisher copyright, cite only', href: 'https://www.smartfreightcentre.org/', credit: 'Smart Freight Centre, Global Logistics Emissions Council Framework v3.3 (October 2026). Not used for any published number unless a verified GLEC factor row is listed in this run\'s manifest. Commercial use needs written permission from Smart Freight Centre.' },
    { name: 'ISO 14083', use: 'Reference for boundaries and allocation (equal mass for passengers and belly freight). The standard itself was not read; it is a reference, and certification is not claimed.', licence: 'Copyrighted standard, cited only', credit: 'DIN EN ISO 14083:2024-06, applicable clause.' },
    { name: 'UK DESNZ / DEFRA conversion factors 2026', use: 'A separate comparison of the fuel emissions, never added to the main figures.', licence: 'OGL-UK-3.0', href: 'https://www.gov.uk/government/collections/government-conversion-factors-for-company-reporting', credit: 'Contains public sector information licensed under the Open Government Licence v3.0 (UK DESNZ/DEFRA GHG Conversion Factors for Company Reporting 2026).' },
  ] },
  { group: 'Loads (passengers, seats, cargo)', rows: [
    { name: 'US DOT BTS, T-100 Segment (All Carriers)', use: 'Seats, passenger load factor, cargo per departure by carrier, route and type (October 2025 to September 2026).', licence: 'US government work, no restriction', credit: 'Source: U.S. Department of Transportation, Bureau of Transportation Statistics, T-100 Segment (All Carriers), October 2025 to September 2026. Passenger load factors, seats and cargo per departure are derived from it.' },
    { name: 'US DOT BTS, Form 41 Schedules P-5.1 and P-5.2', use: 'Fuel issued and airborne hours by carrier and aircraft type (2025 quarter 4 to 2026 quarter 3): the yardstick the fuel model was checked against.', licence: 'US government work, no restriction', credit: 'Source: U.S. Department of Transportation, Bureau of Transportation Statistics, Form 41 Schedules P-5.1 and P-5.2 (aircraft fuel issued and airborne hours by carrier and aircraft type), 2025 quarter 4 to 2026 quarter 3. Compared with the fuel model to find and scale types it gets wrong (seeds/fuel_models.toml).' },
    { name: 'Aircraft manufacturers, typical seating (Airbus, Boeing, Embraer, ATR)', use: 'Second seat step for types without reported seats: the typical seating of the standard cabin, from airport planning documents, specification sheets and brochures (one document and access date per type in seeds/aircraft_registry.toml, accessed 2027-01-01).', licence: 'Manufacturer publications, a factual seat count is quoted with its source, no text or figure is copied', credit: 'Seat counts: Airbus Aircraft Characteristics, Boeing Airplane Characteristics for Airport Planning, Embraer Airport Planning Manual and ATR specification documents, as cited per type.' },
    { name: 'Eurostat avia_par tables', use: 'Passenger load factor by route in Europe (calendar 2024).', licence: 'CC BY 4.0', href: 'https://ec.europa.eu/eurostat', credit: 'Source: Eurostat, avia_par tables (extracted 2026-12-23), modified by AirLaneLog (aggregated to load factors). Eurostat has no responsibility for this use.' },
    { name: 'Statistics Canada, table 23-10-0079-01', use: 'National passenger load factor of Canadian airlines.', licence: 'Statistics Canada Open Licence', credit: 'Adapted from Statistics Canada, Operating and financial statistics for major Canadian airlines, monthly (Table 23-10-0079-01), September 2026. This does not constitute an endorsement by Statistics Canada of this product.' },
    { name: 'UK DESNZ methodology paper 2026, table 36', use: 'Last-resort average load factors for domestic, short-haul and long-haul flights.', licence: 'OGL-UK-3.0', credit: 'Contains public sector information licensed under the Open Government Licence v3.0. DESNZ GHG Conversion Factors 2026 methodology paper, Table 36.' },
  ] },
]

export default function Sources() {
  return (
    <main className="doc">
      <h1>Sources and credits</h1>
      <p>{PRODUCT_NAME} is built on open data and public references. Each source is listed with what it is used for, its licence and the credit it asks for.</p>
      <h2>The licence of this project</h2>
      <p>
        The code of {PRODUCT_NAME} is licensed under the <strong>PolyForm Noncommercial License 1.0.0</strong>. That makes it <strong>source-available, not open source</strong>: reading and non-commercial use are allowed, commercial use is not.
        Published figures derived from adsb.lol stay under ODbL-1.0, a separate licence for the data.
      </p>
      {ENTRIES.map((g) => (
        <section key={g.group}>
          <h2>{g.group}</h2>
          {g.rows.map((r) => (
            <div key={r.name} className="card my-3">
              <h3 className="!m-0">{r.href ? <a href={r.href} rel="noreferrer noopener">{r.name}</a> : r.name}</h3>
              <p><strong>Used for.</strong> {r.use}</p>
              <p><strong>Licence.</strong> {r.licenceHref ? <a href={r.licenceHref} rel="noreferrer noopener">{r.licence}</a> : r.licence}</p>
              <p className="muted"><strong>Credit.</strong> {r.credit}</p>
            </div>
          ))}
        </section>
      ))}
      <p className="text-small text-ink-2">The credit of each source above is the text that also travels with the published files (the attribution block of the data and of every audit bundle), word for word. It is shown once, here.</p>
    </main>
  )
}
