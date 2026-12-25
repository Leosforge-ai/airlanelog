import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig, loadEnv } from 'vite'

const appVersion = (JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')) as { version: string }).version

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)), 'VITE_')
  return {
    define: { __APP_VERSION__: JSON.stringify(appVersion) },
    plugins: [
      react(),
      tailwindcss(),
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
    ],
    server: { port: 5174, strictPort: true },
    build: { sourcemap: false },
  }
})
