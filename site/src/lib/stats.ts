/** Small, pure helpers for the figures. Tested in tests/stats.test.mjs. */

export function quantile(sorted: number[], q: number): number | null {
  if (!sorted.length) return null
  const pos = (sorted.length - 1) * q
  const lo = Math.floor(pos)
  const hi = Math.ceil(pos)
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo)
}

export function finite(values: (number | null | undefined)[]): number[] {
  return values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
}

export function summary(values: (number | null | undefined)[]) {
  const sorted = finite(values).sort((a, b) => a - b)
  return { n: sorted.length, p5: quantile(sorted, 0.05), p25: quantile(sorted, 0.25), median: quantile(sorted, 0.5), p75: quantile(sorted, 0.75), p95: quantile(sorted, 0.95) }
}

export interface Bin {
  from: number
  to: number
  count: number
}

/** Equal-width bins between lo and hi. Values outside are counted in the first and last bin, so no leg is dropped from the picture. */
export function histogram(values: (number | null | undefined)[], lo: number, hi: number, bins: number): Bin[] {
  const out: Bin[] = Array.from({ length: bins }, (_, i) => ({ from: lo + ((hi - lo) * i) / bins, to: lo + ((hi - lo) * (i + 1)) / bins, count: 0 }))
  for (const v of finite(values)) {
    const i = Math.min(bins - 1, Math.max(0, Math.floor(((v - lo) / (hi - lo)) * bins)))
    out[i].count += 1
  }
  return out
}

export function sum(values: (number | null | undefined)[]): number {
  return finite(values).reduce((a, b) => a + b, 0)
}

export function share(part: number, whole: number): number | null {
  return whole > 0 ? (100 * part) / whole : null
}
