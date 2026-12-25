import assert from 'node:assert/strict'
import { test } from 'node:test'
import { join } from 'node:path'
import { DARK, GROUP_STYLE, LIGHT, contrast, distance } from '../src/lib/palette.ts'
import { SITE, text } from './helpers.mjs'

const THEMES = { light: LIGHT, dark: DARK }
const ratio = (fg, bg) => contrast(fg, bg).toFixed(2)

test('text has at least 4.5:1 on every ground it sits on, in light and dark (WCAG AA)', () => {
  for (const [name, t] of Object.entries(THEMES)) {
    for (const bg of ['bg', 'surface', 'sunken']) for (const fg of ['ink', 'ink2', 'ink3', 'link', 'linkHover']) assert.ok(contrast(t[fg], t[bg]) >= 4.5, `${name}: ${fg} on ${bg} ${ratio(t[fg], t[bg])}`)
    for (const fg of ['ink', 'ink2']) assert.ok(contrast(t[fg], t.note) >= 4.5, `${name}: ${fg} on note`)
    for (const fg of ['frameInk', 'frameInk2']) assert.ok(contrast(t[fg], t.frame) >= 4.5, `${name}: ${fg} on the masthead`)
    assert.ok(contrast(t.signInk, t.sign) >= 7, `${name}: text on the route sign`)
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

test('the custom properties of styles.css are the colours tested here, and every one of them is tested', () => {
  const css = text(join(SITE, 'src', 'styles.css'))
  const dark = css.slice(css.indexOf('@media (prefers-color-scheme: dark)'))
  const light = css.slice(0, css.indexOf('@media (prefers-color-scheme: dark)'))
  const prop = (k) => `--c-${k.replace(/([A-Z0-9])/g, (m) => `-${m.toLowerCase()}`)}`
  const value = (block, k) => new RegExp(`${prop(k)}:\\s*(#[0-9a-f]{6})`, 'i').exec(block)?.[1].toLowerCase()
  for (const [k, v] of Object.entries(LIGHT)) assert.equal(value(light, k), v.toLowerCase(), `light ${prop(k)}`)
  // The dark block repeats only what changes; what it leaves out is the light value, and that must be the dark value tested.
  for (const [k, v] of Object.entries(DARK)) assert.equal(value(dark, k) ?? value(light, k), v.toLowerCase(), `dark ${prop(k)}`)
  const tested = new Set(Object.keys(LIGHT).map(prop))
  const shipped = new Set([...css.matchAll(/(--c-[a-z0-9-]+):\s*#/g)].map((m) => m[1]))
  assert.deepEqual([...shipped].filter((p) => !tested.has(p)), [], 'a colour in styles.css that no test checks')
})

test('contrast is symmetric and 21:1 for black and white', () => {
  assert.ok(Math.abs(contrast('#000000', '#ffffff') - 21) < 1e-9)
  assert.equal(contrast('#123456', '#abcdef'), contrast('#abcdef', '#123456'))
})
