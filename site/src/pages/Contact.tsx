import { useEffect, useRef } from 'react'
import { ContactEmail } from '../operator.tsx'
import { link } from '../nav.tsx'

/** The one third-party script of the site, loaded on the contact page only. tests/privacy.test.mjs keeps this, the CSP and the privacy notice in step. */
export const TURNSTILE_SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'

/** The public Turnstile site key, set at build time (`VITE_TURNSTILE_SITE_KEY`). Without it the page shows only the email address. */
const SITE_KEY = (import.meta.env.VITE_TURNSTILE_SITE_KEY as string | undefined)?.trim() ?? ''

type Turnstile = { render: (el: HTMLElement, options: Record<string, unknown>) => string; remove: (id: string) => void }

function useTurnstile(box: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    if (!SITE_KEY || !box.current) return
    const el = box.current
    let widget = ''
    // Turnstile's own 'auto' follows the device only; the header switch can force a theme (a class on <html>, see lib/theme.ts), so the widget is drawn
    // in the theme the page shows and drawn again when the switch changes it.
    const shown = () => { const c = document.documentElement.classList; return c.contains('theme-dark') ? 'dark' : c.contains('theme-light') ? 'light' : 'auto' }
    let theme = ''
    const draw = () => {
      const turnstile = (window as unknown as { turnstile?: Turnstile }).turnstile
      if (!turnstile || (widget && theme === shown())) return
      if (widget) turnstile.remove(widget)
      theme = shown()
      widget = turnstile.render(el, { sitekey: SITE_KEY, theme, language: 'en' })
    }
    const switched = new MutationObserver(draw)
    switched.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
    let script = document.querySelector<HTMLScriptElement>('script[data-turnstile]')
    if (!script) {
      script = document.createElement('script')
      script.src = TURNSTILE_SCRIPT
      script.async = true
      script.dataset.turnstile = ''
      document.head.appendChild(script)
    }
    if ((window as unknown as { turnstile?: Turnstile }).turnstile) draw()
    else script.addEventListener('load', draw)
    return () => {
      switched.disconnect()
      script?.removeEventListener('load', draw)
      const turnstile = (window as unknown as { turnstile?: Turnstile }).turnstile
      if (widget) turnstile?.remove(widget)
    }
  }, [box])
}

export function Contact() {
  const box = useRef<HTMLDivElement>(null)
  useTurnstile(box)
  return (
    <main className="doc" id="contact">
      <h1>Contact</h1>
      {SITE_KEY ? (
        <>
          <p>
            Your message reaches me as an email. The site does not store it and sets no cookies. To protect against spam, only this page loads Cloudflare Turnstile. What is processed is described in the{' '}
            <a href="/datenschutz#contact-form">privacy notice</a>. You can also write by email directly: <ContactEmail />.
          </p>
          <form className="contact" method="post" action="/api/contact" acceptCharset="utf-8">
            <p>
              <label htmlFor="name">Name <span className="muted">(optional)</span></label>
              <input id="name" name="name" type="text" maxLength={100} autoComplete="name" />
            </p>
            <p>
              <label htmlFor="email">Email address <span className="muted">(for the reply)</span></label>
              <input id="email" name="email" type="email" maxLength={254} autoComplete="email" required />
            </p>
            <p>
              <label htmlFor="message">Message <span className="muted">(10 to 2000 characters)</span></label>
              <textarea id="message" name="message" rows={8} minLength={10} maxLength={2000} required />
            </p>
            <div className="trap" aria-hidden="true">
              <label htmlFor="website">Please leave empty</label>
              <input id="website" name="website" type="text" tabIndex={-1} autoComplete="off" />
            </div>
            <div ref={box} />
            <p className="muted form-note">
              Email address and message are needed so I can answer. I use them only for that, and the site does not store them (<a href="/datenschutz#contact-form">privacy notice</a>).
            </p>
            <p><button type="submit">Send</button></p>
          </form>
        </>
      ) : (
        <p className="banner" role="note">The contact form is not switched on yet. Until then please write to me at <ContactEmail />.</p>
      )}
    </main>
  )
}

export function ContactSent() {
  return (
    <main className="doc">
      <h1>Thank you</h1>
      <p>Your message is on its way. I will answer at the email address you gave; please check your spam folder if you do not see a reply.</p>
      <p>{link('/', 'Back to the routes')}</p>
    </main>
  )
}

export function ContactError() {
  return (
    <main className="doc">
      <h1>That did not work</h1>
      <p>
        Your message was not sent and not stored. Check the length (10 to 2000 characters) and the email address and try again, or write to me directly at <ContactEmail />.
        The number 403 means the bot check failed: reload the page and try again. If you write, please mention the number after <code>code=</code> in the address bar.
      </p>
      <p>{link('/contact', 'Back to the form')}</p>
    </main>
  )
}
