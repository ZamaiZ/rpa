import { useEffect } from 'react'
import { Link, Outlet, useLocation } from 'react-router-dom'
import * as DialogPrimitive from '@radix-ui/react-dialog'
import {
  Activity, Bot, FileClock, HeartPulse, LayoutDashboard, Moon, PlayCircle, Settings, ShieldAlert, Sun, WifiOff, type LucideIcon,
} from '@/lib/icons'
import { cn } from '@/lib/utils'
import { Badge } from '@/components/ui/badge'
import { Kbd } from '@/components/ui/kbd'
import { Tooltip } from '@/components/ui/tooltip'
import { useRobot } from '@/hooks/robot'
import { useSidebar } from '@/hooks/sidebar'
import { useTheme } from '@/hooks/theme'
import { Dot } from './common'
import { ROBOT_STATUS, COMMAND_LABEL } from '@/lib/format'

interface Item { to: string; label: string; icon: LucideIcon; end?: boolean }
const GROUPS: { label: string; items: Item[] }[] = [
  { label: 'Operação', items: [
    { to: '/', label: 'Painel', icon: LayoutDashboard, end: true },
    { to: '/nova', label: 'Nova execução', icon: PlayCircle },
    { to: '/ao-vivo', label: 'Ao vivo', icon: Activity },
  ] },
  { label: 'Registro', items: [{ to: '/historico', label: 'Histórico', icon: FileClock }] },
  { label: 'Sistema', items: [
    { to: '/configuracoes', label: 'Configurações', icon: Settings },
    { to: '/diagnostico', label: 'Diagnóstico', icon: HeartPulse },
  ] },
]
const ENV_LABEL = { development: 'Desenvolvimento', 'non-production': 'Não produção', production: 'Produção' } as const

