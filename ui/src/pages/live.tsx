import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Activity, Bell, CheckCircle2, ExternalLink, Hand, Loader2, MonitorPlay, OctagonX, PlayCircle, RotateCcw, Square, Terminal, UserRound } from '@/lib/icons'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { EmptyState, PageHeader, ResultBadge, RobotBadge, Section } from '@/components/app/common'
import { Stepper } from '@/components/app/stepper'
import { Timeline } from '@/components/app/timeline'
import { Gallery } from '@/components/app/gallery'
import { api, ApiError, fileUrl, type Capture, type RunEvent, type SkippedMeasurement } from '@/lib/api'
import { currentEntry, measurementRows, outcomes, stageStates } from '@/lib/derive'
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

/** Free-text answer to a question of the robot (a corrected SPE, date, value...). */
function TextAnswer({ label, onSend }: { label: string; onSend: (text: string) => void }) {
  const [text, setText] = useState('')
  const send = () => { if (text.trim()) onSend(text.trim()) }
  return (
    <form className="mb-3 flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); send() }}>
      <Input autoFocus aria-label={label} placeholder={label} value={text} onChange={(e) => setText(e.target.value)} className="max-w-md" />
      <Button type="submit" disabled={!text.trim()}>Usar este valor</Button>
    </form>
  )
}

