/** A tiny history router: the site is static pages under one index.html (the host rewrites every path to it). */
export const STATIC_ROUTES = ['/', '/types', '/airlines', '/coverage', '/methodology', '/disclosures', '/sources', '/impressum', '/datenschutz', '/contact', '/contact/sent', '/contact/error', '/design', '/design/route'] as const

export type Match =
  | { name: (typeof STATIC_ROUTES)[number] }
  | { name: 'route' | 'type' | 'airline'; param: string }
  | { name: '/404' }

const CODE = /^[A-Za-z0-9]{2,6}$/

export function matchRoute(pathname: string): Match {
  const clean = pathname.replace(/\/+$/, '') || '/'
  if ((STATIC_ROUTES as readonly string[]).includes(clean)) return { name: clean as (typeof STATIC_ROUTES)[number] }
  const route = /^\/route\/([A-Z0-9]{3,5}-[A-Z0-9]{3,5})$/.exec(clean)
  if (route) return { name: 'route', param: route[1] }
  const type = /^\/type\/([A-Z0-9]{2,5})$/.exec(clean)
  if (type && CODE.test(type[1])) return { name: 'type', param: type[1] }
  const airline = /^\/airline\/([A-Z0-9]{2,4})$/.exec(clean)
  if (airline && CODE.test(airline[1])) return { name: 'airline', param: airline[1] }
  return { name: '/404' }
}

export const routePath = (key: string) => `/route/${key}`
export const typePath = (code: string) => `/type/${code}`
export const airlinePath = (code: string) => `/airline/${code}`
