import { PRODUCT_NAME } from '../brand.ts'

/**
 * The logo, in one place. The current mark is public/favicon.svg; the identity is provisional (a Leosforge brand worker is proposing one),
 * so a new mark replaces this file and the favicon, nothing else.
 */
export function Logo({ size = 28, withName = true }: { size?: number; withName?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <img src="/favicon.svg" alt="" width={size} height={size} className="block rounded-[6px]" />
      {withName && <span>{PRODUCT_NAME}</span>}
    </span>
  )
}
