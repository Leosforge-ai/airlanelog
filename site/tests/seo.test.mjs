import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { SITE } from './helpers.mjs'
import { pageHtml, writeSeoPages, structuredData, dataPaths } from '../seo-build.ts'
import { PAGE_META } from '../src/seo.ts'
import { STATIC_ROUTES } from '../src/lib/router.ts'

const ORIGIN = 'https://airlanelog.leosforge.xyz'
const shell = readFileSync(join(SITE, 'index.html'), 'utf8')
const tag = (html, key) => html.match(new RegExp(`<meta (?:property|name)="${key}" content="([^"]*)"`))?.[1]
const canonical = (html) => html.match(/<link rel="canonical" href="([^"]*)"/)?.[1]

test('every static route has a title, and every indexable page a unique description', () => {
  for (const route of STATIC_ROUTES) assert.ok(PAGE_META[route]?.title, route)
  const descriptions = Object.values(PAGE_META).filter((m) => !m.noindex).map((m) => m.description)
  assert.ok(descriptions.every((d) => d && d.length >= 50 && d.length <= 200), 'descriptions of 50 to 200 characters')
  assert.equal(new Set(descriptions).size, descriptions.length)
})

test('a page file carries its own title, description, canonical and link preview', () => {
  const html = pageHtml(shell, '/types', PAGE_META['/types'])
  assert.match(html, /<title>Aircraft types · AirLaneLog<\/title>/)
  assert.equal(tag(html, 'description'), PAGE_META['/types'].description)
  assert.equal(tag(html, 'og:description'), PAGE_META['/types'].description)
  assert.equal(tag(html, 'og:title'), 'Aircraft types · AirLaneLog')
  assert.equal(tag(html, 'og:url'), `${ORIGIN}/types`)
  assert.equal(canonical(html), `${ORIGIN}/types`)
  assert.doesNotMatch(html, /noindex|ld\+json|<!--structured-data-->/)
})

test('noindex pages and the shell name no canonical and no og:url', () => {
  for (const html of [pageHtml(shell, '/contact/sent', PAGE_META['/contact/sent']), pageHtml(shell, '/404', PAGE_META['/404'])]) {
    assert.match(html, /<meta name="robots" content="noindex" \/>/)
    assert.equal(canonical(html), undefined)
    assert.equal(tag(html, 'og:url'), undefined)
  }
  const app = pageHtml(shell, null, { title: 'AirLaneLog' })
  assert.equal(canonical(app), undefined)
  assert.doesNotMatch(app, /noindex|ld\+json/)
})

test('the structured data: WebSite, Dataset with coverage from the data and no licence, Leosforge; no personal data', () => {
  const dir = mkdtempSync(join(tmpdir(), 'seo-data-'))
  try {
    writeFileSync(join(dir, 'index.json'), JSON.stringify({ days: [{ day: '2026-12-20' }, { day: '2026-12-18' }] }))
    writeFileSync(join(dir, 'meta.json'), JSON.stringify({ regions: [{ region: 'europe', label: 'Europe' }, { region: 'intercontinental', label: 'Intercontinental' }] }))
    const block = structuredData(dir)
    const data = JSON.parse(block.match(/<script type="application\/ld\+json">(.*)<\/script>/s)[1])
    assert.deepEqual(data['@graph'].map((n) => n['@type']), ['WebSite', 'Dataset', 'Organization'])
    const dataset = data['@graph'][1]
    // the owner has not chosen a licence for the published figures: none is claimed
    assert.equal('license' in dataset, false)
    assert.doesNotMatch(block, /licen[cs]e|odbl|creativecommons/i)
    // no version or constant that would go stale on an upgrade
    assert.doesNotMatch(dataset.measurementTechnique, /\d\.\d/)
    assert.equal(dataset.temporalCoverage, '2026-12-18/2026-12-20')
    assert.deepEqual(dataset.spatialCoverage, [{ '@type': 'Place', name: 'Europe' }])
    assert.ok(dataset.description.length >= 50 && dataset.description.length <= 5000)
    assert.doesNotMatch(block, /"(address|email|telephone|founder|author|employee|contactPoint)"|"Person"|operator/i)
    assert.doesNotMatch(block, /<\/script>.*<\/script>/s)
    // without data files the block still has a valid Dataset, only without coverage
    const bare = JSON.parse(structuredData(join(dir, 'none')).match(/>(.*)</s)[1])['@graph'][1]
    assert.equal(bare.temporalCoverage, undefined)
  } finally {
    rmSync(dir, { recursive: true, force: true })
  }
})

test('the build step writes the page files, the shell, 404.html and a sitemap with the data pages', () => {
  const out = mkdtempSync(join(tmpdir(), 'seo-out-'))
  try {
    writeFileSync(join(out, 'index.html'), shell)
    for (const [dir, files] of [['routes', ['EDDF-EGLL', 'bad key']], ['types', ['A320', 'index']], ['operators', ['DLH', 'index']]]) {
      mkdirSync(join(out, 'data', dir), { recursive: true })
      for (const f of files) writeFileSync(join(out, 'data', dir, `${f}.json`), '{}')
    }
    assert.deepEqual(dataPaths(join(out, 'data')), ['/route/EDDF-EGLL', '/type/A320', '/airline/DLH'])
    writeSeoPages(out)
    const read = (f) => readFileSync(join(out, f), 'utf8')
    assert.equal(canonical(read('index.html')), `${ORIGIN}/`)
    assert.match(read('index.html'), /<script type="application\/ld\+json">/)
    assert.equal(canonical(read('methodology.html')), `${ORIGIN}/methodology`)
    assert.match(read('contact/error.html'), /noindex/)
    assert.match(read('404.html'), /noindex/)
    assert.doesNotMatch(read('app.html'), /rel="canonical"/)
    const locs = [...read('sitemap.xml').matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].slice(ORIGIN.length))
    assert.deepEqual(locs, ['/', '/types', '/airlines', '/coverage', '/methodology', '/disclosures', '/sources', '/impressum', '/datenschutz', '/contact', '/route/EDDF-EGLL', '/type/A320', '/airline/DLH'])
    assert.throws(() => writeSeoPages(join(out, 'missing')))
  } finally {
    rmSync(out, { recursive: true, force: true })
  }
})

test('a route, type or airline without a data file is reported as missing (the page then shows not found with noindex)', async () => {
  const { loadRoute, DataError } = await import('../src/lib/data.ts')
  const saved = globalThis.fetch
  globalThis.fetch = async () => new Response('Not found', { status: 404 })
  try {
    await assert.rejects(loadRoute('NOPE-NOPE'), (e) => e instanceof DataError && e.status === 404)
  } finally {
    globalThis.fetch = saved
  }
  const context = readFileSync(join(SITE, 'src', 'DataContext.tsx'), 'utf8')
  assert.match(context, /missing: e instanceof DataError && e\.status === 404/)
  assert.match(context, /resource\.missing \? <NotPublished \/>/)
  assert.match(context, /robots\.content = 'noindex'/)
})
