/**
 * The colours of the site, the same values as the custom properties in src/tokens.css (the brand kit, light and dark), so that the tests can check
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
  /** The mark on the page, and on the dark masthead. */
  mark: string
  markFrame: string
  /** The project accent used as text, and as a filled sign with its text colour. */
  accentText: string
  sign: string
  signInk: string
  link: string
  linkHover: string
  focus: string
  lower: string
  lowerTint: string
  same: string
  sameTint: string
  higher: string
  higherTint: string
  note: string
  noteLine: string
  modelled: string
}

/**
 * The colours of src/tokens.css, from the Leosforge brand kit ("Cut", kit/BRAND.md), for the project airlanelog (data-project="airlanelog" on <html>).
 * The neutrals and the project colours come from the kit; the link, focus, comparison-group, note and modelled colours are this site's own
 * (carried through the kit file unchanged).
 */
export const LIGHT: Theme = {
  bg: '#f6f5f2', surface: '#ffffff', sunken: '#ecebe6', ink: '#16171a', ink2: '#55575d', ink3: '#66676a', line: '#e1e0db', lineStrong: '#8c8c89',
  frame: '#16171a', frameInk: '#f6f5f2', frameInk2: '#a2a3a6', mark: '#b38700', markFrame: '#e6b219', accentText: '#816200', sign: '#e6b219', signInk: '#16171a',
  link: '#1a4fc4', linkHover: '#0f3590', focus: '#1a4fc4',
  lower: '#0068a8', lowerTint: '#e3eff8', same: '#6a7380', sameTint: '#eceef1', higher: '#c4520a', higherTint: '#fbeadb', note: '#fff5d1', noteLine: '#d9b443', modelled: '#8a6d00',
}

export const DARK: Theme = {
  bg: '#111214', surface: '#18191c', sunken: '#202125', ink: '#ecebe7', ink2: '#a6a7ab', ink3: '#8a8a8d', line: '#2b2c30', lineStrong: '#656567',
  frame: '#0a0b0c', frameInk: '#ecebe7', frameInk2: '#9a9b9f', mark: '#e6b219', markFrame: '#e6b219', accentText: '#e6b219', sign: '#e6b219', signInk: '#16171a',
  link: '#8db4ff', linkHover: '#b9d0ff', focus: '#8db4ff',
  lower: '#5ab0ea', lowerTint: '#13283a', same: '#8d96a3', sameTint: '#20252c', higher: '#f08a3e', higherTint: '#3a2414', note: '#2a2410', noteLine: '#7a6420', modelled: '#e0b84a',
}

/** Every project accent that tokens.css ships (--lf-*), light and dark, so that the tests cover each shipped colour although this site uses only its own. */
export const PROJECTS: Record<string, { light: Accent; dark: Accent }> = {
  leosforge: { light: { mark: '#b8361f', text: '#b8361f', sign: '#f45c3b', signInk: '#16171a' }, dark: { mark: '#f45c3b', text: '#f45c3b', sign: '#f45c3b', signInk: '#16171a' } },
  sealanelog: { light: { mark: '#2c60c8', text: '#2c60c8', sign: '#4f8ef3', signInk: '#16171a' }, dark: { mark: '#4f8ef3', text: '#4f8ef3', sign: '#4f8ef3', signInk: '#16171a' } },
  airlanelog: { light: { mark: '#b38700', text: '#816200', sign: '#e6b219', signInk: '#16171a' }, dark: { mark: '#e6b219', text: '#e6b219', sign: '#e6b219', signInk: '#16171a' } },
  faretakt: { light: { mark: '#23917a', text: '#1d7160', sign: '#1fcf9c', signInk: '#16171a' }, dark: { mark: '#1fcf9c', text: '#1fcf9c', sign: '#1fcf9c', signInk: '#16171a' } },
  pairsorter: { light: { mark: '#7a3a85', text: '#7a3a85', sign: '#c27aae', signInk: '#16171a' }, dark: { mark: '#c27aae', text: '#c27aae', sign: '#c27aae', signInk: '#16171a' } },
}
export interface Accent { mark: string; text: string; sign: string; signInk: string }

/**
 * The comparison groups: each is a word, a drawn symbol, a bar pattern and a side of the route median, and only then a colour
 * (components/ui.tsx GroupSymbol, components/Comparison.tsx). tests/palette.test.mjs checks that no two share a symbol or a pattern.
 */
export const GROUP_STYLE = {
  lower: { words: 'clearly lower', symbol: 'triangle-down', pattern: 'solid', side: 'left of the route median' },
  same: { words: 'about the same', symbol: 'ring', pattern: 'hatched', side: 'inside the shaded band' },
  higher: { words: 'clearly higher', symbol: 'triangle-up', pattern: 'dotted', side: 'right of the route median' },
} as const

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
