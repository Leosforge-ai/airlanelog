import type { ReactNode } from 'react'
import { PRODUCT_NAME } from '../brand.ts'
import { useData } from '../DataContext.tsx'
import { go, link } from '../nav.tsx'
import type { Route } from '../lib/router.ts'

const NAV: [Route, string][] = [['/', 'Home'], ['/data', 'Data'], ['/analysis', 'Analysis'], ['/methodology', 'Methodology'], ['/disclosures', 'Disclosures'], ['/sources', 'Sources']]

export default function Layout({ path, children }: { path: Route; children: ReactNode }) {
  const { state, selectDay } = useData()
  return (
    <>
      <a className="skip" href="#main">Skip to the content</a>
      <header style={{ borderBottom: '1px solid var(--line)' }}>
        <div className="wide" style={{ paddingTop: '0.4rem', paddingBottom: '0.4rem', display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
          <a href="/" onClick={(e) => { e.preventDefault(); go('/') }}
            style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem', fontWeight: 700, fontSize: '1.1rem', color: '#fff', textDecoration: 'none', minHeight: 44 }}>
            <img src="/favicon.svg" alt="" width="26" height="26" />{PRODUCT_NAME}
          </a>
          <nav className="nav" aria-label="Main">
            {NAV.map(([to, label]) => (
              <span key={to}>{link(to, label, undefined, path === to)}</span>
            ))}
          </nav>
          {state.status === 'ready' && state.index.days.length > 1 && (
            <label style={{ fontSize: '0.9rem' }}>Day{' '}
              <select value={state.entry.day} onChange={(e) => selectDay(e.target.value)} style={{ minHeight: 44, background: '#0b1b2e', color: '#e2e8f0', border: '1px solid var(--line)', borderRadius: 8, padding: '0 0.5rem' }}>
                {state.index.days.map((d) => <option key={d.day}>{d.day}</option>)}
              </select>
            </label>
          )}
        </div>
      </header>
      <div id="main" tabIndex={-1}>{children}</div>
      <footer style={{ borderTop: '1px solid var(--line)' }}>
        <div className="wide muted" style={{ fontSize: '0.88rem', paddingTop: '1rem', paddingBottom: '1.5rem' }}>
          <nav aria-label="Legal" className="nav" style={{ display: 'flex', flexWrap: 'wrap' }}>
            {link('/impressum', 'Impressum')}{link('/datenschutz', 'Datenschutz')}{link('/sources', 'Sources and credits')}{link('/disclosures', 'Disclosures')}
          </nav>
          <p style={{ margin: '0.5rem 0' }}>
            {PRODUCT_NAME} v{__APP_VERSION__}. A private preview: not for navigation, not a certified report. The code is licensed under the PolyForm Noncommercial License 1.0.0:
            source-available, not open source. Data derived from adsb.lol are under ODbL-1.0 (see Sources). Texts of this site were drafted with AI assistance (EU AI Act, Art. 50) and
            are not yet reviewed by the operator.
          </p>
        </div>
      </footer>
    </>
  )
}
