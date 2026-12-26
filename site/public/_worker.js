// Contact form for airlanelog.leosforge.xyz (Cloudflare Pages advanced mode; _routes.json sends only /api/contact here).
// A plain HTML form (the Contact page of the site) posts here. Cloudflare Turnstile is checked, then one email goes out through the Cloudflare
// Email Service REST API with this site's own token. Nothing is stored and nothing about the message is logged.
// Every outcome is a 303 redirect to a static page, so no failure page is ever a 5xx the edge would replace.
//
// Pages settings (all on the project "airlanelog"):
//   AIRLANELOG_EMAIL_API_KEY         secret  Cloudflare API token, Email Sending only (sends from noreply@contact-form.leosforge.xyz)
//                                            (the older name AIRLANELOG_EMAIL_API_TOKEN is read if the new one is missing)
//   AIRLANELOG_TURNSTILE_SECRET_KEY  secret  secret key of this site's Turnstile widget
//   EMAIL_ACCOUNT_ID                text    Cloudflare account ID (32 hex characters)
const ACCENT = '#e6b219' // the Cut mark colour of this site, the small accent of the mail
const SITE = 'AirLaneLog'
const FROM = 'noreply@contact-form.leosforge.xyz' // the one sending domain of all Leosforge sites (docs/CONTACT_FORM_STANDARD.md)
const TO = 'contact@leosforge.xyz'
const FIELDS = new Set(['name', 'email', 'message', 'website', 'cf-turnstile-response'])
const MAX_BODY = 24576 // 2,000 characters percent-encoded as 3-byte UTF-8, plus the other fields and the token
const MAX = { name: 100, email: 254, message: 2000, token: 2048 }
const MIN_MESSAGE = 10
const TIMEOUT_MS = 8000
const address = /^[^\s@<>"',;]+@[^\s@<>"',;]+\.[^\s@<>"',;]+$/
// The message may hold line breaks and tabs; name and email may not hold any control character.
const control = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/
const strict = /[\u0000-\u001f\u007f-\u009f]/

// --- Mail format (docs/CONTACT_FORM_STANDARD.md, "Sending", Body): one text part and one simple HTML part, the same in every Leosforge form. ---
// No images, no remote resources, no tracking; every visitor input is HTML-escaped; the message keeps its line breaks.
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c])
const LANGUAGES = { de: 'Deutsch', en: 'English' }
const berlinTime = (date) => new Intl.DateTimeFormat('de-DE', { timeZone: 'Europe/Berlin', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(date) + ' (Europe/Berlin)'

function mailContent({ site, accent, host, name, email, lang, message, when = new Date() }) {
  const rows = [['Name', name || '(keine Angabe / not given)'], ['E-Mail', email]]
  if (LANGUAGES[lang]) rows.push(['Sprache', LANGUAGES[lang]])
  rows.push(['Zeit', berlinTime(when)])
  const footer = [`Gesendet über das Kontaktformular auf ${host}. Antworten geht an den Absender (Reply-To).`, 'Die Seite speichert diese Nachricht nicht. Nach Erledigung löschen, spätestens 3 Monate nach dem letzten Kontakt (siehe /datenschutz).']
  const width = Math.max(...rows.map(([label]) => label.length)) + 2
  const text = [`${site} Kontaktformular`, '='.repeat(`${site} Kontaktformular`.length), '',
    ...rows.map(([label, value]) => `${`${label}:`.padEnd(width)}${value}`), '', 'Nachricht', '---------', message, '', '--', ...footer].join('\n')

  const wrap = 'word-break:break-word;overflow-wrap:anywhere'
  const cell = 'padding:4px 0;font:15px/1.5 Arial,Helvetica,sans-serif'
  const fields = rows.map(([label, value]) => `<tr><td class="mu" style="${cell};color:#6b6c70;width:86px;vertical-align:top">${label}</td><td class="tx" style="${cell};color:#17181a;${wrap}">${label === 'E-Mail' && !/[?%]/.test(value) ? `<a href="mailto:${escapeHtml(value)}" style="color:#1a5fd0">${escapeHtml(value)}</a>` : escapeHtml(value)}</td></tr>`).join('')
  const html = `<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark"><title>${escapeHtml(site)} Kontaktformular</title>
<style>:root{color-scheme:light dark;supported-color-schemes:light dark}@media (prefers-color-scheme:dark){.bg{background:#111214!important}.card{background:#1b1c1f!important}.tx{color:#ececec!important}.mu{color:#a6a7ab!important}.msg{background:#26272b!important;color:#ececec!important}a{color:#8ab4ff!important}}</style></head>
<body class="bg" style="margin:0;padding:0;background:#f4f4f2"><table role="presentation" class="bg" width="100%" cellpadding="0" cellspacing="0" style="background:#f4f4f2"><tr><td align="center" style="padding:20px 12px">
<table role="presentation" class="card" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;table-layout:fixed;background:#ffffff;border-top:5px solid ${accent};border-radius:6px">
<tr><td style="padding:20px 24px 8px"><div class="tx" style="font:bold 20px/1.3 Arial,Helvetica,sans-serif;color:#17181a">${escapeHtml(site)}</div><div class="mu" style="font:14px/1.4 Arial,Helvetica,sans-serif;color:#6b6c70">Neue Nachricht über das Kontaktformular</div></td></tr>
<tr><td style="padding:8px 24px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="table-layout:fixed">${fields}</table></td></tr>
<tr><td style="padding:8px 24px 4px"><div class="mu" style="font:bold 13px/1.4 Arial,Helvetica,sans-serif;color:#6b6c70;text-transform:uppercase;letter-spacing:.06em;padding-bottom:6px">Nachricht</div><div class="msg" style="background:#f4f4f2;border-left:4px solid ${accent};padding:12px 14px;font:16px/1.55 Arial,Helvetica,sans-serif;color:#17181a;white-space:pre-wrap;${wrap}">${escapeHtml(message).replace(/\n/g, '<br>')}</div></td></tr>
<tr><td class="mu" style="padding:16px 24px 20px;font:12px/1.5 Arial,Helvetica,sans-serif;color:#6b6c70">${footer.map(escapeHtml).join('<br>')}</td></tr>
</table></td></tr></table></body></html>`
  return { text, html }
}
// --- end of the mail format ---

function redirect(request, ok, code) {
  const page = ok ? '/contact/sent' : `/contact/error?code=${code}`
  return new Response(null, {
    status: 303,
    headers: { location: new URL(page, request.url).toString(), 'cache-control': 'no-store' },
  })
}

// Reads at most `limit` bytes; null when the body is longer or not valid UTF-8.
async function readBody(request, limit) {
  const declared = Number(request.headers.get('content-length'))
  if (Number.isFinite(declared) && declared > limit) return null
  const reader = request.body?.getReader()
  if (!reader) return ''
  const chunks = []
  let size = 0
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > limit) { await reader.cancel().catch(() => {}); return null }
      chunks.push(value)
    }
  } catch { return null } // the client dropped the connection mid-upload
  const bytes = new Uint8Array(size)
  let at = 0
  for (const chunk of chunks) { bytes.set(chunk, at); at += chunk.byteLength }
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes) } catch { return null }
}

