import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { AlertTriangle, Download, FlaskConical, Loader2, Play, Rocket, ScanSearch, ShieldCheck } from '@/lib/icons'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Badge } from '@/components/ui/badge'
import { Segmented } from '@/components/ui/segmented'
import { PageHeader, RobotBadge, Section } from '@/components/app/common'
import { WeekPicker, defaultPeriod, toBr, type Period } from '@/components/app/week-picker'
import { api, ApiError } from '@/lib/api'
import { useRobot } from '@/hooks/robot'
import { cn } from '@/lib/utils'

type Action = 'lancar' | 'follow-up' | 'analisar' | 'simulate'
type Amount = 'um' | 'quantos' | 'todas'

const ACTIONS: { id: Action; title: string; text: string; icon: typeof Rocket; real?: boolean }[] = [
  { id: 'lancar', title: 'Lançar APs', text: 'Baixa, confere e grava as notas no Mega.', icon: Rocket, real: true },
  { id: 'follow-up', title: 'Follow-up', text: 'Somente leitura: baixa os anexos e confere.', icon: Download },
  { id: 'analisar', title: 'Analisar pasta', text: 'Reconfere anexos já baixados, sem abrir o Mega.', icon: ScanSearch },
  { id: 'simulate', title: 'Simulação', text: 'Cenário fictício, não abre o Mega.', icon: FlaskConical },
]
const SCENARIOS = ['success', 'timeout', 'session-expired', 'unexpected-response', 'uncertain']

