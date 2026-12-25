import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { transform } from 'esbuild'

/** Lets the tests import .ts and .tsx modules of src/ directly: esbuild (a dependency of vite) strips the types and compiles the JSX. */
export async function load(url, context, nextLoad) {
  if (!url.endsWith('.ts') && !url.endsWith('.tsx')) return nextLoad(url, context)
  const source = await readFile(fileURLToPath(url), 'utf8')
  const { code } = await transform(source, { loader: url.endsWith('.tsx') ? 'tsx' : 'ts', jsx: 'automatic', format: 'esm', target: 'es2022', sourcefile: url, define: { __APP_VERSION__: '"test"', 'import.meta.env': JSON.stringify({ DEV: false, VITE_OPERATOR_NAME: 'Test Operator', VITE_OPERATOR_CARE_OF: 'c/o Test Care', VITE_OPERATOR_STREET: 'Teststrasse 1', VITE_OPERATOR_CITY: '12345 Teststadt' }) } })
  return { format: 'module', source: code, shortCircuit: true }
}
