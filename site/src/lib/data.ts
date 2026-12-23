import type { DayData, DayEntry, SiteIndex } from './types.ts'
import { checkLegs } from './legs.ts'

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

export const DAY_FILES = ['summary', 'routes', 'operators', 'types', 'airports', 'coverage', 'analysis', 'legs'] as const

/** Check the parts of a day before the site shows anything: schema, run and day agree, no identifier-like key, legs consistent. */
export function validateDay(entry: DayEntry, parts: Record<(typeof DAY_FILES)[number], unknown>): string[] {
  const problems: string[] = []
  const p = parts as unknown as DayData
  if (p.summary?.run_id !== entry.run_id) problems.push('the summary belongs to another run than the index says')
  for (const name of ['routes', 'operators', 'types', 'airports'] as const) if (p[name]?.day !== entry.day) problems.push(`${name} is for another day`)
  for (const name of DAY_FILES) for (const key of forbiddenKeys(parts[name])) problems.push(`identifier-like key ${key} in ${name}`)
  if (!p.summary?.disclosure?.kinds?.length) problems.push('the summary has no disclosure block')
  if (p.legs) problems.push(...checkLegs(p.legs))
  return problems
}

export const SCHEMA = 1

/** Where the data lives: next to the site, same origin, so the site makes no external request. */
export const DATA_BASE = '/data'

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${DATA_BASE}/${path}`, { credentials: 'same-origin' })
  if (!response.ok) throw new Error(`${path}: ${response.status}`)
  return (await response.json()) as T
}

export async function loadIndex(): Promise<SiteIndex> {
  const index = await getJson<SiteIndex>('index.json')
  if (index.schema !== SCHEMA) throw new Error(`The data files have schema ${index.schema}, this site reads schema ${SCHEMA}.`)
  return index
}

export async function loadDay(entry: DayEntry): Promise<DayData> {
  const parts = Object.fromEntries(
    await Promise.all(DAY_FILES.map(async (name) => [name, await getJson<unknown>(`days/${entry.day}/${name === 'summary' ? 'summary' : name}.json`)])),
  ) as Record<(typeof DAY_FILES)[number], unknown>
  const problems = validateDay(entry, parts)
  if (problems.length) throw new Error(`The data of ${entry.day} is not consistent: ${problems.slice(0, 3).join('; ')}`)
  return { entry, ...(parts as Omit<DayData, 'entry'>) }
}
