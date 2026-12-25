/** What the pages show, worked out in plain functions so that the tests can check it without a browser. */
import type { Airport, Band, Cell, Direction, Group, OperatorCell, RankBand, RankFile, RankRow, RouteFile, SearchFile, TypeCell } from './types.ts'

const fold = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim()

export type AirportEntry = SearchFile['airports'][number]

/**
 * Airports that match what was typed (accents and case do not matter), best first:
 * 0 an exact code (IATA or ICAO), 1 the start of a code, 2 a city that starts with it, 3 words of the name or city that start with every word typed.
 * An exact code is the answer and nothing else is listed: "FRA" is Frankfurt, not every name with "fra" inside ("San Francisco").
 * A fragment inside a word does not match, only the start of a word ("heath" finds Heathrow, "row" does not).
 */
export function matchAirports(airports: AirportEntry[], query: string, limit = 12): AirportEntry[] {
  const q = fold(query)
  if (q.length < 2) return []
  const words = q.split(/[\s,.\-/]+/).filter(Boolean)
  const scored: [number, AirportEntry][] = []
  for (const a of airports) {
    const codes = [a.iata, a.icao].filter(Boolean).map((c) => fold(c as string))
    const city = fold(a.city ?? '')
    const text = fold(`${a.name} ${a.city ?? ''}`).split(/[\s,.\-/()]+/).filter(Boolean)
    const score = codes.includes(q) ? 0 : q.length >= 3 && codes.some((c) => c.startsWith(q)) ? 1 : city.startsWith(q) ? 2 : words.every((w) => text.some((t) => t.startsWith(w))) ? 3 : 9
    if (score < 9) scored.push([score, a])
  }
  const best = Math.min(...scored.map((s) => s[0]), 9)
  const kept = best === 0 ? scored.filter((s) => s[0] === 0) : scored
  return kept.sort((x, y) => x[0] - y[0] || x[1].icao.localeCompare(y[1].icao)).slice(0, limit).map((s) => s[1])
}

export interface RouteHit { key: string; from: string; to: string; flights: number; days: number }

/**
 * Routes for a search: both directions of a pair count as one route. With one box filled, every route with an end that matches; with both,
 * routes between a matching "from" and a matching "to" in either direction. Sorted by the number of flights seen.
 */
export function searchRoutes(search: SearchFile, from: string, to: string, limit = 30): RouteHit[] {
  const a = new Set(matchAirports(search.airports, from, 50).map((x) => x.icao))
  const b = new Set(matchAirports(search.airports, to, 50).map((x) => x.icao))
  if (!a.size && !b.size) return []
  if ((from.trim() && !a.size) || (to.trim() && !b.size)) return []
  const hits = new Map<string, RouteHit>()
  for (const r of search.routes) {
    const ok = a.size && b.size ? (a.has(r.origin) && b.has(r.dest)) || (b.has(r.origin) && a.has(r.dest)) : [r.origin, r.dest].some((e) => (a.size ? a : b).has(e))
    if (!ok) continue
    const hit = hits.get(r.key) ?? { key: r.key, from: r.origin, to: r.dest, flights: 0, days: 0 }
    hit.flights += r.flights
    hit.days = Math.max(hit.days, r.days)
    hits.set(r.key, hit)
  }
  return [...hits.values()].sort((x, y) => y.flights - x.flights || x.key.localeCompare(y.key)).slice(0, limit)
}

export const airportName = (a: Airport | undefined, icao: string) => (a ? `${a.city ?? a.name}${a.iata ? ` (${a.iata})` : ` (${icao})`}` : icao)

export const GROUPS: Record<Group, { symbol: string; text: string; short: string }> = {
  lower: { symbol: '▼', text: 'clearly lower', short: 'lower' },
  same: { symbol: '●', text: 'about the same', short: 'same' },
  higher: { symbol: '▲', text: 'clearly higher', short: 'higher' },
}

