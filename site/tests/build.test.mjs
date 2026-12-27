import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, readdirSync, rmSync, statSync, existsSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { SITE, walk } from './helpers.mjs'

const vite = join(SITE, 'node_modules', '.bin', 'vite')
const build = (out, env) => spawnSync(vite, ['build', '--mode', 'check', '--outDir', out, '--emptyOutDir'], { cwd: SITE, env: { ...process.env, ...env }, encoding: 'utf8' })
const OPERATOR = { VITE_OPERATOR_NAME: 'Test Operator', VITE_OPERATOR_CARE_OF: 'c/o Test', VITE_OPERATOR_STREET: 'Teststrasse 1', VITE_OPERATOR_CITY: '10115 Berlin' }

test('the site builds, ships its own files only and has the headers and the fallback for a static host', () => {
  const out = mkdtempSync(join(tmpdir(), 'site-build-'))
  try {
    const result = build(out, OPERATOR)
    assert.equal(result.status, 0, result.stderr + result.stdout)
    const files = walk(out).map((p) => p.slice(out.length + 1))
    for (const required of ['index.html', 'app.html', '404.html', 'types.html', 'contact/sent.html', 'favicon.svg', '_headers', '_redirects', 'robots.txt', 'sitemap.xml', '_worker.js', '_routes.json']) assert.ok(files.includes(required), required)
    assert.ok(files.some((f) => /^assets\/index-.*\.js$/.test(f)) && files.some((f) => /^assets\/index-.*\.css$/.test(f)))
    assert.ok(!files.some((f) => f.endsWith('.map')), 'no source maps')
    const html = readFileSync(join(out, 'index.html'), 'utf8')
    assert.doesNotMatch(html, /consent\.js|cloudflareinsights/, 'without a token the page carries no consent tag')
    // the only absolute addresses: the site's own (canonical, og:url, preview image) and those named in the structured data block
    assert.doesNotMatch(html.replace(/<script type="application\/ld\+json">.*?<\/script>/s, '').replace(/https:\/\/airlanelog\.leosforge\.xyz\/[a-z0-9.-]*/g, ''), /https?:\/\//)
    for (const f of ['social-preview.png', 'favicon.ico', 'apple-touch-icon.png', 'site.webmanifest', 'icon-192.png', 'icon-512.png', 'icon-maskable-512.png', 'brand/airlanelog-lockup-dark.svg', 'brand/airlanelog-lockup-light.svg', 'fonts/host-grotesk-latin.woff2', 'fonts/OFL-HostGrotesk.txt', 'fonts/OFL-AtkinsonHyperlegibleNext.txt']) assert.ok(files.includes(f), f)
    for (const m of html.matchAll(/(?:href|content)="(https:\/\/airlanelog\.leosforge\.xyz\/)?(\/?[a-z0-9.-]+\.(?:png|ico|svg|webmanifest))"/g)) assert.ok(files.includes(m[2].replace(/^\//, '')), `${m[2]} is in the build`)
    // _worker.js is the contact function (a server file, never sent to a browser; tests/worker.test.mjs); _routes.json runs it for /api/contact only
    assert.deepEqual(JSON.parse(readFileSync(join(out, '_routes.json'), 'utf8')).include, ['/api/contact'])
    for (const f of files.filter((f) => (f.endsWith('.js') && f !== '_worker.js') || f.endsWith('.css'))) {
      const body = readFileSync(join(out, f), 'utf8')
      assert.doesNotMatch(body, /fetch\(["'`]https?:/, f)
      assert.doesNotMatch(body, /url\(["']?https?:/, f)
      assert.doesNotMatch(body, /sessionStorage|document\.cookie|indexedDB/, f)
      if (f === 'consent.js') assert.ok(body.includes('airlanelog-consent') && !body.includes('airlanelog-theme'), 'consent.js stores only the statistics choice')
      else if (f.endsWith('.js')) assert.ok((body.match(/localStorage/g) ?? []).length <= 6 && body.includes('airlanelog-theme'), 'localStorage only for the theme choice')
      assert.ok(statSync(join(out, f)).size < 600_000, `${f} is small`)
    }
    // the operator details given in the environment are in the build, none of them in git
    const js = readFileSync(join(out, files.find((f) => /^assets\/index-.*\.js$/.test(f))), 'utf8')
    assert.match(js, /Teststrasse 1/)
    // no catch-all: route, type and airline pages go to the shell, every other unknown path gets 404.html with 404
    const redirects = readFileSync(join(out, '_redirects'), 'utf8')
    assert.doesNotMatch(redirects, /^\/\*/m)
    for (const prefix of ['route', 'type', 'airline']) assert.match(redirects, new RegExp(`^/${prefix}/\\* /app 200$`, 'm'))
  } finally {
    rmSync(out, { recursive: true, force: true })
  }
})

test('the build fails without the operator details unless a local preview is asked for', () => {
  const out = mkdtempSync(join(tmpdir(), 'site-build-'))
  try {
    const env = { VITE_OPERATOR_NAME: '', VITE_OPERATOR_CARE_OF: '', VITE_OPERATOR_STREET: '', VITE_OPERATOR_CITY: '', VITE_ALLOW_PLACEHOLDER_OPERATOR: '' }
    const result = build(out, env)
    assert.notEqual(result.status, 0)
    assert.match(result.stderr + result.stdout, /VITE_OPERATOR_NAME/)
    assert.equal(readdirSync(out).includes('index.html'), false)
    assert.equal(build(out, { ...env, VITE_ALLOW_PLACEHOLDER_OPERATOR: '1' }).status, 0)
    assert.ok(existsSync(join(out, 'index.html')))
  } finally {
    rmSync(out, { recursive: true, force: true })
  }
})
