// Browser test of the statistics consent (public/consent.js). Needs playwright and a headless chromium: set PLAYWRIGHT_DIR (folder that
// contains node_modules/playwright) and CHROME_HEADLESS (path to chrome-headless-shell); without them the browser tests are skipped.
// It builds the site with a fake token, serves it with the CSP of public/_headers and counts requests to cloudflareinsights.com hosts.
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { createServer } from 'node:http'
import { createRequire } from 'node:module'
import { mkdtempSync, readFileSync, rmSync, existsSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { extname, join } from 'node:path'
import test from 'node:test'
import { SITE } from './helpers.mjs'

const pwDir = process.env.PLAYWRIGHT_DIR
const exe = process.env.CHROME_HEADLESS
const skip = !pwDir || !exe
const TOKEN = '0123456789abcdef0123456789abcdef'
const OPERATOR = { VITE_OPERATOR_NAME: 'Test Operator', VITE_OPERATOR_CARE_OF: 'c/o Test', VITE_OPERATOR_STREET: 'Teststrasse 1', VITE_OPERATOR_CITY: '10115 Berlin' }
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.json': 'application/json', '.woff2': 'font/woff2', '.png': 'image/png' }
const csp = readFileSync(join(SITE, 'public', '_headers'), 'utf8').match(/Content-Security-Policy: (.+)/)[1]

let out, server, browser, base
test.before(async () => {
  if (skip) return
  out = mkdtempSync(join(tmpdir(), 'consent-site-'))
  const built = spawnSync(join(SITE, 'node_modules', '.bin', 'vite'), ['build', '--mode', 'check', '--outDir', out, '--emptyOutDir'],
    { cwd: SITE, env: { ...process.env, ...OPERATOR, VITE_CF_BEACON_TOKEN: TOKEN }, encoding: 'utf8' })
  assert.equal(built.status, 0, built.stderr + built.stdout)
  server = createServer((req, res) => {
    // Resolves like Cloudflare Pages with public/_redirects: a file, else <path>.html, the shell app.html for route, type and airline
    // pages, else 404.html with status 404.
    const path = decodeURIComponent(new URL(req.url, 'http://x').pathname).replace(/(.)\/+$/, '$1')
    const isFile = (f) => f.startsWith(out) && existsSync(f) && !statSync(f).isDirectory()
    let file = [join(out, path), join(out, path === '/' ? 'index.html' : `${path}.html`)].find(isFile)
    if (!file && /^\/(route|type|airline)\//.test(path)) file = join(out, 'app.html')
    if (!file) { file = join(out, '404.html'); res.statusCode = 404 }
    res.setHeader('Content-Security-Policy', csp)
    res.setHeader('Content-Type', TYPES[extname(file)] ?? 'application/octet-stream')
    res.end(readFileSync(file))
  })
  await new Promise((r) => server.listen(0, '127.0.0.1', r))
  base = `http://127.0.0.1:${server.address().port}`
  const { chromium } = createRequire(pwDir + '/')('playwright')
  browser = await chromium.launch({ executablePath: exe, args: ['--no-sandbox', '--disable-gpu'], ignoreDefaultArgs: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] })
})
test.after(async () => {
  if (browser) await browser.close()
  if (server) server.close()
  if (out) rmSync(out, { recursive: true, force: true })
})

async function visit(path, init) {
  const ctx = await browser.newContext({ viewport: { width: 1000, height: 800 } })
  const hits = []
  await ctx.route(/cloudflareinsights\.com/, (route) => { hits.push(route.request().url()); route.fulfill({ status: 200, contentType: 'text/javascript', body: '' }) })
  if (init) await ctx.addInitScript(init)
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => { if (/Content Security Policy/i.test(m.text())) errors.push(m.text()) })
  await page.goto(base + path, { waitUntil: 'networkidle' })
  return { ctx, page, hits, errors }
}

