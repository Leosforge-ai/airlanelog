import { useState } from 'react'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { ChartData } from '../components/charts.tsx'
import { RankBlock } from '../components/Comparison.tsx'
import { PageHeader } from '../components/ui.tsx'
import { go, link } from '../nav.tsx'
import { loadOperatorIndex, loadTypeIndex } from '../lib/data.ts'
import { airlinePath, typePath } from '../lib/router.ts'
import { ALL_REGIONS, BAND_NAMES, bandFor, rank } from '../lib/view.ts'
import { RegionFilter } from '../components/parts.tsx'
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

export function OverviewBody({ kind, file, meta, initialRegion = ALL_REGIONS }: { kind: Kind; file: RankFile; meta: Meta; initialRegion?: string }) {
  const [band, setBand] = useState<Band>(() => bandFor(file, 'short', initialRegion))
  const [region, setRegion] = useState(initialRegion)
  const { ranked, apart } = rank(file, band, region)
  const regionLabel = region === ALL_REGIONS ? 'all regions' : (meta.regions.find((r) => r.region === region)?.label ?? region)
  const noun = kind === 'type' ? 'aircraft types' : 'airlines'
  const path = kind === 'type' ? typePath : airlinePath
  return (
    <>
      <PageHeader title={kind === 'type' ? 'Aircraft types' : 'Airlines'} lead={kind === 'type'
        ? 'Estimated CO2e per passenger-kilometre of each aircraft type, inside one distance band, from the flights on routes that have enough flights to be shown. A type is ranked only when its fuel model could be checked and most of its flights are comparable.'
        : 'Estimated CO2e per passenger-kilometre of each airline, inside one distance band. Most of what separates airlines is the aircraft they fly, so open an airline to see its type mix. In Europe every airline on a route gets the same passenger load.'} />
      <RegionFilter regions={meta.regions} kind={kind} value={region} onChange={(r) => { setRegion(r); setBand(bandFor(file, band, r)) }} />
      <p className="!mt-0 text-small text-ink-2">
        A region is the continent of both airports of a route; intercontinental is a route whose two airports are on different continents (today Europe to North America). Every figure under a region is worked out for that region alone, and is shown only when it has at least {meta.window.rules.min_flights} flights on {meta.window.rules.min_days} days by {meta.window.rules.min_aircraft} aircraft.
      </p>
      <div className="tabs" role="group" aria-label="Distance band">
        {(Object.keys(BAND_NAMES) as Band[]).map((b) => <button key={b} aria-pressed={band === b} onClick={() => setBand(b)}>{BAND_NAMES[b]}</button>)}
      </div>
      <Figure id={kind === 'type' ? 'rank-types' : 'rank-airlines'} level={2} open>
        <p className="!mt-0 text-ink-2">Ranked from the lowest to the highest median in the band. Differences under {meta.window.group_threshold_pct}% are within what the method can tell apart: treat neighbours as about the same.</p>
        {ranked.length ? (
          <>
            <RankBlock label={`${noun} by CO2e per passenger-km, ${BAND_NAMES[band]}, ${regionLabel}`} unit="g CO2e per passenger-km (estimate)" unitShort="g/pkm"
              items={ranked.map((r) => ({
                key: r.row.code, label: r.row.name ?? r.row.code, href: path(r.row.code), onNavigate: go, flights: r.band.flights, days: r.band.days, aircraft: r.band.aircraft,
                median: r.value, p25: r.band.p25, p75: r.band.p75, bandPct: r.band.method_band_pct, group: null, vsRoutePct: null,
                metaText: <>{dec(r.value, 0)} g ({dec(r.band.p25, 0)}–{dec(r.band.p75, 0)}) per passenger-km, ±{dec(r.band.method_band_pct, 0)}% method, {r.band.flights} flights on {r.band.days} days by {r.band.aircraft} aircraft{r.band.ocean_gap_share_pct != null && <>; about {dec(r.band.ocean_gap_share_pct, 0)}% of the distance filled in over the ocean</>}</>,
              }))} />
            <ChartData caption={`${noun} in the ${band} band, ${regionLabel}`} head={['Code', 'Median g/pkm', 'p25', 'p75', 'Flights']} rows={ranked.map((r) => [r.row.code, r.value, r.band.p25 ?? '', r.band.p75 ?? '', r.band.flights])} />
          </>
        ) : <p>Nothing has enough flights in this band{region === ALL_REGIONS ? '' : ` in ${regionLabel}`} to be shown.</p>}
      </Figure>
      <section className="mt-14 rounded-[var(--radius-card)] border border-dashed border-line-strong p-4 sm:p-6" aria-labelledby="apart">
        <h2 id="apart" className="!mt-0">Listed apart, never ranked</h2>
        <p className="text-small text-ink-2">These are in the totals of the routes where they fly, but a comparison with them would not be fair. They are not ranked in any region. The reason is given for each.</p>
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
