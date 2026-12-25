/**
 * The colour theme choice: System (follow the device), Light or Dark. The choice is the only thing this site stores in the browser: one value in
 * localStorage under THEME_KEY, never a cookie. public/theme-init.js applies it before the first paint (same key, same classes); this file changes it
 * afterwards. tokens.css does the colours: no class means the system setting, `theme-light` and `theme-dark` force one.
 */
export const THEME_KEY = 'airlanelog-theme'
export type ThemeChoice = 'system' | 'light' | 'dark'
export const CHOICES: ThemeChoice[] = ['system', 'light', 'dark']

interface StorageLike { getItem(key: string): string | null; setItem(key: string, value: string): void; removeItem(key: string): void }
interface RootLike { classList: { add(...c: string[]): void; remove(...c: string[]): void } }

const browserStorage = (): StorageLike | null => {
  try {
    return typeof window === 'undefined' ? null : window.localStorage
  } catch {
    return null // storage blocked by the browser
  }
}

/** The stored choice; anything else (nothing stored, an unknown value, blocked storage) is System. */
export function readChoice(storage: StorageLike | null = browserStorage()): ThemeChoice {
  try {
    const value = storage?.getItem(THEME_KEY)
    return value === 'light' || value === 'dark' ? value : 'system'
  } catch {
    return 'system'
  }
}

/** Show the choice now (classes on <html>) and remember it. System removes the stored value, so nothing stays stored for the default. A failing storage does not stop the switch. */
export function applyChoice(choice: ThemeChoice, root: RootLike = document.documentElement, storage: StorageLike | null = browserStorage()): void {
  root.classList.remove('theme-light', 'theme-dark')
  if (choice !== 'system') root.classList.add(`theme-${choice}`)
  try {
    if (choice === 'system') storage?.removeItem(THEME_KEY)
    else storage?.setItem(THEME_KEY, choice)
  } catch {
    /* the choice holds for this page view only */
  }
}
