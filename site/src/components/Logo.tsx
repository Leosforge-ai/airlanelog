import { PRODUCT_NAME } from '../brand.ts'

/**
 * The logo, in one place. The current mark is public/favicon.svg; the identity is provisional (a Leosforge brand worker is proposing one),
 * so a new mark replaces this file and the favicon, nothing else. `tone` says what it sits on: the masthead is dark in both themes,
 * the footer follows the theme, so a brand with light and dark marks picks them here.
 */
export function Logo({ size = 28, withName = true, tone: _tone = 'frame' }: { size?: number; withName?: boolean; tone?: 'frame' | 'surface' }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" width={size} height={size} className="block rounded-[6px]" />
      {withName && <span className="font-display">{PRODUCT_NAME}</span>}
    </span>
  )
}
