import { useId, type ReactNode } from 'react'
import { FactRow, GROUP_WORDS, GroupSymbol, type Group } from './ui.tsx'

/**
 * The comparison block of a route page: aircraft types (or airlines) on one shared axis, sorted into the three groups by their distance from the
 * route median. Position, group heading, symbol and bar pattern each say the group; colour only repeats it. site/DESIGN.md, "Comparison block".
 */

export interface CmpItem {
  key: string
  label: string
  href?: string
  onNavigate?: (href: string) => void
  flights: number
  days: number
  aircraft: number
  /** The figure on the axis (kg per passenger for a route, or g per passenger-km). */
  median: number
  p25: number | null
  p75: number | null
  /** The uncertainty of the method in percent, drawn as a whisker around the median. */
  bandPct: number | null
  group: Group | null
  vsRoutePct: number | null
  /** Second unit shown small under the value, e.g. "103 g/km". */
  secondary?: string
  /** The largest filled-in shares, written out next to the row. */
  fills?: string
  /** Replaces the facts line under the name (flights, days, aircraft). */
  metaText?: ReactNode
}

/** The fields a published cell (TypeCell or OperatorCell of lib/types.ts) has; the adapter below turns them into rows. */
export interface CellLike {
  flights: number
  days: number
  aircraft: number
  compared: boolean
  g_per_pkm: { median: number | null; p25: number | null; p75: number | null }
  method_band_pct: number | null
  group: Group | null
  vs_route_pct: number | null
}

/** Rows for the block from published cells. With a distance, the axis is kg per passenger; without, g per passenger-km. */
export function cmpItems<T extends CellLike>(cells: T[], key: (c: T) => string, label: (c: T) => string, distanceKm: number | null, extra?: (c: T) => Partial<CmpItem>): CmpItem[] {
  const scale = (g: number | null) => (g == null ? null : distanceKm ? (g * distanceKm) / 1000 : g)
  return cells
    .filter((c) => c.compared && c.g_per_pkm.median != null)
    .map((c) => ({
      key: key(c), label: label(c), flights: c.flights, days: c.days, aircraft: c.aircraft,
      median: scale(c.g_per_pkm.median) as number, p25: scale(c.g_per_pkm.p25), p75: scale(c.g_per_pkm.p75),
      bandPct: c.method_band_pct, group: c.group, vsRoutePct: c.vs_route_pct,
      secondary: distanceKm ? `${Math.round(c.g_per_pkm.median as number)} g per km` : undefined,
      ...extra?.(c),
    }))
}

const ORDER: Group[] = ['lower', 'same', 'higher']

interface Scale { x: (v: number) => number; max: number; ticks: number[] }

function makeScale(items: CmpItem[], route: number | null, thresholdPct: number): Scale {
  const hi = Math.max(route == null ? 0 : route * (1 + thresholdPct / 100), ...items.map((i) => Math.max(i.p75 ?? i.median, i.median * (1 + (i.bandPct ?? 0) / 100))))
  const step = niceStep(hi / 4)
  const max = Math.ceil((hi * 1.04) / step) * step
  const ticks: number[] = []
  for (let t = 0; t <= max + 1e-9; t += step) ticks.push(t)
  return { x: (v) => (100 * v) / max, max, ticks }
}

function niceStep(raw: number): number {
  const p = 10 ** Math.floor(Math.log10(raw))
  const f = raw / p
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p
}

const fmt = (v: number) => (v === 0 ? '0' : v >= 100 ? Math.round(v).toLocaleString('en-GB') : v >= 10 ? v.toFixed(0) : v.toFixed(1))

