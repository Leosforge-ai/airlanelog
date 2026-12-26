import { useEffect, type ReactNode } from 'react'
import Layout from './components/Layout.tsx'
import { usePath } from './nav.tsx'
import Home from './pages/Home.tsx'
import RoutePage from './pages/Route.tsx'
import Overview from './pages/Overview.tsx'
import Entity from './pages/Entity.tsx'
import Coverage from './pages/Coverage.tsx'
import Methodology from './pages/Methodology.tsx'
import Disclosures from './pages/Disclosures.tsx'
import Sources from './pages/Sources.tsx'
import Impressum from './pages/Impressum.tsx'
import Datenschutz from './pages/Datenschutz.tsx'
import { Contact, ContactError, ContactSent } from './pages/Contact.tsx'
import { PRODUCT_NAME, SITE_ORIGIN } from './brand.ts'
import { DesignRoute, DesignSystem } from './design/DesignPages.tsx'

const TITLES: Record<string, string> = {
  '/': 'Routes', '/types': 'Aircraft types', '/airlines': 'Airlines', '/coverage': 'Data quality and coverage', '/methodology': 'Method', '/disclosures': 'Disclosures',
  '/sources': 'Sources and credits', '/impressum': 'Impressum', '/datenschutz': 'Datenschutzerklärung', '/contact': 'Contact', '/contact/sent': 'Message sent', '/contact/error': 'Message not sent', '/design': 'Design system', '/design/route': 'Design reference: route page', '/404': 'Not found',
}

export default function App() {
  const match = usePath()
  const title = match.name === 'route' ? `Route ${match.param}` : match.name === 'type' ? `Aircraft type ${match.param}` : match.name === 'airline' ? `Airline ${match.param}` : TITLES[match.name]
  useEffect(() => {
    document.title = `${title} · ${PRODUCT_NAME}`
    if (!window.location.hash) window.scrollTo(0, 0)
  }, [title])
  useEffect(() => {
    // Search engines run the script: every page names its own address as canonical, and the answers of the contact form and the 404 page are kept out of the index.
    // (The static index.html carries neither, because the host serves it for every path.)
    const head = document.head
    let canonical = head.querySelector<HTMLLinkElement>('link[rel="canonical"]')
    if (!canonical) { canonical = document.createElement('link'); canonical.rel = 'canonical'; head.appendChild(canonical) }
    canonical.href = `${SITE_ORIGIN}${window.location.pathname.replace(/\/+$/, '') || '/'}`
    head.querySelector('meta[name="robots"]')?.remove()
    if (match.name === '/404' || match.name === '/contact/sent' || match.name === '/contact/error') {
      const robots = document.createElement('meta')
      robots.name = 'robots'
      robots.content = 'noindex'
      head.appendChild(robots)
    }
  }, [match.name, match.name === 'route' || match.name === 'type' || match.name === 'airline' ? match.param : ''])
  useEffect(() => {
    // In-page anchors work after the data has rendered.
    if (window.location.hash) setTimeout(() => document.getElementById(window.location.hash.slice(1))?.scrollIntoView(), 250)
  }, [title])
  let page: ReactNode
  switch (match.name) {
    case '/': page = <Home />; break
    case 'route': page = <RoutePage routeKey={match.param} />; break
    case '/types': page = <Overview kind="type" />; break
    case 'type': page = <Entity kind="type" code={match.param} />; break
    case '/airlines': page = <Overview kind="airline" />; break
    case 'airline': page = <Entity kind="airline" code={match.param} />; break
    case '/coverage': page = <Coverage />; break
    case '/methodology': page = <Methodology />; break
    case '/disclosures': page = <Disclosures />; break
    case '/sources': page = <Sources />; break
    case '/impressum': page = <Impressum />; break
    case '/datenschutz': page = <Datenschutz />; break
    case '/contact': page = <Contact />; break
    case '/contact/sent': page = <ContactSent />; break
    case '/contact/error': page = <ContactError />; break
    // The design pages show the system on a frozen copy of sample figures: for local previews only, never in a build that is published.
    case '/design': if (import.meta.env.DEV) { page = <DesignSystem />; break } // falls through
    case '/design/route': if (import.meta.env.DEV) { page = <DesignRoute />; break } // falls through
    default: page = <main className="doc" id="main"><h1>Page not found</h1><p>There is no such page. Start at the <a href="/">home page</a>.</p></main>
  }
  return <Layout current={match.name === 'route' ? '/' : match.name === 'type' ? '/types' : match.name === 'airline' ? '/airlines' : match.name}>{page}</Layout>
}
