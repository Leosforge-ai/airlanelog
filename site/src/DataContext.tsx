import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import { loadDay, loadIndex } from './lib/data.ts'
import type { DayData, DayEntry, SiteIndex } from './lib/types.ts'

export type State = { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; index: SiteIndex; entry: DayEntry; data: DayData }

const Context = createContext<{ state: State; selectDay: (day: string) => void }>({ state: { status: 'loading' }, selectDay: () => {} })

export function DataProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: 'loading' })
  const [wanted, setWanted] = useState<string | null>(null)
  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const index = await loadIndex()
        if (!index.days.length) throw new Error('No published day.')
        const entry = index.days.find((d) => d.day === wanted) ?? index.days[index.days.length - 1]
        const data = await loadDay(entry)
        if (!cancelled) setState({ status: 'ready', index, entry, data })
      } catch (error) {
        if (!cancelled) setState({ status: 'error', message: error instanceof Error ? error.message : String(error) })
      }
    })()
    return () => {
      cancelled = true
    }
  }, [wanted])
  return <Context.Provider value={{ state, selectDay: setWanted }}>{children}</Context.Provider>
}

export const useData = () => useContext(Context)

/** The data of the chosen day, or a short message while it loads or when it cannot be read. */
export function WithDay({ children }: { children: (data: DayData, index: SiteIndex) => ReactNode }) {
  const { state } = useData()
  if (state.status === 'loading') return <p className="muted" role="status">Loading the published data…</p>
  if (state.status === 'error')
    return <p className="banner" role="alert"><strong>The data could not be read.</strong> {state.message} Run <code>airlanelog site-data</code> and reload.</p>
  return <>{children(state.data, state.index)}</>
}
