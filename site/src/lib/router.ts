/** A tiny history router: the site is static pages under one index.html (the host rewrites every path to it). */
export const ROUTES = ['/', '/data', '/analysis', '/methodology', '/disclosures', '/sources', '/impressum', '/datenschutz'] as const
export type Route = (typeof ROUTES)[number] | '/404'

export function matchRoute(pathname: string): Route {
  const clean = pathname.replace(/\/+$/, '') || '/'
  return (ROUTES as readonly string[]).includes(clean) ? (clean as Route) : '/404'
}
