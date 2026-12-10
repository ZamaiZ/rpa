import { useMemo, useState } from 'react'
import { DayPicker, type DateRange } from 'react-day-picker'
import { ptBR as dpPtBR } from 'react-day-picker/locale'
import 'react-day-picker/style.css'
import { addDays, addWeeks, differenceInCalendarDays, format, isSameDay, startOfWeek } from 'date-fns'
import { ptBR } from 'date-fns/locale'
import { CalendarRange, ChevronLeft, ChevronRight } from '@/lib/icons'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

export interface Period { start: Date; end: Date }

const weekOf = (base: Date, offset: number): Period => {
  const monday = addWeeks(startOfWeek(base, { weekStartsOn: 1 }), 1 + offset)
  return { start: monday, end: addDays(monday, 6) }
}
export const defaultPeriod = () => weekOf(new Date(), 0)
export const toBr = (date: Date) => format(date, 'dd/MM/yyyy')

const PRESETS = [
  { offset: -1, label: 'Esta semana' },
  { offset: 0, label: 'Próxima' },
  { offset: 1, label: 'Daqui a 2' },
  { offset: 2, label: 'Daqui a 3' },
]

export function WeekPicker({ value, onChange }: { value: Period; onChange: (value: Period) => void }) {
  const [open, setOpen] = useState(false)
  const [range, setRange] = useState<DateRange | undefined>({ from: value.start, to: value.end })
  const today = useMemo(() => new Date(), [])
  const days = differenceInCalendarDays(value.end, value.start) + 1
  const isWeek = value.start.getDay() === 1 && days === 7
  const active = PRESETS.find((p) => { const w = weekOf(today, p.offset); return isSameDay(w.start, value.start) && isSameDay(w.end, value.end) })
  const shift = (weeks: number) => onChange({ start: addWeeks(value.start, weeks), end: addWeeks(value.end, weeks) })

  return (
    <div className="space-y-3">
      <div role="radiogroup" aria-label="Atalhos de semana" className="inline-flex flex-wrap gap-0.5 rounded-lg border bg-muted/60 p-[3px]">
        {PRESETS.map((preset) => (
          <button
            key={preset.offset}
            type="button"
            role="radio"
            aria-checked={active?.offset === preset.offset}
            onClick={() => onChange(weekOf(today, preset.offset))}
            className={`h-7 rounded-md px-3 text-[13px] font-medium transition-all outline-none focus-visible:ring-[3px] focus-visible:ring-ring/35 ${active?.offset === preset.offset ? 'bg-card text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
          >
            {preset.label}
          </button>
        ))}
      </div>

      <div className="flex items-stretch gap-2">
        <Button variant="outline" size="icon" onClick={() => shift(-1)} aria-label="Semana anterior" className="h-auto"><ChevronLeft /></Button>
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <button
              type="button"
              className="flex flex-1 items-center justify-between gap-4 rounded-lg border bg-background/40 px-4 py-3.5 text-left transition-colors outline-none hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/35"
            >
              <span>
                <span className="num block text-xl font-medium tracking-tight">
                  {format(value.start, 'dd/MM')} <span className="text-muted-foreground">→</span> {format(value.end, 'dd/MM/yyyy')}
                </span>
                <span className="mt-0.5 block text-[13px] text-muted-foreground first-letter:uppercase">
                  {format(value.start, 'EEEE', { locale: ptBR })} a {format(value.end, 'EEEE', { locale: ptBR })} · {days} {days === 1 ? 'dia' : 'dias'}{!isWeek && ' · intervalo livre'}
                </span>
              </span>
              <span className="flex items-center gap-1.5 text-xs text-muted-foreground"><CalendarRange className="size-4" /> Escolher datas</span>
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-auto p-4">
            <DayPicker
              mode="range"
              locale={dpPtBR}
              weekStartsOn={1}
              selected={range}
              defaultMonth={value.start}
              onSelect={(next) => {
                setRange(next)
                if (next?.from && next.to) { onChange({ start: next.from, end: next.to }); setOpen(false) }
              }}
              showOutsideDays
            />
            <p className="mt-2 text-center text-xs text-muted-foreground">Clique na data inicial e depois na final.</p>
          </PopoverContent>
        </Popover>
        <Button variant="outline" size="icon" onClick={() => shift(1)} aria-label="Próxima semana" className="h-auto"><ChevronRight /></Button>
      </div>
    </div>
  )
}
