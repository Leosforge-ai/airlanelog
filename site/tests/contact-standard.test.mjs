// The contact page follows docs/CONTACT_FORM_STANDARD.md: same fields in the same order, same limits, honeypot, Turnstile box, note, button.
import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const source = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'pages', 'Contact.tsx'), 'utf8')
const form = source.slice(source.indexOf('<form'), source.indexOf('</form>'))

test('fields come in the standard order', () => {
  const names = [...form.matchAll(/ name="(\w+)"/g)].map(m => m[1])
  assert.deepEqual(names, ['name', 'email', 'message', 'website'])
  assert.ok(form.indexOf('ref={box}') > form.indexOf('name="website"'), 'Turnstile box after the honeypot')
  assert.ok(form.indexOf('form-note') > form.indexOf('ref={box}') && form.indexOf('form-note') < form.indexOf('type="submit"'), 'note between the widget and the button')
})

test('limits and required fields match the standard', () => {
  assert.match(form, /id="name" name="name" type="text" maxLength=\{100\} autoComplete="name" \/>/)
  assert.match(form, /id="email" name="email" type="email" maxLength=\{254\} autoComplete="email" required \/>/)
  assert.match(form, /id="message" name="message" rows=\{8\} minLength=\{10\} maxLength=\{2000\} required/)
  assert.match(form, /name="website" type="text" tabIndex=\{-1\} autoComplete="off"/)
  assert.match(form, /className="trap" aria-hidden="true"/)
})

test('labels, note and button use the standard wording', () => {
  for (const text of ['Name <span className="muted">(optional)</span>', 'Email address <span className="muted">(for the reply)</span>', 'Message <span className="muted">(10 to 2000 characters)</span>',
    'Email address and message are needed so I can answer. I use them only for that, and the site does not store them', 'href="/datenschutz#contact-form"', '>Send</button>']) {
    assert.ok(form.includes(text), text)
  }
  assert.doesNotMatch(form, /reply_to|Reply address/)
})

test('the privacy notice names what the function really sends (sender, fixed subject, fields)', () => {
  const worker = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'public', '_worker.js'), 'utf8')
  const notice = readFileSync(join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'pages', 'Datenschutz.tsx'), 'utf8')
  const from = worker.match(/const FROM = '([^']+)'/)[1]
  assert.equal(from, 'noreply@contact-form.leosforge.xyz')
  assert.equal(notice.split(from).length - 1, 2, 'the notice names the sender once in German and once in English')
  assert.match(worker, /const SITE = 'AirLaneLog'/)
  assert.match(worker, /subject: `\$\{SITE\} Kontaktformular`/)
  assert.match(notice, /den Betreff \(immer derselbe Text\)/)
  assert.match(notice, /the subject \(always the same text\)/)
  assert.match(notice, /die von Ihnen angegebene Antwortadresse, den Betreff/)
  assert.match(notice, /the reply address you give, the subject/)
  assert.match(notice, /Ihre E-Mail-Adresse, eine Nachricht und freiwillig einen Namen/)
  assert.match(notice, /your email address, a message and, optionally, a name/)
  assert.doesNotMatch(notice, /noreply@airlanelog/)
})
