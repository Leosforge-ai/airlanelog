// Lets the tests import the .ts modules of src/ directly: the node of this machine has no TypeScript support, so esbuild (a dependency of vite) strips the types.
import { register } from 'node:module'
register('./ts-hooks.mjs', import.meta.url)
