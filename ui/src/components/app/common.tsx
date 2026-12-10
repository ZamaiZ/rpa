import type { ReactNode } from 'react'
import { PanelLeft, type LucideIcon } from '@/lib/icons'
import { Badge, type Tone } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Kbd } from '@/components/ui/kbd'
import { Tooltip } from '@/components/ui/tooltip'
import { cn } from '@/lib/utils'
import { ROBOT_STATUS, SESSION_STATUS, resultLabel, resultTone } from '@/lib/format'
import type { RobotStatus, SessionStatus } from '@/lib/api'
import { useSidebar } from '@/hooks/sidebar'

export function SidebarTrigger({ className }: { className?: string }) {
  const { toggle, collapsed } = useSidebar()
  return (
    <Tooltip content={<>{collapsed ? 'Expandir' : 'Recolher'} menu <Kbd>Ctrl B</Kbd></>} side="bottom">
      <Button variant="outline" size="icon-sm" onClick={toggle} aria-label="Alternar menu lateral" className={className}>
        <PanelLeft />
      </Button>
    </Tooltip>
  )
}

export function PageHeader({ title, description, actions, eyebrow }: { title: ReactNode; description?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <header className="mb-7 animate-rise">
      <div className="mb-5 flex items-center justify-between gap-3">
        <SidebarTrigger />
        {actions && <div className="flex flex-wrap items-center justify-end gap-2">{actions}</div>}
      </div>
      <div className="border-b pb-6">
        {eyebrow && <p className="eyebrow mb-2">{eyebrow}</p>}
        <h1 className="text-[28px] leading-tight font-semibold tracking-tight">{title}</h1>
        {description && <div className="mt-1.5 text-sm text-muted-foreground">{description}</div>}
      </div>
    </header>
  )
}

const DOT: Record<Tone, string> = {
  neutral: 'bg-muted-foreground', primary: 'bg-foreground', success: 'bg-success', warning: 'bg-warning',
  danger: 'bg-danger', info: 'bg-info', uncertain: 'bg-uncertain',
}
const DOT_TEXT: Record<Tone, string> = {
  neutral: 'text-muted-foreground', primary: 'text-foreground', success: 'text-success', warning: 'text-warning',
  danger: 'text-danger', info: 'text-info', uncertain: 'text-uncertain',
}

export function Dot({ tone, pulse, className }: { tone: Tone; pulse?: boolean; className?: string }) {
  return <span className={cn('inline-block size-1.5 shrink-0 rounded-full', DOT[tone], DOT_TEXT[tone], pulse && 'animate-pulse-ring', className)} />
}

export function RobotBadge({ status }: { status: RobotStatus }) {
  const info = ROBOT_STATUS[status]
  return (
    <Badge tone={info.tone}>
      <Dot tone={info.tone} pulse={['executando', 'aguardando_voce', 'captcha', 'parando'].includes(status)} />
      {info.label}
    </Badge>
  )
}

export function SessionBadge({ status }: { status: SessionStatus }) {
  const info = SESSION_STATUS[status]
  return (
    <Badge tone={info.tone}>
      <Dot tone={info.tone} pulse={status === 'em_andamento'} />
      {info.label}
    </Badge>
  )
}

export function ResultBadge({ result, count }: { result: string; count?: number }) {
  return (
    <Badge tone={resultTone(result)}>
      <span className="capitalize">{resultLabel(result)}</span>
      {count != null && <span className="num opacity-70">×{count}</span>}
    </Badge>
  )
}

export function Stat({ label, value, hint, tone = 'neutral', icon: Icon }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone; icon?: LucideIcon }) {
  return (
    <div className="glass rounded-xl p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="eyebrow">{label}</span>
        {Icon && <Icon className={cn('size-4', tone === 'neutral' ? 'text-muted-foreground' : DOT_TEXT[tone])} />}
      </div>
      <div className="num mt-3 text-[30px] leading-none font-medium tracking-tight">{value}</div>
      {hint && <div className="mt-2 text-xs text-muted-foreground">{hint}</div>}
    </div>
  )
}

export function Section({ title, description, actions, children, className }: { title: string; description?: string; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn('glass rounded-xl', className)}>
      <div className="flex items-start justify-between gap-3 border-b px-5 py-4">
        <div>
          <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
          {description && <p className="mt-0.5 text-[13px] text-muted-foreground">{description}</p>}
        </div>
        {actions}
      </div>
      <div className="p-5">{children}</div>
    </section>
  )
}

export function EmptyState({ icon: Icon, title, description, action }: { icon: LucideIcon; title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="grid place-items-center rounded-xl border border-dashed px-6 py-14 text-center">
      <div className="mb-4 grid size-11 place-items-center rounded-lg border bg-muted/60 text-muted-foreground">
        <Icon className="size-5" />
      </div>
      <p className="text-sm font-medium">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[13px] text-muted-foreground">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}
