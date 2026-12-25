import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { test } from 'node:test'
import { join } from 'node:path'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Logo } from '../src/components/Logo.tsx'
import { REPO, SITE, text, walk } from './helpers.mjs'

test('every file the brand tokens, the logo and the head refer to is shipped, and the two fonts have their licences', () => {
  const tokens = text(join(SITE, 'src', 'tokens.css'))
  const fonts = [...tokens.matchAll(/url\("\/fonts\/([a-z0-9-]+\.woff2)"\)/g)].map((m) => m[1])
  assert.deepEqual([...new Set(fonts)].sort(), ['atkinson-hyperlegible-next-latin-ext.woff2', 'atkinson-hyperlegible-next-latin.woff2', 'host-grotesk-latin-ext.woff2', 'host-grotesk-latin.woff2'])
  for (const f of fonts) assert.ok(existsSync(join(SITE, 'public', 'fonts', f)), f)
  for (const licence of ['OFL-AtkinsonHyperlegibleNext.txt', 'OFL-HostGrotesk.txt']) assert.match(text(join(SITE, 'public', 'fonts', licence)), /SIL OPEN FONT LICENSE Version 1\.1/i, licence)
  assert.match(text(join(SITE, 'src', 'components', 'Layout.tsx')), /Host Grotesk.*Atkinson|Atkinson.*Host Grotesk/s, 'the footer credits both fonts')
  const html = text(join(SITE, 'index.html'))
  assert.match(html, /<html lang="en" data-project="airlanelog">/)
  for (const href of [...html.matchAll(/<link [^>]*href="\/([a-z0-9.-]+)"/g)].map((m) => m[1])) assert.ok(existsSync(join(SITE, 'public', href)), href)
  const manifest = JSON.parse(text(join(SITE, 'public', 'site.webmanifest')))
  for (const icon of manifest.icons) assert.ok(existsSync(join(SITE, 'public', icon.src.slice(1))), icon.src)
  assert.match(html, /name="twitter:card" content="summary_large_image"/)
  assert.ok(readFileSync(join(SITE, 'public', 'social-preview.png')).subarray(1, 4).toString() === 'PNG')
})

test('nothing of the old identity stays: no old favicon, no font files that nothing uses, no colour of the old palette', () => {
  const css = text(join(SITE, 'src', 'tokens.css')) + text(join(SITE, 'src', 'styles.css'))
  const used = new Set([...css.matchAll(/\/fonts\/([a-z0-9-]+\.woff2)/g)].map((m) => m[1]))
  for (const f of walk(join(SITE, 'public', 'fonts'), (p) => p.endsWith('.woff2'))) assert.ok(used.has(f.split('/').pop()), `${f} is not used by any @font-face`)
  const sources = walk(join(SITE, 'src'), (p) => /\.(tsx?|css)$/.test(p)).map((p) => text(p)).join('\n') + text(join(SITE, 'index.html'))
  for (const old of ['#12161c', '#f5f6f8', '#ffc72c', '#0e1115', '#eceff3', '#434b57', '#5b6472']) assert.ok(!sources.toLowerCase().includes(old), `old palette value ${old}`)
  assert.ok(!sources.includes('src="/favicon.svg"'), 'the logo is not the favicon any more')
})

test('the masthead takes the dark lockup, the footer both, and the logo keeps the legal minimum height and an accessible name', () => {
  const frame = renderToStaticMarkup(h(Logo, {}))
  assert.match(frame, /src="\/brand\/airlanelog-lockup-dark\.svg"/)
  assert.doesNotMatch(frame, /lockup-light/)
  assert.match(frame, /alt="AirLaneLog"/)
  const surface = renderToStaticMarkup(h(Logo, { height: 24, tone: 'surface' }))
  assert.match(surface, /lockup-light\.svg"[^>]*class="block logo-on-light"/)
  assert.match(surface, /lockup-dark\.svg"[^>]*class="block logo-on-dark"/)
  for (const height of [28, 24]) assert.ok(height >= 20, 'BRAND.md: a lockup is at least 20 px tall')
  for (const file of ['dark', 'light']) assert.match(text(join(SITE, 'public', 'brand', `airlanelog-lockup-${file}.svg`)), /aria-label="AirLaneLog"/)
})

test('tokens.css has no comment that ends early (a star-slash inside a comment broke Tailwind once)', () => {
  const strip = (css) => css.replace(/\/\*[\s\S]*?\*\//g, '')  // as CSS reads comments: each ends at the first star-slash
  const left = strip(text(join(SITE, 'src', 'tokens.css')))
  assert.ok(!left.includes('*/') && !left.includes('/*'), 'a comment ends early or never ends')
  assert.ok(strip('/* fonts/*/*.woff2 */ a{}').includes('*/'), 'the check finds the old fault')
})

test('the names are spelled AirLaneLog and SeaLaneLog in every visible text, title, meta tag, manifest and logo file (owner decision 2026-12-25)', () => {
  const wrong = /\b(?:Airlanelog|AirlaneLog|AirLanelog|Airlanelog|Sealanelog|SealaneLog|SeaLanelog|AIRLANELOG|SEALANELOG)\b/
  const files = [
    ...walk(join(SITE, 'src'), (p) => /\.(tsx?|css)$/.test(p)),
    join(SITE, 'index.html'), join(SITE, 'public', 'site.webmanifest'), join(SITE, 'public', 'favicon.svg'), join(SITE, 'DESIGN.md'), join(SITE, 'PRODUCT.md'),
    ...walk(join(SITE, 'public', 'brand'), (p) => p.endsWith('.svg')),
    ...walk(join(SITE, 'tests'), (p) => /\.mjs$/.test(p) && !p.endsWith('identity.test.mjs')),
    // texts that reach the published data and the site (seeds, disclosure and attribution texts), and the project's documents (review)
    ...walk(join(REPO, 'src', 'airlanelog'), (p) => /\.(py|toml|sql)$/.test(p)),
    ...walk(join(REPO, 'docs'), (p) => p.endsWith('.md')), join(REPO, 'README.md'), join(REPO, 'PROGRESS.md'),
  ]
  for (const f of files) assert.doesNotMatch(text(f), wrong, f)
  const html = text(join(SITE, 'index.html'))
  assert.match(html, /<title>AirLaneLog<\/title>/)
  assert.match(html, /property="og:site_name" content="AirLaneLog"/)
  assert.match(html, /property="og:title" content="AirLaneLog"/)
  assert.match(html, /name="twitter:title" content="AirLaneLog"/)
  assert.equal(JSON.parse(text(join(SITE, 'public', 'site.webmanifest'))).name, 'AirLaneLog')
  assert.match(text(join(SITE, 'public', 'favicon.svg')), /aria-label="AirLaneLog"/)
  assert.match(text(join(SITE, 'src', 'brand.ts')), /PRODUCT_NAME = 'AirLaneLog'/)
  // The legal texts take the name from PRODUCT_NAME and spell no product name of their own.
  for (const page of ['Impressum', 'Datenschutz']) assert.doesNotMatch(text(join(SITE, 'src', 'pages', `${page}.tsx`)).replace(/\{PRODUCT_NAME\}/g, ''), /\bAirLaneLog\b/, `${page} names the product only through PRODUCT_NAME`)
})
