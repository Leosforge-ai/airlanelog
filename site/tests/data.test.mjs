import assert from 'node:assert/strict'
import { test } from 'node:test'
import { forbiddenKeys, validateDay } from '../src/lib/data.ts'
import { allRows, checkLegs, decodeKinds } from '../src/lib/legs.ts'
import { fixtureDay } from './helpers.mjs'

test('the published fixture is a consistent day', () => {
  const { entry, parts } = fixtureDay()
  assert.deepEqual(validateDay(entry, parts), [])
  assert.equal(parts.legs.n, 2)
})

test('a summary of another run, another day or without disclosure is refused', () => {
  const { entry, parts } = fixtureDay()
  assert.match(validateDay(entry, { ...parts, summary: { ...parts.summary, run_id: 'other' } })[0], /another run/)
  assert.match(validateDay(entry, { ...parts, routes: { ...parts.routes, day: '2020-01-01' } })[0], /routes is for another day/)
  assert.match(validateDay(entry, { ...parts, summary: { ...parts.summary, disclosure: { kinds: [] } } }).join(), /no disclosure block/)
})

test('no identifier-like key can reach the site, at any depth', () => {
  const { entry, parts } = fixtureDay()
  for (const key of ['icao24', 'registration', 'callsign', 'flight', 'tail_number', 'ownOp', 'desc', 'aircraft_sk', 'leg_key', 'origin_airport_sk', 'operator_sk']) {
    const bad = { ...parts, types: { ...parts.types, rows: [{ ...parts.types.rows[0], [key]: 'x' }] } }
    assert.match(validateDay(entry, bad).join(), /identifier-like key/, key)
  }
  assert.deepEqual(forbiddenKeys({ origin_icao: 'EDDF', icao_airline_code: 'DLH', legs: 2, doc8643_typecode: 'A320' }), [])
  assert.deepEqual(forbiddenKeys({ a: [{ b: { aircraft_sk: 1 } }] }), ['/a[0]/b/aircraft_sk'])
})

test('the fixture carries no identifier key, no leg key and no exact time anywhere', () => {
  const { parts } = fixtureDay()
  for (const [name, part] of Object.entries(parts)) assert.deepEqual(forbiddenKeys(part), [], name)
  const legs = JSON.stringify(parts.legs)
  assert.doesNotMatch(legs, /2026-12-18T|T\d\d:\d\d|leg_key|aircraft/)
  assert.deepEqual(Object.keys(parts.legs.columns).filter((k) => /time|ts|hour|airport|icao|date/.test(k)), [])
})

test('legs decode: kinds from the bit mask, columns checked against their dictionaries', () => {
  const { parts } = fixtureDay()
  const rows = allRows(parts.legs)
  assert.equal(rows.length, 2)
  assert.deepEqual(rows.map((r) => r.kinds.sort()), [['INFERRED_AIRPORT', 'MODELLED_LOAD'], ['PARTIAL_TRACK']].sort())
  assert.deepEqual(decodeKinds(0b101, ['A', 'B', 'C']), ['A', 'C'])
  assert.deepEqual(checkLegs(parts.legs), [])
  const broken = structuredClone(parts.legs)
  broken.columns.grade[0] = 9
  broken.columns.wtw_kg = broken.columns.wtw_kg.slice(1)
  broken.columns.kinds[0] = 2 ** 20
  assert.deepEqual(checkLegs(broken).sort(), ['column wtw_kg has 1 entries, expected 2', 'grade index out of range', 'kind mask out of range'].sort())
})
