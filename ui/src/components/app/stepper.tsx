import { Check, Loader2, X } from '@/lib/icons'
import { cn } from '@/lib/utils'
import { STAGES } from '@/lib/format'
import type { StageState } from '@/lib/derive'

/** One thin line with a node per stage; scrolls sideways when the panel is narrow. */
export function Stepper({ states }: { states: Record<string, StageState> }) {
  return (
    <ol className="flex overflow-x-auto pb-1">
      {STAGES.map((stage, index) => {
        const state = states[stage.id] ?? 'pending'
        const previous = states[STAGES[index - 1]?.id] ?? 'pending'
        return (
          <li key={stage.id} className="relative flex min-w-[84px] flex-1 flex-col items-center gap-2.5 px-1">
            {index > 0 && (
              <span className={cn('absolute top-3 right-1/2 left-[-50%] h-px', previous === 'done' && state !== 'pending' ? 'bg-success/55' : 'bg-border')} />
            )}
            <span
              className={cn(
                'relative z-10 grid size-6 place-items-center rounded-full border bg-background text-[10px] font-medium transition-colors',
                state === 'done' && 'border-success/60 bg-success-soft text-success',
                state === 'current' && 'border-foreground text-foreground shadow-[0_0_0_4px_color-mix(in_oklab,var(--foreground)_10%,transparent)]',
                state === 'failed' && 'border-danger/60 bg-danger-soft text-danger',
                state === 'pending' && 'text-muted-foreground',
              )}
            >
              {state === 'done' ? <Check className="size-3" /> : state === 'current' ? <Loader2 className="size-3 animate-spin" /> : state === 'failed' ? <X className="size-3" /> : <span className="num">{index + 1}</span>}
            </span>
            <span className={cn('text-center text-[11.5px] leading-tight', state === 'pending' ? 'text-muted-foreground' : 'font-medium', state === 'failed' && 'text-danger-text')}>
              {stage.label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}
