import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { join } from 'node:path'
import vm from 'node:vm'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { CHOICES, THEME_KEY, applyChoice, readChoice } from '../src/lib/theme.ts'
import ThemeSwitch from '../src/components/ThemeSwitch.tsx'
import Layout from '../src/components/Layout.tsx'
import { SITE, text } from './helpers.mjs'

const memory = (initial = {}) => {
  const data = { ...initial }
  return { data, getItem: (k) => (k in data ? data[k] : null), setItem: (k, v) => { data[k] = String(v) }, removeItem: (k) => { delete data[k] } }
}
const root = () => {
  const classes = new Set()
  return { classes, classList: { add: (...c) => c.forEach((x) => classes.add(x)), remove: (...c) => c.forEach((x) => classes.delete(x)) } }
}
const broken = { getItem: () => { throw new Error('blocked') }, setItem: () => { throw new Error('blocked') }, removeItem: () => { throw new Error('blocked') } }

test('the choice is System, Light or Dark, and anything else stored counts as System', () => {
  assert.deepEqual(CHOICES, ['system', 'light', 'dark'])
  assert.equal(readChoice(memory()), 'system')
  assert.equal(readChoice(memory({ [THEME_KEY]: 'dark' })), 'dark')
  assert.equal(readChoice(memory({ [THEME_KEY]: 'light' })), 'light')
  for (const odd of ['', 'Dark', 'blue', 'system', '1']) assert.equal(readChoice(memory({ [THEME_KEY]: odd })), 'system', odd)
  assert.equal(readChoice(broken), 'system', 'blocked storage')
  assert.equal(readChoice(null), 'system')
})

test('choosing a theme sets the class and remembers it; System clears both', () => {
  const r = root()
  const s = memory()
  applyChoice('dark', r, s)
  assert.deepEqual([...r.classes], ['theme-dark']) && assert.equal(s.data[THEME_KEY], 'dark')
  applyChoice('light', r, s)
  assert.deepEqual([...r.classes], ['theme-light'])
  assert.equal(s.data[THEME_KEY], 'light')
  applyChoice('system', r, s)
  assert.deepEqual([...r.classes], [])
  assert.ok(!(THEME_KEY in s.data), 'nothing stays stored for the default')
  assert.equal(THEME_KEY, 'airlanelog-theme')
})

test('a blocked storage does not stop the switch: the page changes, nothing is remembered', () => {
  const r = root()
  assert.doesNotThrow(() => applyChoice('dark', r, broken))
  assert.deepEqual([...r.classes], ['theme-dark'])
})

const initScript = readFileSync(join(SITE, 'public', 'theme-init.js'), 'utf8')
function runInit(storage) {
  const r = root()
  vm.runInNewContext(initScript, { window: { localStorage: storage }, document: { documentElement: r } })
  return [...r.classes]
}

test('the script that runs before the first paint applies the stored choice and nothing else', () => {
  assert.deepEqual(runInit(memory({ [THEME_KEY]: 'dark' })), ['theme-dark'])
  assert.deepEqual(runInit(memory({ [THEME_KEY]: 'light' })), ['theme-light'])
  assert.deepEqual(runInit(memory()), [])
  assert.deepEqual(runInit(memory({ [THEME_KEY]: '"><script>' })), [], 'a stored value is never used as a class name')
  assert.deepEqual(runInit(broken), [])
  assert.deepEqual(runInit(null), [])
  // the same key and classes as the code that changes the choice later
  assert.ok(initScript.includes(THEME_KEY) && initScript.includes("'theme-' + choice"))
})

