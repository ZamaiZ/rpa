import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, Bell, CheckCircle2, ExternalLink, Hand, Loader2, OctagonX, PlayCircle, Square, Terminal, UserRound } from '@/lib/icons'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { EmptyState, PageHeader, ResultBadge, RobotBadge, Section } from '@/components/app/common'
import { Stepper } from '@/components/app/stepper'
import { Timeline } from '@/components/app/timeline'
import { Gallery } from '@/components/app/gallery'
import { api, ApiError, type Capture, type RunEvent } from '@/lib/api'
import { currentEntry, outcomes, stageStates } from '@/lib/derive'
import { COMMAND_LABEL, fmtDuration } from '@/lib/format'
import { useRobot } from '@/hooks/robot'
import { cn } from '@/lib/utils'

function useSessionFeed(command: string | null | undefined, id: string | null | undefined, live: boolean) {
  const [events, setEvents] = useState<RunEvent[]>([])
  const [captures, setCaptures] = useState<Capture[]>([])
  const offset = useRef(0)
  const key = `${command}/${id}`

  useEffect(() => {
    setEvents([])
    setCaptures([])
    offset.current = 0
    if (!command || !id) return
    let alive = true
    const pull = async () => {
      try {
        const next = await api.events(command, id, offset.current)
        if (!alive) return
        offset.current = next.proximo
        if (next.eventos.length) setEvents((prev) => [...prev, ...next.eventos])
      } catch { /* the next tick tries again */ }
    }
    const pullCaptures = async () => {
      try {
        const next = await api.captures(command, id)
        if (alive) setCaptures(next.capturas)
      } catch { /* ignore */ }
    }
    void pull(); void pullCaptures()
    const t1 = window.setInterval(() => void pull(), live ? 1000 : 4000)
    const t2 = window.setInterval(() => void pullCaptures(), live ? 3000 : 8000)
    return () => { alive = false; window.clearInterval(t1); window.clearInterval(t2) }
  }, [key, live]) // eslint-disable-line react-hooks/exhaustive-deps

  return { events, captures }
}

