import type { LegsFile } from './types.ts'

/** The kinds of filled-in values set in one leg, from its bit mask (bit i is the i-th code of the dictionary). */
export function decodeKinds(mask: number, kinds: string[]): string[] {
  return kinds.filter((_, i) => (mask >> i) & 1)
}

export interface LegRow {
  hour: number
  wtwKg: number | null
  lowKg: number | null
  highKg: number | null
  grade: string
  coverage: string
  kinds: string[]
  loadLayer: string | null
  fuelClass: string | null
  gPerPkm: number | null
  gPerTkm: number | null
  nullReason: string | null
  fuelUncPct: number | null
}

export function legRow(file: LegsFile, i: number): LegRow {
  const c = file.columns
  const d = file.dictionaries
  const pick = (dict: string[], idx: number | null) => (idx == null ? null : dict[idx])
  return {
    hour: c.hour[i], wtwKg: c.wtw_kg[i], lowKg: c.low_kg[i], highKg: c.high_kg[i], grade: d.grade[c.grade[i]], coverage: d.coverage[c.coverage[i]],
    kinds: decodeKinds(c.kinds[i], d.kinds), loadLayer: pick(d.load_layer, c.load_layer[i]), fuelClass: pick(d.fuel_class, c.fuel_class[i]),
    gPerPkm: c.g_per_pkm[i], gPerTkm: c.g_per_tkm[i], nullReason: pick(d.null_reason, c.null_reason[i]), fuelUncPct: c.fuel_unc_pct[i],
  }
}

export function allRows(file: LegsFile): LegRow[] {
  return Array.from({ length: file.n }, (_, i) => legRow(file, i))
}

/** A leg file is well formed when every column has n entries and every index points into its dictionary. */
export function checkLegs(file: LegsFile): string[] {
  const problems: string[] = []
  for (const [name, col] of Object.entries(file.columns)) if (col.length !== file.n) problems.push(`column ${name} has ${col.length} entries, expected ${file.n}`)
  const within = (col: (number | null)[], size: number) => col.every((v) => v == null || (Number.isInteger(v) && v >= 0 && v < size))
  const d = file.dictionaries
  if (!within(file.columns.grade, d.grade.length)) problems.push('grade index out of range')
  if (!within(file.columns.coverage, d.coverage.length)) problems.push('coverage index out of range')
  if (!within(file.columns.load_layer, d.load_layer.length)) problems.push('load layer index out of range')
  if (!within(file.columns.fuel_class, d.fuel_class.length)) problems.push('fuel class index out of range')
  if (!within(file.columns.null_reason, d.null_reason.length)) problems.push('null reason index out of range')
  if (file.columns.kinds.some((m) => !Number.isInteger(m) || m < 0 || m >= 2 ** d.kinds.length)) problems.push('kind mask out of range')
  if (file.columns.hour.some((h) => !Number.isInteger(h) || h < 0 || h > 23)) problems.push('hour out of range')
  return problems
}
