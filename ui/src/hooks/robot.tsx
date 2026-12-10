import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { api, type AppState, type ConsoleLine } from '@/lib/api'

interface RobotContextValue {
  app: AppState | null
  console: ConsoleLine[]
  offline: boolean
  refresh: () => Promise<void>
}

const RobotContext = createContext<RobotContextValue | null>(null)
const MAX_LINES = 3000

export function RobotProvider({ children }: { children: ReactNode }) {
  const [app, setApp] = useState<AppState | null>(null)
  const [lines, setLines] = useState<ConsoleLine[]>([])
  const [offline, setOffline] = useState(false)
  const lastSeq = useRef(0)
  const startedAt = useRef<number | undefined>(undefined)

  const refresh = useCallback(async () => {
    try {
      const next = await api.state(lastSeq.current)
      if (next.robo.inicio !== startedAt.current) {
        startedAt.current = next.robo.inicio
        lastSeq.current = 0
        setLines([])
        if (next.robo.console_ultimo) {
          const full = await api.state(0)
          lastSeq.current = full.robo.console_ultimo ?? 0
          setLines(full.robo.console ?? [])
          setApp(full)
          setOffline(false)
          return
        }
      }
      const fresh = next.robo.console ?? []
      if (fresh.length) {
        lastSeq.current = next.robo.console_ultimo ?? lastSeq.current
        setLines((previous) => [...previous, ...fresh].slice(-MAX_LINES))
      }
      setApp(next)
      setOffline(false)
    } catch {
      setOffline(true)
    }
  }, [])

  const active = app?.robo.estado && !['ocioso', 'concluido', 'encerrado'].includes(app.robo.estado)
  useEffect(() => {
    void refresh()
    const timer = window.setInterval(() => void refresh(), active ? 1000 : 2500)
    return () => window.clearInterval(timer)
  }, [refresh, active])

  const value = useMemo(() => ({ app, console: lines, offline, refresh }), [app, lines, offline, refresh])
  return <RobotContext.Provider value={value}>{children}</RobotContext.Provider>
}

export function useRobot() {
  const value = useContext(RobotContext)
  if (!value) throw new Error('useRobot fora do RobotProvider')
  return value
}