function SidebarBody({ compact, onNavigate }: { compact: boolean; onNavigate?: () => void }) {
  const { app } = useRobot()
  const { theme, toggle } = useTheme()
  const location = useLocation()
  const robot = app?.robo
  const state = robot?.estado ?? 'ocioso'
  const info = ROBOT_STATUS[state]
  const live = !['ocioso', 'concluido', 'encerrado'].includes(state)

  return (
    <div className="flex h-full flex-col">
      <Link to="/" onClick={onNavigate} className={cn('flex h-14 items-center gap-3 px-3.5', compact && 'justify-center px-0')}>
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground shadow-sm">
          <Bot className="size-4" />
        </span>
        {!compact && (
          <span className="min-w-0 leading-tight">
            <span className="block text-sm font-semibold tracking-tight">Mega RPA</span>
            <span className="block text-[11px] text-muted-foreground">Contas a pagar</span>
          </span>
        )}
      </Link>

      <nav className="flex-1 overflow-y-auto px-2 py-2">
        {GROUPS.map((group) => (
          <div key={group.label} className="mb-4">
            {compact ? <div className="mx-3 mb-2 h-px bg-border" /> : <p className="eyebrow mb-1.5 px-3">{group.label}</p>}
            <ul className="space-y-0.5">
              {group.items.map(({ to, label, icon: Icon, end }) => {
                const active = end ? location.pathname === to : location.pathname.startsWith(to)
                return (
                  <li key={to}>
                    <Tooltip content={label} side="right" disabled={!compact}>
                      <Link
                        to={to}
                        onClick={onNavigate}
                        aria-current={active ? 'page' : undefined}
                        className={cn(
                          'relative flex h-9 items-center gap-3 rounded-lg px-3 text-[13px] font-medium text-muted-foreground transition-colors outline-none hover:bg-accent/70 hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/35',
                          compact && 'justify-center px-0',
                          active && 'bg-accent text-foreground shadow-xs',
                        )}
                      >
                        <Icon className="size-4 shrink-0" />
                        {!compact && <span className="truncate">{label}</span>}
                        {to === '/ao-vivo' && live && <Dot tone={info.tone} pulse className={cn(compact ? 'absolute top-1.5 right-2' : 'ml-auto')} />}
                      </Link>
                    </Tooltip>
                  </li>
                )
              })}
            </ul>
          </div>
        ))}
      </nav>

      <div className="space-y-2 p-2">
        <Tooltip content={`${info.label}${robot?.acao ? ` · ${COMMAND_LABEL[robot.acao] ?? robot.acao}` : ''}`} side="right" disabled={!compact}>
          <Link
            to="/ao-vivo"
            onClick={onNavigate}
            className={cn('flex items-center gap-2.5 rounded-lg border bg-background/40 px-3 py-2.5 text-left outline-none transition-colors hover:bg-accent/60 focus-visible:ring-[3px] focus-visible:ring-ring/35', compact && 'justify-center px-0')}
          >
            <Dot tone={info.tone} pulse={live} className="size-2" />
            {!compact && (
              <span className="min-w-0 leading-tight">
                <span className="block text-xs font-semibold">{info.label}</span>
                <span className="block truncate text-[11px] text-muted-foreground">
                  {robot?.acao ? COMMAND_LABEL[robot.acao] ?? robot.acao : 'Robô disponível'}
                </span>
              </span>
            )}
          </Link>
        </Tooltip>
        <div className={cn('flex items-center gap-1.5', compact ? 'flex-col' : 'justify-between')}>
          {app && !compact && (
            <Badge tone={app.ambiente === 'production' ? 'danger' : 'neutral'}>
              {app.ambiente === 'production' && <ShieldAlert />}{ENV_LABEL[app.ambiente]}
            </Badge>
          )}
          {app && compact && app.ambiente === 'production' && <ShieldAlert className="size-4 text-danger" />}
          <Tooltip content={<>{theme === 'dark' ? 'Tema claro' : 'Tema escuro'} <Kbd>Ctrl Alt T</Kbd></>} side={compact ? 'right' : 'top'}>
            <button
              type="button"
              onClick={(e) => { const r = e.currentTarget.getBoundingClientRect(); toggle({ x: r.left + r.width / 2, y: r.top + r.height / 2 }) }}
              aria-label="Alternar tema"
              className="grid size-8 place-items-center rounded-lg border bg-background/40 text-muted-foreground transition-colors outline-none hover:bg-accent/70 hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/35"
            >
              {theme === 'dark' ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </button>
          </Tooltip>
        </div>
      </div>
    </div>
  )
}

export function Shell() {
  const { app, offline } = useRobot()
  const { collapsed, mobileOpen, setMobileOpen } = useSidebar()
  const location = useLocation()
  const state = app?.robo.estado ?? 'ocioso'
  const needsYou = state === 'aguardando_voce' || state === 'captcha'
  const live = !['ocioso', 'concluido', 'encerrado'].includes(state)

  useEffect(() => { setMobileOpen(false) }, [location.pathname, setMobileOpen])
  useEffect(() => {
    document.title = needsYou ? '● Precisa de você — Mega RPA' : live ? 'Executando — Mega RPA' : 'Mega RPA'
  }, [needsYou, live])

  return (
    <div className="flex min-h-screen">
      <aside
        data-collapsed={collapsed}
        className={cn('sticky top-0 hidden h-screen shrink-0 p-2 transition-[width] duration-200 ease-linear md:block', collapsed ? 'w-[4.25rem]' : 'w-[17rem]')}
      >
        <div className="glass-strong h-full overflow-hidden rounded-2xl">
          <SidebarBody compact={collapsed} />
        </div>
      </aside>

      <DialogPrimitive.Root open={mobileOpen} onOpenChange={setMobileOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/45 backdrop-blur-[3px] md:hidden" />
          <DialogPrimitive.Content aria-describedby={undefined} className="glass-strong fixed top-2 bottom-2 left-2 z-50 w-72 overflow-hidden rounded-2xl outline-none md:hidden">
            <DialogPrimitive.Title className="sr-only">Menu</DialogPrimitive.Title>
            <SidebarBody compact={false} onNavigate={() => setMobileOpen(false)} />
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>

      <div className="flex min-w-0 flex-1 flex-col">
        <main className="mx-auto w-full max-w-[1320px] flex-1 px-4 py-5 md:px-8 md:py-6">
          {offline && (
            <div className="mb-5 flex items-center gap-2.5 rounded-lg border border-danger/30 bg-danger-soft px-4 py-2.5 text-[13px] text-danger-text">
              <WifiOff className="size-4" /> Sem conexão com o painel. Verifique se o comando <code className="num">ui</code> ainda está rodando.
            </div>
          )}
          {app && app.credenciais_faltando.length > 0 && (
            <div className="mb-5 flex items-start gap-2.5 rounded-lg border border-warning/30 bg-warning-soft px-4 py-2.5 text-[13px] text-warning-text">
              <ShieldAlert className="mt-0.5 size-4 shrink-0" />
              <span>Faltam credenciais no <code className="num">.env</code>: <b>{app.credenciais_faltando.join(', ')}</b>. O robô não consegue logar até preenchê-las.</span>
            </div>
          )}
          <div key={location.pathname}><Outlet /></div>
        </main>
      </div>
    </div>
  )
}
