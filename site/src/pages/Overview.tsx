import { useState } from 'react'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { RangeChart, RangeLegend, ChartData } from '../components/charts.tsx'
import { link } from '../nav.tsx'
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
      <h1>{kind === 'type' ? 'Aircraft types' : 'Airlines'}</h1>
      <p>
        {kind === 'type'
          ? 'Estimated CO2e per passenger-kilometre of each aircraft type, inside one distance band, from the flights on routes that have enough flights to be shown. A type is ranked only when its fuel model could be checked and most of its flights are comparable.'
          : 'Estimated CO2e per passenger-kilometre of each airline, inside one distance band. Most of what separates airlines is the aircraft they fly, so open an airline to see its type mix. In Europe every airline on a route gets the same passenger load.'}
      </p>
      <div className="tabs" role="group" aria-label="Distance band">
        {(Object.keys(BAND_NAMES) as Band[]).map((b) => <button key={b} aria-pressed={band === b} onClick={() => setBand(b)}>{BAND_NAMES[b]}</button>)}
      </div>
      <Figure id={kind === 'type' ? 'rank-types' : 'rank-airlines'} open>
        <p className="muted">Ranked from the lowest to the highest median in the band. Differences under {meta.window.group_threshold_pct}% are within what the method can tell apart: treat neighbours as about the same.</p>
        {ranked.length ? (
          <>
            <RangeChart rows={ranked.map((r) => ({ label: r.row.name ?? r.row.code, median: r.value, p25: r.band.p25, p75: r.band.p75, bandPct: r.band.method_band_pct, group: null, text: `${dec(r.value, 0)} g/pkm, ${r.band.flights} flights` }))}
              label={`${noun} by CO2e per passenger-km, ${BAND_NAMES[band]}`} unit="g CO2e per passenger-km (estimate)" />
            <RangeLegend />
            <ol>{ranked.map((r) => <li key={r.row.code}>{link(path(r.row.code), r.row.name ?? r.row.code)}: {dec(r.value, 0)} g ({dec(r.band.p25, 0)}–{dec(r.band.p75, 0)}) per passenger-km, ±{dec(r.band.method_band_pct, 0)}% method, {r.band.flights} flights on {r.band.days} days by {r.band.aircraft} aircraft</li>)}</ol>
            <ChartData caption={`${noun} in the ${band} band`} head={['Code', 'Median g/pkm', 'p25', 'p75', 'Flights']} rows={ranked.map((r) => [r.row.code, r.value, r.band.p25 ?? '', r.band.p75 ?? '', r.band.flights])} />
          </>
        ) : <p>Nothing has enough flights in this band to be shown.</p>}
      </Figure>
      <h2 id="apart">Listed apart, never ranked</h2>
      <p>These are in the totals of the routes where they fly, but a comparison with them would not be fair. The reason is given for each.</p>
      {apart.length ? (
        <ul>{apart.map((r) => <li key={r.code}><strong>{link(path(r.code), r.name ?? r.code)}</strong> ({r.flights.toLocaleString('en-GB')} flights): {r.not_ranked_reason}</li>)}</ul>
      ) : <p>None.</p>}
    </>
  )
}
