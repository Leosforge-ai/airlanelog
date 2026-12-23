import { useMemo, useState, type ReactNode } from 'react'

export interface Col<T> {
  key: string
  head: string
  value: (row: T) => number | string | null
  show: (row: T) => ReactNode
  left?: boolean
}

/** A sortable, searchable table that shows the first rows and the rest on request. Sorting never changes the figures. */
export default function Table<T>({ rows, cols, caption, search, initialSort, pageSize = 25 }: {
  rows: T[]
  cols: Col<T>[]
  caption: string
  search?: (row: T) => string
  initialSort?: { key: string; desc: boolean }
  pageSize?: number
}) {
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState(initialSort ?? { key: cols[0].key, desc: false })
  const [shown, setShown] = useState(pageSize)
  const view = useMemo(() => {
    const q = query.trim().toLowerCase()
    const col = cols.find((c) => c.key === sort.key) ?? cols[0]
    const out = q && search ? rows.filter((r) => search(r).toLowerCase().includes(q)) : rows.slice()
    out.sort((a, b) => {
      const x = col.value(a)
      const y = col.value(b)
      if (x == null) return 1
      if (y == null) return -1
      const d = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))
      return sort.desc ? -d : d
    })
    return out
  }, [rows, cols, query, sort, search])
  return (
    <div>
      {search && (
        <label style={{ display: 'block', margin: '0.3rem 0' }}>
          <span className="muted" style={{ fontSize: '0.9rem' }}>Search </span>
          <input className="search" type="search" value={query} onChange={(e) => { setQuery(e.target.value); setShown(pageSize) }} aria-label={`Search ${caption}`} />
        </label>
      )}
      <div className="table-wrap" role="region" aria-label={caption} tabIndex={0}>
        <table className="data">
          <caption>{caption} ({view.length.toLocaleString('en-GB')} rows)</caption>
          <thead>
            <tr>
              {cols.map((c) => (
                <th key={c.key} scope="col" className={c.left ? 'left' : undefined} aria-sort={sort.key === c.key ? (sort.desc ? 'descending' : 'ascending') : 'none'}>
                  <button onClick={() => setSort({ key: c.key, desc: sort.key === c.key ? !sort.desc : true })}>
                    {c.head}{sort.key === c.key ? (sort.desc ? ' ▼' : ' ▲') : ''}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {view.slice(0, shown).map((r, i) => (
              <tr key={i}>{cols.map((c) => <td key={c.key} className={c.left ? 'left' : undefined}>{c.show(r)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown < view.length && (
        <button className="tabs" style={{ minHeight: 44, margin: '0.5rem 0', padding: '0 1rem', border: '1px solid var(--line)', borderRadius: 999, background: 'transparent', color: '#e2e8f0' }} onClick={() => setShown(shown + pageSize * 4)}>
          Show more ({(view.length - shown).toLocaleString('en-GB')} left)
        </button>
      )}
    </div>
  )
}
