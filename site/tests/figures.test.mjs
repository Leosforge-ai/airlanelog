import assert from 'node:assert/strict'
import { test } from 'node:test'
import { join } from 'node:path'
import { FIGURES, FUEL_KINDS, INTENSITY_KINDS } from '../src/lib/figures.ts'
import { EFFECTS } from '../src/content/effects.ts'
import { SITE, documentedKinds, fixture, text, walk } from './helpers.mjs'

/** Every figure id written in a page: <Figure id="x"> or an expression with quoted ids. */
const used = () => {
  const ids = new Set()
  for (const file of walk(join(SITE, 'src'), (p) => p.endsWith('.tsx'))) {
    for (const m of text(file).matchAll(/<Figure id=(?:"([a-z-]+)"|\{([^}]+)\})/g)) {
      if (m[1]) ids.add(m[1])
      else for (const q of m[2].matchAll(/'([a-z]+-[a-z]+)'/g)) ids.add(q[1])
    }
  }
  return ids
}

test('every figure on a page is registered, and every registered figure is on a page', () => {
  const ids = used()
  for (const id of ids) assert.ok(FIGURES[id], `figure ${id} is not registered`)
  for (const id of Object.keys(FIGURES)) assert.ok(ids.has(id), `figure ${id} is registered but not used`)
})

test('every figure names the kinds of filled-in values that can change it, and they are real kinds', () => {
  const documented = new Set(documentedKinds())
  for (const [id, spec] of Object.entries(FIGURES)) {
    assert.ok(spec.title.length > 3, id)
    assert.ok(spec.kinds.length > 0, `${id} has no disclosure`)
    for (const kind of spec.kinds) assert.ok(documented.has(kind), `${id}: ${kind} is not in docs/DISCLOSURES.md`)
  }
  for (const kind of [...FUEL_KINDS, ...INTENSITY_KINDS]) assert.ok(documented.has(kind), kind)
})

test('every figure that shows emissions carries the fuel model caveat, every intensity figure the rules for flights without one', () => {
  for (const [id, spec] of Object.entries(FIGURES)) {
    if (/emission|CO2|fuel|intensity|passenger|tonne|types|routes|airports|airlines/i.test(spec.title) && !/filled in|open/i.test(spec.title)) assert.equal(spec.fuelModel, true, `${id} shows emissions without the fuel model caveat`)
    if (/per passenger|per tonne|intensity/i.test(spec.title)) assert.equal(spec.intensityRules, true, id)
  }
})

test('the Figure component always puts the strip with the kinds and the caveat next to the figure', () => {
  const source = text(join(SITE, 'src', 'components', 'Figure.tsx'))
  for (const needle of ['disclosure-strip', 'spec.kinds', 'spec.fuelModel', 'spec.intensityRules', 'Fuel is modelled. The model was checked against what US airlines report', "throw new Error(`figure ${id} is not in lib/figures.ts`)"]) assert.ok(source.includes(needle), needle)
})

test('the registered kinds exist in the disclosure block of the published data, and every kind of the doc has its measured effect on the disclosures page', () => {
  const codes = new Set(fixture().meta.kinds.map((k) => k.code))
  for (const spec of Object.values(FIGURES)) for (const kind of spec.kinds) assert.ok(codes.has(kind), `${kind} is not in the published kinds`)
  for (const kind of ['LOAD_CELL_SKIPPED', 'FUEL_CALIBRATED', 'NOT_COMPARABLE', 'OCEAN_GAP']) assert.ok(FUEL_KINDS.includes(kind) || INTENSITY_KINDS.includes(kind), `${kind} is not in the registry`)
  assert.deepEqual(Object.keys(EFFECTS).sort(), documentedKinds().sort())
  for (const [code, effect] of Object.entries(EFFECTS)) assert.ok(effect.length > 40, code)
})