export default function Live() {
  const { app, console: lines, refresh } = useRobot()
  const robot = app?.robo
  const state = robot?.estado ?? 'ocioso'
  const active = !['ocioso', 'concluido', 'encerrado'].includes(state)
  const { events, captures } = useSessionFeed(robot?.acao, robot?.sessao, active)
  const [now, setNow] = useState(Date.now())
  const [confirmKill, setConfirmKill] = useState(false)
  const consoleBox = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!active) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [active])

  useEffect(() => {
    if (consoleBox.current) consoleBox.current.scrollTop = consoleBox.current.scrollHeight
  }, [lines.length])

  if (!robot || robot.acao == null) {
    return (
      <div>
        <PageHeader eyebrow="Operação" title="Ao vivo" description="Acompanhe a execução em tempo real." />
        <EmptyState
          icon={PlayCircle}
          title="Nenhuma execução em andamento"
          description="Inicie uma execução para ver etapas, eventos e prints chegando aqui."
          action={<Button asChild><Link to="/nova"><PlayCircle /> Nova execução</Link></Button>}
        />
      </div>
    )
  }

  const hasLog = robot.acao === 'lancar' || robot.acao === 'follow-up'
  const states = stageStates(events, active)
  const entry = currentEntry(events)
  const done = outcomes(events)
  const elapsed = ((robot.fim ? robot.fim * 1000 : now) - (robot.inicio ?? 0) * 1000) / 1000
  const question = robot.pergunta

  const answer = async (value: string) => {
    try { await api.answer(value); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao responder.') }
  }
  const stop = async () => {
    try { await api.stop(); toast.message('Parada solicitada: o robô termina o passo atual com segurança.'); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao parar.') }
  }
  const kill = async () => {
    try { await api.kill(); setConfirmKill(false); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao encerrar.') }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Operação"
        title={`${COMMAND_LABEL[robot.acao] ?? robot.acao} ao vivo`}
        description={<span className="num text-[13px]">{(robot.argumentos ?? []).slice(1).join(' ') || 'sem argumentos'}</span>}
        actions={
          <>
            <RobotBadge status={state} />
            <span className="num text-[13px] text-muted-foreground">{fmtDuration(elapsed)}</span>
            {active && (
              <>
                <Button variant="outline" onClick={() => void stop()} disabled={state === 'parando'}><Square /> Parar com segurança</Button>
                {state === 'parando' && <Button variant="destructive" onClick={() => setConfirmKill(true)}><OctagonX /> Encerrar à força</Button>}
              </>
            )}
            {!active && <Button variant="outline" asChild><Link to="/nova"><PlayCircle /> Nova execução</Link></Button>}
          </>
        }
      />

      <div className="space-y-4">
        {state === 'captcha' && (
          <Banner tone="warning" icon={Hand} title="Resolva o CAPTCHA na janela do navegador">
            O robô enviou o login do portal e espera você. Depois de resolver, ele segue sozinho.
          </Banner>
        )}
        {question && (
          <Banner tone={question.alert ? 'danger' : 'warning'} icon={Bell} title="O robô precisa de uma decisão">
            <p className="mb-3">{question.prompt}</p>
            <div className="flex flex-wrap gap-2">
              {question.options.map((option, i) => (
                <Button key={option.value || 'x'} variant={i === 0 && option.value ? 'default' : 'outline'} onClick={() => void answer(option.value)}>{option.label}</Button>
              ))}
            </div>
          </Banner>
        )}
        {!active && (
          <Banner tone={state === 'concluido' ? 'success' : 'danger'} icon={state === 'concluido' ? CheckCircle2 : OctagonX} title={state === 'concluido' ? 'Execução concluída' : `Execução encerrada (código ${robot.codigo_saida ?? '?'})`}>
            {robot.sessao && <Link to={`/historico/${robot.acao}/${robot.sessao}`} className="inline-flex items-center gap-1 font-medium underline underline-offset-4">Abrir relatório completo <ExternalLink className="size-3.5" /></Link>}
          </Banner>
        )}

        {hasLog && (
          <Section
            title="Etapas da medição atual"
            description="Cada medição passa pelas mesmas etapas, de Medições até Exportar."
            actions={entry && (
              <span className="num flex items-center gap-2 rounded-md border bg-background/40 px-2.5 py-1 text-xs">
                <UserRound className="size-3.5 text-muted-foreground" />{entry.contrato ?? '—'} · med. {entry.medicao ?? '—'}{entry.nota ? ` · NF ${entry.nota}` : ''}
              </span>
            )}
          >
            <Stepper states={states} />
          </Section>
        )}

        {done.length > 0 && (
          <div className="glass flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl px-4 py-3">
            <span className="eyebrow">Resultados até agora</span>
            {done.map((o, i) => (
              <span key={i} className="inline-flex items-center gap-1.5">
                <span className="num text-xs text-muted-foreground">{o.medicao ?? o.contrato}</span>
                <ResultBadge result={o.resultado} />
              </span>
            ))}
          </div>
        )}

        <Tabs defaultValue={hasLog ? 'eventos' : 'console'}>
          <TabsList>
            {hasLog && <TabsTrigger value="eventos"><Activity /> Eventos <span className="num text-[11px] opacity-60">{events.length}</span></TabsTrigger>}
            {hasLog && <TabsTrigger value="capturas">Capturas <span className="num text-[11px] opacity-60">{captures.length}</span></TabsTrigger>}
            <TabsTrigger value="console"><Terminal /> Console</TabsTrigger>
          </TabsList>
          <TabsContent value="eventos">
            {events.length === 0
              ? <EmptyState icon={Loader2} title={active ? 'Aguardando o primeiro evento' : 'Nenhum evento registrado'} description={active ? 'O robô ainda está abrindo o navegador.' : 'A execução terminou sem gerar eventos.'} />
              : <Timeline events={events} follow={active} />}
          </TabsContent>
          <TabsContent value="capturas"><Gallery captures={[...captures].reverse()} /></TabsContent>
          <TabsContent value="console">
            <div ref={consoleBox} className="num max-h-[520px] overflow-auto rounded-xl border bg-[oklch(0.13_0.006_255)] p-4 text-[12.5px] leading-relaxed text-[oklch(0.86_0.006_255)]">
              {lines.length === 0 ? <span className="opacity-50">Sem saída ainda…</span> : lines.map((line) => (
                <div key={line.n} className={cn('flex gap-3 whitespace-pre-wrap', /erro|parei|falh/i.test(line.texto) && 'text-[oklch(0.76_0.15_22)]', /resolva|aten/i.test(line.texto) && 'text-[oklch(0.84_0.12_80)]')}>
                  <span className="w-12 shrink-0 text-right opacity-40">{line.t.toFixed(0)}s</span>
                  <span className="min-w-0 break-all">{line.texto}</span>
                </div>
              ))}
            </div>
          </TabsContent>
        </Tabs>
      </div>

      <Dialog open={confirmKill} onOpenChange={setConfirmKill}>
        <DialogContent>
          <DialogTitle>Encerrar o robô à força?</DialogTitle>
          <DialogDescription>
            O processo e o navegador serão fechados na hora, sem registrar nada. Se uma nota estava sendo gravada, confira-a no Mega: o registro local pode ficar como “executando”.
          </DialogDescription>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirmKill(false)}>Voltar</Button>
            <Button variant="destructive" onClick={() => void kill()}><OctagonX /> Encerrar à força</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function Banner({ tone, icon: Icon, title, children }: { tone: 'warning' | 'danger' | 'success'; icon: typeof Bell; title: string; children?: React.ReactNode }) {
  const styles = {
    warning: 'border-warning/30 bg-warning-soft text-warning-text', danger: 'border-danger/30 bg-danger-soft text-danger-text',
    success: 'border-success/30 bg-success-soft text-success-text',
  }[tone]
  return (
    <div className={cn('flex gap-3 rounded-xl border p-4 animate-rise', styles)}>
      <Icon className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1 text-[13px]">
        <p className="mb-1 font-semibold">{title}</p>
        <div className="text-foreground/85">{children}</div>
      </div>
    </div>
  )
}
