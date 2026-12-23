import assert from 'node:assert/strict'
import { test } from 'node:test'
import { GRADE_STYLE, MUTED, OKABE, PAGE, PANEL, TEXT, contrast } from '../src/lib/palette.ts'

test('text on the page and on panels has at least 4.5:1, WCAG AA', () => {
  for (const bg of [PAGE, PANEL]) for (const fg of [TEXT, MUTED, '#67e8f9', '#fde68a']) assert.ok(contrast(fg, bg) >= 4.5, `${fg} on ${bg}: ${contrast(fg, bg).toFixed(2)}`)
})

test('every chart colour has at least 3:1 against the page, the minimum for graphics', () => {
  for (const [name, colour] of Object.entries(OKABE)) assert.ok(contrast(colour, PAGE) >= 3, `${name} ${contrast(colour, PAGE).toFixed(2)}`)
})

test('the grades differ by pattern as well as by colour, so colour is never the only carrier', () => {
  const patterns = Object.values(GRADE_STYLE).map((s) => s.pattern)
  assert.equal(new Set(patterns).size, patterns.length)
  assert.equal(new Set(Object.values(GRADE_STYLE).map((s) => s.color)).size, patterns.length)
})

test('contrast is symmetric and 21:1 for black and white', () => {
  assert.ok(Math.abs(contrast('#000000', '#ffffff') - 21) < 1e-9)
  assert.equal(contrast('#123456', '#abcdef'), contrast('#abcdef', '#123456'))
})
