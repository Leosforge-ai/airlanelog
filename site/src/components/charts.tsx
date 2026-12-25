import { GROUPS } from '../lib/view.ts'
import type { Group } from '../lib/types.ts'
import { OKABE } from '../lib/palette.ts'

/** The table behind a chart, for readers who cannot see it and for everyone who wants the numbers. */
export function ChartData({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="chart-data">
      <summary>Numbers behind this chart</summary>
      <div className="table-wrap" style={{ maxHeight: '16rem' }}>
        <table className="data">
          <caption>{caption}</caption>
          <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </details>
  )
}

export interface RangeRow {
  label: string
  median: number
  p25: number | null
  p75: number | null
  /** Relative uncertainty of the method in percent: drawn as a whisker around the median, never merged with the spread. */
  bandPct: number | null
  group: Group | null
  text: string
}

const nf = (v: number) => (v >= 100 ? v.toFixed(0) : v.toFixed(1))

/**
 * Medians of several figures on one axis. For each row: the middle half of the flights (a bar with a hatch), the median (a diamond), the method band
 * (a thin whisker with end caps, a different thing from the spread) and the written value. A group is a symbol and words, never a colour.
 */
export function RangeChart({ rows, label, unit, width = 760 }: { rows: RangeRow[]; label: string; unit: string; width?: number }) {
  const rowH = 34
  const left = 190
  const right = 250
  const max = Math.max(1, ...rows.map((r) => Math.max(r.p75 ?? r.median, r.median * (1 + (r.bandPct ?? 0) / 100))))
  const x = (v: number) => left + ((width - left - right) * v) / (max * 1.05)
  const height = rows.length * rowH + 46
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * max)
  return (
    <svg className="chart" role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} width="100%" style={{ maxWidth: width }}>
      <defs>
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill={OKABE.deepBlue} /><rect width="2.2" height="6" fill="#071526" /></pattern>
      </defs>
      {ticks.map((t) => (
        <g key={t}><line className="grid" x1={x(t)} x2={x(t)} y1={0} y2={height - 34} /><text className="muted-text" x={x(t)} y={height - 20} textAnchor="middle">{nf(t)}</text></g>
      ))}
      <text className="muted-text" x={left} y={height - 3} fontSize={11}>{unit}</text>
      {rows.map((r, i) => {
        const y = 4 + i * rowH
        const lo = r.bandPct == null ? null : r.median * (1 - r.bandPct / 100)
        const hi = r.bandPct == null ? null : r.median * (1 + r.bandPct / 100)
        return (
          <g key={r.label + i}>
            <text x={left - 8} y={y + 19} textAnchor="end">{r.label}</text>
            {r.p25 != null && r.p75 != null && <rect x={x(r.p25)} y={y + 8} width={Math.max(2, x(r.p75) - x(r.p25))} height={14} fill="url(#hatch)" stroke="#e2e8f0" strokeWidth={1} />}
            {lo != null && hi != null && (
              <g stroke="#f8fafc" strokeWidth={1.4}><line x1={x(lo)} x2={x(hi)} y1={y + 15} y2={y + 15} /><line x1={x(lo)} x2={x(lo)} y1={y + 10} y2={y + 20} /><line x1={x(hi)} x2={x(hi)} y1={y + 10} y2={y + 20} /></g>
            )}
            <polygon points={`${x(r.median)},${y + 6} ${x(r.median) + 7},${y + 15} ${x(r.median)},${y + 24} ${x(r.median) - 7},${y + 15}`} fill="#f8fafc" stroke="#071526" strokeWidth={1.5} />
            <text x={width - right + 8} y={y + 19}>{r.text}{r.group ? `  ${GROUPS[r.group].symbol} ${GROUPS[r.group].text}` : ''}</text>
          </g>
        )
      })}
    </svg>
  )
}

export function RangeLegend() {
  return (
    <p className="muted" style={{ fontSize: '0.85rem' }}>
      How to read it: the <strong>diamond</strong> is the median of the flights, the <strong>hatched bar</strong> is the middle half of the flights (their real spread), the thin
      <strong> whisker</strong> is the uncertainty of the method (shared by all flights, it does not shrink with more flights). ▼ clearly lower, ● about the same, ▲ clearly higher than the route as a whole.
    </p>
  )
}
