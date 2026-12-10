import { Link, useNavigate } from 'react-router-dom'
import { addDays, addWeeks, format, startOfWeek } from 'date-fns'
import { ArrowRight, CheckCircle2, CircleHelp, FileClock, Layers, OctagonAlert, PlayCircle } from '@/lib/icons'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, THead, TH, TR, TD } from '@/components/ui/table'
import { EmptyState, PageHeader, ResultBadge, RobotBadge, Section, SessionBadge, Stat } from '@/components/app/common'
import { api } from '@/lib/api'
import { COMMAND_LABEL, fmtDateTime } from '@/lib/format'
import { useAsync } from '@/hooks/use-async'
import { useRobot } from '@/hooks/robot'

const br = (iso: string | null) => (iso ? iso.split('-').reverse().join('/') : '—')

export default function Dashboard() {
  const { app } = useRobot()
  const navigate = useNavigate()
  const { data, loading } = useAsync(() => api.sessions(), [], 5000)
  const sessions = data?.sessoes ?? []
  const launches = sessions.filter((s) => s.comando === 'lancar')
  const total = (pred: (key: string) => boolean) =>
    launches.reduce((sum, s) => sum + Object.entries(s.resultados).filter(([k]) => pred(k)).reduce((a, [, n]) => a + n, 0), 0)
  const monday = addWeeks(startOfWeek(new Date(), { weekStartsOn: 1 }), 1)
  const robot = app?.robo

  return (
    <div>
      <PageHeader
        eyebrow="Operação"
        title="Painel"
        description="Visão geral do robô de lançamento de AP no Mega."
        actions={<Button onClick={() => navigate('/nova')}><PlayCircle /> Nova execução</Button>}
      />

      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="APs lançadas" value={total((k) => k.startsWith('ap_'))} tone="success" icon={CheckCircle2} hint="soma das execuções" />
        <Stat label="Pendentes" value={total((k) => k === 'pendente' || k.startsWith('nota_gravada'))} tone="warning" icon={OctagonAlert} hint="exceções de negócio" />
        <Stat label="Incertas" value={total((k) => k === 'incerto')} tone="uncertain" icon={CircleHelp} hint="conferir no Mega antes de repetir" />
        <Stat label="Execuções" value={sessions.length} icon={Layers} hint="registradas neste computador" />
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Section
          title="Execuções recentes"
          description="As cinco últimas."
          actions={<Button variant="ghost" size="sm" asChild><Link to="/historico">Ver tudo <ArrowRight /></Link></Button>}
          className="order-2 xl:order-1"
        >
          {loading && !data ? (
            <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-11" />)}</div>
          ) : sessions.length === 0 ? (
            <EmptyState icon={FileClock} title="Nenhuma execução ainda" description="Quando o robô rodar, cada execução aparece aqui com resultado, logs e prints." />
          ) : (
            <div className="-mx-2 overflow-x-auto">
              <Table>
                <THead><tr><TH>Execução</TH><TH>Período</TH><TH>Resultado</TH><TH>Status</TH><TH className="text-right">Quando</TH></tr></THead>
                <tbody>
                  {sessions.slice(0, 5).map((s) => (
                    <TR key={`${s.comando}${s.id}`} className="cursor-pointer" onClick={() => navigate(`/historico/${s.comando}/${s.id}`)}>
                      <TD className="font-medium">{COMMAND_LABEL[s.comando]}{s.ensaio && <span className="ml-1.5 text-xs font-normal text-muted-foreground">ensaio</span>}</TD>
                      <TD className="num text-xs text-muted-foreground">{br(s.inicio)} → {br(s.fim)}</TD>
                      <TD><div className="flex flex-wrap gap-1">{Object.entries(s.resultados).slice(0, 2).map(([k, n]) => <ResultBadge key={k} result={k} count={n} />)}</div></TD>
                      <TD><SessionBadge status={s.status} /></TD>
                      <TD className="num text-right text-xs text-muted-foreground">{fmtDateTime(s.ultimo_evento)}</TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </Section>

        <Section title="Semana padrão" description="Usada quando você não escolhe outra." actions={robot && <RobotBadge status={robot.estado} />} className="order-1 self-start xl:order-2">
          <p className="num text-[32px] leading-none font-medium tracking-tight">
            {format(monday, 'dd/MM')} <span className="text-muted-foreground">→</span> {format(addDays(monday, 6), 'dd/MM')}
          </p>
          <p className="mt-2 text-[13px] text-muted-foreground">segunda a domingo · {format(addDays(monday, 6), 'yyyy')}</p>
          <div className="mt-5 flex flex-col gap-2">
            <Button onClick={() => navigate('/nova')}><PlayCircle /> Configurar e iniciar</Button>
            {robot && robot.estado !== 'ocioso' && <Button variant="outline" onClick={() => navigate('/ao-vivo')}>Ver execução <ArrowRight /></Button>}
          </div>
        </Section>
      </div>
    </div>
  )
}
