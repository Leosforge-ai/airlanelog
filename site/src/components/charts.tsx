import { useId, type ReactNode } from 'react'
import { GRADE_STYLE, OKABE } from '../lib/palette.ts'

/** Fill patterns, so that no chart depends on colour alone. Each id gets the chart's own prefix. */
export function PatternDefs({ prefix }: { prefix: string }) {
  const colors = { ...Object.fromEntries(Object.entries(GRADE_STYLE).map(([g, s]) => [g, s.color])) }
  return (
    <defs>
      {Object.entries(colors).map(([grade, color]) => (
        <g key={grade}>
          <pattern id={`${prefix}-dots-${grade}`} width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill={color} /><circle cx="3" cy="3" r="1.4" fill="#071526" /></pattern>
          <pattern id={`${prefix}-stripes-${grade}`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="6" height="6" fill={color} /><rect width="2.4" height="6" fill="#071526" /></pattern>
          <pattern id={`${prefix}-cross-${grade}`} width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" fill={color} /><path d="M0 0L6 6M6 0L0 6" stroke="#071526" strokeWidth="1.3" /></pattern>
        </g>
      ))}
    </defs>
  )
}

export function gradeFill(prefix: string, grade: string): string {
  const s = GRADE_STYLE[grade]
  return s.pattern === 'solid' ? s.color : `url(#${prefix}-${s.pattern}-${grade})`
}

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

export interface BarRow {
  label: string
  value: number
  low?: number | null
  high?: number | null
  text: string
  /** Second line, for example the share of partial legs. */
  note?: string
}

/** Horizontal bars with the value written at the end of each bar, and the low to high range as a whisker with end caps. */
export function HBar({ rows, label, color = OKABE.deepBlue, labelWidth = 150, width = 760 }: { rows: BarRow[]; label: string; color?: string; labelWidth?: number; width?: number }) {
  const rowH = 30
  const right = 190
  const max = Math.max(1, ...rows.map((r) => Math.max(r.value, r.high ?? 0)))
  const x = (v: number) => labelWidth + ((width - labelWidth - right) * v) / max
  const height = rows.length * rowH + 8
  return (
    <svg className="chart" role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} width="100%" style={{ maxWidth: width }}>
      <line className="axis" x1={labelWidth} x2={labelWidth} y1={0} y2={height} />
      {rows.map((r, i) => {
        const y = 4 + i * rowH
        return (
          <g key={r.label}>
            <text x={labelWidth - 8} y={y + 17} textAnchor="end">{r.label}</text>
            <rect x={labelWidth} y={y + 3} width={Math.max(1, x(r.value) - labelWidth)} height={16} fill={color} stroke="#e2e8f0" strokeWidth={1} />
            {r.low != null && r.high != null && (
              <g stroke="#f8fafc" strokeWidth={2}>
                <line x1={x(r.low)} x2={x(r.high)} y1={y + 11} y2={y + 11} />
                <line x1={x(r.low)} x2={x(r.low)} y1={y + 5} y2={y + 17} />
                <line x1={x(r.high)} x2={x(r.high)} y1={y + 5} y2={y + 17} />
              </g>
            )}
            <text x={x(Math.max(r.value, r.high ?? 0)) + 8} y={y + 17}>{r.text}</text>
          </g>
        )
      })}
    </svg>
  )
}

export interface Column {
  from: number
  to: number
  count: number
}

/** A histogram. The y axis starts at zero, the bin edges are labelled, the count is written on each column. */
export function Columns({ bins, label, xLabel, formatEdge, color = OKABE.deepBlue, marks = [] }: {
  bins: Column[]
  label: string
  xLabel: string
  formatEdge: (v: number) => string
  color?: string
  marks?: { at: number; text: string }[]
}) {
  const width = 760
  const height = 260
  const left = 54
  const bottom = 46
  const top = 18
  const max = Math.max(1, ...bins.map((b) => b.count))
  const bw = (width - left - 10) / bins.length
  const lo = bins[0].from
  const hi = bins[bins.length - 1].to
  const xAt = (v: number) => left + ((v - lo) / (hi - lo)) * (width - left - 10)
  const ticks = [0, 0.5, 1].map((f) => Math.round(max * f))
  return (
    <svg className="chart" role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} width="100%" style={{ maxWidth: width }}>
      {ticks.map((t) => {
        const y = height - bottom - ((height - bottom - top) * t) / max
        return <g key={t}><line className="grid" x1={left} x2={width - 10} y1={y} y2={y} /><text className="muted-text" x={left - 6} y={y + 4} textAnchor="end">{t.toLocaleString('en-GB')}</text></g>
      })}
      {bins.map((b, i) => {
        const h = ((height - bottom - top) * b.count) / max
        return <rect key={i} x={left + i * bw + 1} y={height - bottom - h} width={Math.max(1, bw - 2)} height={h} fill={color} stroke="#e2e8f0" strokeWidth={0.6} />
      })}
      <line className="axis" x1={left} x2={width - 10} y1={height - bottom} y2={height - bottom} />
      {[0, Math.floor(bins.length / 2), bins.length].map((i) => (
        <text key={i} x={left + i * bw} y={height - bottom + 16} textAnchor="middle">{formatEdge(i === bins.length ? hi : bins[i].from)}</text>
      ))}
      <text className="muted-text" x={(left + width) / 2} y={height - 6} textAnchor="middle">{xLabel}</text>
      {marks.map((m, i) => (
        <g key={m.text}>
          <line x1={xAt(m.at)} x2={xAt(m.at)} y1={top} y2={height - bottom} stroke="#f8fafc" strokeWidth={2} strokeDasharray={i % 2 ? '2 4' : '8 4'} />
          <text x={xAt(m.at) + 4} y={top + 10 + i * 14}>{m.text}</text>
        </g>
      ))}
    </svg>
  )
}

export interface Segment {
  key: string
  label: string
  value: number
  fill: string
}

/** One stacked bar of shares. Each segment carries its letter and percentage as text, and a pattern. */
export function Stack({ segments, label }: { segments: Segment[]; label: string }) {
  const width = 760
  const total = segments.reduce((a, s) => a + s.value, 0) || 1
  let at = 0
  return (
    <svg className="chart" role="img" aria-label={label} viewBox={`0 0 ${width} 56`} width="100%" style={{ maxWidth: width }}>
      {segments.map((s) => {
        const w = (width * s.value) / total
        const x0 = at
        at += w
        return (
          <g key={s.key}>
            <rect x={x0} y={4} width={Math.max(0, w)} height={30} fill={s.fill} stroke="#e2e8f0" strokeWidth={1} />
            {w > 38 && <text x={x0 + w / 2} y={52} textAnchor="middle">{s.key} {((100 * s.value) / total).toFixed(0)}%</text>}
          </g>
        )
      })}
    </svg>
  )
}

export function Legend({ children }: { children: ReactNode }) {
  return <div className="legend">{children}</div>
}

export function Swatch({ fill, prefix, pattern, children }: { fill: string; prefix?: string; pattern?: string; children: ReactNode }) {
  const id = useId()
  return (
    <span>
      <svg width="22" height="14" aria-hidden="true">
        {prefix && <PatternDefs prefix={`${prefix}${id}`} />}
        <rect width="22" height="14" fill={pattern ? `url(#${prefix}${id}-${pattern})` : fill} stroke="#e2e8f0" strokeWidth="1" />
      </svg>
      {children}
    </span>
  )
}
