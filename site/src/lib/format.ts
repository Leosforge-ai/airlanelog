const nf = (digits: number) => new Intl.NumberFormat('en-GB', { maximumFractionDigits: digits, minimumFractionDigits: digits })

export const int = (v: number | null | undefined) => (v == null ? 'n/a' : nf(0).format(v))
export const dec = (v: number | null | undefined, digits = 1) => (v == null ? 'n/a' : nf(digits).format(v))
export const pct = (v: number | null | undefined, digits = 1) => (v == null ? 'n/a' : `${nf(digits).format(v)}%`)
/** Kilograms of CO2e shown as tonnes. */
export const tonnes = (kg: number | null | undefined, digits = 0) => (kg == null ? 'n/a' : `${nf(digits).format(kg / 1000)} t`)
export const grams = (v: number | null | undefined) => (v == null ? 'n/a' : `${nf(0).format(v)} g`)

/** Short, readable form of a region code. */
export const REGION_NAMES: Record<string, string> = {
  EU: 'Europe', NA: 'North America', EU_NA: 'Europe to North America', AS: 'Asia', AF: 'Africa', OC: 'Oceania', SA: 'South America', INTERREGIONAL: 'Between regions',
}
export const regionName = (code: string) => REGION_NAMES[code] ?? code

export const BODY_NAMES: Record<string, string> = { NARROWBODY: 'Narrow-body', WIDEBODY: 'Wide-body', REGIONAL: 'Regional', UNKNOWN: 'Unknown' }
export const bodyName = (code: string | null) => BODY_NAMES[code ?? 'UNKNOWN'] ?? String(code)

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
/** "18 December 2026" from 2026-12-18 (no time zone arithmetic: the day is the UTC departure day). */
export const longDay = (iso: string) => `${Number(iso.slice(8, 10))} ${MONTHS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`
/** "18 to 23 December 2026", or "18 December to 2 January 2027" when the months differ. */
export function dayRange(start: string, end: string): string {
  if (start === end) return longDay(start)
  const [a, b] = [longDay(start), longDay(end)]
  if (start.slice(0, 7) === end.slice(0, 7)) return `${Number(start.slice(8, 10))} to ${b}`
  if (start.slice(0, 4) === end.slice(0, 4)) return `${a.slice(0, a.lastIndexOf(' '))} to ${b}`
  return `${a} to ${b}`
}
/** "25 December 2026, 08:28 UTC" from an ISO time, or "not recorded". */
export const updatedAt = (iso: string | null | undefined) => (iso ? `${longDay(iso.slice(0, 10))}, ${iso.slice(11, 16)} UTC` : 'not recorded')
