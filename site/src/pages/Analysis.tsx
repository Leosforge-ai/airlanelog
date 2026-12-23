import { useEffect, useMemo, useState } from 'react'
import { ChartData, Columns, HBar, Legend, PatternDefs, Stack, Swatch, gradeFill } from '../components/charts.tsx'
import Figure from '../components/Figure.tsx'
import { WithDay } from '../DataContext.tsx'
import { DATA_BASE } from '../lib/data.ts'
import { bodyName, dec, int, pct, regionName, tonnes } from '../lib/format.ts'
import { allRows } from '../lib/legs.ts'
import { OKABE } from '../lib/palette.ts'
import { histogram, summary, sum } from '../lib/stats.ts'
import type { Analysis as AnalysisFile, DayData, SiteIndex } from '../lib/types.ts'
import { link } from '../nav.tsx'

/** From this many published days the series gets a 7-day mean. Before that nothing is drawn beyond the days themselves. */
export const MOVING_MEAN_FROM_DAYS = 28

function Kpis({ data }: { data: DayData }) {
  const t = data.analysis.totals
  return (
    <div className="kpi">
      <div className="panel"><b>{int(t.legs)}</b><span>flights in the open regions, {int(t.partial_legs)} of them seen only in part</span></div>
      <div className="panel"><b>{tonnes(t.full_leg_kg)}</b><span>CO2e of fully observed flights, range {tonnes(t.full_leg_low_kg)} to {tonnes(t.full_leg_high_kg)} (empty to full aircraft)</span></div>
      <div className="panel"><b>{int(t.routes)}</b><span>routes, {int(t.types)} aircraft types, {int(t.operators)} airlines</span></div>
    </div>
  )
}

function BodyClass({ data }: { data: DayData }) {
  const rows = data.analysis.by_body_class.map((b) => ({ label: bodyName(b.body_class), value: b.full_leg_kg, low: b.low_kg, high: b.high_kg, text: `${tonnes(b.full_leg_kg)}, ${int(b.legs)} flights` }))
  return (
    <Figure id="chart-body-class">
      <HBar rows={rows} label="Emissions of fully observed flights by aircraft class, with the range from an empty to a full aircraft" />
      <p className="muted">Bar: CO2e of fully observed flights. Whisker: empty aircraft to full aircraft.</p>
      <ChartData caption="By aircraft class" head={['Class', 'Flights', 'CO2e full flights', 'Low', 'High', 'Partial flights', 'CO2e partial (too low)']}
        rows={data.analysis.by_body_class.map((b) => [bodyName(b.body_class), int(b.legs), tonnes(b.full_leg_kg), tonnes(b.low_kg), tonnes(b.high_kg), int(b.partial_legs), tonnes(b.partial_kg)])} />
    </Figure>
  )
}

function TopTypes({ data }: { data: DayData }) {
  const top = [...data.types.rows].sort((a, b) => (b.wtw_full_leg_kg ?? 0) - (a.wtw_full_leg_kg ?? 0)).slice(0, 10)
  return (
    <Figure id="chart-top-types">
      <HBar labelWidth={70} rows={top.map((r) => ({ label: r.doc8643_typecode, value: r.wtw_full_leg_kg ?? 0, low: r.wtw_full_leg_low_kg, high: r.wtw_full_leg_high_kg, text: `${tonnes(r.wtw_full_leg_kg)}, ${bodyName(r.body_class)}` }))}
        label="The ten aircraft types with the most emissions" />
      <ChartData caption="Top types" head={['Type', 'Class', 'Flights', 'CO2e full flights', 'Range']}
        rows={top.map((r) => [r.doc8643_typecode, bodyName(r.body_class), int(r.legs), tonnes(r.wtw_full_leg_kg), `${tonnes(r.wtw_full_leg_low_kg)} to ${tonnes(r.wtw_full_leg_high_kg)}`])} />
    </Figure>
  )
}

function Grades({ data }: { data: DayData }) {
  const grades = data.summary.disclosure.uncertainty.grades
  const prefix = 'grades'
  return (
    <Figure id="chart-grades">
      <svg width="0" height="0" aria-hidden="true" style={{ position: 'absolute' }}><PatternDefs prefix={prefix} /></svg>
      <Stack label="Share of flights by quality grade" segments={grades.map((g) => ({ key: g.grade, label: g.grade, value: g.legs, fill: gradeFill(prefix, g.grade) }))} />
      <Legend>{grades.map((g) => <span key={g.grade}><svg width="22" height="14" aria-hidden="true"><rect width="22" height="14" fill={gradeFill(prefix, g.grade)} stroke="#e2e8f0" /></svg><b>{g.grade}</b> {pct(g.pct)} ({int(g.legs)}): {g.meaning}</span>)}</Legend>
      <p className="muted">The grade says what was filled in. It is not a measured accuracy.</p>
    </Figure>
  )
}

