# Contact form

The form follows the standard shared by all Leosforge sites: `docs/CONTACT_FORM_STANDARD.md`.

`/contact` shows a form once `VITE_TURNSTILE_SITE_KEY` is set at build time (in the untracked `site/.env.production.local`); without it the page shows only the email address. The form is a plain HTML post to `/api/contact`, handled by `site/public/_worker.js` (Cloudflare Pages advanced mode: the build copies it into `site/dist`, and `_routes.json` runs it only for that path, so every other request is served as a static file as before). The function checks the origin, the body size (24 KiB, message 2000 characters), an exact field list (`name`, `email`, `message`, `website`, `cf-turnstile-response`), a hidden honeypot field and Cloudflare Turnstile (no IP address is passed on), then sends one email (subject `AirLaneLog Kontaktformular`, Reply-To the visitor's required `email`) from `noreply@contact-form.leosforge.xyz` to `contact@leosforge.xyz` through the Cloudflare Email Service REST API (`POST /accounts/{id}/email/sending/send`). Nothing is stored and nothing is logged. Every outcome is a 303 redirect to `/contact/sent` or `/contact/error?code=N` (never a 5xx). No Cloudflare rate-limiting rule is used: the account has one, and SeaLaneLog uses it. The privacy notice covers the form in section 6.

## Pages variables and secrets (project airlanelog, production)

| Name | Type | Value |
| --- | --- | --- |
| `AIRLANELOG_EMAIL_API_KEY` | secret | API token with Email Sending: Edit, AirLaneLog's own |
| `AIRLANELOG_TURNSTILE_SECRET_KEY` | secret | Secret key of the existing Turnstile widget `sealanelog-form` (see below); already set |
| `EMAIL_ACCOUNT_ID` | secret (a Pages secret, not secret by nature) | Cloudflare account ID; already set |

## Not verified end to end
The function is covered by unit tests with a faked Turnstile and a faked provider (`site/tests/worker.test.mjs`). The first real message has to be sent after the dashboard steps above.

## CSP
`site/public/_headers` allows, besides `'self'`, only `challenges.cloudflare.com` (script, frame, connect) for Turnstile, `static.cloudflareinsights.com` (script) and `cloudflareinsights.com` (connect) for Web Analytics (loaded by `site/public/consent.js` only after the visitor accepts the banner), and `form-action 'self'`. `site/tests/privacy.test.mjs` fails on anything more.

## Referrer policy and Origin
The function refuses a post whose `Origin` is not the site's own. Under `Referrer-Policy: no-referrer` a browser sends `Origin: null` with a form post, so every message was refused (seen in Firefox, review of PR 4). `_headers` therefore sets `Referrer-Policy: same-origin`: posts and requests to this site carry the origin, other sites still get no referrer. `site/tests/privacy.test.mjs` keeps it so.

## Turnstile theme
Turnstile's own `auto` follows the device only. The contact page draws the widget in the theme the page shows (`theme-dark` / `theme-light` class on `<html>`, else `auto`) and draws it again when the header switch changes the class. Siteverify must name `airlanelog.leosforge.xyz` as hostname, or the message is refused (403).

## Which widget and which sending domain (decided 2026-12-25)
- Turnstile: the one existing widget `sealanelog-form` (site key `0x4AAAAAAGxI2UlWJVWzzw5Z`, public; domain `leosforge.xyz`, which covers every subdomain). No second widget. Its secret key was copied straight from the Cloudflare API into the Pages secret `AIRLANELOG_TURNSTILE_SECRET_KEY` and never shown or stored. The site key is in the untracked `site/.env.production.local` as `VITE_TURNSTILE_SITE_KEY`.
- Sending (changed 2026-12-26, item 159): every Leosforge form sends from `noreply@contact-form.leosforge.xyz`, so there is one sending domain to watch. `airlanelog.leosforge.xyz` stays onboarded but is no longer used by the form. The apex `leosforge.xyz` is not a sending domain; its mail records are not touched by this.
- Done by the owner (2026-12-26): the token is in the Pages secret `AIRLANELOG_EMAIL_API_KEY` (Email Sending: Edit); Email preview is off. The function also reads the older name `AIRLANELOG_EMAIL_API_TOKEN` if the new one is missing.
