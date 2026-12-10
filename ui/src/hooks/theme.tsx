import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type ThemeChoice = 'light' | 'dark' | 'system'
type Resolved = 'light' | 'dark'

interface ThemeValue {
  choice: ThemeChoice
  theme: Resolved
  setChoice: (choice: ThemeChoice) => void
  /** Flips light/dark; with a point, the change spreads from it as a circle. */
  toggle: (origin?: { x: number; y: number }) => void
}

const ThemeContext = createContext<ThemeValue>({ choice: 'system', theme: 'dark', setChoice: () => {}, toggle: () => {} })
const KEY = 'mega-theme'
const systemTheme = (): Resolved => (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

export const isEditable = (target: EventTarget | null) => {
  const el = target as HTMLElement | null
  if (!el) return false
  return el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName)
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [choice, setChoiceState] = useState<ThemeChoice>(() => (localStorage.getItem(KEY) as ThemeChoice) || 'system')
  const [system, setSystem] = useState<Resolved>(systemTheme)
  const theme: Resolved = choice === 'system' ? system : choice

  useEffect(() => {
    const query = matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setSystem(systemTheme())
    query.addEventListener('change', onChange)
    return () => query.removeEventListener('change', onChange)
  }, [])

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
  }, [theme])

  const setChoice = useCallback((next: ThemeChoice) => {
    localStorage.setItem(KEY, next)
    setChoiceState(next)
  }, [])

  const toggle = useCallback(
    (origin?: { x: number; y: number }) => {
      const next: Resolved = theme === 'dark' ? 'light' : 'dark'
      const apply = () => {
        document.documentElement.classList.toggle('dark', next === 'dark')
        setChoice(next)
      }
      const start = (document as Document & { startViewTransition?: (cb: () => void) => unknown }).startViewTransition
      if (!start || matchMedia('(prefers-reduced-motion: reduce)').matches) return apply()
      const x = origin?.x ?? innerWidth / 2
      const y = origin?.y ?? innerHeight / 2
      const root = document.documentElement.style
      root.setProperty('--reveal-x', `${x}px`)
      root.setProperty('--reveal-y', `${y}px`)
      root.setProperty('--reveal-r', `${Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))}px`)
      start.call(document, apply)
    },
    [theme, setChoice],
  )

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.altKey && !event.shiftKey && !event.metaKey && event.code === 'KeyT') {
        if (isEditable(event.target)) return
        event.preventDefault()
        toggle()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [toggle])

  const value = useMemo(() => ({ choice, theme, setChoice, toggle }), [choice, theme, setChoice, toggle])
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export const useTheme = () => useContext(ThemeContext)