export default function NewRun() {
  const navigate = useNavigate()
  const { app } = useRobot()
  const [action, setAction] = useState<Action>('lancar')
  const [period, setPeriod] = useState<Period>(defaultPeriod)
  const [amount, setAmount] = useState<Amount>('um')
  const [count, setCount] = useState('3')
  const [medicao, setMedicao] = useState('')
  const [ensaio, setEnsaio] = useState(false)
  const [scenario, setScenario] = useState('success')
  const [folder, setFolder] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [understood, setUnderstood] = useState(false)
  const [busy, setBusy] = useState(false)

  const robot = app?.robo
  const sessionReady = robot?.estado === 'sessao_pronta'
  const sessionOpen = robot?.modo === 'sessao' && !['concluido', 'encerrado'].includes(robot.estado)
  const occupied = robot != null && !['ocioso', 'concluido', 'encerrado', 'sessao_pronta'].includes(robot.estado)
  const usesPeriod = action === 'lancar' || action === 'follow-up'
  const real = action === 'lancar' && !ensaio
  const production = app?.ambiente === 'production'

  const payload = () => {
    const body: Record<string, unknown> = { acao: action }
    if (usesPeriod) { body.inicio = toBr(period.start); body.fim = toBr(period.end) }
    if (action === 'lancar') {
      if (ensaio) { body.ensaio = true; body.limite = 1 }
      else if (amount === 'todas') body.todas = true
      else body.limite = amount === 'um' ? 1 : Number(count)
      if (medicao.trim()) body.medicao = medicao.trim()
    }
    if (action === 'follow-up' && amount !== 'todas') body.limite = amount === 'um' ? 1 : Number(count)
    if (action === 'simulate') body.cenario = scenario
    if (action === 'analisar' && folder.trim()) body.pasta = folder.trim()
    return body
  }

  const start = async () => {
    setBusy(true)
    try {
      if (sessionReady && usesPeriod) await api.command({ tipo: 'rodar', ...payload() })
      else await api.start(payload())
      toast.success('Execução iniciada')
      navigate('/ao-vivo')
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : 'Não foi possível iniciar.')
    } finally { setBusy(false); setConfirm(false); setUnderstood(false) }
  }

  const connect = async () => {
    setBusy(true)
    try {
      await api.start({ acao: 'sessao' })
      toast.success('Abrindo o navegador: resolva o CAPTCHA uma vez só.')
      navigate('/ao-vivo')
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : 'Não foi possível conectar.')
    } finally { setBusy(false) }
  }

  const amountLabel = amount === 'todas' ? (action === 'lancar' ? 'TODAS as medições aptas' : 'todas as medições do período') : amount === 'um' ? '1 medição' : `${count || '?'} medições`
  const step = (n: number) => `${n} · `
  let n = 1

  return (
    <div>
      <PageHeader eyebrow="Operação" title="Nova execução" description="Escolha o que o robô vai fazer e para qual semana." actions={robot && <RobotBadge status={robot.estado} />} />

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="space-y-5">
          <Section title={`${step(n++)}O que fazer`} description="Só “Lançar APs” grava no Mega real.">
            <div role="radiogroup" aria-label="Ação" className="grid gap-2 sm:grid-cols-2">
              {ACTIONS.map(({ id, title, text, icon: Icon, real: isReal }) => {
                const on = action === id
                return (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={on}
                    onClick={() => { setAction(id); if (id !== 'lancar') setEnsaio(false) }}
                    className={cn(
                      'flex items-start gap-3 rounded-lg border p-3.5 text-left transition-colors outline-none focus-visible:ring-[3px] focus-visible:ring-ring/35',
                      on ? 'border-foreground/40 bg-accent/70' : 'bg-background/30 hover:bg-accent/40',
                    )}
                  >
                    <span className={cn('grid size-8 shrink-0 place-items-center rounded-md border', on ? 'bg-primary text-primary-foreground' : 'bg-muted/60 text-muted-foreground')}><Icon className="size-4" /></span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2 text-[13px] font-semibold">{title}{isReal && <Badge tone="warning">grava</Badge>}</span>
                      <span className="mt-0.5 block text-xs text-muted-foreground">{text}</span>
                    </span>
                    <span className={cn('mt-1 grid size-4 shrink-0 place-items-center rounded-full border', on && 'border-foreground')}>{on && <span className="size-2 rounded-full bg-foreground" />}</span>
                  </button>
                )
              })}
            </div>
          </Section>

          {usesPeriod && (
            <Section title={`${step(n++)}Semana de pagamento`} description="Filtro “Dt. Pgto.” do Follow-Up. Padrão: a semana que vem, de segunda a domingo.">
              <WeekPicker value={period} onChange={setPeriod} />
            </Section>
          )}

          {(action === 'lancar' || action === 'follow-up') && (
            <Section title={`${step(n++)}Quantidade`} description="Quantas medições olhar nesta execução, aptas ou não.">
              <div className="space-y-5">
                <div className="flex flex-wrap items-end gap-4">
                  <div className={cn(ensaio && 'pointer-events-none opacity-50')}>
                    <Segmented value={amount} onChange={setAmount} label="Quantidade" options={[{ value: 'um', label: 'Uma' }, { value: 'quantos', label: 'Algumas' }, { value: 'todas', label: 'Todas' }]} />
                  </div>
                  {amount === 'quantos' && !ensaio && (
                    <label className="block w-28 text-xs text-muted-foreground">Quantas
                      <Input type="number" min={1} value={count} onChange={(e) => setCount(e.target.value)} className="num mt-1" />
                    </label>
                  )}
                </div>
                {action === 'lancar' && (
                  <>
                    <label className="block max-w-sm text-xs text-muted-foreground">Medição específica (opcional)
                      <Input value={medicao} onChange={(e) => setMedicao(e.target.value)} placeholder="Ex.: 311. Vazio pega a primeira apta" className="mt-1" />
                    </label>
                    <div className="flex items-center justify-between gap-4 rounded-lg border bg-background/30 p-3.5">
                      <div>
                        <p className="flex items-center gap-2 text-[13px] font-semibold"><ShieldCheck className="size-4 text-success" />Modo ensaio</p>
                        <p className="mt-0.5 text-xs text-muted-foreground">Percorre até “Itens” e cancela antes de gravar. Usa uma única medição.</p>
                      </div>
                      <Switch checked={ensaio} onCheckedChange={setEnsaio} aria-label="Modo ensaio" />
                    </div>
                  </>
                )}
              </div>
            </Section>
          )}

          {action === 'simulate' && (
            <Section title={`${step(n++)}Cenário`}><Segmented value={scenario} onChange={setScenario} label="Cenário" options={SCENARIOS.map((id) => ({ value: id, label: <span className="num">{id}</span> }))} /></Section>
          )}

          {action === 'analisar' && (
            <Section title={`${step(n++)}Pasta`} description="Vazio usa a pasta de período mais recente em Downloads.">
              <Input value={folder} onChange={(e) => setFolder(e.target.value)} placeholder="C:\Users\...\Markinvest-Mega\2026-12-14_a_2026-12-20" className="num text-[13px]" />
            </Section>
          )}
        </div>

        <aside className="xl:sticky xl:top-6 xl:self-start">
          <Section title="Resumo" description="Confira antes de iniciar.">
            <dl className="space-y-2.5 text-[13px]">
              <Row k="Ação" v={ACTIONS.find((a) => a.id === action)!.title + (ensaio ? ' (ensaio)' : '')} />
              {usesPeriod && <Row k="Período" v={`${toBr(period.start)} → ${toBr(period.end)}`} mono />}
              {(action === 'lancar' || action === 'follow-up') && <Row k="Quantidade" v={ensaio ? '1 medição' : amountLabel} />}
              {medicao && action === 'lancar' && <Row k="Medição" v={medicao} mono />}
              {action === 'simulate' && <Row k="Cenário" v={scenario} mono />}
            </dl>
            <div className="mt-4 space-y-3">
              {real && (
                <div className="flex gap-2.5 rounded-lg border border-warning/30 bg-warning-soft p-3 text-xs text-warning-text">
                  <AlertTriangle className="mt-0.5 size-4 shrink-0" />
                  <span>Vai gravar notas e anexos no <b>Mega real</b>. Você resolve o CAPTCHA na janela do navegador.</span>
                </div>
              )}
              {production && <div className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-xs text-danger-text">Ambiente configurado como <b>produção</b>.</div>}
              {occupied && <p className="text-xs text-warning-text">Já existe uma execução em andamento. Aguarde ou pare a atual.</p>}
              {sessionReady && usesPeriod && <p className="text-xs text-success-text">Sessão conectada: esta execução reaproveita o login, sem novo CAPTCHA.</p>}
              {!sessionOpen && !occupied && usesPeriod && (
                <Button variant="outline" className="w-full" disabled={busy} onClick={() => void connect()}>Conectar sessão (login uma vez)</Button>
              )}
              <Button size="lg" className="w-full" disabled={occupied || busy || (amount === 'quantos' && !ensaio && Number(count) < 1)} onClick={() => (real ? setConfirm(true) : void start())}>
                {busy ? <Loader2 className="animate-spin" /> : <Play />} {real ? 'Revisar e iniciar' : 'Iniciar'}
              </Button>
            </div>
          </Section>
        </aside>
      </div>

      <Dialog open={confirm} onOpenChange={(o) => { setConfirm(o); if (!o) setUnderstood(false) }}>
        <DialogContent>
          <div className="grid size-10 place-items-center rounded-lg border border-warning/30 bg-warning-soft text-warning-text"><AlertTriangle className="size-5" /></div>
          <div>
            <DialogTitle>Gravar no Mega real?</DialogTitle>
            <DialogDescription className="mt-1.5">
              O robô vai lançar <b>{amountLabel}</b> de <span className="num">{toBr(period.start)}</span> a <span className="num">{toBr(period.end)}</span>. Cliques que gravam não são repetidos; se algo falhar no meio, a nota fica marcada como <b>incerta</b> para você conferir.
            </DialogDescription>
          </div>
          <label className="flex cursor-pointer items-start gap-3 rounded-lg border p-3 text-[13px]">
            <input type="checkbox" className="mt-0.5 accent-[var(--foreground)]" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
            Entendo que isto grava no Mega e que não devo mexer na janela do robô durante a execução.
          </label>
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setConfirm(false)}>Cancelar</Button>
            <Button disabled={!understood || busy} onClick={() => void start()}>{busy ? <Loader2 className="animate-spin" /> : <Rocket />} Iniciar lançamento</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

function Row({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border/60 pb-2.5 last:border-0 last:pb-0">
      <dt className="text-muted-foreground">{k}</dt>
      <dd className={cn('text-right font-medium', mono && 'num text-xs')}>{v}</dd>
    </div>
  )
}
