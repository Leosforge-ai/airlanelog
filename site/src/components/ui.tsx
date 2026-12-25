import { useId, type ReactNode } from 'react'

/**
 * The shared pieces of the AirLaneLog design system (site/DESIGN.md). Pages compose these and the classes of styles.css;
 * no page sets its own colours or sizes.
 */

export type Group = 'lower' | 'same' | 'higher'

export const GROUP_WORDS: Record<Group, { title: string; short: string }> = {
  lower: { title: 'Clearly lower', short: 'clearly lower' },
  same: { title: 'About the same', short: 'about the same' },
  higher: { title: 'Clearly higher', short: 'clearly higher' },
}

/** The symbol of a group, drawn: a triangle down, a circle, a triangle up. Shape and word carry the meaning, colour only repeats it. */
export function GroupSymbol({ group, size = 14 }: { group: Group; size?: number }) {
  const fill = `var(--c-${group})`
  return (
    <svg width={size} height={size} viewBox="0 0 14 14" aria-hidden="true" className="flex-none">
      {group === 'lower' && <path d="M1.5 3h11L7 12.5z" fill={fill} />}
      {group === 'same' && <circle cx="7" cy="7" r="4.6" fill="var(--c-surface)" stroke={fill} strokeWidth="2.4" />}
      {group === 'higher' && <path d="M1.5 11h11L7 1.5z" fill={fill} />}
    </svg>
  )
}

/** A group as symbol and words, for tables and value columns. */
export function GroupMark({ group, children }: { group: Group | null; children?: ReactNode }) {
  if (!group) return <span className="text-caption text-ink-3">not compared</span>
  return (
    <span className="inline-flex items-center gap-1.5 text-caption font-bold text-ink whitespace-nowrap">
      <GroupSymbol group={group} />
      {children ?? GROUP_WORDS[group].short}
    </span>
  )
}

/** The head of a page: where the reader is, the title, and one or two sentences that answer or frame the page's question. */
export function PageHeader({ trail, title, lead, children }: { trail?: ReactNode; title: ReactNode; lead?: ReactNode; children?: ReactNode }) {
  return (
    <header className="mb-8">
      {trail && <nav aria-label="You are here" className="mb-3 text-small text-ink-2">{trail}</nav>}
      <h1 className="text-title font-extrabold text-ink m-0">{title}</h1>
      {lead && <p className="lead mt-3 mb-0">{lead}</p>}
      {children}
    </header>
  )
}

/**
 * A route set like an airport direction sign: the codes large on the yellow sign, the cities under them. The arrow says the direction;
 * a pair of arrows says both directions.
 */
export function RouteSign({ from, to, fromCity, toCity, both = false, size = 'large' }: {
  from: string; to: string; fromCity?: string; toCity?: string; both?: boolean; size?: 'large' | 'small'
}) {
  const large = size === 'large'
  return (
    <div className={`inline-flex items-stretch rounded-[var(--radius-control)] bg-sign text-sign-ink ${large ? 'px-4 py-2.5 gap-3 sm:px-5 sm:gap-4' : 'px-2.5 py-1 gap-2'}`}
      role="img" aria-label={`${fromCity ?? from} ${both ? 'and' : 'to'} ${toCity ?? to}`}>
      <SignEnd code={from} city={fromCity} large={large} />
      <svg viewBox="0 0 32 20" className={`self-center flex-none ${large ? 'w-8 sm:w-10' : 'w-5'}`} aria-hidden="true">
        {both
          ? <g fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="square"><path d="M3 7h25M22 2l6 5M29 13H4M10 18l-6-5" /></g>
          : <g fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="square"><path d="M2 10h26M20 3l8 7-8 7" /></g>}
      </svg>
      <SignEnd code={to} city={toCity} large={large} />
    </div>
  )
}

