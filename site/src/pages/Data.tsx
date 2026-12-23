import { useMemo, useState } from 'react'
import Figure from '../components/Figure.tsx'
import Table, { type Col } from '../components/Table.tsx'
import { WithDay } from '../DataContext.tsx'
import { allRows, type LegRow } from '../lib/legs.ts'
import { bodyName, dec, grams, int, pct, tonnes } from '../lib/format.ts'
import type { AggregateRow, AirportRow, DayData, OperatorRow, RouteRow, TypeRow } from '../lib/types.ts'
import { link } from '../nav.tsx'

type Tab = 'routes' | 'airports' | 'airlines' | 'types' | 'legs'
const TABS: [Tab, string][] = [['routes', 'Routes'], ['airports', 'Airports'], ['airlines', 'Airlines'], ['types', 'Aircraft types'], ['legs', 'Single flights']]

/** Emissions columns of an aggregate row. Fully observed and partial flights stay in separate columns and are never added. */
function emissionCols<T extends AggregateRow>(): Col<T>[] {
  return [
    { key: 'legs', head: 'Flights', value: (r) => r.legs, show: (r) => int(r.legs) },
    { key: 'full', head: 'CO2e, full flights', value: (r) => r.wtw_full_leg_kg, show: (r) => tonnes(r.wtw_full_leg_kg, 1) },
    { key: 'range', head: 'Range (empty to full)', value: (r) => r.wtw_full_leg_low_kg, show: (r) => (r.wtw_full_leg_low_kg == null ? 'n/a' : `${tonnes(r.wtw_full_leg_low_kg, 1)} to ${tonnes(r.wtw_full_leg_high_kg, 1)}`) },
    { key: 'partial', head: 'Partial flights', value: (r) => r.legs_observed_segment_only, show: (r) => (r.legs_observed_segment_only ? `${int(r.legs_observed_segment_only)} (${tonnes(r.wtw_observed_segment_only_kg, 1)}, too low)` : 'none') },
    { key: 'gradeA', head: 'Grade A', value: (r) => r.pct_grade_a, show: (r) => pct(r.pct_grade_a, 0) },
    { key: 'gradeC', head: 'Grade C+D', value: (r) => r.pct_grade_c + r.pct_grade_d, show: (r) => pct(r.pct_grade_c + r.pct_grade_d, 0) },
    { key: 'inferred', head: 'Airport from route table', value: (r) => r.pct_fill_inferred_airport, show: (r) => pct(r.pct_fill_inferred_airport, 0) },
  ]
}

function Routes({ rows, listed, total }: { rows: RouteRow[]; listed: number; total: number }) {
  const cols: Col<RouteRow>[] = [{ key: 'route', head: 'Route', left: true, value: (r) => `${r.origin_icao}-${r.dest_icao}`, show: (r) => `${r.origin_icao} to ${r.dest_icao}` }, ...emissionCols<RouteRow>()]
  return (
    <Figure id="table-routes">
      <p className="muted">The {int(listed)} routes with the most emissions of {int(total)} routes of the day. Airports are shown by their ICAO code.</p>
      <Table rows={rows} cols={cols} caption="Routes" search={(r) => `${r.origin_icao} ${r.dest_icao}`} initialSort={{ key: 'full', desc: true }} />
    </Figure>
  )
}

function Airports({ rows }: { rows: AirportRow[] }) {
  const [continent, setContinent] = useState('')
  const shown = continent ? rows.filter((r) => r.continent === continent) : rows
  const cols: Col<AirportRow>[] = [
    { key: 'code', head: 'Airport', left: true, value: (r) => r.icao, show: (r) => <>{r.icao}{r.name ? ` ${r.name}` : ''}{r.country ? ` (${r.country})` : ''}</> },
    { key: 'dep', head: 'Departures', value: (r) => r.dep_legs, show: (r) => int(r.dep_legs) },
    { key: 'depkg', head: 'CO2e of departing full flights', value: (r) => r.dep_full_leg_kg, show: (r) => tonnes(r.dep_full_leg_kg, 1) },
    { key: 'arr', head: 'Arrivals', value: (r) => r.arr_legs, show: (r) => int(r.arr_legs) },
    { key: 'arrkg', head: 'CO2e of arriving full flights', value: (r) => r.arr_full_leg_kg, show: (r) => tonnes(r.arr_full_leg_kg, 1) },
    { key: 'partial', head: 'Partial flights (dep / arr)', value: (r) => r.dep_partial_legs + r.arr_partial_legs, show: (r) => `${int(r.dep_partial_legs)} / ${int(r.arr_partial_legs)}` },
  ]
  return (
    <Figure id="table-airports">
      <p className="muted">Emissions are attributed to the airport the flight left or reached; a flight appears at both. The two columns are not added. Flights with an airport taken from the route table are counted here under that airport and flagged.</p>
      <div className="tabs" role="group" aria-label="Continent">
        {[['', 'All'], ['EU', 'Europe'], ['NA', 'North America']].map(([c, label]) => (
          <button key={c} aria-pressed={continent === c} onClick={() => setContinent(c)}>{label}</button>
        ))}
      </div>
      <Table rows={shown} cols={cols} caption="Airports" search={(r) => `${r.icao} ${r.name ?? ''} ${r.country ?? ''}`} initialSort={{ key: 'depkg', desc: true }} />
    </Figure>
  )
}

