import { useEffect } from 'react'
import Layout from './components/Layout.tsx'
import { usePath } from './nav.tsx'
import Home from './pages/Home.tsx'
import DataPage from './pages/Data.tsx'
import Analysis from './pages/Analysis.tsx'
import Methodology from './pages/Methodology.tsx'
import Disclosures from './pages/Disclosures.tsx'
import Sources from './pages/Sources.tsx'
import Impressum from './pages/Impressum.tsx'
import Datenschutz from './pages/Datenschutz.tsx'
import { PRODUCT_NAME } from './brand.ts'

const TITLES: Record<string, string> = {
  '/': 'Home', '/data': 'Data', '/analysis': 'Analysis', '/methodology': 'Methodology', '/disclosures': 'Disclosures',
  '/sources': 'Sources and credits', '/impressum': 'Impressum', '/datenschutz': 'Datenschutzerklärung', '/404': 'Not found',
}

export default function App() {
  const path = usePath()
  useEffect(() => {
    document.title = `${TITLES[path]} · ${PRODUCT_NAME}`
    if (!window.location.hash) window.scrollTo(0, 0)
  }, [path])
  useEffect(() => {
    // In-page anchors work after the data has rendered.
    if (window.location.hash) setTimeout(() => document.getElementById(window.location.hash.slice(1))?.scrollIntoView(), 150)
  }, [path])
  return (
    <Layout path={path}>
      {path === '/' && <Home />}
      {path === '/data' && <DataPage />}
      {path === '/analysis' && <Analysis />}
      {path === '/methodology' && <Methodology />}
      {path === '/disclosures' && <Disclosures />}
      {path === '/sources' && <Sources />}
      {path === '/impressum' && <Impressum />}
      {path === '/datenschutz' && <Datenschutz />}
      {path === '/404' && (
        <main className="doc" id="main"><h1>Page not found</h1><p>There is no such page. Start at the <a href="/">home page</a>.</p></main>
      )}
    </Layout>
  )
}
