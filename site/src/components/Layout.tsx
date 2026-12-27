import type { ReactNode } from 'react'
import { Logo } from './Logo.tsx'
import ThemeSwitch from './ThemeSwitch.tsx'
import { go, link } from '../nav.tsx'
import { PRODUCT_NAME } from '../brand.ts'

const NAV: [string, string][] = [['/', 'Routes'], ['/types', 'Aircraft types'], ['/airlines', 'Airlines'], ['/coverage', 'Data quality and coverage'], ['/methodology', 'Method'], ['/disclosures', 'Disclosures'], ['/sources', 'Sources']]

/** The frame of every page: a dark masthead with the sign mark and the navigation, the page, and a quiet footer with the licence and notices. */
export default function Layout({ current, children }: { current: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <a className="skip" href="#main">Skip to the content</a>
      <header className="bg-frame text-frame-ink">
        <div className="mx-auto flex max-w-[calc(var(--container-frame)+8rem)] flex-wrap items-center gap-x-6 px-5 sm:px-8">
          <a href="/" onClick={(e) => { e.preventDefault(); go('/') }} className="inline-flex min-h-14 items-center gap-2.5 text-[1.125rem] font-extrabold tracking-[0.01em] text-frame-ink no-underline hover:text-frame-ink order-1">
            <Logo />
          </a>
          <div className="order-2 ml-auto lg:order-3 lg:ml-0"><ThemeSwitch /></div>
          <nav className="nav order-3 -mx-3 flex basis-full overflow-x-auto whitespace-nowrap pb-1 lg:order-2 lg:mx-0 lg:basis-auto lg:flex-1 lg:justify-end lg:pb-0" aria-label="Main">
            {NAV.map(([to, label]) => <span key={to} className="flex">{link(to, label, undefined, current === to)}</span>)}
          </nav>
        </div>
      </header>
      <div id="main" tabIndex={-1} className="flex-1 outline-none">{children}</div>
      <footer className="border-t border-line bg-surface">
        <div className="mx-auto grid max-w-[var(--container-frame)] gap-6 px-5 py-8 sm:grid-cols-[1fr_2fr] sm:px-8">
          <div>
            <p className="!m-0 font-extrabold"><Logo height={24} tone="surface" /></p>
            <nav aria-label="Legal" className="footer-nav mt-2 flex flex-wrap gap-x-4">
              {link('/contact', 'Contact')}{link('/impressum', 'Impressum')}{link('/datenschutz', 'Datenschutz')}<button type="button" className="linkbtn" data-consent-open>Statistics settings / Statistik-Einstellungen</button>{link('/sources', 'Sources and credits')}{link('/disclosures', 'Disclosures')}{import.meta.env.DEV && link('/design', 'Design system')}
            </nav>
          </div>
          <div className="space-y-2 text-small text-ink-2 [&_p]:m-0 [&_p]:max-w-[var(--container-read)]">
            <p><strong className="text-ink">Figures are estimates.</strong> They are modelled, not a certified report and not for navigation.</p>
            <p>Version {__APP_VERSION__}. The code is licensed under the PolyForm Noncommercial License 1.0.0: source-available, not open source. Data derived from adsb.lol are under ODbL-1.0 (see Sources). Fonts: Atkinson Hyperlegible Next (Braille Institute) and Host Grotesk (Element Type), both under the SIL Open Font License 1.1, served from this site. Logo and colours: the Leosforge brand kit. {PRODUCT_NAME} is a project on <a href="https://www.leosforge.xyz/en/">Leosforge</a>.</p>
            <p>Texts of this site were drafted with AI assistance (EU AI Act, Art. 50) and are not yet reviewed by the operator.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