function Airlines({ rows }: { rows: OperatorRow[] }) {
  const cols: Col<OperatorRow>[] = [{ key: 'code', head: 'Airline (ICAO designator)', left: true, value: (r) => r.icao_airline_code, show: (r) => r.icao_airline_code }, ...emissionCols<OperatorRow>()]
  return (
    <Figure id="table-operators">
      <p className="muted">Airlines are identified by their ICAO designator, taken from the callsign of the flight. Airlines of the allowlist only.</p>
      <Table rows={rows} cols={cols} caption="Airlines" search={(r) => r.icao_airline_code} initialSort={{ key: 'full', desc: true }} />
    </Figure>
  )
}

function Types({ rows }: { rows: TypeRow[] }) {
  const cols: Col<TypeRow>[] = [
    { key: 'code', head: 'Type', left: true, value: (r) => r.doc8643_typecode, show: (r) => r.doc8643_typecode },
    { key: 'body', head: 'Class', left: true, value: (r) => r.body_class, show: (r) => bodyName(r.body_class) },
    ...emissionCols<TypeRow>(),
    { key: 'pkm', head: 'g CO2e per passenger-km', value: (r) => r.intensity_g_per_pkm_modelled, show: (r) => grams(r.intensity_g_per_pkm_modelled) },
    { key: 'tkm', head: 'g CO2e per tonne-km', value: (r) => r.intensity_g_per_tkm_modelled, show: (r) => grams(r.intensity_g_per_tkm_modelled) },
  ]
  return (
    <Figure id="table-types">
      <p className="muted">The intensities are sums of emissions over sums of transport work for the fully observed flights of the type. They rest on modelled loads and seat counts (see below).</p>
      <Table rows={rows} cols={cols} caption="Aircraft types" search={(r) => `${r.doc8643_typecode} ${r.body_class ?? ''}`} initialSort={{ key: 'full', desc: true }} />
    </Figure>
  )
}

function Legs({ data }: { data: DayData }) {
  const rows = useMemo(() => allRows(data.legs), [data.legs])
  const cols: Col<LegRow>[] = [
    { key: 'hour', head: 'Hour (UTC)', left: true, value: (r) => r.hour, show: (r) => `${String(r.hour).padStart(2, '0')}:00` },
    { key: 'wtw', head: 'CO2e', value: (r) => r.wtwKg, show: (r) => `${dec(r.wtwKg, 0)} kg` },
    { key: 'range', head: 'Range (empty to full)', value: (r) => r.lowKg, show: (r) => `${dec(r.lowKg, 0)} to ${dec(r.highKg, 0)} kg` },
    { key: 'grade', head: 'Grade', left: true, value: (r) => r.grade, show: (r) => r.grade },
    { key: 'cov', head: 'Coverage', left: true, value: (r) => r.coverage, show: (r) => (r.coverage === 'FULL_LEG' ? 'whole flight' : 'part only') },
    { key: 'pkm', head: 'g per passenger-km', value: (r) => r.gPerPkm, show: (r) => (r.gPerPkm == null ? (r.nullReason ? `none (${r.nullReason.toLowerCase().replaceAll('_', ' ')})` : 'none') : grams(r.gPerPkm)) },
    { key: 'tkm', head: 'g per tonne-km', value: (r) => r.gPerTkm, show: (r) => (r.gPerTkm == null ? 'none' : grams(r.gPerTkm)) },
    { key: 'load', head: 'Load from', left: true, value: (r) => r.loadLayer, show: (r) => (r.loadLayer ?? 'n/a').toLowerCase().replaceAll('_', ' ') },
    { key: 'kinds', head: 'Filled in', left: true, value: (r) => r.kinds.length, show: (r) => (r.kinds.length ? `${r.kinds.length} kinds` : 'none') },
  ]
  return (
    <Figure id="table-legs">
      <p className="muted">
        One row is one flight of the day in the open regions: {int(rows.length)} rows. A single flight carries <strong>no airport, airline, aircraft, flight number or exact time</strong>, only the hour of departure, so that it cannot be matched
        to a tracker (see the {link('/datenschutz', 'privacy notice')}). The aggregates above carry the airports.
      </p>
      <Table rows={rows} cols={cols} caption="Single flights (anonymous)" initialSort={{ key: 'wtw', desc: true }} pageSize={25} />
    </Figure>
  )
}

export default function DataPage() {
  const [tab, setTab] = useState<Tab>('routes')
  return (
    <main className="wide">
      <h1>Data</h1>
      <p>The open regions only, Europe and North America. Every table shows what is filled in next to it; the numbers are model estimates, not measurements.</p>
      <div className="tabs" role="group" aria-label="Data views">
        {TABS.map(([id, label]) => <button key={id} aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>)}
      </div>
      <WithDay>
        {(data) => (
          <>
            {tab === 'routes' && <Routes rows={data.routes.rows} listed={data.routes.rows.length} total={data.routes.total ?? data.routes.rows.length} />}
            {tab === 'airports' && <Airports rows={data.airports.rows} />}
            {tab === 'airlines' && <Airlines rows={data.operators.rows} />}
            {tab === 'types' && <Types rows={data.types.rows} />}
            {tab === 'legs' && <Legs data={data} />}
          </>
        )}
      </WithDay>
    </main>
  )
}
