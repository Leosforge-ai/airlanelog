import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

export const SITE = join(dirname(fileURLToPath(import.meta.url)), '..')
export const REPO = join(SITE, '..')
export const FIXTURE = join(SITE, 'tests', 'fixtures', 'published')
export const json = (path) => JSON.parse(readFileSync(path, 'utf8'))
export const text = (path) => readFileSync(path, 'utf8')

export function fixtureDay() {
  const index = json(join(FIXTURE, 'index.json'))
  const entry = index.days[0]
  const parts = Object.fromEntries(['summary', 'routes', 'operators', 'types', 'airports', 'coverage', 'analysis', 'legs'].map((n) => [n, json(join(FIXTURE, 'days', entry.day, `${n}.json`))]))
  return { index, entry, parts }
}

export function walk(dir, filter = () => true) {
  const out = []
  for (const name of readdirSync(dir)) {
    const path = join(dir, name)
    if (statSync(path).isDirectory()) out.push(...walk(path, filter))
    else if (filter(path)) out.push(path)
  }
  return out
}

/** The kind codes of the table in docs/DISCLOSURES.md (the first column of rows that start with a backticked upper-case code). */
export function documentedKinds() {
  const doc = text(join(REPO, 'docs', 'DISCLOSURES.md'))
  const start = doc.indexOf('| Code |')
  const table = doc.slice(start, doc.indexOf('\n\n', start))
  return [...table.matchAll(/^\| `([A-Z_]+)` \|/gm)].map((m) => m[1])
}
