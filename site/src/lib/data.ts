import type { DayFile, EntityFile, Meta, RankFile, RouteFile, SearchFile, SiteIndex } from './types.ts'

export const SCHEMA = 2

/** Where the data lives: next to the site, same origin, so the site makes no external request. */
export const DATA_BASE = '/data'

/** Keys that must never be in the data of the site. The export refuses them as well (sitedata.py); this is the second lock. */
export const FORBIDDEN_KEY = /icao24|regist|callsign|flight$|^tail|^hex$|ownop|^desc$|aircraft_sk|leg_key|airport_sk|operator_sk|_sk$/i

export function forbiddenKeys(value: unknown, path = ''): string[] {
  const found: string[] = []
  if (Array.isArray(value)) {
    value.slice(0, 50).forEach((inner, i) => found.push(...forbiddenKeys(inner, `${path}[${i}]`)))
  } else if (value && typeof value === 'object') {
    for (const [key, inner] of Object.entries(value)) {
      if (FORBIDDEN_KEY.test(key)) found.push(`${path}/${key}`)
      found.push(...forbiddenKeys(inner, `${path}/${key}`))
    }
  }
  return found
}

/** Check a file before the site shows anything of it: the schema, no identifier-like key, and the file is the one that was asked for. */
export function validate<T extends { schema: number }>(name: string, file: T, expect: (file: T) => string | null = () => null): T {
  if (file.schema !== SCHEMA) throw new Error(`${name} has schema ${file.schema}, this site reads schema ${SCHEMA}.`)
  const bad = forbiddenKeys(file)
  if (bad.length) throw new Error(`${name} has identifier-like keys: ${bad.slice(0, 3).join(', ')}`)
  const problem = expect(file)
  if (problem) throw new Error(`${name}: ${problem}`)
  return file
}

/** A data file the host did not deliver; `status` 404 means there is no such file (the host answers missing files with 404). */
export class DataError extends Error {
  readonly status: number
  constructor(message: string, status: number) { super(message); this.status = status }
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${DATA_BASE}/${path}`, { credentials: 'same-origin' })
  if (!response.ok) throw new DataError(`${path}: ${response.status}`, response.status)
  return (await response.json()) as T
}

const SAFE = /^[A-Za-z0-9-]{2,24}$/
function safe(part: string): string {
  if (!SAFE.test(part)) throw new Error('not a valid code')
  return part
}

export const loadIndex = async () => validate('index.json', await getJson<SiteIndex>('index.json'), (f) => (f.days.length ? null : 'no published day'))
export const loadMeta = async () => validate('meta.json', await getJson<Meta>('meta.json'))
export const loadSearch = async () => validate('search.json', await getJson<SearchFile>('search.json'))
export const loadRoute = async (key: string) => validate(`route ${key}`, await getJson<RouteFile>(`routes/${safe(key)}.json`), (f) => (f.route_key === key ? null : 'is another route'))
export const loadTypeIndex = async () => validate('types/index.json', await getJson<RankFile>('types/index.json'))
export const loadOperatorIndex = async () => validate('operators/index.json', await getJson<RankFile>('operators/index.json'))
export const loadType = async (code: string) => validate(`type ${code}`, await getJson<EntityFile>(`types/${safe(code)}.json`), (f) => (f.code === code ? null : 'is another type'))
export const loadOperator = async (code: string) => validate(`airline ${code}`, await getJson<EntityFile>(`operators/${safe(code)}.json`), (f) => (f.code === code ? null : 'is another airline'))
export const loadDay = async (day: string) => validate(`day ${day}`, await getJson<DayFile>(`days/${safe(day)}.json`), (f) => (f.day === day ? null : 'is another day'))
