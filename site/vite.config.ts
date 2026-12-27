import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig, loadEnv } from 'vite'
import { writeSeoPages } from './seo-build.ts'

const appVersion = (JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')) as { version: string }).version

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)), 'VITE_')
  return {
    define: { __APP_VERSION__: JSON.stringify(appVersion) },
    plugins: [
      react(),
      tailwindcss(),
      {
        // Web Analytics runs only after consent: the page carries the tag of public/consent.js (which adds the beacon after Accept), never the beacon itself.
        // The token is public (it is in the page source of every beacon), a build value, not a secret. Without it no tag is written: no banner, no beacon.
        name: 'consent-script',
        transformIndexHtml() {
          // The production build uses the token of the Web Analytics site airlanelog.leosforge.xyz (manual setup, created 2026-12-26) unless
          // VITE_CF_BEACON_TOKEN is set; other modes (tests, previews) have no token unless it is set.
          const token = (env.VITE_CF_BEACON_TOKEN || (mode === 'production' ? '61245998b9d84fef9907142e96b6ba82' : '')).trim()
          if (!token) return []
          if (!/^[0-9a-f]{32}$/.test(token)) throw new Error('VITE_CF_BEACON_TOKEN looks wrong (32 hex characters)')
          return [{ tag: 'script', attrs: { src: '/consent.js', defer: true, 'data-token': token }, injectTo: 'head' as const }]
        },
      },
      {
        // The Impressum needs the operator's name and address, which are not in git (same rule as SeaLaneLog): fail the build without them.
        name: 'operator-details',
        buildStart() {
          const missing = ['NAME', 'CARE_OF', 'STREET', 'CITY'].map((key) => `VITE_OPERATOR_${key}`).filter((key) => !env[key]?.trim())
          if (missing.length && env.VITE_ALLOW_PLACEHOLDER_OPERATOR !== '1') {
            throw new Error(`Missing ${missing.join(', ')}. Set them in site/.env.production.local (or VITE_ALLOW_PLACEHOLDER_OPERATOR=1 for a local preview).`)
          }
        },
      },
      {
        // One HTML file per static page (own title, description, canonical, link preview), app.html for route, type and airline pages,
        // 404.html and sitemap.xml: seo-build.ts.
        name: 'seo-pages',
        apply: 'build',
        writeBundle(options) {
          writeSeoPages(options.dir ?? fileURLToPath(new URL('./dist', import.meta.url)))
        },
      },
    ],
    server: { port: 5174, strictPort: true },
    build: { sourcemap: false },
  }
})