/** CO2e per passenger over the whole route in kilograms: the figure per passenger-kilometre times the distance of the route. */
export const perPassengerKg = (gPerPkm: number | null, distanceKm: number | null) => (gPerPkm == null || distanceKm == null ? null : (gPerPkm * distanceKm) / 1000)

export interface RouteView {
  direction: Direction
  headline: Cell
  distanceKm: number | null
  perPassengerKg: number | null
  compared: TypeCell[]
  notCompared: TypeCell[]
  airlines: OperatorCell[]
  airlinesNotCompared: OperatorCell[]
  /** The greatest difference between two compared types, in percent of the lower one; the point the route page makes. */
  typeSpreadPct: number | null
}

const byMedian = (a: { g_per_pkm: { median: number | null } }, b: { g_per_pkm: { median: number | null } }) => (a.g_per_pkm.median ?? 0) - (b.g_per_pkm.median ?? 0)

export function routeView(route: RouteFile, index: number): RouteView {
  const direction = route.directions[Math.min(index, route.directions.length - 1)]
  const compared = direction.types.filter((t) => t.compared).sort(byMedian)
  const medians = compared.map((t) => t.g_per_pkm.median).filter((m): m is number => m != null && m > 0)
  return {
    direction,
    headline: direction.route,
    distanceKm: route.distance_km,
    perPassengerKg: perPassengerKg(direction.route.compared ? direction.route.g_per_pkm.median : null, route.distance_km),
    compared,
    notCompared: direction.types.filter((t) => !t.compared),
    airlines: direction.operators.filter((o) => o.compared).sort(byMedian),
    airlinesNotCompared: direction.operators.filter((o) => !o.compared),
    typeSpreadPct: medians.length > 1 ? Math.round((100 * (Math.max(...medians) / Math.min(...medians) - 1)) * 10) / 10 : null,
  }
}

/** The filter value for no region filter. */
export const ALL_REGIONS = 'all'

export interface Ranking { ranked: { row: RankRow; band: RankBand; value: number }[]; apart: RankRow[] }

/** Types or airlines in one distance band: only those that can be compared and have a figure in the band are ranked, by CO2e per passenger-km. The rest are listed apart, never ranked. */
export function rank(file: RankFile, band: Band, region = ALL_REGIONS): Ranking {
  const ranked: Ranking['ranked'] = []
  const apart: RankRow[] = []
  for (const row of file.rows) {
    const figures = region === ALL_REGIONS ? row.bands[band] : row.regions?.[region]?.[band]
    if (row.not_ranked_reason) apart.push(row) // never ranked, in no region
    else if (figures?.median != null) ranked.push({ row, band: figures, value: figures.median })
  }
  ranked.sort((a, b) => a.value - b.value || a.row.code.localeCompare(b.row.code))
  apart.sort((a, b) => b.flights - a.flights || a.code.localeCompare(b.code))
  return { ranked, apart }
}

/** The band to show for a region: the current one if it ranks anything there, else the first that does (intercontinental flights are all long). */
export function bandFor(file: RankFile, band: Band, region = ALL_REGIONS): Band {
  if (rank(file, band, region).ranked.length) return band
  return (['short', 'medium', 'long'] as Band[]).find((b) => rank(file, b, region).ranked.length) ?? band
}

export const BAND_NAMES: Record<Band, string> = { short: 'Short (under 1,500 km)', medium: 'Medium (1,500 to 4,000 km)', long: 'Long (over 4,000 km)' }

/** The shares worth showing next to a figure: what is filled in, as short phrases with the share, largest first. Never hidden: all of them are returned. */
export function fillPhrases(cell: Cell, titles: Record<string, string>): { code: string; title: string; pct: number }[] {
  return Object.entries(cell.fills)
    .map(([code, pct]) => ({ code, title: titles[code] ?? code, pct }))
    .sort((a, b) => b.pct - a.pct || a.code.localeCompare(b.code))
}