export function ComparisonBlock({ items, routeMedian, thresholdPct, unit, unitShort, label, compact = false, empty }: {
  items: CmpItem[]
  routeMedian: number
  thresholdPct: number
  /** Axis unit in words, e.g. "kg CO2e per passenger, one way (estimate)". */
  unit: string
  /** Unit after the value, e.g. "kg". */
  unitShort: string
  label: string
  compact?: boolean
  empty?: ReactNode
}) {
  const id = useId().replace(/:/g, '')
  const scale = makeScale(items, routeMedian, thresholdPct)
  const groups = ORDER.map((g) => ({ g, rows: items.filter((i) => i.group === g).sort((a, b) => a.median - b.median) }))
  const ungrouped = items.filter((i) => !i.group)
  return (
    <div className="my-6" role="group" aria-label={label}>
      <Patterns id={id} />
      {groups.map(({ g, rows }) => (
        <section key={g} className="cmp-group" aria-label={GROUP_WORDS[g].title}>
          <h3 className="!m-0 !mb-1 flex flex-wrap items-center gap-x-2 text-small font-bold text-ink">
            <GroupSymbol group={g} size={16} />
            <span className="whitespace-nowrap">{GROUP_WORDS[g].title}</span>
            <span className="font-normal text-ink-2">
              {g === 'same' ? `within ${thresholdPct}% of the route` : `more than ${thresholdPct}% ${g === 'lower' ? 'below' : 'above'} the route`}
            </span>
          </h3>
          {rows.length === 0
            ? <p className="!my-0 py-2.5 border-t border-line text-small text-ink-3">None {compact ? 'of the airlines' : 'of the aircraft types'} on this route.</p>
            : rows.map((r) => <Row key={r.key} item={r} scale={scale} route={routeMedian} t={thresholdPct} id={id} unitShort={unitShort} compact={compact} />)}
        </section>
      ))}
      {ungrouped.length > 0 && (
        <section className="cmp-group" aria-label="Not grouped">
          <h3 className="!m-0 !mb-1 text-small font-bold">Not grouped</h3>
          {ungrouped.map((r) => <Row key={r.key} item={r} scale={scale} route={routeMedian} t={thresholdPct} id={id} unitShort={unitShort} compact={compact} />)}
        </section>
      )}
      {items.length === 0 && empty}
      <Axis scale={scale} unit={unit} />
      <CmpLegend id={id} thresholdPct={thresholdPct} />
    </div>
  )
}

