import { useState } from 'react'
import { link, go } from '../nav.tsx'
import { DARK, LIGHT, contrast, distance, type Deficiency } from '../lib/palette.ts'
import { ComparisonBlock, HeadlineFigure } from '../components/Comparison.tsx'
import { Disclosure, FactRow, FilledInLabel, GroupMark, Note, PageHeader, RouteSign, Section } from '../components/ui.tsx'
import { RouteReference, fillRows, universalKinds } from './RouteReference.tsx'
import { SAMPLE } from './sample.ts'

const SAMPLE_NOTE = (
  <Note tone="plain" title="Design reference with sample data">
    Real figures of two routes from the published window ({SAMPLE.window.days} days to {SAMPLE.window.end}), shown to set the design of the route page. The live route pages use the same components.
  </Note>
)

/** /design/route: the reference route page, on two sample routes. */
export function DesignRoute() {
  const keys = Object.keys(SAMPLE.routes)
  const [key, setKey] = useState(keys[0])
  return (
    <main className="wide">
      {SAMPLE_NOTE}
      <div className="tabs" role="group" aria-label="Sample route">
        {keys.map((k) => <button key={k} aria-pressed={k === key} onClick={() => setKey(k)}>{k.replace('-', ' – ')}</button>)}
      </div>
      <RouteReference key={key} route={SAMPLE.routes[key]} kinds={SAMPLE.kinds} window={SAMPLE.window}
        trail={<>{link('/', 'Routes')} <span aria-hidden="true">/</span> {key.replace('-', ' – ')}</>} />
    </main>
  )
}

const SWATCHES: [keyof typeof LIGHT, string][] = [
  ['bg', 'Page'], ['surface', 'Card'], ['sunken', 'Sunken'], ['ink', 'Ink'], ['ink2', 'Ink 2'], ['ink3', 'Ink 3'], ['line', 'Line'], ['lineStrong', 'Line strong'],
  ['frame', 'Frame'], ['sign', 'Sign'], ['link', 'Link'], ['lower', 'Lower'], ['same', 'Same'], ['higher', 'Higher'], ['note', 'Note'], ['modelled', 'Modelled'],
]
const KINDS: Deficiency[] = ['protanopia', 'deuteranopia', 'tritanopia', 'achromatopsia']