test('nothing is requested before Accept; Accept loads the beacon at once and remembers the choice (localStorage, no cookie)', { skip }, async () => {
  const { ctx, page, hits, errors } = await visit('/')
  assert.equal(await page.locator('#consent').count(), 1)
  assert.deepEqual(hits, [])
  await page.locator('#consent [data-consent=accept]').click()
  await page.waitForTimeout(300)
  assert.equal(hits.length, 1)
  assert.match(hits[0], /^https:\/\/static\.cloudflareinsights\.com\/beacon\.min\.js/)
  assert.equal(await page.locator('script[data-cf-beacon]').getAttribute('data-cf-beacon'), JSON.stringify({ token: TOKEN }))
  assert.equal(await page.locator('#consent').count(), 0)
  assert.deepEqual(errors, [])
  assert.equal(JSON.parse(await page.evaluate(() => localStorage.getItem('airlanelog-consent'))).analytics, true)
  assert.deepEqual(await ctx.cookies(), [])
  await page.goto(base + '/impressum', { waitUntil: 'networkidle' })
  await page.waitForTimeout(300)
  assert.equal(hits.length, 2)
  await ctx.close()
})

test('Decline: nothing is ever requested, also on later pages', { skip }, async () => {
  const { ctx, page, hits } = await visit('/')
  await page.locator('#consent [data-consent=decline]').click()
  await page.goto(base + '/datenschutz', { waitUntil: 'networkidle' })
  await page.waitForTimeout(300)
  assert.equal(await page.locator('#consent').count(), 0)
  assert.deepEqual(hits, [])
  await ctx.close()
})

test('closing without a choice declines this visit and asks again next time', { skip }, async () => {
  const { ctx, page, hits } = await visit('/datenschutz')
  await page.locator('#consent .consent-close').click()
  assert.equal(await page.evaluate(() => localStorage.getItem('airlanelog-consent')), null)
  await page.reload({ waitUntil: 'networkidle' })
  assert.equal(await page.locator('#consent').count(), 1)
  await page.locator('#consent').focus()
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('#consent').count(), 0)
  assert.deepEqual(hits, [])
  await ctx.close()
})

test('the legal pages stay readable with the banner open and nothing is covered at the end of the page', { skip }, async () => {
  for (const path of ['/impressum', '/datenschutz']) {
    const { ctx, page } = await visit(path)
    assert.ok(await page.locator('h1').first().isVisible(), path)
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
    const covered = await page.evaluate(() => document.querySelector('footer').getBoundingClientRect().bottom > document.querySelector('#consent').getBoundingClientRect().top + 1)
    assert.equal(covered, false, path)
    await ctx.close()
  }
})

test('Do Not Track and Global Privacy Control count as decline: no banner, no request', { skip }, async () => {
  for (const init of ["Object.defineProperty(navigator, 'doNotTrack', { value: '1' })", "Object.defineProperty(navigator, 'globalPrivacyControl', { value: true })",
    "localStorage.setItem('airlanelog-consent', JSON.stringify({ v: 1, analytics: true })); Object.defineProperty(navigator, 'globalPrivacyControl', { value: true })"]) {
    const { ctx, page, hits } = await visit('/', init)
    assert.equal(await page.locator('#consent').count(), 0, init)
    assert.deepEqual(hits, [], init)
    await ctx.close()
  }
})

test('text in the page language (English app, German legal pages, English version by link); the settings link reopens the choice; a new version asks again', { skip }, async () => {
  const { ctx, page, hits } = await visit('/', "if (!localStorage.getItem('airlanelog-consent')) localStorage.setItem('airlanelog-consent', JSON.stringify({ v: 1, analytics: false }))")
  assert.equal(await page.locator('#consent').count(), 0)
  const link = page.locator('footer [data-consent-open]')
  assert.match(await link.innerText(), /Statistics settings/)
  assert.match(await link.innerText(), /Statistik-Einstellungen/)
  await link.click()
  let text = await page.locator('#consent').innerText()
  assert.match(text, /Accept[\s\S]*Decline/)
  assert.match(text, /anonymous page visits, referrer, device and browser type, country and page load performance/)
  assert.match(text, /No cookies/)
  assert.match(await page.locator('#consent .consent-state').innerText(), /not allowed.*Decline reloads the page/)
  assert.equal(await page.evaluate(() => document.activeElement.id), 'consent')
  assert.equal(await page.locator('#consent a').getAttribute('href'), '/datenschutz#english')
  // the app navigates without a reload: the open panel follows the page language
  await page.evaluate(() => { history.pushState({}, '', '/datenschutz'); window.dispatchEvent(new PopStateEvent('popstate')) })
  text = await page.locator('#consent').innerText()
  assert.match(text, /Akzeptieren[\s\S]*Ablehnen/)
  assert.match(text, /anonyme Seitenaufrufe, Referrer, Geräte- und Browsertyp, Land und Ladeleistung/)
  assert.match(text, /Keine|keine Cookies/i)
  assert.equal(await page.locator('#consent a').getAttribute('href'), '/datenschutz')
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('#consent').count(), 0)
  assert.equal(await page.locator('article [data-consent-open], main [data-consent-open]').count(), 2, 'the settings button is in the German and in the English text')
  assert.deepEqual(hits, [])
  await ctx.close()
  const v2 = await visit('/', "localStorage.setItem('airlanelog-consent', JSON.stringify({ v: 0, analytics: true }))")
  assert.equal(await v2.page.locator('#consent').count(), 1)
  assert.deepEqual(v2.hits, [])
  await v2.ctx.close()
})

