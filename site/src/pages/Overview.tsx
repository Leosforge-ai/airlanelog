import { useState } from 'react'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { ChartData } from '../components/charts.tsx'
import { RankBlock } from '../components/Comparison.tsx'
import { PageHeader } from '../components/ui.tsx'
import { go, link } from '../nav.tsx'
import { loadOperatorIndex, loadTypeIndex } from '../lib/data.ts'
import { airlinePath, typePath } from '../lib/router.ts'
import { BAND_NAMES, rank } from '../lib/view.ts'
import { dec } from '../lib/format.ts'
import type { Band, Meta, RankFile } from '../lib/types.ts'

type Kind = 'type' | 'airline'

export default function Overview({ kind }: { kind: Kind }) {
  const resource = useResource(() => (kind === 'type' ? loadTypeIndex() : loadOperatorIndex()), kind)
  return (
    <main className="wide">
      <WithBase>{({ meta }) => <WithResource resource={resource}>{(file) => <OverviewBody kind={kind} file={file} meta={meta} />}</WithResource>}</WithBase>
    </main>
  )
}

export function OverviewBody({ kind, file, meta }: { kind: Kind; file: RankFile; meta: Meta }) {
  const [band, setBand] = useState<Band>('short')
  const { ranked, apart } = rank(file, band)
  const noun = kind === 'type' ? 'aircraft types' : 'airlines'
  const path = kind === 'type' ? typePath : airlinePath
  return (
    <>
      <PageHeader title={kind === 'type' ? 'Aircraft types' : 'Airlines'} lead={kind === 'type'
        ? 'Estimated CO2e per passenger-kilometre of each aircraft type, inside one distance band, from the flights on routes that have enough flights to be shown. A type is ranked only when its fuel model could be checked and most of its flights are comparable.'
        : 'Estimated CO2e per passenger-kilometre of each airline, inside one distance band. Most of what separates airlines is the aircraft they fly, so open an airline to see its type mix. In Europe every airline on a route gets the same passenger load.'} />
      <div className="tabs" role="group" aria-label="Distance band">
        {(Object.keys(BAND_NAMES) as Band[]).map((b) => <button key={b} aria-pressed={band === b} onClick={() => setBand(b)}>{BAND_NAMES[b]}</button>)}
      </div>
      <Figure id={kind === 'type' ? 'rank-types' : 'rank-airlines'} level={2} open>
        <p className="!mt-0 text-ink-2">Ranked from the lowest to the highest median in the band. Differences under {meta.window.group_threshold_pct}% are within what the method can tell apart: treat neighbours as about the same.</p>
        {ranked.length ? (
          <>
            <RankBlock label={`${noun} by CO2e per passenger-km, ${BAND_NAMES[band]}`} unit="g CO2e per passenger-km (estimate)" unitShort="g/pkm"
              items={ranked.map((r) => ({
                key: r.row.code, label: r.row.name ?? r.row.code, href: path(r.row.code), onNavigate: go, flights: r.band.flights, days: r.band.days, aircraft: r.band.aircraft,
                median: r.value, p25: r.band.p25, p75: r.band.p75, bandPct: r.band.method_band_pct, group: null, vsRoutePct: null,
                metaText: <>{dec(r.value, 0)} g ({dec(r.band.p25, 0)}–{dec(r.band.p75, 0)}) per passenger-km, ±{dec(r.band.method_band_pct, 0)}% method, {r.band.flights} flights on {r.band.days} days by {r.band.aircraft} aircraft</>,
              }))} />
            <ChartData caption={`${noun} in the ${band} band`} head={['Code', 'Median g/pkm', 'p25', 'p75', 'Flights']} rows={ranked.map((r) => [r.row.code, r.value, r.band.p25 ?? '', r.band.p75 ?? '', r.band.flights])} />
          </>
        ) : <p>Nothing has enough flights in this band to be shown.</p>}
      </Figure>
      <section className="mt-14 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4 sm:p-6" aria-labelledby="apart">
        <h2 id="apart" className="!mt-0">Listed apart, never ranked</h2>
        <p className="text-small text-ink-2">These are in the totals of the routes where they fly, but a comparison with them would not be fair. The reason is given for each.</p>
        {apart.length ? (
          <ul className="!list-none !p-0 !mb-0">{apart.map((r) => (
            <li key={r.code} className="!my-0 !max-w-none py-2.5 border-t border-line text-small grid gap-x-4 sm:grid-cols-[15rem_1fr]">
              <span><strong>{link(path(r.code), r.name ?? r.code)}</strong> <span className="text-ink-3">({r.flights.toLocaleString('en-GB')} flights)</span></span>
              <span className="text-ink-2">{r.not_ranked_reason}</span>
            </li>
          ))}</ul>
        ) : <p>None.</p>}
      </section>
    </>
  )
}
