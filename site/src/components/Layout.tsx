import type { ReactNode } from 'react'
import { PRODUCT_NAME } from '../brand.ts'
import { go, link } from '../nav.tsx'

const NAV: [string, string][] = [['/', 'Routes'], ['/types', 'Aircraft types'], ['/airlines', 'Airlines'], ['/coverage', 'Data quality and coverage'], ['/methodology', 'Method'], ['/disclosures', 'Disclosures'], ['/sources', 'Sources']]

/** The logo: a yellow sign with a route on it, the same mark as the favicon. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="6" fill="var(--c-sign)" />
      <path d="M6 22 C 11 10, 21 10, 26 22" fill="none" stroke="var(--c-sign-ink)" strokeWidth="2.6" strokeLinecap="round" strokeDasharray="0.1 5.2" />
      <circle cx="6" cy="22" r="3" fill="var(--c-sign-ink)" />
      <path d="M22.5 19.5 L26 22.6 L27.6 18.2" fill="none" stroke="var(--c-sign-ink)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

/** The frame of every page: a dark masthead with the sign mark and the navigation, the page, and a quiet footer with the licence and notices. */
export default function Layout({ current, children }: { current: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <a className="skip" href="#main">Skip to the content</a>
      <header className="bg-frame text-frame-ink">
        <div className="mx-auto flex max-w-[var(--container-frame)] flex-wrap items-center gap-x-6 px-5 sm:px-8">
          <a href="/" onClick={(e) => { e.preventDefault(); go('/') }} className="inline-flex min-h-14 items-center gap-2.5 text-[1.125rem] font-extrabold tracking-[0.01em] text-frame-ink no-underline hover:text-frame-ink">
            <Mark />{PRODUCT_NAME}
          </a>
          <nav className="nav -mx-3 flex flex-1 overflow-x-auto whitespace-nowrap sm:mx-0 sm:justify-end" aria-label="Main">
            {NAV.map(([to, label]) => <span key={to} className="flex">{link(to, label, undefined, current === to)}</span>)}
          </nav>
        </div>
      </header>
      <div id="main" tabIndex={-1} className="flex-1 outline-none">{children}</div>
      <footer className="border-t border-line bg-surface">
        <div className="mx-auto grid max-w-[var(--container-frame)] gap-6 px-5 py-8 sm:grid-cols-[1fr_2fr] sm:px-8">
          <div>
            <p className="!m-0 inline-flex items-center gap-2 font-extrabold"><Mark size={22} />{PRODUCT_NAME}</p>
            <nav aria-label="Legal" className="footer-nav mt-2 flex flex-wrap gap-x-4">
              {link('/impressum', 'Impressum')}{link('/datenschutz', 'Datenschutz')}{link('/sources', 'Sources and credits')}{link('/disclosures', 'Disclosures')}{link('/design', 'Design system')}
            </nav>
          </div>
          <div className="space-y-2 text-small text-ink-2 [&_p]:m-0 [&_p]:max-w-[var(--container-read)]">
            <p><strong className="text-ink">A private preview.</strong> Figures are estimates, not a certified report and not for navigation.</p>
            <p>Version {__APP_VERSION__}. The code is licensed under the PolyForm Noncommercial License 1.0.0: source-available, not open source. Data derived from adsb.lol are under ODbL-1.0 (see Sources). Font: Atkinson Hyperlegible Next, SIL Open Font License 1.1.</p>
            <p>Texts of this site were drafted with AI assistance (EU AI Act, Art. 50) and are not yet reviewed by the operator.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
