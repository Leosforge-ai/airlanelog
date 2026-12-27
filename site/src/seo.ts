/** Title and description of every static page. App.tsx sets the title from here; the build (vite.config.ts, seo-pages)
 * writes one HTML file per page with the same title, description, canonical and link preview, so search engines and
 * link previews see them without running the script. */
export interface PageMeta { title: string; description?: string; noindex?: boolean }

export const PAGE_META: Record<string, PageMeta> = {
  '/': { title: 'Flight CO2e by route', description: 'Estimated fuel and CO2e of airline flights on your route, rebuilt from open ADS-B positions, with aircraft types and airlines compared on the same route and every filled-in value shown.' },
  '/types': { title: 'Aircraft types', description: 'Estimated CO2e per passenger-kilometre of each aircraft type inside one distance band, from flights rebuilt from open ADS-B data.' },
  '/airlines': { title: 'Airlines', description: 'Estimated CO2e per passenger-kilometre of each airline inside one distance band, with the aircraft type mix that explains most of the difference.' },
  '/coverage': { title: 'Data quality and coverage', description: 'What AirLaneLog covers, what had to be filled in and how much, how the fuel model was checked, and what it does not model.' },
  '/methodology': { title: 'Method', description: 'How AirLaneLog turns open ADS-B positions into flights, modelled fuel and CO2e: fuel model, constants, passenger and cargo loads, allocation.' },
  '/disclosures': { title: 'Disclosures', description: 'Every kind of value AirLaneLog fills in, how it is produced, how many flights it touches and its measured effect.' },
  '/sources': { title: 'Sources and credits', description: 'The open data and public references behind AirLaneLog, with what each is used for, its licence and the credit it asks for.' },
  '/impressum': { title: 'Impressum', description: 'Impressum von AirLaneLog nach § 5 DDG: Anbieter und Kontakt per E-Mail oder Kontaktformular.' },
  '/datenschutz': { title: 'Datenschutzerklärung', description: 'Datenschutzerklärung von AirLaneLog: keine Cookies, Statistik nur nach Einwilligung, Kontaktformular ohne Speicherung.' },
  '/contact': { title: 'Contact', description: 'Contact form of AirLaneLog: a message to the operator, sent as an email and not stored on the site.' },
  '/contact/sent': { title: 'Message sent', noindex: true },
  '/contact/error': { title: 'Message not sent', noindex: true },
  '/design': { title: 'Design system', noindex: true },
  '/design/route': { title: 'Design reference: route page', noindex: true },
  '/404': { title: 'Not found', noindex: true },
}

/** Pages that get no file of their own in a published build (local previews only). */
export const DEV_ONLY = ['/design', '/design/route']
