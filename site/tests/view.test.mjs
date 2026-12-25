import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fillPhrases, matchAirports, perPassengerKg, rank, routeView, searchRoutes } from '../src/lib/view.ts'
import { fixture } from './helpers.mjs'

test('search finds airports by code, city and name, in any case and without accents', () => {
  const { search } = fixture()
  const codes = (q) => matchAirports(search.airports, q).map((a) => a.icao)
  assert.deepEqual(codes('fra'), ['EDDF'])
  assert.deepEqual(codes('EGLL'), ['EGLL'])
  assert.deepEqual(codes('london'), ['EGLL'])
  assert.deepEqual(codes('Heathrow'), ['EGLL'])
  assert.deepEqual(codes('new york'), ['KJFK'])
  assert.deepEqual(codes('f'), [], 'one letter is not a search')
  assert.deepEqual(codes('zzzz'), [])
})

test('a route search takes both directions as one route and lists routes by the flights seen', () => {
  const { search } = fixture()
  const keys = (from, to) => searchRoutes(search, from, to).map((r) => r.key)
  assert.deepEqual(keys('FRA', 'LHR'), ['EDDF-EGLL'])
  assert.deepEqual(keys('LHR', 'FRA'), ['EDDF-EGLL'], 'the other direction finds the same page')
  assert.deepEqual(keys('LHR', ''), ['EDDF-EGLL', 'EGLL-KJFK'], 'one box lists every route from or to a match, the busier first (64 flights against 16 per direction)')
  assert.deepEqual(keys('', 'new york'), ['EGLL-KJFK'])
  assert.deepEqual(keys('FRA', 'JFK'), [], 'no route between them has enough flights')
  assert.deepEqual(keys('', ''), [])
  assert.deepEqual(keys('nowhere', 'LHR'), [], 'a box that matches nothing gives nothing, not every route of the other box')
  const hit = searchRoutes(search, 'FRA', 'LHR')[0]
  assert.equal(hit.flights, 48 + 16, 'both directions are added: 48 flights Frankfurt to London and 16 London to Frankfurt')
})

test('the route view splits the types into compared and not compared and never groups a type that is not compared', () => {
  const { route } = fixture()
  const view = routeView(route('EDDF-EGLL'), 0)
  assert.deepEqual(view.compared.map((t) => t.type), ['A320'])
  assert.deepEqual(view.notCompared.map((t) => t.type), ['A20N'])
  assert.ok(view.notCompared.every((t) => t.group === null && t.g_per_pkm.median === null && t.not_compared_reason))
  assert.ok(view.notCompared[0].total_co2e_kg > 0, 'it is in the totals')
  assert.deepEqual(view.airlines.map((o) => o.operator).sort(), ['BAW', 'DLH'])
  assert.equal(view.perPassengerKg, perPassengerKg(100, route('EDDF-EGLL').distance_km))
  assert.ok(Math.abs(view.perPassengerKg - 100 * route('EDDF-EGLL').distance_km / 1000) < 1e-9)
  assert.equal(routeView(route('EDDF-EGLL'), 1).direction.origin, 'EGLL')
})

test('types are ranked within a band only when they can be compared, and the rest are listed apart with their reason', () => {
  const { types } = fixture()
  const { ranked, apart } = rank(types, 'short')
  assert.deepEqual(ranked.map((r) => r.row.code), ['A320'])
  assert.deepEqual(apart.map((r) => r.code), ['A20N'])
  assert.ok(apart[0].not_ranked_reason && !ranked.some((r) => r.row.not_ranked_reason))
  assert.deepEqual(rank(types, 'long').ranked.map((r) => r.row.code), ['B77W'])
  assert.deepEqual(rank(types, 'medium').ranked, [])
  // a type with a reason is apart even when it has a figure in the band
  const forced = structuredClone(types)
  forced.rows.find((r) => r.code === 'A320').not_ranked_reason = 'x'
  assert.deepEqual(rank(forced, 'short').ranked, [])
})

test('the fill shares of a cell are all listed, largest first, with their titles', () => {
  const { route, meta } = fixture()
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const cell = route('EGLL-KJFK').directions[0].route
  const phrases = fillPhrases(cell, titles)
  assert.deepEqual(phrases.map((p) => p.code).sort(), Object.keys(cell.fills).sort())
  assert.ok(phrases.every((p, i) => i === 0 || phrases[i - 1].pct >= p.pct))
  assert.ok(phrases.some((p) => p.code === 'OCEAN_GAP' && p.pct === 100))
})
