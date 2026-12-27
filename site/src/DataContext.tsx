import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { DataError, loadIndex, loadMeta, loadSearch } from './lib/data.ts'
import type { Meta, SearchFile, SiteIndex } from './lib/types.ts'

export type Base = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; index: SiteIndex; meta: Meta; search: SearchFile }

export const Context = createContext<Base>({ status: 'loading' })

/** Loads the three files every page needs: the index, the method block and the search index. */
export function DataProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<Base>({ status: 'loading' })
  useEffect(() => {
    let cancelled = false
    Promise.all([loadIndex(), loadMeta(), loadSearch()])
      .then(([index, meta, search]) => !cancelled && setState({ status: 'ready', index, meta, search }))
      .catch((e) => !cancelled && setState({ status: 'error', message: e instanceof Error ? e.message : String(e) }))
    return () => { cancelled = true }
  }, [])
  return <Context.Provider value={state}>{children}</Context.Provider>
}

export const useBase = () => useContext(Context)

export function Problem({ message }: { message: string }) {
  return <p className="banner" role="alert"><strong>The data could not be read.</strong> {message} Run <code>airlanelog site-data</code> and reload.</p>
}

/** The base data of the site, or a short message while it loads or when it cannot be read. */
export function WithBase({ children }: { children: (base: Extract<Base, { status: 'ready' }>) => ReactNode }) {
  const base = useBase()
  if (base.status === 'loading') return <p className="muted" role="status">Loading the published data…</p>
  if (base.status === 'error') return <Problem message={base.message} />
  return <>{children(base)}</>
}

/** One more file of the data (a route, a type, an airline, a day), loaded when the page asks for it. */
export function useResource<T>(load: () => Promise<T>, key: string): { status: 'loading' } | { status: 'error'; message: string; missing?: boolean } | { status: 'ready'; data: T } {
  const [state, setState] = useState<{ key: string; value: ReturnType<typeof useResource<T>> }>({ key, value: { status: 'loading' } })
  useEffect(() => {
    let cancelled = false
    setState({ key, value: { status: 'loading' } })
    load()
      .then((data) => !cancelled && setState({ key, value: { status: 'ready', data } }))
      .catch((e) => !cancelled && setState({ key, value: { status: 'error', message: e instanceof Error ? e.message : String(e), missing: e instanceof DataError && e.status === 404 } }))
    return () => { cancelled = true }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  return state.key === key ? state.value : { status: 'loading' }
}

export function WithResource<T>({ resource, children }: { resource: ReturnType<typeof useResource<T>>; children: (data: T) => ReactNode }) {
  if (resource.status === 'loading') return <p className="muted" role="status">Loading…</p>
  if (resource.status === 'error') return resource.missing ? <NotPublished /> : <Problem message={resource.message} />
  return <>{children(resource.data)}</>
}

/** A route, type or airline with no data file (never published, or no longer): a not-found page that search engines drop.
 * The host cannot answer 404 here (one shell serves every key), so the page sets noindex and removes the canonical itself. */
export function NotPublished() {
  useEffect(() => {
    document.head.querySelector('link[rel="canonical"]')?.remove()
    document.head.querySelector('meta[name="robots"]')?.remove()
    const robots = document.createElement('meta')
    robots.name = 'robots'
    robots.content = 'noindex'
    document.head.appendChild(robots)
  }, [])
  return <><h1>Page not found</h1><p>Nothing is published under this address. Start at the <a href="/">home page</a>.</p></>
}