function Hours({ data }: { data: DayData }) {
  const rows = useMemo(() => allRows(data.legs), [data.legs])
  const perHour = Array.from({ length: 24 }, (_, h) => ({ from: h, to: h + 1, count: rows.filter((r) => r.hour === h).length }))
  const kgHour = Array.from({ length: 24 }, (_, h) => ({ from: h, to: h + 1, count: Math.round(sum(rows.filter((r) => r.hour === h && r.coverage === 'FULL_LEG').map((r) => r.wtwKg)) / 1000) }))
  return (
    <Figure id="chart-hours">
      <h3 style={{ margin: 0 }}>Flights by hour of departure (UTC)</h3>
      <Columns bins={perHour} label="Number of flights by hour of departure" xLabel="Hour of the day, UTC" formatEdge={(v) => `${v}h`} />
      <h3>CO2e of fully observed flights by hour of departure (tonnes)</h3>
      <Columns bins={kgHour} label="Tonnes of CO2e of fully observed flights by hour of departure" xLabel="Hour of the day, UTC" formatEdge={(v) => `${v}h`} color={OKABE.green} />
      <ChartData caption="By hour" head={['Hour', 'Flights', 'CO2e full flights (t)']} rows={perHour.map((b, i) => [`${b.from}:00`, int(b.count), int(kgHour[i].count)])} />
    </Figure>
  )
}

function Intensity({ data, kind }: { data: DayData; kind: 'pkm' | 'tkm' }) {
  const rows = useMemo(() => allRows(data.legs), [data.legs])
  const values = rows.map((r) => (kind === 'pkm' ? r.gPerPkm : r.gPerTkm))
  const [lo, hi, bins] = kind === 'pkm' ? [0, 400, 40] : [0, 3000, 30]
  const s = summary(values)
  const bars = histogram(values, lo, hi, bins)
  const reasons = new Map<string, number>()
  for (const r of rows) if ((kind === 'pkm' ? r.gPerPkm : r.gPerTkm) == null) reasons.set(r.nullReason ?? 'no load for this flight type', (reasons.get(r.nullReason ?? 'no load for this flight type') ?? 0) + 1)
  const above = values.filter((v) => v != null && v >= hi).length
  return (
    <Figure id={kind === 'pkm' ? 'chart-intensity-pkm' : 'chart-intensity-tkm'}>
      <Columns bins={bars} label={`Number of flights by grams CO2e per ${kind === 'pkm' ? 'passenger' : 'tonne'}-km`} xLabel={`g CO2e per ${kind === 'pkm' ? 'passenger' : 'tonne'}-km`} formatEdge={(v) => String(Math.round(v))}
        marks={[{ at: s.median ?? 0, text: `median ${dec(s.median, 0)}` }, { at: Math.min(s.p95 ?? 0, hi), text: `95th percentile ${dec(s.p95, 0)}` }]} />
      <p className="muted">
        {int(s.n)} of {int(rows.length)} flights have a value (5th percentile {dec(s.p5, 0)}, median {dec(s.median, 0)}, 95th {dec(s.p95, 0)} g). {above ? `${int(above)} flights above ${hi} g are in the last column. ` : ''}
        The rest has none: {[...reasons].map(([k, n]) => `${k.toLowerCase().replaceAll('_', ' ')} ${int(n)}`).join(', ') || 'no flight'}. A value always rests on modelled loads and seats.
      </p>
    </Figure>
  )
}

function Uncertainty({ data }: { data: DayData }) {
  const values = data.legs.columns.fuel_unc_pct
  const s = summary(values)
  return (
    <Figure id="chart-uncertainty">
      <Columns bins={histogram(values, 0, 40, 40)} label="Number of flights by relative fuel uncertainty" xLabel="Relative uncertainty of the fuel, percent" formatEdge={(v) => `${Math.round(v)}%`}
        marks={[{ at: s.median ?? 0, text: `median ${dec(s.median, 1)}%` }]} />
      <p className="muted">
        The uncertainty combines the load factor, a similar aircraft model, ground speed used as airspeed and bridged gaps, as independent errors (an assumption). It does <strong>not</strong> contain the error of the fuel model itself, which has not been checked against
        measured fuel, nor the shortfall of a flight seen only in part. See {link('/methodology#accuracy', 'accuracy')}.
      </p>
    </Figure>
  )
}