export default function Live() {
  const { app, console: lines, refresh } = useRobot()
  const robot = app?.robo
  const state = robot?.estado ?? 'ocioso'
  const active = !['ocioso', 'concluido', 'encerrado'].includes(state)
  const { events, captures } = useSessionFeed(robot?.acao, robot?.sessao, active)
  const remote = app?.tela_remota ?? null
  const [tab, setTab] = useState<string | null>(null)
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
  const rows = measurementRows(events)
  const elapsed = ((robot.fim ? robot.fim * 1000 : now) - (robot.inicio ?? 0) * 1000) / 1000
  const question = robot.pergunta
  const skipped = robot.puladas ?? []

  const answer = async (value: string) => {
    try { await api.answer(value); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao responder.') }
  }
  const stop = async () => {
    try { await api.stop(); toast.message('Parada solicitada: o robô termina o passo atual com segurança.'); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao parar.') }
  }
  const sessionCommand = async (tipo: 'recarregar' | 'encerrar') => {
    try { await api.command({ tipo }); await refresh() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao enviar o comando.') }
  }
  const retry = async (item: SkippedMeasurement) => {
    try {
      await api.command({ tipo: 'rodar', acao: 'lancar', inicio: item.inicio, fim: item.fim, medicao: item.medicao })
      toast.message(`Tentando de novo a medição ${item.medicao}.`)
      await refresh()
    } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao tentar de novo.') }
  }
  const pause = async () => {
    try { await api.pause(); toast.message('Pausa pedida: o robô para antes da próxima medição.') } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao pausar.') }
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
                {robot.modo === 'sessao' && (robot.acao === 'follow-up' || robot.acao === 'lancar') && state === 'executando' && <Button variant="outline" onClick={() => void pause()}>Pausar</Button>}
                <Button variant="outline" onClick={() => void stop()} disabled={state === 'parando'}><Square /> Parar com segurança</Button>
                {state === 'parando' && <Button variant="destructive" onClick={() => setConfirmKill(true)}><OctagonX /> Encerrar à força</Button>}
              </>
            )}
            {!active && state !== 'sessao_pronta' && <Button variant="outline" asChild><Link to="/nova"><PlayCircle /> Nova execução</Link></Button>}
          </>
        }
      />

      <div className="space-y-4">
        {state === 'captcha' && (
          <Banner tone="warning" icon={Hand} title={remote ? 'Resolva o CAPTCHA na aba Tela remota' : 'Resolva o CAPTCHA na janela do navegador'}>
            <p>O robô enviou o login do portal e espera você. Depois de resolver, ele segue sozinho.</p>
            {remote && <Button className="mt-3" onClick={() => setTab('tela')}><MonitorPlay /> Abrir a tela remota</Button>}
          </Banner>
        )}
        {question && (
          <Banner tone={question.alert ? 'danger' : 'warning'} icon={Bell} title="O robô precisa de uma decisão">
            <p className="mb-3">{question.prompt}</p>
            {question.alert && <FailureDetail events={events} captures={captures} />}
            {question.campo && <TextAnswer key={question.id} label={question.campo} onSend={(text) => void answer(text)} />}
            <div className="flex flex-wrap gap-2">
              {question.options.map((option, i) => (
                <Button key={option.value || 'x'} variant={i === 0 && option.value && !question.campo ? 'default' : 'outline'} onClick={() => void answer(option.value)}>{option.label}</Button>
              ))}
            </div>
          </Banner>
        )}
        {state === 'aguardando_periodo' && <PeriodBanner current={robot.periodo ?? null} onDone={refresh} />}
        {state === 'autenticando' && (
          <Banner tone="warning" icon={Loader2} title="Entrando no Mega">O robô está abrindo o navegador e fazendo o login. Isso só acontece uma vez nesta sessão.</Banner>
        )}
        {state === 'sessao_pronta' && (
          <Banner tone="success" icon={CheckCircle2} title="Sessão pronta: login mantido">
            {robot.ultimo_codigo != null && <p className="mb-2">Última execução terminou com código {robot.ultimo_codigo}.</p>}
            <div className="flex flex-wrap gap-2">
              <Button asChild><Link to="/nova"><PlayCircle /> Nova execução (mudar datas e filtros)</Link></Button>
              <Button variant="outline" onClick={() => void sessionCommand('recarregar')}>Recarregar código</Button>
              <Button variant="outline" onClick={() => void sessionCommand('encerrar')}>Encerrar sessão e fechar o navegador</Button>
            </div>
          </Banner>
        )}
        {!active && state !== 'sessao_pronta' && state !== 'autenticando' && (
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

        {rows.length > 0 && <MeasurementTable rows={rows} />}

        {skipped.length > 0 && <SkippedTable items={skipped} canRetry={robot.modo === 'sessao' && state === 'sessao_pronta'} onRetry={(item) => void retry(item)} />}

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

        <Tabs value={tab ?? (remote && state === 'captcha' ? 'tela' : hasLog ? 'eventos' : 'console')} onValueChange={setTab}>
          <TabsList>
            {remote && <TabsTrigger value="tela"><MonitorPlay /> Tela remota</TabsTrigger>}
            {hasLog && <TabsTrigger value="eventos"><Activity /> Eventos <span className="num text-[11px] opacity-60">{events.length}</span></TabsTrigger>}
            {hasLog && <TabsTrigger value="capturas">Capturas <span className="num text-[11px] opacity-60">{captures.length}</span></TabsTrigger>}
            <TabsTrigger value="console"><Terminal /> Console</TabsTrigger>
          </TabsList>
          {remote && (
            <TabsContent value="tela">
              <iframe title="Tela remota do robô" src={remote} className="h-[760px] w-full rounded-xl border bg-black" allow="clipboard-read; clipboard-write" />
            </TabsContent>
          )}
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

const brToIso = (br?: string | null) => {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(br ?? '')
  return m ? `${m[3]}-${m[2]}-${m[1]}` : ''
}
const isoToBr = (iso: string) => iso.split('-').reverse().join('/')

/** What went wrong, in plain words, with the screen as the robot saw it. */
function FailureDetail({ events, captures }: { events: RunEvent[]; captures: Capture[] }) {
  const failure = [...events].reverse().find((e) => e.nivel === 'ERRO')
  const shot = [...captures].reverse().find((c) => c.tipo === 'falha')
  const recent = events.filter((e) => e.tipo !== 'passo').slice(-5)
  return (
    <div className="mb-3 grid gap-3 rounded-lg border bg-background/50 p-3 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="min-w-0 space-y-2 text-xs">
        {failure && (
          <p className="num break-words text-danger-text">
            {String(failure.erro ?? failure.tipo)}
            {failure.etapa ? ` · etapa ${failure.etapa}` : ''}{failure.medicao ? ` · medição ${failure.medicao}` : ''}
          </p>
        )}
        <p className="eyebrow">Últimos eventos</p>
        <ul className="space-y-0.5">
          {recent.map((e, i) => (
            <li key={i} className="num flex gap-2 text-muted-foreground"><span className="shrink-0 opacity-60">{e.ts.slice(11, 19)}</span><span className="truncate">{e.tipo}</span></li>
          ))}
        </ul>
      </div>
      {shot && (
        <a href={fileUrl(shot.caminho)} target="_blank" rel="noreferrer" title="Abrir a captura inteira">
          <img src={fileUrl(shot.caminho)} alt="Tela do Mega no momento da falha" className="w-full rounded-md border" />
        </a>
      )}
    </div>
  )
}

const SITUACAO_TONE: Record<string, string> = {
  baixado: 'text-success-text', 'em andamento': 'text-warning-text', erro: 'text-danger-text', pulada: 'text-muted-foreground',
}

function MeasurementTable({ rows }: { rows: ReturnType<typeof measurementRows> }) {
  return (
    <Section title="Medições" description="Situação de cada medição percorrida. Para repetir, pular ou voltar, use a pausa ou o aviso de falha.">
      <div className="max-h-72 overflow-auto rounded-lg border">
        <table className="w-full text-[13px]">
          <thead className="sticky top-0 bg-muted/70 text-left text-xs text-muted-foreground">
            <tr><th className="px-3 py-2">Contrato</th><th className="px-3 py-2">Medição</th><th className="px-3 py-2">Fornecedor</th><th className="px-3 py-2">Situação</th><th className="px-3 py-2 text-right">Tentativas</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.contrato}/${r.medicao}`} className="border-t">
                <td className="num px-3 py-1.5">{r.contrato ?? '—'}</td>
                <td className="num px-3 py-1.5">{r.medicao}</td>
                <td className="px-3 py-1.5">{r.fornecedor ?? '—'}</td>
                <td className={cn('px-3 py-1.5 font-medium', SITUACAO_TONE[r.situacao])}>{r.situacao}</td>
                <td className="num px-3 py-1.5 text-right">{r.tentativas}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

/** Measurements left as exception, with the reason. Retry runs that one measurement again on the open session. */
function SkippedTable({ items, canRetry, onRetry }: { items: SkippedMeasurement[]; canRetry: boolean; onRetry: (item: SkippedMeasurement) => void }) {
  return (
    <Section
      title={`Puladas nesta execução (${items.length})`}
      description={canRetry ? 'O robô deixou estas como exceção e seguiu para a próxima. Tentar de novo relê os anexos com o código atual.' : 'O robô deixou estas como exceção e seguiu para a próxima. Para tentar de novo, espere a sessão ficar ociosa.'}
    >
      <div className="max-h-72 overflow-auto rounded-lg border">
        <table className="w-full text-[13px]">
          <thead className="sticky top-0 bg-muted/70 text-left text-xs text-muted-foreground">
            <tr><th className="px-3 py-2">Contrato</th><th className="px-3 py-2">Medição</th><th className="px-3 py-2">NF</th><th className="px-3 py-2">Motivo</th><th className="px-3 py-2" /></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.medicao} className="border-t align-top">
                <td className="num px-3 py-1.5">{item.contrato || '—'}</td>
                <td className="num px-3 py-1.5">{item.medicao}</td>
                <td className="num px-3 py-1.5">{item.nota || '—'}</td>
                <td className="px-3 py-1.5">{item.motivo}</td>
                <td className="px-3 py-1.5 text-right">
                  <Button size="sm" variant="outline" disabled={!canRetry} onClick={() => onRetry(item)}><RotateCcw /> Tentar de novo</Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Section>
  )
}

function PeriodBanner({ current, onDone }: { current: { inicio: string; fim: string } | null; onDone: () => Promise<void> }) {
  const [start, setStart] = useState(brToIso(current?.inicio))
  const [end, setEnd] = useState(brToIso(current?.fim))
  const valid = start !== '' && end !== '' && start <= end
  const send = async (payload: Record<string, unknown>) => {
    try { await api.command(payload); await onDone() } catch (e) { toast.error(e instanceof ApiError ? e.message : 'Falha ao enviar o período.') }
  }
  return (
    <Banner tone="warning" icon={Bell} title="Escolha o novo período">
      <p className="mb-3">Cada período vira um lote novo, com pasta e relatórios próprios. O lote anterior fica guardado.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="block text-xs">Início<Input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="num mt-1 w-40" /></label>
        <label className="block text-xs">Fim<Input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="num mt-1 w-40" /></label>
        <Button disabled={!valid} onClick={() => void send({ tipo: 'mudar_periodo', inicio: isoToBr(start), fim: isoToBr(end) })}>Filtrar este período</Button>
        <Button variant="outline" onClick={() => void send({ tipo: 'cancelar_periodo' })}>Cancelar</Button>
      </div>
    </Banner>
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
