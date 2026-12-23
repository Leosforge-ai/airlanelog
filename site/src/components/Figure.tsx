import type { ReactNode } from 'react'
import { FIGURES } from '../lib/figures.ts'
import { useData } from '../DataContext.tsx'
import { link } from '../nav.tsx'
import { pct } from '../lib/format.ts'

/**
 * A figure with its disclosure next to it. The kinds of filled-in values that can change it are listed with their share of
 * the legs of the day, the fuel model caveat goes with every emission figure, and so does the rule for flights that cannot
 * be modelled. The list comes from lib/figures.ts, the numbers and texts from the disclosure block of the published data.
 */
export default function Figure({ id, children }: { id: string; children: ReactNode }) {
  const spec = FIGURES[id]
  const { state } = useData()
  if (!spec) throw new Error(`figure ${id} is not in lib/figures.ts`)
  const block = state.status === 'ready' ? state.data.summary.disclosure : null
  const kinds = block ? block.kinds.filter((k) => spec.kinds.includes(k.code)) : []
  const spoof = block?.general.find((g) => g.includes('spoofed or jammed'))
  return (
    <figure className="figure" data-figure={id}>
      <figcaption>{spec.title}</figcaption>
      {children}
      <details className="disclosure-strip" open>
        <summary>Filled in for this figure ({kinds.filter((k) => (k.legs ?? 0) > 0).length} kinds in use)</summary>
        <ul>
          {kinds.map((k) => (
            <li key={k.code} title={k.text}>
              <span>{link(`/disclosures#${k.code}`, k.title)}</span>
              <span>{k.legs === 0 ? 'none' : `${pct(k.pct)} of legs`}</span>
            </li>
          ))}
        </ul>
        {spec.fuelModel && (
          <p className="general">
            Fuel is modelled, <strong>not validated against measured fuel</strong>. The range shown is an empty to a full aircraft, not a confidence interval. {spoof ? `${spoof} ` : ''}
            {link('/methodology#accuracy', 'Accuracy')}
          </p>
        )}
        {spec.intensityRules && block && (
          <p className="general">{block.intensity_rules[0]} {link('/disclosures#intensity', 'Rules')}</p>
        )}
      </details>
    </figure>
  )
}