function Filled({ data }: { data: DayData }) {
  const kinds = [...data.summary.disclosure.kinds].sort((a, b) => (b.pct ?? 0) - (a.pct ?? 0))
  return (
    <Figure id="chart-filled-in">
      <HBar width={980} labelWidth={400} color={OKABE.orange} rows={kinds.map((k) => ({ label: k.title, value: k.pct ?? 0, text: `${pct(k.pct)} (${int(k.legs)})` }))} label="Share of flights by kind of filled-in value" />
      <p className="muted">A flight can carry several kinds. The full text and the measured effect of each kind are on the {link('/disclosures', 'disclosures page')}.</p>
    </Figure>
  )
}

function Coverage({ data }: { data: DayData }) {
  const regions = [...data.coverage.regions].sort((a, b) => a.pct_with_inferred - b.pct_with_inferred)
  const limit = regions[0]?.limit_pct ?? 15
  const width = 760
  const left = 150
  const rowH = 42
  const max = 100
  const x = (v: number) => left + ((width - left - 150) * v) / max
  const closed = regions.filter((r) => !r.open)
  return (
    <section id="coverage" aria-labelledby="coverage-h">
      <h2 id="coverage-h">Coverage: which regions are open, and why not more</h2>
      <p>
        A region is open, and its flights are published, only when at most {limit}% of its flights lack a known airport after the route table has filled in what it can.
        A flight without a known airport has no route and no reliable distance. {data.coverage.basis} The regions below the limit are published, the others are not, and nothing from them is on this site.
      </p>
      <Figure id="coverage-regions">
        <svg className="chart" role="img" aria-label="Share of flights without a known airport by region, observed only and after the route table, against the limit" viewBox={`0 0 ${width} ${regions.length * rowH + 30}`} width="100%" style={{ maxWidth: width }}>
          <PatternDefs prefix="cov" />
          {regions.map((r, i) => {
            const y = 10 + i * rowH
            return (
              <g key={r.region}>
                <text x={left - 8} y={y + 16} textAnchor="end">{regionName(r.region)}</text>
                <rect x={left} y={y} width={Math.max(1, x(r.pct_observed) - left)} height={14} fill="url(#cov-stripes-C)" stroke="#e2e8f0" />
                <rect x={left} y={y + 18} width={Math.max(1, x(r.pct_with_inferred) - left)} height={14} fill={r.open ? OKABE.green : OKABE.vermillion} stroke="#e2e8f0" />
                <text x={x(r.pct_observed) + 6} y={y + 12}>{pct(r.pct_observed)} before the route table</text>
                <text x={x(r.pct_with_inferred) + 6} y={y + 30}>{pct(r.pct_with_inferred)} after, {r.open ? 'OPEN' : 'BLOCKED'}</text>
              </g>
            )
          })}
          <line x1={x(limit)} x2={x(limit)} y1={0} y2={regions.length * rowH + 14} stroke="#f8fafc" strokeWidth={2} strokeDasharray="6 4" />
          <text x={x(limit) + 4} y={regions.length * rowH + 26}>limit {limit}%</text>
        </svg>
        <Legend>
          <Swatch fill="" prefix="covl" pattern="stripes-C">share of flights without an airport before the route table</Swatch>
          <Swatch fill={OKABE.green}>after the route table, region open</Swatch>
          <Swatch fill={OKABE.vermillion}>after the route table, region blocked</Swatch>
        </Legend>
        <div className="table-wrap" style={{ maxHeight: '18rem' }}>
          <table className="data">
            <caption>Coverage by region</caption>
            <thead><tr><th>Region</th><th>Flights</th><th>Without airport, observed</th><th>Filled by route table</th><th>Without airport, after</th><th>Status</th><th>Flights that would need an airport to open</th></tr></thead>
            <tbody>
              {regions.map((r) => (
                <tr key={r.region}><td>{regionName(r.region)}</td><td>{int(r.legs)}</td><td>{int(r.unknown_observed_legs)} ({pct(r.pct_observed)})</td><td>{int(r.inferred_by_route_table_legs)}</td>
                  <td>{int(r.unknown_with_inferred_legs)} ({pct(r.pct_with_inferred)})</td><td><b>{r.open ? 'Open' : 'Blocked'}</b></td><td>{r.open ? 'none' : int(r.legs_to_resolve_to_open)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Figure>
      <h3>What would improve it</h3>
      <ul>
        <li>
          <strong>More known airports.</strong> {closed.length ? `To open ${closed.map((r) => regionName(r.region)).join(', ')} the flights listed in the last column would need a known airport. ` : ''}
          Airports come from the first and last positions of a flight and from a public callsign route table. A flight is blind at its end when the receivers do not hear it low enough, or the route table has no unique route for its callsign.
        </li>
        <li><strong>A route source with more flights</strong> (the table fills {int(sum(regions.map((r) => r.inferred_by_route_table_legs)))} flights of this day). Any new source needs its licence checked first.</li>
        <li><strong>Receivers close to the airports</strong> of the closed regions, so that the ends of flights are heard. This is outside the project&rsquo;s control.</li>
        <li><strong>More days do not help.</strong> The share is a property of each day&rsquo;s reception, not of the amount of data. Lowering the {limit}% limit is a decision for the owner and would put flights with weak routes into the figures; it is not planned.</li>
      </ul>
    </section>
  )
}

function useSeries(index: SiteIndex) {
  const [series, setSeries] = useState<{ day: string; analysis: AnalysisFile }[] | null>(null)
  useEffect(() => {
    let cancelled = false
    Promise.all(index.days.map(async (d) => ({ day: d.day, analysis: (await (await fetch(`${DATA_BASE}/days/${d.day}/analysis.json`)).json()) as AnalysisFile })))
      .then((s) => !cancelled && setSeries(s))
      .catch(() => !cancelled && setSeries([]))
    return () => { cancelled = true }
  }, [index])
  return series
}

function Days({ index }: { index: SiteIndex }) {
  const series = useSeries(index)
  const days = series ?? []
  const rows = days.map((d, i) => {
    const window = days.slice(Math.max(0, i - 6), i + 1)
    const mean = days.length >= MOVING_MEAN_FROM_DAYS && window.length === 7 ? window.reduce((a, b) => a + b.analysis.totals.full_leg_kg, 0) / 7 : null
    return { label: d.day, value: d.analysis.totals.full_leg_kg, text: `${tonnes(d.analysis.totals.full_leg_kg)}${mean == null ? '' : `, 7-day mean ${tonnes(mean)}`}` }
  })
  return (
    <section id="forecast" aria-labelledby="forecast-h">
      <h2 id="forecast-h">Over time, and why there is no forecast</h2>
      <Figure id="chart-days">
        {rows.length ? <HBar labelWidth={100} rows={rows} label="CO2e of fully observed flights of each published day" /> : <p className="muted" role="status">Loading the days…</p>}
        <p>
          <strong>{index.days.length} published {index.days.length === 1 ? 'day' : 'days'}.</strong>{' '}
          {index.days.length < MOVING_MEAN_FROM_DAYS
            ? `With fewer than ${MOVING_MEAN_FROM_DAYS} days no trend, no weekly pattern and no forecast can be shown honestly: one day says nothing about the next, and a single day may be unusual (reception differs from day to day). `
            : 'A 7-day mean is shown beside each day. '}
          This section lists every published day as it is added. A forecast would also need a method that is checked against later days, and a year of days to see the seasons. None is offered, and nothing here is extrapolated.
        </p>
      </Figure>
    </section>
  )
}

export default function Analysis() {
  return (
    <main className="wide">
      <h1>Analysis</h1>
      <p>Dashboards on the published Gold of the open regions. Every chart has its numbers under it, its disclosure beside it, and none relies on colour alone.</p>
      <WithDay>
        {(data, index) => (
          <>
            <Kpis data={data} />
            <h2>Emissions</h2>
            <BodyClass data={data} />
            <TopTypes data={data} />
            <Hours data={data} />
            <h2>Emissions per passenger and per tonne</h2>
            <Intensity data={data} kind="pkm" />
            <Intensity data={data} kind="tkm" />
            <h2>Quality and what is filled in</h2>
            <Grades data={data} />
            <Uncertainty data={data} />
            <Filled data={data} />
            <Coverage data={data} />
            <Days index={index} />
            <h2>Live aircraft map</h2>
            <div className="placeholder" role="note">Reserved. A map of live aircraft would need its own permission and a privacy review first. Nothing on this site draws live positions.</div>
           
          </>
        )}
      </WithDay>
    </main>
  )
}
