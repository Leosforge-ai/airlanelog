import { EFFECTS } from '../content/effects.ts'
import { WithBase } from '../DataContext.tsx'
import { int, pct } from '../lib/format.ts'

export default function Disclosures() {
  return (
    <main className="doc">
      <h1>Disclosures: what is filled in</h1>
      <p>
        Whenever information is missing, the site fills it in and says so. This page lists every kind, how it is produced, how many flights of the comparison window it touches and its measured effect.
        The same list is next to every figure. The effects are measurements on published days; they are not a validation against measured fuel. The full table is <code>docs/DISCLOSURES.md</code>.
      </p>
      <WithBase>
        {({ meta }) => {
          const v = meta.factor_verification
          return (
            <>
              <h2>Rules for the whole site</h2>
              <ul>{meta.general.map((g) => <li key={g}>{g}</li>)}{meta.window.disclosure.map((g) => <li key={g}>{g}</li>)}</ul>
              <h2>The kinds, with their share of the {int(meta.window.legs)} flights of the window</h2>
              {meta.kinds.map((k) => (
                <section key={k.code} id={k.code} className="panel" style={{ margin: '0.8rem 0' }}>
                  <h3 style={{ margin: 0 }}>{k.title} <code style={{ fontSize: '0.8rem', fontWeight: 400 }}>{k.code}</code></h3>
                  <p><strong>{k.window_pct === 0 ? 'No flight of the window.' : `${pct(k.window_pct)} of flights.`}</strong> {k.text}</p>
                  <p className="muted"><strong>Measured effect.</strong> {EFFECTS[k.code]}</p>
                </section>
              ))}
              <h2 id="intensity">Flights without a per-passenger or per-tonne figure</h2>
              <ul>{meta.intensity_rules.map((g) => <li key={g}>{g}</li>)}</ul>
              <h2 id="grades">Quality grades and uncertainty</h2>
              <ul>{meta.uncertainty.grades.map((g) => <li key={g.grade}><strong>{g.grade}</strong>: {g.meaning}</li>)}</ul>
              <ul>{meta.uncertainty.text.map((t) => <li key={t}>{t}</li>)}</ul>
              <h2 id="factors">Emission factors: who verified what</h2>
              {v ? (
                <>
                  <p>Status <strong>{v.status}</strong>{v.verified_by ? `: ${v.verified_by}, ${v.verified_on}` : ''}. Record version {v.seed_version}, digest <code>{v.seed_sha256.slice(0, 16)}…</code>.</p>
                  {v.constants.map((c) => (
                    <div key={c.name} className="panel" style={{ margin: '0.6rem 0' }}>
                      <h3 style={{ margin: 0 }}>{c.name.replaceAll('_', ' ')} = {c.value} {c.unit}</h3>
                      <p>{c.method}</p>
                      <ul>{c.sources.map((s) => <li key={s.document + s.locator}>{s.document}, {s.edition}, {s.locator}</li>)}</ul>
                      {c.caveat && <p className="muted"><strong>Caveat.</strong> {c.caveat}</p>}
                    </div>
                  ))}
                </>
              ) : <p>No verification record in this data.</p>}
              <h2>Where the raw data came from</h2>
              <ul>
                {meta.sources.map((s) => <li key={s.day}>{s.day}: adsb.lol release <code>{s.release_tag}</code>{s.fallback ? `, fallback ${s.fallback}` : ''}</li>)}
                {meta.source_notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </>
          )
        }}
      </WithBase>
    </main>
  )
}
