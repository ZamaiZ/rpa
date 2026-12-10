import { useEffect, useMemo, useRef, useState } from 'react'
import { AlertTriangle, CheckCircle2, ChevronRight, CircleHelp, Info, Search, XOctagon } from '@/lib/icons'
import { Input } from '@/components/ui/input'
import { Badge } from '@/components/ui/badge'
import { Segmented } from '@/components/ui/segmented'
import { cn } from '@/lib/utils'
import { LEVEL, eventSummary, fmtTime } from '@/lib/format'
import type { RunEvent, UiLevel } from '@/lib/api'

const ICON = { info: Info, sucesso: CheckCircle2, aviso: AlertTriangle, erro: XOctagon, incerto: CircleHelp }
const COLOR = { info: 'text-muted-foreground', sucesso: 'text-success', aviso: 'text-warning', erro: 'text-danger', incerto: 'text-uncertain' }
const NOISE = new Set(['tentativa:inicio', 'etapa:registrada', 'etapa:inicio', 'login:preencher'])

export function Timeline({ events, follow = false, height = 'max-h-[560px]' }: { events: RunEvent[]; follow?: boolean; height?: string }) {
  const [level, setLevel] = useState<UiLevel | 'todos'>('todos')
  const [query, setQuery] = useState('')
  const [detail, setDetail] = useState(false)
  const [open, setOpen] = useState<Set<number>>(new Set())
  const box = useRef<HTMLDivElement>(null)
  const stick = useRef(true)

  const counts = useMemo(() => {
    const total: Record<string, number> = { todos: events.length }
    for (const event of events) total[event.ui] = (total[event.ui] ?? 0) + 1
    return total
  }, [events])

  const rows = useMemo(() => {
    const term = query.trim().toLowerCase()
    return events
      .map((event, index) => ({ event, index }))
      .filter(({ event }) => (level === 'todos' || event.ui === level) && (detail || event.ui !== 'info' || !NOISE.has(event.tipo)))
      .filter(({ event }) => !term || `${event.tipo} ${event.etapa ?? ''} ${eventSummary(event)}`.toLowerCase().includes(term))
  }, [events, level, query, detail])

  useEffect(() => {
    if (follow && stick.current && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [rows.length, follow])

  const shown = rows.slice(-1500)
  const options = (['todos', 'sucesso', 'aviso', 'erro', 'incerto', 'info'] as const).map((value) => ({
    value, label: value === 'todos' ? 'Todos' : LEVEL[value].label, count: counts[value] ?? 0,
  }))

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <Segmented value={level} onChange={setLevel} options={options} size="sm" label="Filtrar por nível" />
        <label className="ml-auto flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
          <input type="checkbox" checked={detail} onChange={(e) => setDetail(e.target.checked)} className="accent-[var(--foreground)]" />
          Detalhes técnicos
        </label>
        <div className="relative w-full sm:w-56">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar nos eventos…" className="h-8 pl-8 text-[13px]" />
        </div>
      </div>

      <div
        ref={box}
        onScroll={(e) => { const el = e.currentTarget; stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40 }}
        className={cn('surface-read overflow-auto rounded-xl', height)}
      >
        {shown.length === 0 ? (
          <p className="px-4 py-10 text-center text-[13px] text-muted-foreground">Nenhum evento para este filtro.</p>
        ) : (
          <ul className="divide-y divide-border/60">
            {shown.map(({ event, index }) => {
              const Icon = ICON[event.ui]
              const expandable = Boolean(event.traceback)
              const expanded = open.has(index)
              return (
                <li key={index} className={cn(event.ui === 'erro' && 'bg-danger-soft/50', event.ui === 'incerto' && 'bg-uncertain-soft/50')}>
                  <div
                    className={cn('flex items-start gap-3 px-4 py-2.5', expandable && 'cursor-pointer hover:bg-accent/40')}
                    onClick={() => expandable && setOpen((s) => { const n = new Set(s); if (n.has(index)) n.delete(index); else n.add(index); return n })}
                  >
                    <span className="num mt-px w-[62px] shrink-0 text-xs text-muted-foreground">{fmtTime(event.ts)}</span>
                    <Icon className={cn('mt-0.5 size-3.5 shrink-0', COLOR[event.ui])} />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2 text-[13px]">
                        <span className="font-medium">{event.tipo}</span>
                        {event.etapa && <Badge>{event.etapa}</Badge>}
                        {event.tentativa != null && <span className="num text-[11px] text-muted-foreground">t{event.tentativa}</span>}
                      </div>
                      {eventSummary(event) && <p className="num mt-0.5 text-xs break-words text-muted-foreground">{eventSummary(event)}</p>}
                    </div>
                    {expandable && <ChevronRight className={cn('mt-0.5 size-4 text-muted-foreground transition-transform', expanded && 'rotate-90')} />}
                  </div>
                  {expandable && expanded && (
                    <pre className="num mx-4 mb-3 max-h-64 overflow-auto rounded-lg border bg-background/70 p-3 text-[11.5px] leading-relaxed text-muted-foreground">{String(event.traceback)}</pre>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </div>
      {rows.length > shown.length && <p className="text-xs text-muted-foreground">Mostrando os últimos {shown.length} de {rows.length} eventos.</p>}
    </div>
  )
}
