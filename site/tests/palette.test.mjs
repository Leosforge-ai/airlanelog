import assert from 'node:assert/strict'
import { test } from 'node:test'
import { join } from 'node:path'
import { DARK, GROUP_STYLE, LIGHT, PROJECTS, contrast, distance } from '../src/lib/palette.ts'
import { SITE, text } from './helpers.mjs'

const THEMES = { light: LIGHT, dark: DARK }
const ratio = (fg, bg) => contrast(fg, bg).toFixed(2)

test('text has at least 4.5:1 on every ground it sits on, in light and dark (WCAG AA)', () => {
  for (const [name, t] of Object.entries(THEMES)) {
    for (const bg of ['bg', 'surface', 'sunken']) for (const fg of ['ink', 'ink2', 'ink3', 'link', 'linkHover']) assert.ok(contrast(t[fg], t[bg]) >= 4.5, `${name}: ${fg} on ${bg} ${ratio(t[fg], t[bg])}`)
    for (const fg of ['ink', 'ink2']) assert.ok(contrast(t[fg], t.note) >= 4.5, `${name}: ${fg} on note`)
    for (const fg of ['frameInk', 'frameInk2']) assert.ok(contrast(t[fg], t.frame) >= 4.5, `${name}: ${fg} on the masthead`)
    assert.ok(contrast(t.signInk, t.sign) >= 7, `${name}: text on the route sign`)
    assert.ok(contrast(t.ink, t.bg) >= 7 && contrast(t.ink, t.sunken) >= 7, `${name}: ink on the page`)
    // The ocean-gap track writes "filled in, N%" in the modelled colour on the card.
    for (const bg of ['bg', 'surface']) assert.ok(contrast(t.modelled, t[bg]) >= 4.5, `${name}: modelled text on ${bg} ${ratio(t.modelled, t[bg])}`)
    for (const fg of ['ink', 'ink2']) for (const bg of ['lowerTint', 'sameTint', 'higherTint']) assert.ok(contrast(t[fg], t[bg]) >= 4.5, `${name}: ${fg} on ${bg}`)
  }
})

test('marks, borders of controls and the focus ring have at least 3:1 against the card and the page (WCAG 1.4.11)', () => {
  for (const [name, t] of Object.entries(THEMES)) {
    for (const bg of ['bg', 'surface']) {
      for (const fg of ['lower', 'same', 'higher', 'modelled', 'lineStrong', 'focus']) assert.ok(contrast(t[fg], t[bg]) >= 3, `${name}: ${fg} on ${bg} ${ratio(t[fg], t[bg])}`)
    }
  }
})

test('the group colours stay apart for protanopia, deuteranopia and tritanopia, in light and dark', () => {
  for (const [name, t] of Object.entries(THEMES)) {
    for (const kind of [undefined, 'protanopia', 'deuteranopia', 'tritanopia']) {
      for (const [a, b] of [['lower', 'same'], ['lower', 'higher'], ['same', 'higher']]) {
        const d = distance(t[a], t[b], kind)
        assert.ok(d >= 0.07, `${name} ${kind ?? 'typical'}: ${a} and ${b} are ${d.toFixed(3)} apart in OKLab`)
      }
    }
  }
})

test('without colour vision the groups still differ by words, symbol, pattern and side', () => {
  // Achromatopsia: colours alone would merge (checked here so that the test fails if they ever look safe enough to drop the other carriers).
  assert.ok(distance(LIGHT.same, LIGHT.higher, 'achromatopsia') < 0.07)
  for (const field of ['words', 'symbol', 'pattern', 'side']) {
    const values = Object.values(GROUP_STYLE).map((g) => g[field])
    assert.equal(new Set(values).size, values.length, field)
  }
})

/** The text between the braces that follow `marker` in a style sheet. */
function block(css, marker) {
  const start = css.indexOf('{', css.indexOf(marker))
  let depth = 0
  for (let i = start; i < css.length; i++) {
    if (css[i] === '{') depth++
    if (css[i] === '}' && --depth === 0) return css.slice(start + 1, i)
  }
  throw new Error(`no block after ${marker}`)
}

