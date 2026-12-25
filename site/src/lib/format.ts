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