function SignEnd({ code, city, large }: { code: string; city?: string; large: boolean }) {
  return (
    <span className="flex flex-col justify-center leading-none">
      <span className={`font-display font-extrabold tracking-[0.02em] ${large ? 'text-[1.75rem] sm:text-[2.25rem]' : 'text-[0.95rem]'}`}>{code}</span>
      {city && large && <span className="mt-1 text-caption font-semibold opacity-80">{city}</span>}
    </span>
  )
}

/** A note to read before the figures. tone="caution" for limits of the data, "plain" for asides. */
export function Note({ title, children, tone = 'caution' }: { title?: ReactNode; children: ReactNode; tone?: 'caution' | 'plain' }) {
  return (
    <div className={`note ${tone === 'plain' ? 'note-plain' : ''}`} role="note">
      {title && <strong className="block mb-0.5">{title}</strong>}
      {children}
    </div>
  )
}

/** A disclosure that reads as part of the page: a clear label, closed or open, the detail behind it. */
export function Disclosure({ summary, children, open = false }: { summary: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <details className="disclosure-strip" open={open}>
      <summary>{summary}</summary>
      <div className="text-small text-ink-2 [&_p]:my-2 [&_p]:max-w-[var(--container-read)]">{children}</div>
    </details>
  )
}

/** A share as a thin bar with its number, so that 100% and 0.5% look different at a glance. */
export function Meter({ pct, label, text }: { pct: number; label?: string; text?: string }) {
  const w = Math.max(0, Math.min(100, pct))
  return (
    <span className="inline-flex items-center gap-2 justify-end" title={label}>
      <span className="relative inline-block h-1.5 w-12 sm:w-16 rounded-full bg-sunken overflow-hidden" aria-hidden="true">
        <span className="absolute inset-y-0 left-0 rounded-full bg-ink-2" style={{ width: `${w}%`, minWidth: w > 0 ? 2 : 0 }} />
      </span>
      <span className="min-w-12 text-right font-bold tabular-nums">{text ?? fmtPct(pct)}</span>
    </span>
  )
}

export const fmtPct = (v: number) => (v >= 99.95 ? '100%' : v >= 10 ? `${v.toFixed(0)}%` : v > 0 && v < 0.1 ? '<0.1%' : `${v.toFixed(1)}%`)

/** A row of small facts: number first, word after, separated quietly. */
export function FactRow({ items }: { items: [ReactNode, ReactNode][] }) {
  return (
    <dl className="flex flex-wrap gap-x-5 gap-y-1 m-0 text-small text-ink-2">
      {items.map(([value, label], i) => (
        <div key={i} className="flex gap-1.5 items-baseline">
          <dt className="sr-only">{typeof label === 'string' ? label : ''}</dt>
          <dd className="m-0"><strong className="text-ink tabular-nums">{value}</strong> {label}</dd>
        </div>
      ))}
    </dl>
  )
}

export interface FillRow { code: string; title: string; pct: number; text?: string }

/**
 * What is filled in for a figure, set like a facts label: the kinds assumed for every flight of the window first (part of the method), then
 * everything filled in for these flights, each with its share and a bar, even at 100%. Nothing is hidden; the list is open by default.
 */