/** /design: the system itself, for the people who build the pages. */
export function DesignSystem() {
  const r = SAMPLE.routes['KLAS-KLAX']
  const d = r.directions[0]
  const { rows, extra } = fillRows(d.route, SAMPLE.kinds)
  return (
    <main className="wide">
      <PageHeader title="Design system" lead="Colour, type, spacing and the shared components of AirLaneLog. site/DESIGN.md explains each decision; this page shows them with real figures." />

      <Section id="colour" title="Colour">
        <p>Light by default, dark when the reader’s system asks for it. Contrast is the WCAG ratio against the card colour; text needs 4.5, marks and borders 3.</p>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 my-4">
          {SWATCHES.map(([k, name]) => (
            <div key={k} className="rounded-[var(--radius-control)] border border-line overflow-hidden bg-surface">
              <div className="flex h-12"><span className="flex-1" style={{ background: LIGHT[k] }} /><span className="flex-1" style={{ background: DARK[k] }} /></div>
              <div className="px-2.5 py-1.5 text-caption">
                <strong className="block text-ink">{name}</strong>
                <span className="text-ink-2 tabular-nums">{LIGHT[k]} · {contrast(LIGHT[k], LIGHT.surface).toFixed(1)}:1</span>
              </div>
            </div>
          ))}
        </div>
        <h3>Groups under colour vision deficiencies</h3>
        <p>Distance in OKLab between the group colours as simulated (Machado 2009). Above 0.1 is a clear difference. Without any colour vision the colours merge, which is why the groups are also a word, a symbol, a bar pattern and a position.</p>
        <div className="table-wrap">
          <table className="data">
            <thead><tr><th scope="col">Vision</th><th scope="col">Lower – same</th><th scope="col">Lower – higher</th><th scope="col">Same – higher</th></tr></thead>
            <tbody>
              {[undefined, ...KINDS].map((k) => (
                <tr key={k ?? 'normal'}>
                  <td>{k ?? 'typical'}</td>
                  <td>{distance(LIGHT.lower, LIGHT.same, k).toFixed(2)}</td>
                  <td>{distance(LIGHT.lower, LIGHT.higher, k).toFixed(2)}</td>
                  <td>{distance(LIGHT.same, LIGHT.higher, k).toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>

      <Section id="type" title="Type">
        <p>Text in Atkinson Hyperlegible Next, made by the Braille Institute for readers with low vision: letters that cannot be mistaken for each other (0 and O, 1, l and I), which also matters for airport codes. Headings and figures in Host Grotesk, the face of the Leosforge wordmarks. Weights 400 to 800, tabular figures everywhere.</p>
        <div className="card space-y-4">
          <p className="!m-0 text-figure font-extrabold">61 <span className="text-lead">kg</span></p>
          <p className="!m-0 text-title font-extrabold">Figure · Title 28–40px</p>
          <p className="!m-0 text-section font-bold">Section 21–26px</p>
          <p className="!m-0 text-lead text-ink-2">Lead 20px: one or two sentences that answer the page’s question.</p>
          <p className="!m-0 text-body">Body 17px at a 68-character measure. Every figure is an estimate from a model, and everything that had to be filled in is shown next to it.</p>
          <p className="!m-0 text-small text-ink-2">Small 15px for notes, tables and facts.</p>
          <p className="!m-0 text-caption text-ink-3">Caption 13px for chart labels and secondary facts. Nothing smaller.</p>
        </div>
      </Section>

      <Section id="components" title="Components">
        <h3>Route sign</h3>
        <div className="flex flex-wrap gap-4 items-center">
          <RouteSign from="LAS" to="LAX" fromCity="Las Vegas" toCity="Los Angeles" both />
          <RouteSign from="LHR" to="LAX" size="small" />
        </div>
        <h3>Group marks</h3>
        <div className="flex flex-wrap gap-5"><GroupMark group="lower" /><GroupMark group="same" /><GroupMark group="higher" /><GroupMark group={null} /></div>
        <h3>Headline figure with what is filled in</h3>
        <HeadlineFigure value={61} unit="kg CO2e per passenger, one way" qualifier="An estimate for the typical flight from Las Vegas to Los Angeles." p25={51.8} p75={70} bandPct={11}
          facts={[[d.route.flights, 'flights'], [d.route.days, 'days'], [d.route.aircraft, 'different aircraft']]}>
          <FilledInLabel rows={rows} extra={extra} universal={universalKinds(SAMPLE.kinds)} />
        </HeadlineFigure>
        <h3>Comparison block (compact)</h3>
        <ComparisonBlock compact routeMedian={61} thresholdPct={15} unit="kg CO2e per passenger, one way (estimate)" unitShort="kg" label="Example"
          items={[
            { key: 'a', label: 'Boeing 737 MAX 8', flights: 11, days: 5, aircraft: 11, median: 45.8, p25: 45.3, p75: 46.4, bandPct: 18.3, group: 'lower', vsRoutePct: -25.1 },
            { key: 'b', label: 'Boeing 737-800', flights: 26, days: 6, aircraft: 19, median: 57.1, p25: 54.8, p75: 59.5, bandPct: 11, group: 'same', vsRoutePct: -6.4 },
            { key: 'c', label: 'Embraer E175', flights: 20, days: 6, aircraft: 17, median: 79.4, p25: 78.3, p75: 81, bandPct: 15.8, group: 'higher', vsRoutePct: 30.1 },
          ]} />
        <h3>Notes and disclosures</h3>
        <Note title="Private preview.">The fuel model was checked against what US airlines report per flight hour, not against measured fuel of single flights.</Note>
        <Note tone="plain">An aside that does not limit the figures.</Note>
        <Disclosure summary="How this was estimated">
          <p>The detail behind a figure goes here. It is closed by default only when the figure itself already carries its uncertainty and filled-in shares.</p>
        </Disclosure>
        <h3>Facts, tabs, search, table</h3>
        <FactRow items={[[123, 'flights'], [6, 'days'], [110, 'different aircraft'], ['380 km', 'distance']]} />
        <div className="tabs" role="group" aria-label="Example tabs"><button aria-pressed="true">LAS to LAX</button><button aria-pressed="false">LAX to LAS</button></div>
        <div className="grid sm:grid-cols-2 gap-3 max-w-[36rem]">
          <label className="text-small font-bold">From<input className="search mt-1" type="search" placeholder="LAS, Las Vegas…" /></label>
          <label className="text-small font-bold">To<input className="search mt-1" type="search" placeholder="LAX, Los Angeles…" /></label>
        </div>
        <div className="table-wrap mt-6">
          <table className="data">
            <caption>Aircraft types on the route, from the lowest to the highest estimate</caption>
            <thead><tr><th scope="col">Type</th><th scope="col">Flights</th><th scope="col">kg per passenger</th><th scope="col">Against the route</th></tr></thead>
            <tbody>
              <tr><td>{link('/design/route', 'Boeing 737 MAX 8')}</td><td>11</td><td>45.8</td><td><GroupMark group="lower" /> −25%</td></tr>
              <tr><td>{link('/design/route', 'Boeing 737-800')}</td><td>26</td><td>57.1</td><td><GroupMark group="same" /> −6%</td></tr>
              <tr><td>{link('/design/route', 'Embraer E175')}</td><td>20</td><td>79.4</td><td><GroupMark group="higher" /> +30%</td></tr>
            </tbody>
          </table>
        </div>
        <p className="mt-8"><a href="/design/route" onClick={(e) => { e.preventDefault(); go('/design/route') }}>See the reference route page</a></p>
      </Section>
    </main>
  )
}
