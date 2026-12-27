/** Build step for search engines and link previews (used by vite.config.ts, plugin seo-pages; tested in tests/seo.test.mjs).
 * The host serves files, not routes: each static page gets its own HTML file with its title, description, canonical and
 * Open Graph tags; route, type and airline pages share app.html (rewritten to in public/_redirects); 404.html makes the
 * host answer every other path with 404. sitemap.xml lists the static pages and every route, type and airline that has a data file. */
import { existsSync, readdirSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { PAGE_META, DEV_ONLY, type PageMeta } from './src/seo.ts'
import { PRODUCT_NAME, SITE_ORIGIN } from './src/brand.ts'

const escape = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

function swap(html: string, pattern: RegExp, replacement: string, what: string): string {
  if (!pattern.test(html)) throw new Error(`seo-pages: ${what} not found in index.html`)
  return html.replace(pattern, replacement)
}

/** The built index.html with the head of one page. `path` null is the shell for route, type and airline pages: no canonical and no og:url
 * (the script names them), no structured data. */
export function pageHtml(shell: string, path: string | null, meta: PageMeta, structuredData = ''): string {
  const title = path === null ? PRODUCT_NAME : `${meta.title} · ${PRODUCT_NAME}`
  let html = swap(shell, /<title>[^<]*<\/title>/, `<title>${escape(title)}</title>`, 'title')
  for (const key of ['og:title', 'twitter:title']) html = swap(html, new RegExp(`(<meta (?:property|name)="${key}" content=")[^"]*(")`), `$1${escape(title)}$2`, key)
  if (meta.description) {
    for (const key of ['description', 'og:description', 'twitter:description']) {
      html = swap(html, new RegExp(`(<meta (?:property|name)="${key}" content=")[^"]*(")`), `$1${escape(meta.description)}$2`, key)
    }
  }
  const url = path === null ? null : `${SITE_ORIGIN}${path}`
  if (url && !meta.noindex) {
    html = swap(html, /(<link rel="canonical" href=")[^"]*(")/, `$1${url}$2`, 'canonical')
    html = swap(html, /(<meta property="og:url" content=")[^"]*(")/, `$1${url}$2`, 'og:url')
  } else {
    html = swap(html, /\s*<link rel="canonical" href="[^"]*" \/>/, '', 'canonical')
    html = swap(html, /\s*<meta property="og:url" content="[^"]*" \/>/, '', 'og:url')
  }
  if (meta.noindex) html = html.replace('<meta name="viewport"', '<meta name="robots" content="noindex" />\n    <meta name="viewport"')
  return swap(html, /\s*<!--structured-data-->/, structuredData ? `\n    ${structuredData}` : '', 'structured-data marker')
}

const readJson = (file: string) => (existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : null)

/** JSON-LD for the start page: WebSite, the Dataset of published figures (no licence named), and Leosforge as publisher. No person, address or email.
 * Browsers never run an ld+json block, so script-src 'self' holds. */
export function structuredData(dataDir: string): string {
  const index = readJson(join(dataDir, 'index.json')) as { days?: { day: string }[] } | null
  const meta = readJson(join(dataDir, 'meta.json')) as { regions?: { label: string; region: string }[] } | null
  const days = (index?.days ?? []).map((d) => d.day).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d)).sort()
  const places = (meta?.regions ?? []).filter((r) => r.region !== 'intercontinental').map((r) => ({ '@type': 'Place', name: r.label }))
  const org = 'https://www.leosforge.xyz/#organization'
  const dataset: Record<string, unknown> = {
    '@type': 'Dataset',
    '@id': `${SITE_ORIGIN}/#dataset`,
    name: `${PRODUCT_NAME}: modelled fuel and CO2e of airline flights by route, aircraft type and airline`,
    description: `Daily estimates of fuel burn and CO2e (combustion and life-cycle) for commercial flights, rebuilt from openly broadcast ADS-B positions (adsb.lol) and modelled with an open aircraft performance model. Figures are aggregated by route, aircraft type and airline; small groups are suppressed, and every filled-in value (airports, loads, fuel model) is declared next to the figure. Estimates from a model, not measurements and not a certified report.`,
    url: `${SITE_ORIGIN}/`,
    // No `license`: the owner has not chosen a licence for the published figures (the footer names the adsb.lol terms).
    isAccessibleForFree: true,
    creator: { '@id': org },
    publisher: { '@id': org },
    keywords: ['aviation emissions', 'CO2e', 'flight fuel', 'ADS-B', 'airlines', 'aircraft types', 'routes'],
    // Versions and constants stay on the method page (they change with an upgrade); here only the technique.
    measurementTechnique: 'Flights rebuilt from ADS-B positions; fuel flow from an aircraft performance model; CO2e from fuel with published emission factors',
    isBasedOn: ['https://github.com/adsblol/globe_history_2026', 'https://ourairports.com/data/', 'https://openflights.org/data.php'],
    distribution: [{ '@type': 'DataDownload', encodingFormat: 'application/json', contentUrl: `${SITE_ORIGIN}/data/index.json` }],
  }
  if (days.length) dataset.temporalCoverage = `${days[0]}/${days[days.length - 1]}`
  if (places.length) dataset.spatialCoverage = places
  const data = {
    '@context': 'https://schema.org',
    '@graph': [
      { '@type': 'WebSite', '@id': `${SITE_ORIGIN}/#website`, name: PRODUCT_NAME, url: `${SITE_ORIGIN}/`, inLanguage: 'en', publisher: { '@id': org } },
      dataset,
      { '@type': 'Organization', '@id': org, name: 'Leosforge', url: 'https://www.leosforge.xyz/' },
    ],
  }
  return `<script type="application/ld+json">${JSON.stringify(data).replace(/</g, '\\u003c')}</script>`
}

/** Paths with a data file: /route/KEY, /type/CODE, /airline/CODE (same patterns as src/lib/router.ts). */
export function dataPaths(dataDir: string): string[] {
  const stems = (dir: string, pattern: RegExp) => (existsSync(join(dataDir, dir))
    ? readdirSync(join(dataDir, dir)).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5)).filter((s) => pattern.test(s)).sort()
    : [])
  return [
    ...stems('routes', /^[A-Z0-9]{3,5}-[A-Z0-9]{3,5}$/).map((k) => `/route/${k}`),
    ...stems('types', /^[A-Z0-9]{2,5}$/).map((c) => `/type/${c}`),
    ...stems('operators', /^[A-Z0-9]{2,4}$/).map((c) => `/airline/${c}`),
  ]
}

export const staticPaths = () => Object.keys(PAGE_META).filter((p) => p !== '/404' && !DEV_ONLY.includes(p))

export function sitemap(paths: string[]): string {
  return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    + paths.map((p) => `  <url><loc>${SITE_ORIGIN}${p}</loc></url>\n`).join('') + '</urlset>\n'
}

/** Writes the page files, app.html, 404.html and sitemap.xml into a built `out` directory. */
export function writeSeoPages(out: string) {
  const shell = readFileSync(join(out, 'index.html'), 'utf8')
  const write = (file: string, body: string) => { mkdirSync(dirname(join(out, file)), { recursive: true }); writeFileSync(join(out, file), body) }
  const indexable: string[] = []
  for (const path of staticPaths()) {
    const meta = PAGE_META[path]
    write(path === '/' ? 'index.html' : `${path.slice(1)}.html`, pageHtml(shell, path, meta, path === '/' ? structuredData(join(out, 'data')) : ''))
    if (!meta.noindex) indexable.push(path)
  }
  write('app.html', pageHtml(shell, null, { title: PRODUCT_NAME }))
  write('404.html', pageHtml(shell, '/404', PAGE_META['/404']))
  write('sitemap.xml', sitemap([...indexable, ...dataPaths(join(out, 'data'))]))
}