test('the custom properties of tokens.css are the colours tested here, and every one of them is tested', () => {
  const css = text(join(SITE, 'src', 'tokens.css'))
  const light = block(css, ':root {')
  const dark = block(css, ':root:not(.theme-light) {')
  const darkForced = block(css, ':root.theme-dark {')
  const project = block(css, '[data-project="airlanelog"]')
  const prop = (k) => `--c-${k.replace(/([A-Z0-9])/g, (m) => `-${m.toLowerCase()}`)}`
  const hex = (b, name) => new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, 'i').exec(b)?.[1].toLowerCase()
  // A value is a colour or var(--x); the project block points at --lf-airlanelog* and the theme block says what those are.
  const resolve = (theme, name) => {
    for (const where of [project, theme]) {
      const m = new RegExp(`${name}:\\s*(#[0-9a-f]{6}|var\\((--[a-z0-9-]+)\\))`, 'i').exec(where)
      if (m) return (m[2] ? hex(theme, m[2]) : m[1]).toLowerCase()
    }
  }
  const brandKeys = new Set(['mark', 'markFrame', 'accentText', 'sign', 'signInk'])
  const lookup = (theme, fallback, k) => (brandKeys.has(k) ? resolve(theme, prop(k)) ?? resolve(fallback, prop(k)) : hex(theme, prop(k)) ?? hex(fallback, prop(k)))
  for (const [k, v] of Object.entries(LIGHT)) assert.equal(lookup(light, light, k), v.toLowerCase(), `light ${prop(k)}`)
  // The dark block repeats what changes; the brand values the dark block does not set are the light ones, but --lf-* are all re-set in it.
  for (const [k, v] of Object.entries(DARK)) assert.equal(lookup(dark, light, k), v.toLowerCase(), `dark ${prop(k)}`)
  for (const [k, v] of Object.entries(DARK)) assert.equal(lookup(darkForced, light, k), v.toLowerCase(), `forced dark ${prop(k)}`)
  // Every colour that ships is tested: the --c-* of the site and the --lf-* accents of all five projects.
  const tested = new Set(Object.keys(LIGHT).map(prop))
  const siteOwned = [...css.matchAll(/(--c-[a-z0-9-]+):\s*#/g)].map((m) => m[1])
  assert.deepEqual([...new Set(siteOwned)].filter((p) => !tested.has(p)), [], 'a colour in tokens.css that no test checks')
  for (const [name, themes] of Object.entries(PROJECTS)) {
    for (const [mode, theme, accent] of [['light', light, themes.light], ['dark', dark, themes.dark]]) {
      for (const [field, suffix] of [['mark', ''], ['text', '-text'], ['sign', '-sign'], ['signInk', '-sign-ink']]) {
        assert.equal(hex(theme, `--lf-${name}${suffix}`), accent[field].toLowerCase(), `${mode} --lf-${name}${suffix}`)
      }
    }
  }
  const shipped = new Set([...css.matchAll(/(--lf-[a-z0-9-]+):\s*#/g)].map((m) => m[1]))
  const covered = new Set(Object.keys(PROJECTS).flatMap((n) => ['', '-text', '-sign', '-sign-ink'].map((s) => `--lf-${n}${s}`)))
  assert.deepEqual([...shipped].filter((p) => !covered.has(p)), [], 'a brand colour in tokens.css that no test checks')
  assert.equal(css.match(/--c-mark-frame:\s*#[0-9a-f]{6}/gi).length, 6, 'one masthead mark colour per project, and the default in :root')
})

test('the mark and the accent have enough contrast where they sit: the mark 3:1, accent text 4.5:1, the sign text 4.5:1, on the masthead 3:1 (every project, both themes)', () => {
  for (const [name, themes] of Object.entries(PROJECTS)) {
    for (const [mode, t] of [['light', LIGHT], ['dark', DARK]]) {
      const a = themes[mode]
      for (const bg of ['bg', 'surface']) assert.ok(contrast(a.mark, t[bg]) >= 3, `${name} ${mode}: mark on ${bg} ${ratio(a.mark, t[bg])}`)
      for (const bg of ['bg', 'surface', 'sunken']) assert.ok(contrast(a.text, t[bg]) >= 4.5, `${name} ${mode}: accent text on ${bg} ${ratio(a.text, t[bg])}`)
      assert.ok(contrast(a.signInk, a.sign) >= 4.5, `${name} ${mode}: text on the sign ${ratio(a.signInk, a.sign)}`)
    }
  }
  for (const [mode, t] of [['light', LIGHT], ['dark', DARK]]) {
    assert.ok(contrast(t.markFrame, t.frame) >= 3, `${mode}: the mark on the masthead ${ratio(t.markFrame, t.frame)}`)
    assert.ok(contrast(t.accentText, t.bg) >= 4.5 && contrast(t.accentText, t.surface) >= 4.5, `${mode}: accent text of this site`)
  }
})

test('the colours of the brand marks stay apart for the common colour vision deficiencies, and the name carries the identity where they do not', () => {
  for (const mode of ['light', 'dark']) {
    const marks = Object.entries(PROJECTS).map(([n, p]) => [n, p[mode].mark])
    for (const kind of [undefined, 'protanopia', 'deuteranopia', 'tritanopia']) {
      for (let i = 0; i < marks.length; i++) for (let j = i + 1; j < marks.length; j++) {
        // Sealanelog (blue) and Faretakt (green) in the light theme under tritanopia are the known close pair of kit/BRAND.md: their marks differ in shape.
        if (mode === 'light' && kind === 'tritanopia' && [marks[i][0], marks[j][0]].sort().join() === 'faretakt,sealanelog') continue
        const d = distance(marks[i][1], marks[j][1], kind)
        assert.ok(d >= 0.07, `${mode} ${kind ?? 'typical'}: ${marks[i][0]} and ${marks[j][0]} are ${d.toFixed(3)} apart`)
      }
    }
  }
})

test('contrast is symmetric and 21:1 for black and white', () => {
  assert.ok(Math.abs(contrast('#000000', '#ffffff') - 21) < 1e-9)
  assert.equal(contrast('#123456', '#abcdef'), contrast('#abcdef', '#123456'))
})