test('withdrawing while the beacon runs reloads the page: the app navigates without page loads, so the beacon would keep counting', { skip }, async () => {
  const { ctx, page, hits } = await visit('/')
  await page.locator('#consent [data-consent=accept]').click()
  await page.waitForTimeout(300)
  assert.equal(hits.length, 1)
  await page.locator('footer a[href="/datenschutz"]').click() // in-app navigation, same document
  await page.locator('footer [data-consent-open]').click()
  await Promise.all([page.waitForEvent('load'), page.locator('#consent [data-consent=decline]').click()])
  await page.waitForLoadState('networkidle')
  assert.equal(await page.locator('script[data-cf-beacon]').count(), 0)
  assert.equal(new URL(page.url()).pathname, '/datenschutz')
  await page.locator('footer a[href="/impressum"]').click()
  await page.waitForTimeout(300)
  assert.equal(hits.length, 1)
  // declining when nothing runs does not reload
  await page.locator('footer [data-consent-open]').click()
  await page.evaluate(() => { window.__same = true })
  await page.locator('#consent [data-consent=decline]').click()
  await page.waitForTimeout(300)
  assert.equal(await page.evaluate(() => window.__same), true)
  await ctx.close()
})

test('Accept and Decline are identical in size and styling', { skip }, async () => {
  const { ctx, page } = await visit('/')
  const style = (sel) => page.locator(sel).evaluate((e) => { const c = getComputedStyle(e), r = e.getBoundingClientRect()
    return [c.backgroundColor, c.color, c.borderTopWidth, c.borderTopColor, c.fontWeight, c.fontSize, Math.round(r.width), Math.round(r.height)].join('|') })
  assert.equal(await style('[data-consent=accept]'), await style('[data-consent=decline]'))
  await ctx.close()
})

test('static: consent.js has both languages and names only the pinned beacon URL; the CSP names the analytics hosts once each; index.html never carries the beacon', () => {
  const code = readFileSync(join(SITE, 'public', 'consent.js'), 'utf8')
  for (const word of ['Akzeptieren', 'Ablehnen', 'Accept', 'Decline', 'Datenschutzerklärung', 'Privacy notice', 'Decline reloads the page', 'lädt „Ablehnen“ die Seite neu', 'Do Not Track|doNotTrack'.split('|')[1]]) assert.ok(code.includes(word), word)
  assert.deepEqual(code.match(/https?:\/\/[^'"\s)]*/g), ['https://static.cloudflareinsights.com/beacon.min.js'])
  assert.doesNotMatch(code, /document\.cookie|sessionStorage|fetch\(|XMLHttpRequest|innerHTML|eval\(/)
  assert.match(csp, /script-src 'self' https:\/\/challenges\.cloudflare\.com https:\/\/static\.cloudflareinsights\.com;/)
  assert.match(csp, /connect-src 'self' https:\/\/challenges\.cloudflare\.com https:\/\/cloudflareinsights\.com;/)
  assert.doesNotMatch(readFileSync(join(SITE, 'index.html'), 'utf8'), /cloudflareinsights|consent\.js/)
})

test('the test server serves the per-page files like the host: the banner runs on them, on the shell and on 404.html', { skip }, async () => {
  const head = async (path) => { const r = await fetch(base + path); return [r.status, (await r.text()).match(/<title>([^<]*)/)[1]] }
  assert.deepEqual(await head('/impressum'), [200, 'Impressum · AirLaneLog'])
  assert.deepEqual(await head('/no-such-page'), [404, 'Not found · AirLaneLog'])
  assert.deepEqual(await head('/route/EDDF-EGLL'), [200, 'AirLaneLog'])
  for (const path of ['/impressum', '/no-such-page']) {
    const { ctx, page } = await visit(path)
    assert.equal(await page.locator('#consent').count(), 1, path)
    await ctx.close()
  }
})