// Failure codes (in the address of the error page, never a 5xx): 400 invalid fields, 403 bot check failed or wrong
// origin, 408 timeout, 413 too large or not UTF-8, 415 not a form post, 424 no usable answer from a service,
// 412 not configured, or Cloudflare's own API error code (four digits or more).
async function contact(request, env) {
  if (request.method !== 'POST') return new Response('Method not allowed', { status: 405, headers: { allow: 'POST' } })
  if (request.headers.get('origin') !== new URL(request.url).origin) return redirect(request, false, 403)
  if (!request.headers.get('content-type')?.toLowerCase().startsWith('application/x-www-form-urlencoded')) {
    return redirect(request, false, 415)
  }
  const raw = await readBody(request, MAX_BODY)
  if (raw === null) return redirect(request, false, 413)
  const form = new URLSearchParams(raw)

  const token = env.AIRLANELOG_EMAIL_API_KEY || env.AIRLANELOG_EMAIL_API_TOKEN
  const secret = env.AIRLANELOG_TURNSTILE_SECRET_KEY
  const account = env.EMAIL_ACCOUNT_ID
  if (!/^[!-~]+$/.test(token ?? '') || !/^[!-~]+$/.test(secret ?? '') || !/^[0-9a-f]{32}$/.test(account ?? '')) {
    return redirect(request, false, 412)
  }
  const keys = [...form.keys()]
  if (new Set(keys).size !== keys.length || keys.some(key => !FIELDS.has(key))) return redirect(request, false, 400)
  // The hidden field is only ever filled by programs: answer as if it worked, send nothing.
  if (form.get('website')) return redirect(request, true)

  const name = (form.get('name') ?? '').trim()
  const email = (form.get('email') ?? '').trim()
  const message = (form.get('message') ?? '').replace(/\r\n?/g, '\n').trim()
  const challenge = form.get('cf-turnstile-response') ?? ''
  if (message.length < MIN_MESSAGE || message.length > MAX.message || control.test(message)
      || name.length > MAX.name || strict.test(name)
      || !email || email.length > MAX.email || strict.test(email) || !address.test(email)) return redirect(request, false, 400)

  // No token (the widget was not solved, or was drawn again just before sending) is a failed bot check, not bad input.
  if (!challenge || challenge.length > MAX.token) return redirect(request, false, 403)

  try {
    const check = await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ secret, response: challenge }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
    const verdict = await check.json().catch(() => null)
    if (!verdict) return redirect(request, false, 424)
    // Siteverify names the hostname the widget was solved on; an answer without this site's hostname is refused too.
    if (verdict.success !== true || verdict.hostname !== new URL(request.url).hostname) {
      return redirect(request, false, 403)
    }
    const send = await fetch(`https://api.cloudflare.com/client/v4/accounts/${account}/email/sending/send`, {
      method: 'POST',
      headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: JSON.stringify({
        from: FROM,
        to: TO,
        reply_to: email,
        subject: `${SITE} Kontaktformular`,
        ...mailContent({ site: SITE, accent: ACCENT, host: new URL(request.url).hostname, name, email, lang: 'en', message }),
      }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    })
    if (!send.ok) {
      const code = (await send.json().catch(() => null))?.errors?.[0]?.code
      return redirect(request, false, Number.isSafeInteger(code) && code >= 1000 ? code : 424)
    }
  } catch (error) {
    return redirect(request, false, error?.name === 'TimeoutError' ? 408 : 424)
  }
  return redirect(request, true)
}

export default {
  async fetch(request, env) {
    if (new URL(request.url).pathname === '/api/contact') return contact(request, env)
    return env.ASSETS.fetch(request)
  },
}
