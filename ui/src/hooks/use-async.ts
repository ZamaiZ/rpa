import { useCallback, useEffect, useRef, useState } from 'react'

/** Loads once (and again on `reload`), optionally polling; keeps the last data while refreshing. */
export function useAsync<T>(load: () => Promise<T>, deps: unknown[], intervalMs?: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<Error | null>(null)
  const [loading, setLoading] = useState(true)
  const loadRef = useRef(load)
  loadRef.current = load

  const reload = useCallback(async () => {
    try {
      setData(await loadRef.current())
      setError(null)
    } catch (caught) {
      setError(caught as Error)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    setLoading(true)
    void reload()
    if (!intervalMs) return
    const timer = window.setInterval(() => void reload(), intervalMs)
    return () => window.clearInterval(timer)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, intervalMs, reload])

  return { data, error, loading, reload, setData }
}
