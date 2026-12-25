import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { transform } from 'esbuild'

/** Lets the tests import .ts and .tsx modules of src/ directly: esbuild (a dependency of vite) strips the types and compiles the JSX. */
export async function load(url, context, nextLoad) {
  if (!url.endsWith('.ts') && !url.endsWith('.tsx')) return nextLoad(url, context)
  const source = await readFile(fileURLToPath(url), 'utf8')
  const { code } = await transform(source, { loader: url.endsWith('.tsx') ? 'tsx' : 'ts', jsx: 'automatic', format: 'esm', target: 'es2022', sourcefile: url, define: { __APP_VERSION__: '"test"' } })
  return { format: 'module', source: code, shortCircuit: true }
}
