export type Theme = 'auto' | 'light' | 'dark'
const dark = matchMedia('(prefers-color-scheme: dark)')

/** Per-browser settings. Storage can be switched off, and nothing may break then. */
export const remember = {
  get: (k: string) => { try { return localStorage.getItem('privai:' + k) } catch { return null } },
  set: (k: string, v: string) => { try { localStorage.setItem('privai:' + k, v) } catch { /* not kept */ } },
}
export const theme = () => (remember.get('theme') ?? 'auto') as Theme
export function applyTheme(t: Theme = theme()) {
  document.documentElement.dataset.theme = t === 'auto' ? (dark.matches ? 'dark' : 'light') : t
}
export function setTheme(t: Theme) { remember.set('theme', t); applyTheme(t) }
dark.addEventListener('change', () => applyTheme())
