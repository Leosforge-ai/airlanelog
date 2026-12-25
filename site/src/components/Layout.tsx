import type { ReactNode } from 'react'
import { PRODUCT_NAME } from '../brand.ts'
import { go, link } from '../nav.tsx'

const NAV: [string, string][] = [['/', 'Routes'], ['/types', 'Aircraft types'], ['/airlines', 'Airlines'], ['/coverage', 'Data quality and coverage'], ['/methodology', 'Method'], ['/disclosures', 'Disclosures'], ['/sources', 'Sources']]

export default function Layout({ current, children }: { current: string; children: ReactNode }) {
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
              <span key={to}>{link(to, label, undefined, current === to)}</span>
            ))}
          </nav>
        </div>
      </header>
      <div id="main" tabIndex={-1}>{children}</div>
      <footer style={{ borderTop: '1px solid var(--line)' }}>
        <div className="wide muted" style={{ fontSize: '0.88rem', paddingTop: '1rem', paddingBottom: '1.5rem' }}>
          <nav aria-label="Legal" className="nav" style={{ display: 'flex', flexWrap: 'wrap' }}>
            {link('/impressum', 'Impressum')}{link('/datenschutz', 'Datenschutz')}{link('/sources', 'Sources and credits')}{link('/disclosures', 'Disclosures')}
          </nav>
          <p style={{ margin: '0.5rem 0' }}>
            {PRODUCT_NAME} v{__APP_VERSION__}. A private preview: figures are estimates, not a certified report and not for navigation. The code is licensed under the PolyForm Noncommercial License 1.0.0:
            source-available, not open source. Data derived from adsb.lol are under ODbL-1.0 (see Sources). Texts of this site were drafted with AI assistance (EU AI Act, Art. 50) and
            are not yet reviewed by the operator.
          </p>
        </div>
      </footer>
    </>
  )
}
