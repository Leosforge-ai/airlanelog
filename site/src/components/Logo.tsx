import { PRODUCT_NAME } from '../brand.ts'

/**
 * The Leosforge "Cut" logo for Airlanelog (kit/airlanelog/svg, see DESIGN.md): the block with a climbing cut, and the name outlined in Host Grotesk.
 * `tone` says what it sits on. The masthead is dark in both themes, so it always takes the dark files; the footer follows the theme, so it takes both
 * and the style sheet shows one of them (.logo-on-light, .logo-on-dark). The wordmark is part of the drawing; the name is also the image's text.
 * The lockup must stay at least 20 px tall and keep a quarter of its height free on every side (BRAND.md).
 */
export function Logo({ height = 28, tone = 'frame' }: { height?: number; tone?: 'frame' | 'surface' }) {
  const img = (file: 'dark' | 'light', cls: string) => <img src={`/brand/airlanelog-lockup-${file}.svg`} alt={PRODUCT_NAME} height={height} width={Math.round(height * 5.42)} className={`block ${cls}`} style={{ height, width: 'auto' }} />
  return tone === 'frame' ? img('dark', '') : <>{img('light', 'logo-on-light')}{img('dark', 'logo-on-dark')}</>
}
