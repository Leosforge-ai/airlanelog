import assert from 'node:assert/strict'
import { test } from 'node:test'
import { join } from 'node:path'
import { existsSync } from 'node:fs'
import { REPO, SITE, text, walk } from './helpers.mjs'

const sources = () => walk(join(SITE, 'src'), (p) => /\.(ts|tsx|css)$/.test(p)).map((p) => [p, text(p)])

test('the only thing the site stores in the browser is the theme choice, in localStorage, never a cookie; nothing is sent but reads of its own files', () => {
  const banned = /sessionStorage|document\.cookie|indexedDB|navigator\.sendBeacon|XMLHttpRequest|WebSocket|EventSource|serviceWorker|\.postMessage\(|new Image\(|importScripts/
  for (const [path, source] of sources()) assert.doesNotMatch(source, banned, path)
  // localStorage appears in the theme code and, in words, in the privacy notice, and nowhere else
  const users = sources().filter(([, source]) => /localStorage/.test(source)).map(([path]) => path.slice(SITE.length + 1)).sort()
  assert.deepEqual(users, [join('src', 'lib', 'theme.ts'), join('src', 'pages', 'Datenschutz.tsx')])
  assert.doesNotMatch(text(join(SITE, 'public', 'theme-init.js')), /document\.cookie|sessionStorage|fetch|XMLHttpRequest/)
})

test('no source file loads anything from another origin: fetches go to the data base, links to other sites are plain <a> tags', () => {
  for (const [path, source] of sources()) {
    for (const m of source.matchAll(/fetch\(([^)]*)\)/g)) assert.match(m[1], /DATA_BASE|`\$\{DATA_BASE\}/, `${path}: ${m[0]}`)
    assert.doesNotMatch(source, /@import\s+(?:url\()?['"]?https?:|url\(\s*['"]?https?:|<script[^>]*src=|<link[^>]*href=['"]?https?:|<iframe|<img[^>]*src=['"]https?:|from ['"]https?:/, path)
  }
  const html = text(join(SITE, 'index.html'))
  // The share image of og:image and twitter:image has to be an absolute URL; it is this site's own, a file in public/, and a meta tag loads nothing.
  const images = [...html.matchAll(/<meta (?:property|name)="(?:og|twitter):image" content="(https:\/\/airlanelog\.leosforge\.xyz\/([a-z0-9.-]+))"/g)]
  assert.equal(images.length, 2, 'og:image and twitter:image')
  for (const m of images) assert.ok(existsSync(join(SITE, 'public', m[2])), `${m[2]} is a self-hosted file`)
  // canonical and og:url name the site's own address (a link and a meta tag load nothing)
  assert.match(html, /<link rel="canonical" href="https:\/\/airlanelog\.leosforge\.xyz\/" \/>/)
  assert.doesNotMatch(html.replace(/<meta (?:property|name)="(?:og|twitter):image" content="[^"]*" \/>/g, '').replace(/"https:\/\/airlanelog\.leosforge\.xyz\/"/g, ''), /https?:\/\/(?!www\.w3\.org)/)
})

const HOSTS = ['challenges.cloudflare.com', 'static.cloudflareinsights.com', 'cloudflareinsights.com']

test('the privacy notice names every third-party host, and the CSP lets the page load from its own origin plus exactly those', () => {
  const notice = text(join(SITE, 'src', 'pages', 'Datenschutz.tsx'))
  assert.match(notice, /export const thirdPartyHosts: string\[\] = \['challenges\.cloudflare\.com', 'static\.cloudflareinsights\.com', 'cloudflareinsights\.com'\]/)
  for (const host of HOSTS) assert.ok((notice.match(new RegExp(`<code>${host.replace(/\./g, '\\.')}</code>`, 'g')) ?? []).length >= 2, `${host} is named in German and English`)
  const csp = Object.fromEntries(text(join(SITE, 'public', '_headers')).match(/Content-Security-Policy: (.+)/)[1].split(';').map((d) => d.trim().split(/\s+/)).map(([name, ...values]) => [name, values]))
  assert.deepEqual(csp['default-src'], ["'self'"])
  assert.deepEqual(csp['script-src'], ["'self'", 'https://challenges.cloudflare.com', 'https://static.cloudflareinsights.com'])
  assert.deepEqual(csp['connect-src'], ["'self'", 'https://challenges.cloudflare.com', 'https://cloudflareinsights.com'])
  assert.deepEqual(csp['frame-src'], ['https://challenges.cloudflare.com'])
  assert.deepEqual(csp['form-action'], ["'self'"])
  assert.deepEqual(csp['frame-ancestors'], ["'none'"])
  for (const [name, values] of Object.entries(csp)) for (const v of values) assert.ok(!/unsafe-eval|^\*$|^http:/.test(v) && (!v.startsWith('https:') || ['script-src', 'connect-src', 'frame-src'].includes(name)), `${name} ${v}`)
  assert.doesNotMatch(csp['style-src'].join(' ') + csp['img-src'].join(' ') + csp['default-src'].join(' '), /https?:\/\//)
})

test('the only source that loads anything from another origin is the Turnstile loader of the contact page', () => {
  const holders = sources().filter(([, source]) => /https:\/\/(?:challenges|static)\.cloudflare/.test(source)).map(([path]) => path.slice(SITE.length + 1)).sort()
  assert.deepEqual(holders, [join('src', 'pages', 'Contact.tsx')])
  const contact = text(join(SITE, 'src', 'pages', 'Contact.tsx'))
  assert.match(contact, /TURNSTILE_SCRIPT = 'https:\/\/challenges\.cloudflare\.com\/turnstile\/v0\/api\.js\?render=explicit'/)
  assert.match(contact, /if \(!SITE_KEY \|\| !box\.current\) return/, 'no key, no request')
  // nothing else in the program reaches the Cloudflare analytics host: the beacon is added by public/consent.js after Accept, never by the page or the app
  assert.ok(!sources().some(([, source]) => /cloudflareinsights/.test(source.replace(/<code>[^<]*<\/code>/g, '')) && !/thirdPartyHosts/.test(source)))
})

test('search engines may list the site: no noindex in the page, crawling allowed, the sitemap named, a canonical address set per page, answers of the form kept out', () => {
  assert.doesNotMatch(text(join(SITE, 'index.html')), /noindex/)
  const robots = text(join(SITE, 'public', 'robots.txt'))
  assert.match(robots, /^Allow: \/$/m)
  assert.doesNotMatch(robots, /^Disallow:\s*\/\s*$/m)
  assert.match(robots, /Sitemap: https:\/\/airlanelog\.leosforge\.xyz\/sitemap\.xml/)
  // the build writes sitemap.xml (seo-build.ts; tests/seo.test.mjs checks its content)
  assert.equal(existsSync(join(SITE, 'public', 'sitemap.xml')), false, 'no hand-kept sitemap that could go stale')
  const seo = text(join(SITE, 'src', 'seo.ts'))
  for (const path of ['/contact/sent', '/contact/error', '/404']) assert.match(seo, new RegExp(`'${path.replace(/\//g, '\\/')}': \\{[^}]*noindex: true`), path)
  const app = text(join(SITE, 'src', 'App.tsx'))
  assert.match(app, /rel = 'canonical'/)
  assert.match(app, /PAGE_META\[match\.name\]\.noindex/)
})

test('the retention periods of the privacy notice are those of the code', () => {
  const code = text(join(REPO, 'src', 'airlanelog', 'retention.py'))
  const num = (name) => Number(new RegExp(`${name}\\s*=\\s*(\\d+)`).exec(code)[1])
  const bronze = num('BRONZE_DEFAULT_DAYS')
  const silver = num('SILVER_POSITION_DEFAULT_DAYS')
  const limits = [...code.matchAll(/(\d+)/g)]
  assert.ok(limits.length)
  const notice = text(join(SITE, 'src', 'pages', 'Datenschutz.tsx'))
  assert.match(notice, new RegExp(`spätestens nach ${bronze} Tagen`))
  assert.match(notice, new RegExp(`Positionen werden ${silver} Tage gespeichert`))
  assert.match(notice, /höchstens 30 Tage/)
  assert.match(notice, /ersetzt hat, werden gelöscht, sobald der neue Lauf veröffentlicht ist/)
  assert.match(notice, /replaced are deleted as soon as the new run is published/)
  assert.match(notice, /gescheiterten oder abgebrochenen Laufs, sobald ein späterer Lauf desselben Tages veröffentlicht ist/)
  assert.match(notice, /failed or abandoned run once a later run of the same day is published/)
  assert.match(notice, /nie länger als 90 Tage/)
  // the stored theme setting is named in both languages: where, what, and that it never leaves the device
  assert.match(notice, /<code>localStorage<\/code>,\s*Schlüssel <code>airlanelog-theme<\/code>, Wert <code>light<\/code> oder <code>dark<\/code>/)
  assert.match(notice, /wird nie an einen Server gesendet/)
  assert.match(notice, /<code>localStorage<\/code>, key <code>airlanelog-theme<\/code>, value <code>light<\/code> or <code>dark<\/code>/)
  assert.match(notice, /is never sent to a server/)
  assert.match(notice, /§ 25 Abs\. 2 Nr\. 2 TDDDG/)
  assert.match(notice, new RegExp(`after ${bronze} days at the latest`))
  assert.match(notice, new RegExp(`kept ${silver} days`))
  assert.match(code, /BRONZE_DAYS\s*=\s*30/)
  assert.match(code, /SILVER_POSITION_DAYS\s*=\s*90/)
})

test('the Impressum takes the operator from the build environment and shows the contact address of the SeaLaneLog site', () => {
  const operator = text(join(SITE, 'src', 'operator.tsx'))
  for (const key of ['NAME', 'CARE_OF', 'STREET', 'CITY']) assert.match(operator, new RegExp(`VITE_OPERATOR_${key}`))
  assert.match(operator, /contact@leosforge\.xyz/)
  const impressum = text(join(SITE, 'src', 'pages', 'Impressum.tsx'))
  assert.match(impressum, /§ 5 DDG/)
  assert.match(impressum, /operator\.name/)
  assert.doesNotMatch(impressum + operator, /OpenSky/i)
})

test('the pages never claim to be open source or mention OpenSky, and say what the licence is', () => {
  const pages = walk(join(SITE, 'src'), (p) => p.endsWith('.tsx')).map(text).join('\n')
  assert.doesNotMatch(pages, /OpenSky/i)
  // "not open source" and "kein Open Source" are the statements wanted; "open sources" means the data sources
  assert.doesNotMatch(pages, /(?<!not )(?<!kein )open[- ]source(?!s)/i)
  assert.match(pages, /PolyForm Noncommercial/)
})

test('no banned wording appears on the site', () => {
  const pages = walk(join(SITE, 'src'), (p) => /\.tsx?$/.test(p)).map(text).join('\n')
  for (const phrase of [/carbon[- ]neutral/i, /climate[- ]neutral/i, /green flight/i, /ISO 14083 certified/i]) assert.doesNotMatch(pages, phrase)
})

test('the referrer policy lets the browser send the Origin of a form post (no-referrer makes it "null" and the contact function refuses every message), and still sends nothing to other sites', () => {
  const policy = text(join(SITE, 'public', '_headers')).match(/Referrer-Policy: (.+)/)[1].trim()
  assert.equal(policy, 'same-origin')
  assert.match(text(join(SITE, 'public', '_worker.js')), /request\.headers\.get\('origin'\) !== new URL\(request\.url\)\.origin/)
})

test('Turnstile is drawn in the theme the page shows, also when the header switch overrides the device, and drawn again when the switch changes', () => {
  const contact = text(join(SITE, 'src', 'pages', 'Contact.tsx'))
  assert.doesNotMatch(contact, /theme: 'auto'/)
  assert.match(contact, /contains\('theme-dark'\) \? 'dark' : c\.contains\('theme-light'\) \? 'light' : 'auto'/)
  assert.match(contact, /new MutationObserver\(draw\)/)
  assert.match(contact, /attributeFilter: \['class'\]/)
})

test('for the contact form, Turnstile and Web Analytics the privacy notice names provider and location, transfer basis, retention and legal basis, in German and English', () => {
  const notice = text(join(SITE, 'src', 'pages', 'Datenschutz.tsx'))
  const para = (start) => { const at = notice.indexOf(start); assert.ok(at > 0, start); return notice.slice(at, notice.indexOf('</p>', at)) }
  const de = { analytics: para('<strong>Cloudflare Web Analytics, nur mit Ihrer Einwilligung.</strong>'), form: para('<strong>Kontaktformular.</strong>'), turnstile: para('<strong>Spam-Schutz (Cloudflare Turnstile).</strong>') }
  const en = { analytics: para('<strong>Cloudflare Web Analytics, only with your consent.</strong>'), form: para('<strong>Contact form.</strong>'), turnstile: para('<strong>Spam protection (Cloudflare Turnstile).</strong>') }
  for (const [name, p] of Object.entries(de)) {
    assert.match(p, /Cloudflare, Inc\.(?: \(USA\)|, USA\))/, `de ${name}: provider and location`)
    assert.match(p, /Abschnitt 3/, `de ${name}: transfer basis`)
    assert.match(p, /Aufbewahrungsfristen|31 Tage lang|spätestens drei Monate/, `de ${name}: retention`)
    assert.match(p, /Art\. 6 Abs\. 1 lit\. [abf] (bzw\. lit\. f )?DSGVO/, `de ${name}: legal basis`)
  }
  for (const [name, p] of Object.entries(en)) {
    assert.match(p, /Cloudflare, Inc\.(?: \(USA\)|, USA\))/, `en ${name}: provider and location`)
    assert.match(p, /section 3/, `en ${name}: transfer basis`)
    assert.match(p, /retention periods|31 days|three months after/, `en ${name}: retention`)
    assert.match(p, /Art\. 6\(1\)\((a|b|f)\)/, `en ${name}: legal basis`)
  }
})