function Row({ item: r, scale, route, t, id, unitShort, compact, rank = false }: { item: CmpItem; scale: Scale; route: number | null; t: number; id: string; unitShort: string; compact: boolean; rank?: boolean }) {
  const lo = r.bandPct == null ? null : r.median * (1 - r.bandPct / 100)
  const hi = r.bandPct == null ? null : r.median * (1 + r.bandPct / 100)
  const fill = r.group === 'lower' ? 'var(--c-lower)' : r.group === 'higher' ? `url(#${id}-higher)` : `url(#${id}-same)`
  const stroke = r.group ? `var(--c-${r.group})` : 'var(--c-ink-2)'
  const h = compact ? 30 : 36
  const mid = h / 2
  // A difference that rounds to the threshold itself gets a decimal, so that "−25%" never stands under "more than 25% below".
  const off = r.vsRoutePct == null ? '' : Math.round(Math.abs(r.vsRoutePct)) === t && t > 0 ? Math.abs(r.vsRoutePct).toFixed(1) : `${Math.abs(Math.round(r.vsRoutePct))}`
  const vs = r.vsRoutePct == null ? '' : `${r.vsRoutePct > 0 ? '+' : r.vsRoutePct < 0 ? '−' : '±'}${off}% against the route`
  return (
    <div className={rank ? 'cmp-row cmp-rank' : 'cmp-row'}>
      <div className="cmp-name">
        {r.href ? <a href={r.href} onClick={r.onNavigate ? (e) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; e.preventDefault(); r.onNavigate!(r.href!) } : undefined}>{r.label}</a> : r.label}
      </div>
      <div className="cmp-meta">
        {r.metaText ?? <>{r.flights.toLocaleString('en-GB')} flights · {r.days} days · {r.aircraft} aircraft{vs ? <> · {vs}</> : null}</>}
      </div>
      {r.fills && <div className="cmp-fills">Filled in: {r.fills}</div>}
      <div className="cmp-plot">
        <svg className="chart block w-full" height={h} role="img"
          aria-label={`${r.label}: median ${fmt(r.median)} ${unitShort}${r.p25 != null && r.p75 != null ? `, middle half of the flights ${fmt(r.p25)} to ${fmt(r.p75)}` : ''}${r.bandPct != null ? `, method uncertainty ±${Math.round(r.bandPct)}%` : ''}${r.group ? `, ${GROUP_WORDS[r.group].short}` : ''}.`}>
          {route != null && <>
            <rect x={`${scale.x(route * (1 - t / 100))}%`} width={`${scale.x(route * (2 * t / 100))}%`} y="0" height={h} fill="var(--c-same-tint)" />
            <line x1={`${scale.x(route)}%`} x2={`${scale.x(route)}%`} y1="0" y2={h} stroke="var(--c-ink-3)" strokeWidth="1.5" strokeDasharray="3 3" />
          </>}
          {route == null && scale.ticks.map((tk) => <line key={tk} x1={`${scale.x(tk)}%`} x2={`${scale.x(tk)}%`} y1="0" y2={h} className="grid" />)}
          {lo != null && hi != null && (
            <g stroke="var(--c-ink)" strokeWidth="1.5">
              <line x1={`${scale.x(lo)}%`} x2={`${scale.x(hi)}%`} y1={mid} y2={mid} />
              <line x1={`${scale.x(lo)}%`} x2={`${scale.x(lo)}%`} y1={mid - 6} y2={mid + 6} />
              <line x1={`${scale.x(hi)}%`} x2={`${scale.x(hi)}%`} y1={mid - 6} y2={mid + 6} />
            </g>
          )}
          {r.p25 != null && r.p75 != null && (
            <rect x={`${scale.x(r.p25)}%`} width={`${Math.max(0.6, scale.x(r.p75) - scale.x(r.p25))}%`} y={mid - 7} height="14" rx="2" fill={fill} stroke={stroke} strokeWidth="1.5" />
          )}
          <svg x={`${scale.x(r.median)}%`} y={mid} overflow="visible">
            <path d="M0 -8 L4.5 0 L0 8 L-4.5 0 Z" fill="var(--c-ink)" stroke="var(--c-surface)" strokeWidth="1.5" />
          </svg>
        </svg>
      </div>
      <div className="cmp-value">
        <span className={`${compact ? 'text-[1.125rem]' : 'text-[1.375rem]'} font-extrabold text-ink`}>{fmt(r.median)}</span>
        <span className="text-small font-semibold text-ink-2"> {unitShort}</span>
        {r.secondary && <span className="block text-caption text-ink-3">{r.secondary}</span>}
      </div>
    </div>
  )
}

