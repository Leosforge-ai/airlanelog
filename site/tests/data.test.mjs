import assert from 'node:assert/strict'
import { test } from 'node:test'
import { forbiddenKeys, validate } from '../src/lib/data.ts'
import { matchRoute } from '../src/lib/router.ts'
import { fixture, walk, text } from './helpers.mjs'
import { FIXTURE } from './helpers.mjs'

test('the published fixture is schema 2 and every file passes the checks of the site', () => {
  const f = fixture()
  for (const [name, file] of Object.entries({ index: f.index, meta: f.meta, search: f.search, types: f.types, operators: f.operators })) assert.equal(validate(name, file), file)
  assert.equal(validate('route', f.route('EDDF-EGLL'), (r) => (r.route_key === 'EDDF-EGLL' ? null : 'wrong')).route_key, 'EDDF-EGLL')
  assert.throws(() => validate('route', f.route('EDDF-EGLL'), (r) => (r.route_key === 'KJFK-LTFM' ? null : 'is another route')), /is another route/)
  assert.throws(() => validate('old', { ...f.index, schema: 1 }), /schema 1/)
})

test('no identifier-like key can reach the site, at any depth, and the fixture has none', () => {
  const f = fixture()
  for (const key of ['icao24', 'registration', 'callsign', 'flight', 'tail_number', 'ownOp', 'desc', 'aircraft_sk', 'leg_key', 'origin_airport_sk', 'operator_sk']) {
    const bad = { ...f.route('EDDF-EGLL'), directions: [{ ...f.route('EDDF-EGLL').directions[0], [key]: 'x' }] }
    assert.throws(() => validate('route', bad), /identifier-like/, key)
  }
  assert.deepEqual(forbiddenKeys({ origin: 'EDDF', operator: 'DLH', flights: 3, doc8643_typecode: 'A320' }), [])
  assert.deepEqual(forbiddenKeys({ a: [{ b: { aircraft_sk: 1 } }] }), ['/a[0]/b/aircraft_sk'])
  for (const path of walk(FIXTURE, (p) => p.endsWith('.json'))) assert.deepEqual(forbiddenKeys(JSON.parse(text(path))), [], path)
})

test('there is no single flight in the data: no leg file, no hour, no date or time of a flight', () => {
  const files = walk(FIXTURE, (p) => p.endsWith('.json')).map((p) => p.slice(FIXTURE.length + 1))
  assert.ok(!files.some((f) => /leg|hour|analysis/.test(f)), files.join())
  const all = walk(FIXTURE, (p) => p.endsWith('.json')).map(text).join('\n')
  // The one time of day in the data is when the newest day was published (meta and index "updated_at"), not the time of any flight.
  const times = [...all.matchAll(/"([a-z_]+)":"[0-9-]+T\d\d:\d\d[^"]*"/g)].map((m) => m[1])
  assert.deepEqual([...new Set(times)], ['updated_at'])
  assert.doesNotMatch(all.replace(/"updated_at":"[^"]*"/g, ''), /leg_key|aircraft_sk|dep_date|T\d\d:\d\d/)
})

test('the router knows the pages and the codes of routes, types and airlines, and nothing else', () => {
  assert.deepEqual(matchRoute('/'), { name: '/' })
  assert.deepEqual(matchRoute('/coverage/'), { name: '/coverage' })
  assert.deepEqual(matchRoute('/route/EDDF-KJFK'), { name: 'route', param: 'EDDF-KJFK' })
  assert.deepEqual(matchRoute('/type/A20N'), { name: 'type', param: 'A20N' })
  assert.deepEqual(matchRoute('/airline/DLH'), { name: 'airline', param: 'DLH' })
  for (const bad of ['/route/../etc', '/route/edd-kj', '/type/', '/type/A320/../x', '/airline/DLH/x', '/data', '/analysis', '/route/EDDF-KJFK-X']) assert.deepEqual(matchRoute(bad), { name: '/404' }, bad)
})
