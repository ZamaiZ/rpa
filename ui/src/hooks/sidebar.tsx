import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { isEditable } from './theme'

interface SidebarValue {
  collapsed: boolean
  toggle: () => void
  mobileOpen: boolean
  setMobileOpen: (open: boolean) => void
}

const SidebarContext = createContext<SidebarValue | null>(null)
const KEY = 'mega-sidebar'

export function SidebarProvider({ children }: { children: ReactNode }) {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(KEY) === 'collapsed')
  const [mobileOpen, setMobileOpen] = useState(false)

  const toggle = useCallback(() => {
    if (matchMedia('(max-width: 767px)').matches) return setMobileOpen((open) => !open)
    setCollapsed((value) => {
      localStorage.setItem(KEY, value ? 'expanded' : 'collapsed')
      return !value
    })
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === 'b') {
        if (isEditable(event.target)) return
        event.preventDefault()
        toggle()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [toggle])

  const value = useMemo(() => ({ collapsed, toggle, mobileOpen, setMobileOpen }), [collapsed, toggle, mobileOpen])
  return <SidebarContext.Provider value={value}>{children}</SidebarContext.Provider>
}

export function useSidebar() {
  const value = useContext(SidebarContext)
  if (!value) throw new Error('useSidebar fora do SidebarProvider')
  return value
}
