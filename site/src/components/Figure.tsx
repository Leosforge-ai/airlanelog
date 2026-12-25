import type { ReactNode } from 'react'
import { FIGURES } from '../lib/figures.ts'
import { useBase } from '../DataContext.tsx'
import { link } from '../nav.tsx'
import { pct } from '../lib/format.ts'
import type { Meta } from '../lib/types.ts'

/** What a figure type of lib/figures.ts is filled in with, as a list of the kinds with their share of the flights of the window. */
export function FilledStrip({ id, meta, open = false }: { id: string; meta: Meta; open?: boolean }) {
  const spec = FIGURES[id]
  if (!spec) throw new Error(`figure ${id} is not in lib/figures.ts`)
  const kinds = meta.kinds.filter((k) => spec.kinds.includes(k.code))
  const used = kinds.filter((k) => k.window_pct > 0)
  return (
    <details className="disclosure-strip" open={open}>
      <summary>Filled in across the whole window, for this kind of figure ({used.length} kinds in use, share of all {meta.window.legs.toLocaleString('en-GB')} flights of the window; the figure's own shares are shown with it)</summary>
      <ul>
        {kinds.map((k) => (
          <li key={k.code} title={k.text}>
            <span>{link(`/disclosures#${k.code}`, k.title)}</span>
            <span>{k.window_pct === 0 ? 'none' : pct(k.window_pct)}</span>
          </li>
        ))}
      </ul>
      {spec.fuelModel && (
        <p className="general">
          Fuel is modelled. The model was checked against what US airlines report per flight hour, not against measured fuel of single flights. Per-passenger figures use loads that are priors, never measurements.{' '}
          {link('/coverage#fuel-check', 'How it was checked')}
        </p>
      )}
      {spec.intensityRules && <p className="general">Per-passenger figures count only flights that go from one airport to another with a known distance; flights that end where they began, are very short, loop, or lack an observed airport have none. {link('/disclosures#intensity', 'Rules')}</p>}
    </details>
  )
}

/**
 * A figure with its disclosure next to it. The kinds come from lib/figures.ts, the shares and texts from the method block of the published data.
 * The figure title is a heading: level 2 when the figure is a section of its own (the route page), level 3 inside a section.
 */
export default function Figure({ id, children, open = false, level = 3, strip = true }: {
  id: string; children: ReactNode; open?: boolean; level?: 2 | 3
  /** The window-wide strip; leave it off only where an earlier figure of the same page already shows the same kinds. */
  strip?: boolean
}) {
  const spec = FIGURES[id]
  const base = useBase()
  if (!spec) throw new Error(`figure ${id} is not in lib/figures.ts`)
  return (
    <figure className="figure" data-figure={id}>
      <figcaption>{level === 2 ? <h2>{spec.title}</h2> : <h3>{spec.title}</h3>}</figcaption>
      {children}
      {strip && base.status === 'ready' && <FilledStrip id={id} meta={base.meta} open={open} />}
    </figure>
  )
}