function Patterns({ id }: { id: string }) {
  return (
    <svg width="0" height="0" className="absolute" aria-hidden="true">
      <defs>
        <pattern id={`${id}-same`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="5" height="5" fill="var(--c-surface)" /><rect width="1.6" height="5" fill="var(--c-same)" />
        </pattern>
        <pattern id={`${id}-higher`} width="6" height="6" patternUnits="userSpaceOnUse">
          <rect width="6" height="6" fill="var(--c-higher)" /><circle cx="3" cy="3" r="1.15" fill="var(--c-surface)" />
        </pattern>
      </defs>
    </svg>
  )
}

function Axis({ scale, unit }: { scale: Scale; unit: string }) {
  return (
    <div className="cmp-axis border-t border-line-strong" aria-hidden="true">
      <svg className="chart w-full" height="34">
        {scale.ticks.map((t) => (
          <g key={t}>
            <line x1={`${scale.x(t)}%`} x2={`${scale.x(t)}%`} y1="0" y2="5" className="axis" />
            <text x={`${scale.x(t)}%`} y="19" textAnchor={t === 0 ? 'start' : t >= scale.max ? 'end' : 'middle'} className="muted-text">{fmt(t)}</text>
          </g>
        ))}
        <text x="0" y="33" className="muted-text" fontSize="11.5">{unit}</text>
      </svg>
    </div>
  )
}

/**
 * A ranking on one axis, in the order given: the same rows as the comparison block, without groups or a route median. For types and airlines
 * inside one distance band, where neighbours closer than the threshold are to be read as about the same (the page says so above it).
 */
export function RankBlock({ items, unit, unitShort, label }: { items: CmpItem[]; unit: string; unitShort: string; label: string }) {
  const id = useId().replace(/:/g, '')
  const scale = makeScale(items, null, 0)
  return (
    <div className="my-6" role="group" aria-label={label}>
      <Patterns id={id} />
      <ol className="!list-none !p-0 !m-0">
        {items.map((r, i) => (
          <li key={r.key} className="!m-0 !max-w-none relative">
            <span className="sr-only">{i + 1}. </span>
            <Row item={r} scale={scale} route={null} t={0} id={id} unitShort={unitShort} compact rank />
          </li>
        ))}
      </ol>
      <Axis scale={scale} unit={unit} />
      <div className="legend" aria-label="How to read the chart">
        <span><svg width="16" height="18" aria-hidden="true"><path d="M8 1 L12.5 9 L8 17 L3.5 9 Z" fill="var(--c-ink)" /></svg>median of the flights</span>
        <span><svg width="26" height="12" aria-hidden="true"><rect x="1" y="1" width="24" height="10" rx="2" fill={`url(#${id}-same)`} stroke="var(--c-ink-2)" strokeWidth="1.5" /></svg>middle half of the flights</span>
        <span><svg width="26" height="12" aria-hidden="true"><g stroke="var(--c-ink)" strokeWidth="1.5"><line x1="1" x2="25" y1="6" y2="6" /><line x1="1" x2="1" y1="0" y2="12" /><line x1="25" x2="25" y1="0" y2="12" /></g></svg>uncertainty of the method</span>
      </div>
    </div>
  )
}

function CmpLegend({ id, thresholdPct }: { id: string; thresholdPct: number }) {
  return (
    <div className="legend" aria-label="How to read the chart">
      <span><svg width="16" height="18" aria-hidden="true"><path d="M8 1 L12.5 9 L8 17 L3.5 9 Z" fill="var(--c-ink)" /></svg>median of the flights</span>
      <span><svg width="26" height="12" aria-hidden="true"><rect x="1" y="1" width="24" height="10" rx="2" fill={`url(#${id}-same)`} stroke="var(--c-same)" strokeWidth="1.5" /></svg>middle half of the flights</span>
      <span><svg width="26" height="12" aria-hidden="true"><g stroke="var(--c-ink)" strokeWidth="1.5"><line x1="1" x2="25" y1="6" y2="6" /><line x1="1" x2="1" y1="0" y2="12" /><line x1="25" x2="25" y1="0" y2="12" /></g></svg>uncertainty of the method</span>
      <span><svg width="26" height="14" aria-hidden="true"><rect width="26" height="14" fill="var(--c-same-tint)" /><line x1="13" x2="13" y1="0" y2="14" stroke="var(--c-ink-3)" strokeWidth="1.5" strokeDasharray="3 3" /></svg>route median and ±{thresholdPct}%</span>
    </div>
  )
}

/**
 * The headline of a route page: one figure, large, with its spread and uncertainty under it in words and as a strip, and the facts behind it.
 */
export function HeadlineFigure({ value, unit, qualifier, p25, p75, bandPct, facts, prefix, suffix, stats = true, children }: {
  value: number
  unit: ReactNode
  qualifier: ReactNode
  p25: number | null
  p75: number | null
  bandPct: number | null
  /** Small facts under the figure, as [value, label] pairs, or a sentence. */
  facts: [ReactNode, ReactNode][] | ReactNode
  /** A word before the figure ("About") and a note after the unit ("(an estimate)"). */
  prefix?: ReactNode
  suffix?: ReactNode
  /** Show the middle half and the method uncertainty as two labelled values; off when the qualifier already says them in words. */
  stats?: boolean
  children?: ReactNode
}) {
  const max = Math.max(p75 ?? value, value * (1 + (bandPct ?? 0) / 100)) * 1.15
  const x = (v: number) => `${(100 * v) / max}%`
  const lo = bandPct == null ? null : value * (1 - bandPct / 100)
  const hi = bandPct == null ? null : value * (1 + bandPct / 100)
  return (
    <div className="card">
      <p className="!m-0 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        {prefix && <span className="text-lead font-bold text-ink-2">{prefix}</span>}
        <span className="font-display text-figure font-extrabold text-ink">{fmt(value)}</span>
        <span className="text-lead font-bold text-ink leading-tight">{unit}</span>
        {suffix && <span className="text-small font-semibold text-ink-2">{suffix}</span>}
      </p>
      <p className="!mt-1 !mb-0 text-small text-ink-2">{qualifier}</p>
      {stats && <dl className="mt-5 grid gap-x-8 gap-y-3 sm:grid-cols-2 text-small m-0">
        {p25 != null && p75 != null && (
          <div><dt className="text-ink-2">Most flights (the middle half)</dt><dd className="m-0 text-lead font-bold text-ink tabular-nums">{fmt(p25)} to {fmt(p75)}</dd></div>
        )}
        {bandPct != null && (
          <div><dt className="text-ink-2">Uncertainty of the method</dt><dd className="m-0 text-lead font-bold text-ink tabular-nums">±{Math.round(bandPct)}%{lo != null && hi != null ? <span className="text-small font-semibold text-ink-2"> ({fmt(lo)} to {fmt(hi)})</span> : null}</dd></div>
        )}
      </dl>}
      <svg className="chart block w-full mt-3" height={stats ? 30 : 44} aria-hidden="true">
        <line x1="0" x2="100%" y1="15" y2="15" className="grid" />
        {p25 != null && p75 != null && <rect x={x(p25)} width={`${(100 * (p75 - p25)) / max}%`} y="9" height="12" rx="2" fill="var(--c-same-tint)" stroke="var(--c-ink-2)" strokeWidth="1.5" />}
        {lo != null && hi != null && (
          <g stroke="var(--c-ink)" strokeWidth="1.5"><line x1={x(lo)} x2={x(hi)} y1="15" y2="15" /><line x1={x(lo)} x2={x(lo)} y1="8" y2="22" /><line x1={x(hi)} x2={x(hi)} y1="8" y2="22" /></g>
        )}
        <svg x={x(value)} y="15" overflow="visible"><path d="M0 -10 L8 0 L0 10 L-8 0 Z" fill="var(--c-ink)" stroke="var(--c-surface)" strokeWidth="2" /></svg>
        {!stats && p25 != null && p75 != null && (
          <g className="muted-text" fontSize="12">
            <text x={x(p25)} y="40" textAnchor="end" className="muted-text">{fmt(p25)}</text>
            <text x={x(p75)} y="40" className="muted-text">{fmt(p75)}</text>
          </g>
        )}
      </svg>
      <div className="mt-4 pt-4 border-t border-line">{Array.isArray(facts) ? <FactRow items={facts as [ReactNode, ReactNode][]} /> : <div className="text-small text-ink-2 [&_p]:m-0 [&_strong]:text-ink">{facts}</div>}</div>
      {children}
    </div>
  )
}

/** Types or airlines that fly the route but are not compared, listed apart with the reason, never ranked. */
export function NotCompared({ title, intro, items }: { title: string; intro?: ReactNode; items: { key: string; label: ReactNode; flights: number; reason: string }[] }) {
  if (!items.length) return null
  return (
    <section className="mt-6 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4 sm:p-5" aria-label={title}>
      <h3 className="!m-0 text-small font-bold">{title}</h3>
      {intro && <p className="!mt-1 !mb-2 text-small text-ink-2">{intro}</p>}
      <ul className="!list-none !p-0 !m-0">
        {items.map((i) => (
          <li key={i.key} className="!my-0 py-2 border-t border-line first:border-t-0 text-small grid sm:grid-cols-[13rem_1fr] gap-x-4">
            <span className="font-bold">{i.label} <span className="font-normal text-ink-3">· {i.flights} flights</span></span>
            <span className="text-ink-2">{i.reason}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