export function FilledInLabel({ rows, extra = [], universal, footer, open = true, heading = 'What is filled in' }: {
  rows: FillRow[]; extra?: FillRow[]
  /** Codes of the kinds assumed for every flight of the window (window share 100%): method, not gaps. Everything else is listed with its share. */
  universal: Set<string>
  footer?: ReactNode; open?: boolean; heading?: string
}) {
  const all = [...rows, ...extra].filter((r) => r.pct > 0)
  const every = all.filter((r) => universal.has(r.code))
  const some = all.filter((r) => !universal.has(r.code)).sort((a, b) => b.pct - a.pct)
  return (
    <details className="disclosure-strip" open={open}>
      <summary>
        <span>{heading}</span>
        <span className="ml-auto text-caption font-semibold text-ink-2">{some.length} filled in here, {every.length} assumed for every flight</span>
      </summary>
      {every.length > 0 && (
        <p className="general !mt-1">
          <strong className="text-ink">Assumed for every flight of the site:</strong> {every.map((r) => r.title.charAt(0).toLowerCase() + r.title.slice(1)).join('; ')}. These are part of the method, not gaps in the data.
        </p>
      )}
      {some.length > 0 && (
        <>
          <p className="general !mb-0"><strong className="text-ink">Filled in here</strong> (share of these flights):</p>
          <ul className="!grid-cols-1">
            {some.map((r) => (
              <li key={r.code} title={r.text}><span>{r.title}</span><Meter pct={r.pct} label={`${fmtPct(r.pct)} of the flights`} /></li>
            ))}
          </ul>
        </>
      )}
      {footer && <div className="general">{footer}</div>}
    </details>
  )
}

/**
 * The part of a route filled in over the ocean, drawn as a track: seen, filled in (dashed, not seen), seen. The share is the median of the flights.
 */
export function OceanGap({ from, to, medianPct, p95Pct, title, children }: { from: string; to: string; medianPct: number; p95Pct?: number | null; title?: ReactNode; children?: ReactNode }) {
  const id = useId()
  const gap = Math.max(5, Math.min(90, medianPct))
  const start = (100 - gap) / 2
  return (
    <section className="card my-6" aria-labelledby={`${id}-h`}>
      <h3 id={`${id}-h`} className="!mt-0 !mb-1 text-[1.125rem] font-bold">{title ?? `About ${Math.round(medianPct)}% of this route is modelled, not seen`}</h3>
      <svg viewBox="0 0 400 44" className="w-full max-w-[34rem] my-3" role="img"
        aria-label={`Track from ${from} to ${to}: the middle ${Math.round(medianPct)}% of the distance has no positions and is filled in.`}>
        <line x1="4" x2={4 + 3.92 * start} y1="18" y2="18" stroke="var(--c-ink)" strokeWidth="4" strokeLinecap="round" />
        <line x1={4 + 3.92 * start} x2={4 + 3.92 * (start + gap)} y1="18" y2="18" stroke="var(--c-modelled)" strokeWidth="3" strokeDasharray="2 7" strokeLinecap="round" />
        <line x1={4 + 3.92 * (start + gap)} x2="396" y1="18" y2="18" stroke="var(--c-ink)" strokeWidth="4" strokeLinecap="round" />
        <text x="4" y="40" className="fill-ink" fontSize="12" fontWeight="700">{from} · seen</text>
        <text x="200" y="40" textAnchor="middle" fill="var(--c-modelled)" fontSize="12" fontWeight="700">filled in, {Math.round(medianPct)}%</text>
        <text x="396" y="40" textAnchor="end" className="fill-ink" fontSize="12" fontWeight="700">seen · {to}</text>
      </svg>
      <div className="text-small text-ink-2 [&_p]:my-2">
        {children ?? (
          <p>
            No positions were received for about {Math.round(medianPct)}% of the distance of the typical flight{p95Pct != null ? ` (up to ${Math.round(p95Pct)}% for one flight in twenty)` : ''}, mostly over the ocean.
            That stretch is filled in as a straight flight at the speeds before and after it, without wind or the real ocean track, and the uncertainty is widened for it.
          </p>
        )}
      </div>
    </section>
  )
}

/** A section of a page with its heading and an optional one-line explanation. More space above than below. */
export function Section({ title, intro, children, id }: { title: ReactNode; intro?: ReactNode; children: ReactNode; id?: string }) {
  return (
    <section className="mt-14 first:mt-0" id={id} aria-labelledby={id ? `${id}-h` : undefined}>
      <h2 id={id ? `${id}-h` : undefined} className="!mt-0 !mb-2">{title}</h2>
      {intro && <p className="!mt-0 text-ink-2">{intro}</p>}
      {children}
    </section>
  )
}
