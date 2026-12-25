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

/** A figure with its disclosure next to it. The kinds come from lib/figures.ts, the shares and texts from the method block of the published data. */
export default function Figure({ id, children, open = false }: { id: string; children: ReactNode; open?: boolean }) {
  const spec = FIGURES[id]
  const base = useBase()
  if (!spec) throw new Error(`figure ${id} is not in lib/figures.ts`)
  return (
    <figure className="figure" data-figure={id}>
      <figcaption>{spec.title}</figcaption>
      {children}
      {base.status === 'ready' && <FilledStrip id={id} meta={base.meta} open={open} />}
    </figure>
  )
}