test('the script is a file of this site loaded before the styles, so the page never flashes, and the CSP needs no inline script', () => {
  const html = text(join(SITE, 'index.html'))
  const head = html.slice(html.indexOf('<head>'), html.indexOf('</head>'))
  assert.ok(head.indexOf('<script src="/theme-init.js"></script>') > 0, 'a plain blocking script in the head')
  assert.doesNotMatch(head.replace(/<script src="[^"]*"( type="module")?( crossorigin)?><\/script>/g, ''), /<script/, 'no inline script')
  assert.match(text(join(SITE, 'public', '_headers')), /script-src 'self'[ ;]/)
  assert.doesNotMatch(/script-src[^;]*/.exec(text(join(SITE, 'public', '_headers')))[0], /unsafe/)
  assert.match(html, /<meta name="color-scheme" content="light dark" \/>/)
})

test('the switch is a labelled group of three real buttons, and the pressed one is marked', () => {
  const html = renderToStaticMarkup(h(ThemeSwitch))
  assert.match(html, /^<div class="theme-switch" role="group" aria-label="Colour theme">/)
  const buttons = [...html.matchAll(/<button type="button" aria-pressed="(true|false)" aria-label="([^"]+)"[^>]*>.*?<span class="theme-switch-text">([^<]+)<\/span><\/button>/g)]
  assert.deepEqual(buttons.map((b) => b[3]), ['System', 'Light', 'Dark'])
  assert.deepEqual(buttons.map((b) => b[1]), ['true', 'false', 'false'], 'System is pressed without a stored choice')
  assert.deepEqual(buttons.map((b) => b[2]), ['System: Follow the device setting', 'Light: Light colours', 'Dark: Dark colours'], 'each button has a full accessible name, also where only the icon shows')
  assert.equal([...html.matchAll(/<svg[^>]*aria-hidden="true"/g)].length, 3, 'icons are decoration')
})

test('the switch has a visible state that is not colour alone, a visible focus, and is reachable in the header on every screen size', () => {
  const css = text(join(SITE, 'src', 'styles.css'))
  assert.match(css, /\.theme-switch button\[aria-pressed="true"\]::after \{ content: "\\2713"/, 'a tick on the pressed one')
  assert.match(css, /\.theme-switch button\[aria-pressed="true"\] \{[^}]*font-weight: 800/, 'and a heavier weight and a border')
  assert.match(css, /\.theme-switch button:focus-visible \{ outline: 3px solid var\(--c-frame-ink\)/)
  assert.match(css, /@media \(min-width: 40rem\) and \(max-width: 63\.99rem\) \{ \.theme-switch-text \{ display: inline; \} \}/, 'names on tablets, icons only where the navigation shares the row')
  assert.match(css, /\.theme-switch button \{[^}]*min-height: 2\.25rem; min-width: 2\.25rem/, 'a target of at least 36 px')
  const layout = text(join(SITE, 'src', 'components', 'Layout.tsx'))
  const header = layout.slice(layout.indexOf('<header'), layout.indexOf('</header>'))
  assert.ok(header.includes('<ThemeSwitch />'), 'in the masthead, not in the footer or on a page')
  assert.match(header, /order-2 ml-auto/, 'beside the logo on a phone, after the navigation on a desktop')
})

test('every colour rule that follows the device setting also honours the forced class', () => {
  const sources = [text(join(SITE, 'src', 'tokens.css')), text(join(SITE, 'src', 'styles.css'))]
  for (const css of sources) {
    for (const m of css.matchAll(/@media \(prefers-color-scheme: dark\)\s*\{([^}]*\{[^}]*\}[^}]*)\}/g)) assert.match(m[1], /:not\(\.theme-light\)/, 'a media rule must not apply when light is forced')
  }
  const tokens = sources[0]
  assert.match(tokens, /:root\.theme-dark \{/)
  assert.match(tokens, /:root\.theme-light \{ color-scheme: light; \}/)
  assert.match(sources[1], /:root\.theme-dark \.logo-on-light \{ display: none; \}/)
  for (const file of ['Comparison.tsx', 'charts.tsx', 'ui.tsx', 'parts.tsx']) assert.doesNotMatch(text(join(SITE, 'src', 'components', file)), /prefers-color-scheme|\bdark:/, `${file} must follow the classes, not the media query`)
})

test('the page renders the switch in its header', () => {
  const html = renderToStaticMarkup(h(Layout, { current: '/' }, h('p', null, 'x')))
  assert.match(html, /<header[^>]*>.*aria-label="Colour theme".*<nav[^>]*aria-label="Main"/s, 'the switch comes before the navigation in the document, so it is found first by keyboard on a phone')
})
