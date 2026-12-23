/**
 * The colours of the charts: the Okabe and Ito palette, chosen to stay apart for the common kinds of colour blindness,
 * on the dark page. Colour is never the only carrier of meaning: every mark also has a pattern or a direct label (components/charts.tsx).
 */
export const PAGE = '#071526'
export const PANEL = '#0d2035'
export const TEXT = '#e2e8f0'
export const MUTED = '#a8b5c8'

export const OKABE = {
  blue: '#56B4E9',
  orange: '#E69F00',
  green: '#009E73',
  yellow: '#F0E442',
  vermillion: '#D55E00',
  purple: '#CC79A7',
  deepBlue: '#0072B2',
} as const

/** Quality grades A (best) to D, with a pattern each. */
export const GRADE_STYLE: Record<string, { color: string; pattern: 'solid' | 'dots' | 'stripes' | 'cross' }> = {
  A: { color: OKABE.blue, pattern: 'solid' },
  B: { color: OKABE.yellow, pattern: 'dots' },
  C: { color: OKABE.orange, pattern: 'stripes' },
  D: { color: OKABE.vermillion, pattern: 'cross' },
}

function channel(v: number): number {
  const c = v / 255
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}
export function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16)
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255)
}
/** WCAG contrast ratio of two colours. 4.5 is the minimum for text, 3 for graphics. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
