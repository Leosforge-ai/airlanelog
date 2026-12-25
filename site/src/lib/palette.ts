/**
 * The colours of the site, the same values as the custom properties in styles.css (light and dark), so that the tests can check
 * contrast (WCAG 2.2 AA) and how the colours look to readers with the common colour vision deficiencies. Colour never carries
 * meaning alone: a comparison group is also a word, a symbol and a position on the axis, a bar also a pattern (components/Comparison.tsx).
 */
export interface Theme {
  bg: string
  surface: string
  sunken: string
  ink: string
  ink2: string
  ink3: string
  line: string
  lineStrong: string
  frame: string
  frameInk: string
  frameInk2: string
  sign: string
  signInk: string
  link: string
  lower: string
  lowerTint: string
  same: string
  sameTint: string
  higher: string
  higherTint: string
  note: string
  modelled: string
}

export const LIGHT: Theme = {
  bg: '#f5f6f8', surface: '#ffffff', sunken: '#eceff3', ink: '#12161c', ink2: '#434b57', ink3: '#5b6472', line: '#d9dee5', lineStrong: '#858e9b',
  frame: '#12161c', frameInk: '#f5f6f8', frameInk2: '#b9c0ca', sign: '#ffc72c', signInk: '#12161c', link: '#1a4fc4',
  lower: '#0068a8', lowerTint: '#e3eff8', same: '#6a7380', sameTint: '#eceef1', higher: '#c4520a', higherTint: '#fbeadb', note: '#fff5d1', modelled: '#8a6d00',
}

export const DARK: Theme = {
  bg: '#0e1115', surface: '#161a20', sunken: '#1d222a', ink: '#eceff3', ink2: '#b3bbc6', ink3: '#9aa3af', line: '#2b313a', lineStrong: '#6a7380',
  frame: '#08090c', frameInk: '#eceff3', frameInk2: '#a9b1bc', sign: '#ffc72c', signInk: '#12161c', link: '#8db4ff',
  lower: '#5ab0ea', lowerTint: '#13283a', same: '#8d96a3', sameTint: '#20252c', higher: '#f08a3e', higherTint: '#3a2414', note: '#2a2410', modelled: '#e0b84a',
}

/** Kept for older imports: the light theme's page, card and text colours. */
export const PAGE = LIGHT.bg
export const PANEL = LIGHT.surface
export const TEXT = LIGHT.ink
export const MUTED = LIGHT.ink2

/** The Okabe and Ito palette, for reference. Charts use CHART below, which keeps only colours with 3:1 on both grounds. */
export const OKABE = {
  blue: '#56B4E9',
  orange: '#E69F00',
  green: '#009E73',
  yellow: '#F0E442',
  vermillion: '#D55E00',
  purple: '#CC79A7',
  deepBlue: '#0072B2',
} as const

/** Categorical chart colours that hold 3:1 against the light and the dark card, drawn from Okabe and Ito. */
export const CHART = {
  blue: '#0072B2',
  vermillion: '#D55E00',
  green: '#009E73',
  purple: '#B5629A',
  grey: '#7A8492',
} as const

/**
 * The comparison groups: each is a word, a drawn symbol, a bar pattern and a side of the route median, and only then a colour
 * (components/ui.tsx GroupSymbol, components/Comparison.tsx). tests/palette.test.mjs checks that no two share a symbol or a pattern.
 */
export const GROUP_STYLE = {
  lower: { words: 'clearly lower', symbol: 'triangle-down', pattern: 'solid', side: 'left of the route median' },
  same: { words: 'about the same', symbol: 'ring', pattern: 'hatched', side: 'inside the shaded band' },
  higher: { words: 'clearly higher', symbol: 'triangle-up', pattern: 'dotted', side: 'right of the route median' },
} as const

/** Quality grades A (best) to D, with a pattern each. */
export const GRADE_STYLE: Record<string, { color: string; pattern: 'solid' | 'dots' | 'stripes' | 'cross' }> = {
  A: { color: CHART.blue, pattern: 'solid' },
  B: { color: CHART.green, pattern: 'dots' },
  C: { color: CHART.purple, pattern: 'stripes' },
  D: { color: CHART.vermillion, pattern: 'cross' },
}

function channel(v: number): number {
  const c = v / 255
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}
function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}
export function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map(channel)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
/** WCAG contrast ratio of two colours. 4.5 is the minimum for text, 3 for large text and graphics. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

export type Deficiency = 'protanopia' | 'deuteranopia' | 'tritanopia' | 'achromatopsia'

/** Machado, Oliveira and Fernandes (2009), severity 1.0, applied to linear RGB. Achromatopsia is the luminance alone. */
const MACHADO: Record<Exclude<Deficiency, 'achromatopsia'>, number[][]> = {
  protanopia: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deuteranopia: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  tritanopia: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.3039]],
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v))

/** A colour as a reader with the given deficiency sees it, as linear RGB. */
export function simulate(hex: string, kind: Deficiency): [number, number, number] {
  const lin = rgb(hex).map(channel) as [number, number, number]
  if (kind === 'achromatopsia') {
    const y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return [y, y, y]
  }
  const m = MACHADO[kind]
  return m.map((row) => clamp01(row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2])) as [number, number, number]
}

/** Linear RGB to OKLab (Ottosson 2020). */
export function oklab([r, g, b]: [number, number, number]): [number, number, number] {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ]
}

/** Distance of two colours in OKLab, optionally as seen with a deficiency. 0.1 is a clear difference, under 0.02 hard to tell apart. */
export function distance(a: string, b: string, kind?: Deficiency): number {
  const lin = (hex: string) => (kind ? simulate(hex, kind) : (rgb(hex).map(channel) as [number, number, number]))
  const [p, q] = [oklab(lin(a)), oklab(lin(b))]
  return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2])
}
