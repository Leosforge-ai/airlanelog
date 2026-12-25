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

// A search index like the real one, where "fra" is inside the name of San Francisco: the bug of the owner's review was that typing FRA listed
// every route of San Francisco, because any text that contained the letters matched.
const SEARCH = {
  schema: 2,
  airports: [
    { icao: 'EDDF', iata: 'FRA', name: 'Frankfurt Airport', city: 'Frankfurt am Main', country: 'DE' },
    { icao: 'EGLL', iata: 'LHR', name: 'London Heathrow Airport', city: 'London', country: 'GB' },
    { icao: 'KSFO', iata: 'SFO', name: 'San Francisco International Airport', city: 'San Francisco', country: 'US' },
    { icao: 'KLAX', iata: 'LAX', name: 'Los Angeles International Airport', city: 'Los Angeles', country: 'US' },
    { icao: 'KJFK', iata: 'JFK', name: 'John F Kennedy International Airport', city: 'New York', country: 'US' },
    { icao: 'LFPG', iata: 'CDG', name: 'Charles de Gaulle International Airport', city: 'Paris', country: 'FR' },
  ],
  routes: [
    { key: 'EDDF-EGLL', origin: 'EDDF', dest: 'EGLL', flights: 40, days: 6, compared: true },
    { key: 'EDDF-EGLL', origin: 'EGLL', dest: 'EDDF', flights: 38, days: 6, compared: true },
    { key: 'KLAX-KSFO', origin: 'KSFO', dest: 'KLAX', flights: 300, days: 6, compared: true },
    { key: 'EGLL-KSFO', origin: 'KSFO', dest: 'EGLL', flights: 30, days: 6, compared: true },
    { key: 'EGLL-KJFK', origin: 'EGLL', dest: 'KJFK', flights: 90, days: 6, compared: true },
  ],
}
const found = (from, to) => searchRoutes(SEARCH, from, to).map((r) => r.key)

test('typing a code finds that airport only, not every name that contains the letters', () => {
  assert.deepEqual(matchAirports(SEARCH.airports, 'FRA').map((a) => a.icao), ['EDDF'])
  assert.deepEqual(matchAirports(SEARCH.airports, 'sfo').map((a) => a.icao), ['KSFO'])
  assert.deepEqual(found('FRA', ''), ['EDDF-EGLL'], 'San Francisco routes are not Frankfurt routes')
  assert.deepEqual(found('', 'fra'), ['EDDF-EGLL'])
})

test('a city, and the start of a word of the airport name, filter the routes; a fragment inside a word does not', () => {
  assert.deepEqual(found('Frankfurt', ''), ['EDDF-EGLL'])
  assert.deepEqual(found('san fran', ''), ['KLAX-KSFO', 'EGLL-KSFO'], 'a city, the busier route first')
  assert.deepEqual(found('Heath', ''), ['EGLL-KJFK', 'EDDF-EGLL', 'EGLL-KSFO'], 'part of an airport name: every route of London Heathrow')
  assert.deepEqual(found('kennedy', ''), ['EGLL-KJFK'])
  assert.deepEqual(found('row', ''), [], 'the middle of a word is not a search')
  assert.deepEqual(found('cisco', ''), [])
})

test('both boxes filter to routes between the two, in either direction, and nothing else', () => {
  assert.deepEqual(found('FRA', 'LHR'), ['EDDF-EGLL'])
  assert.deepEqual(found('LHR', 'FRA'), ['EDDF-EGLL'])
  assert.deepEqual(found('London', 'San Francisco'), ['EGLL-KSFO'])
  assert.deepEqual(found('FRA', 'SFO'), [], 'no route between them: no result, not the routes of one of them')
  assert.deepEqual(found('Paris', ''), [], 'a real airport without a route that is shown')
})

test('a region ranks from the figures the exporter worked out for that region, and never ranks what is listed apart', () => {
  const { types } = fixture()
  const codes = (band, region) => rank(types, band, region).ranked.map((r) => r.row.code)
  assert.deepEqual(codes('short', 'all'), ['A320'])
  assert.deepEqual(codes('short', 'europe'), ['A320'])
  assert.deepEqual(codes('short', 'north_america'), [], 'no cell in a region: nothing is ranked, nothing is taken from the global figure')
  assert.deepEqual(codes('long', 'all'), ['B77W'])
  assert.deepEqual(codes('long', 'europe'), [])
  assert.deepEqual(codes('long', 'intercontinental'), ['B77W'])
  const rows = rank(types, 'long', 'intercontinental').ranked
  assert.ok(rows[0].band.ocean_gap_share_pct > 50, 'an intercontinental cell carries the ocean gap share')
  for (const region of ['all', 'europe', 'intercontinental']) assert.ok(rank(types, 'short', region).apart.some((r) => r.code === 'A20N'), 'not comparable: listed apart in every region')
  // the browser does not compute a region: with the regions removed from the data, a region shows nothing
  const stripped = { ...types, rows: types.rows.map((r) => ({ ...r, regions: {} })) }
  assert.deepEqual(rank(stripped, 'short', 'europe').ranked, [])
})

test('the band follows the region: a region without figures in the current band opens the first band that has some', async () => {
  const { bandFor } = await import('../src/lib/view.ts')
  const { fixture } = await import('./helpers.mjs')
  const f = fixture()
  assert.equal(bandFor(f.types, 'short', 'intercontinental'), 'long')
  assert.equal(bandFor(f.types, 'short', 'europe'), 'short')
  assert.equal(bandFor(f.types, 'long', 'all'), 'long')
})
