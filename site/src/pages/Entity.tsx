import { useState } from 'react'
import { WithBase, WithResource, useResource } from '../DataContext.tsx'
import Figure from '../components/Figure.tsx'
import { RankBlock } from '../components/Comparison.tsx'
import { Box } from '../components/parts.tsx'
import { link } from '../nav.tsx'
import { loadOperator, loadType } from '../lib/data.ts'
import { routePath, typePath } from '../lib/router.ts'
import { ALL_REGIONS, BAND_NAMES } from '../lib/view.ts'
import { RegionFilter } from '../components/parts.tsx'
import { dec, int, pct } from '../lib/format.ts'
import type { Band, EntityFile, Meta } from '../lib/types.ts'

export default function Entity({ kind, code }: { kind: 'type' | 'airline'; code: string }) {
  const resource = useResource(() => (kind === 'type' ? loadType(code) : loadOperator(code)), `${kind}/${code}`)
  return (
    <main className="wide">
      <WithBase>{({ meta }) => <WithResource resource={resource}>{(file) => <EntityBody kind={kind} file={file} meta={meta} />}</WithResource>}</WithBase>
    </main>
  )
}

export function EntityBody({ kind, file, meta, initialRegion = ALL_REGIONS }: { kind: 'type' | 'airline'; file: EntityFile; meta: Meta; initialRegion?: string }) {
  const titles = Object.fromEntries(meta.kinds.map((k) => [k.code, k.title]))
  const [region, setRegion] = useState(initialRegion)
  const shown = region === ALL_REGIONS ? file.bands : (file.regions?.[region] ?? {})
  const regionLabel = region === ALL_REGIONS ? 'all regions' : (meta.regions.find((r) => r.region === region)?.label ?? region)
  const bands = (Object.keys(BAND_NAMES) as Band[]).filter((b) => shown[b])
  const fills = Object.entries(file.fills).sort((a, b) => b[1] - a[1])
  return (
    <>
      <nav aria-label="You are here" className="mb-3 text-small">{link(kind === 'type' ? '/types' : '/airlines', kind === 'type' ? 'All aircraft types' : 'All airlines')}</nav>
      <h1>{file.name ?? file.code} <span className="ml-1 align-middle rounded-[var(--radius-control)] border border-line-strong px-2 py-0.5 text-small font-bold text-ink-2">{file.code}</span></h1>
      <p className="lead">{int(file.flights)} flights in the routes shown{kind === 'airline' ? ' (operated by this airline, by callsign)' : ''}; {pct(file.pct_not_comparable)} of them are not comparable.</p>
      {file.not_ranked_reason && (
        <Box title="Not ranked, and why">
          <p>{file.not_ranked_reason}</p>
          <p>Its flights are in the totals of the routes where they fly. They are not compared with other {kind === 'type' ? 'types' : 'airlines'}, and they never appear in a ranking.</p>
        </Box>
      )}
      {Object.keys(file.regions ?? {}).length > 0 && <RegionFilter regions={meta.regions.filter((r) => file.regions[r.region])} kind={kind} value={region} onChange={setRegion} />}
      <Figure id="entity-bands" level={2} open>
        {bands.length ? (
          <>
            <RankBlock label={`CO2e per passenger-km by distance band, ${file.name ?? file.code}, ${regionLabel}`} unit="g CO2e per passenger-km (estimate)" unitShort="g/pkm"
              items={bands.map((b) => { const f = shown[b]!; return { key: b, label: BAND_NAMES[b].split(' (')[0], flights: f.flights, days: f.days, aircraft: f.aircraft, median: f.g_per_pkm.median ?? 0, p25: f.g_per_pkm.p25, p75: f.g_per_pkm.p75, bandPct: f.method_band_pct, group: null, vsRoutePct: null, metaText: `${BAND_NAMES[b].split(' (')[1]?.replace(')', '') ?? ''} · ${f.flights} flights on ${f.routes} routes${f.ocean_gap_share_pct != null ? `; about ${dec(f.ocean_gap_share_pct, 0)}% of the distance filled in over the ocean` : ''}` } })} />
            <ul className="text-small text-ink-2 [&_strong]:text-ink">{bands.map((b) => { const f = shown[b]!; return <li key={b}><strong>{BAND_NAMES[b]}</strong>: {dec(f.g_per_pkm.median, 0)} g per passenger-km (middle half {dec(f.g_per_pkm.p25, 0)}–{dec(f.g_per_pkm.p75, 0)}), about {dec(f.co2e_per_flight_kg, 0)} kg CO2e per flight; {f.flights} flights on {f.days} days by {f.aircraft} aircraft on {f.routes} routes; method uncertainty ±{dec(f.method_band_pct, 0)}%; {pct(f.pct_partial_legs, 0)} of flights seen only in part.</li> })}</ul>
          </>
        ) : <p>No distance band has enough comparable flights for a figure{region === ALL_REGIONS ? '' : ` in ${regionLabel}`}.</p>}
        <details className="disclosure-strip" open>
          <summary>Filled in for this {kind === 'type' ? 'type' : 'airline'}: {fills.length} kinds</summary>
          <ul>{fills.map(([k, v]) => <li key={k}><span>{titles[k] ?? k}</span><span>{pct(v)}</span></li>)}</ul>
        </details>
      </Figure>
      {file.type_mix.length > 0 && (
        <>
          <h2>The aircraft it flies</h2>
          <p>Most of the difference between airlines is the aircraft they fly: compare these types first. The list names the types with enough flights on the routes shown here, most flights first; it gives no counts.</p>
          <ul>{file.type_mix.map((t) => <li key={t.type}>{link(typePath(t.type), t.name ?? t.type)}</li>)}</ul>
        </>
      )}
      {file.routes.length > 0 && (
        <>
          <h2>Routes where it has the most comparable flights</h2>
          <ul>{file.routes.slice(0, 20).map((r) => <li key={r.route_key + r.origin}>{link(routePath(r.route_key), `${r.origin} → ${r.dest}`)}: {r.flights} flights, {dec(r.g_per_pkm_median, 0)} g per passenger-km</li>)}</ul>
        </>
      )}
    </>
  )
}
