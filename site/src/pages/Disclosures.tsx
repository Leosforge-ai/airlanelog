import { EFFECTS } from '../content/effects.ts'
import { WithDay } from '../DataContext.tsx'
import { int, pct } from '../lib/format.ts'

export default function Disclosures() {
  return (
    <main className="doc">
      <h1>Disclosures: what is filled in</h1>
      <p>
        Whenever information is missing, {`the site`} fills it in and says so. This page lists every kind, how it is produced, how many flights of the published day it touches and its measured effect. The same list is next to every figure.
        The effects were measured on 2026-12-18; they are not a validation against measured fuel. The full table is <code>docs/DISCLOSURES.md</code>.
      </p>
      <WithDay>
        {(data) => {
          const d = data.summary.disclosure
          const v = d.factor_verification
          return (
            <>
              <h2>Rules for the whole site</h2>
              <ul>{d.general.map((g) => <li key={g}>{g}</li>)}</ul>
              <h2>The kinds, with their share of the {int(d.legs)} flights of the day</h2>
              {d.kinds.map((k) => (
                <section key={k.code} id={k.code} className="panel" style={{ margin: '0.8rem 0' }}>
                  <h3 style={{ margin: 0 }}>{k.title} <code style={{ fontSize: '0.8rem', fontWeight: 400 }}>{k.code}</code></h3>
                  <p><strong>{k.legs === 0 ? 'No flight of the day.' : `${pct(k.pct)} of flights (${int(k.legs)}).`}</strong> {k.text}</p>
                  <p className="muted"><strong>Measured effect.</strong> {EFFECTS[k.code]}</p>
                </section>
              ))}
              <h2 id="intensity">Flights without a per-passenger or per-tonne figure</h2>
              <ul>{d.intensity_rules.map((g) => <li key={g}>{g}</li>)}</ul>
              <h2 id="grades">Quality grades and uncertainty</h2>
              <ul>{d.uncertainty.grades.map((g) => <li key={g.grade}><strong>{g.grade}</strong>, {pct(g.pct)} of flights: {g.meaning}</li>)}</ul>
              <ul>{d.uncertainty.text.map((t) => <li key={t}>{t}</li>)}</ul>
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
                {d.sources.map((s) => <li key={s.day}>{s.day}: adsb.lol release <code>{s.release_tag}</code>{s.fallback ? `, fallback ${s.fallback}` : ''}</li>)}
                {d.source_notes.map((n) => <li key={n}>{n}</li>)}
              </ul>
            </>
          )
        }}
      </WithDay>
    </main>
  )
}
