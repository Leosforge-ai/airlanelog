import { useState } from 'react'
import { CHOICES, applyChoice, readChoice, type ThemeChoice } from '../lib/theme.ts'

const LABEL: Record<ThemeChoice, string> = { system: 'System', light: 'Light', dark: 'Dark' }
const HINT: Record<ThemeChoice, string> = { system: 'Follow the device setting', light: 'Light colours', dark: 'Dark colours' }

function Icon({ choice }: { choice: ThemeChoice }) {
  const common = { width: 16, height: 16, viewBox: '0 0 16 16', fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true } as const
  if (choice === 'light') return <svg {...common}><circle cx="8" cy="8" r="3" /><path d="M8 1.5v2M8 12.5v2M1.5 8h2M12.5 8h2M3.4 3.4l1.4 1.4M11.2 11.2l1.4 1.4M12.6 3.4l-1.4 1.4M4.8 11.2l-1.4 1.4" /></svg>
  if (choice === 'dark') return <svg {...common}><path d="M13.5 9.6A5.8 5.8 0 0 1 6.4 2.5a5.8 5.8 0 1 0 7.1 7.1z" /></svg>
  return <svg {...common}><rect x="1.5" y="2.5" width="13" height="8.5" rx="1.2" /><path d="M5.5 14h5M8 11v3" /></svg>
}

/**
 * System / Light / Dark. Three real buttons in a labelled group: Tab and Enter or Space work, the pressed one says so to screen readers (aria-pressed) and
 * shows it without colour (a tick and a heavier weight, see .theme-switch in styles.css). On a phone only the icons show, the names stay in the buttons' labels.
 */
export default function ThemeSwitch() {
  const [choice, setChoice] = useState<ThemeChoice>(() => readChoice())
  const pick = (next: ThemeChoice) => {
    applyChoice(next)
    setChoice(next)
  }
  return (
    <div className="theme-switch" role="group" aria-label="Colour theme">
      {CHOICES.map((c) => (
        <button key={c} type="button" aria-pressed={choice === c} aria-label={`${LABEL[c]}: ${HINT[c]}`} title={HINT[c]} onClick={() => pick(c)}>
          <Icon choice={c} />
          <span className="theme-switch-text">{LABEL[c]}</span>
        </button>
      ))}
    </div>
  )
}
