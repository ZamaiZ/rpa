import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Activity, ArrowLeft, Camera, CheckCircle2, CircleHelp, Download, FileSpreadsheet, LayoutList, MousePointerClick, OctagonAlert, TriangleAlert } from '@/lib/icons'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Skeleton } from '@/components/ui/skeleton'
import { Badge } from '@/components/ui/badge'
import { Table, THead, TH, TR, TD } from '@/components/ui/table'
import { EmptyState, PageHeader, ResultBadge, Section, SessionBadge, Stat } from '@/components/app/common'
import { Stepper } from '@/components/app/stepper'
import { Timeline } from '@/components/app/timeline'
import { Gallery } from '@/components/app/gallery'
import { api, logUrl, type RunEvent } from '@/lib/api'
import { outcomes, stageStates } from '@/lib/derive'
import { COMMAND_LABEL, fmtDateTime, fmtDuration } from '@/lib/format'
import { useAsync } from '@/hooks/use-async'

const br = (iso: string | null) => (iso ? iso.split('-').reverse().join('/') : '—')

export default function SessionDetail() {
  const { cmd = '', id = '' } = useParams()
  const session = useAsync(() => api.session(cmd, id), [cmd, id], 4000)
  const events = useAsync(async () => {
    const all: RunEvent[] = []
    let after = 0
    for (let i = 0; i < 20; i++) {
      const page = await api.events(cmd, id, after)
      all.push(...page.eventos)
      if (page.eventos.length < 2000) break
      after = page.proximo
    }
    return all
  }, [cmd, id])
  const captures = useAsync(() => api.captures(cmd, id), [cmd, id])
  const reports = useAsync(() => api.reports(cmd, id), [cmd, id])
  const actions = useAsync(() => api.actions(cmd, id), [cmd, id])

  const s = session.data
  const list = events.data ?? []
  const states = useMemo(() => stageStates(list, false), [list])
  const done = useMemo(() => outcomes(list), [list])

  if (session.error && !s) {
    return <EmptyState icon={OctagonAlert} title="Execução não encontrada" description={session.error.message} action={<Button asChild variant="outline"><Link to="/historico"><ArrowLeft /> Voltar ao histórico</Link></Button>} />
  }
  if (!s) return <div className="space-y-4"><Skeleton className="h-24 w-1/2" /><Skeleton className="h-28" /><Skeleton className="h-96" /></div>

  const count = (pred: (k: string) => boolean) => Object.entries(s.resultados).filter(([k]) => pred(k)).reduce((a, [, n]) => a + n, 0)
  const ACTION_COLUMNS = ['n', 'tipo', 'alvo', 'fonte', 'ms', 'dist_px']

  return (
    <div>
      <PageHeader
        eyebrow="Histórico"
        title={`${COMMAND_LABEL[s.comando]} · ${br(s.inicio)} → ${br(s.fim)}`}
        description={<span className="flex flex-wrap items-center gap-2.5"><SessionBadge status={s.status} /><span className="num text-xs">{fmtDateTime(s.ultimo_evento)} · {fmtDuration(s.duracao_s)}</span>{s.ensaio && <Badge tone="info">ensaio</Badge>}</span>}
        actions={<><Button variant="ghost" asChild><Link to="/historico"><ArrowLeft /> Voltar</Link></Button><Button variant="outline" asChild><a href={logUrl(cmd, id)} download><Download /> Baixar log</a></Button></>}
      />

      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="APs lançadas" value={count((k) => k.startsWith('ap_'))} tone="success" icon={CheckCircle2} />
        <Stat label="Pendentes" value={count((k) => k === 'pendente' || k.startsWith('nota_gravada'))} tone="warning" icon={TriangleAlert} />
        <Stat label="Incertas" value={count((k) => k === 'incerto')} tone="uncertain" icon={CircleHelp} hint={count((k) => k === 'incerto') ? 'Conferir no Mega' : undefined} />
        <Stat label="Avisos · erros" value={<>{s.avisos}<span className="text-muted-foreground"> · </span>{s.erros}</>} tone={s.erros ? 'danger' : 'neutral'} icon={Activity} />
      </div>

      <Tabs defaultValue="resumo">
        <TabsList>
          <TabsTrigger value="resumo"><LayoutList /> Resumo</TabsTrigger>
          <TabsTrigger value="eventos"><Activity /> Logs <span className="num text-[11px] opacity-60">{s.eventos}</span></TabsTrigger>
          <TabsTrigger value="capturas"><Camera /> Capturas <span className="num text-[11px] opacity-60">{captures.data?.capturas.length ?? 0}</span></TabsTrigger>
          <TabsTrigger value="resultados"><FileSpreadsheet /> Resultados</TabsTrigger>
          <TabsTrigger value="acoes"><MousePointerClick /> Ações</TabsTrigger>
        </TabsList>

        <TabsContent value="resumo" className="space-y-5">
          <Section title="Resultado por medição" description="O que aconteceu com cada medição desta execução.">
            {done.length === 0 ? <p className="text-[13px] text-muted-foreground">Nenhuma medição chegou a um resultado.</p> : (
              <ul className="-my-3 divide-y">
                {done.map((o, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-x-4 gap-y-1.5 py-3">
                    <span className="num min-w-[200px] text-[13px]">{o.contrato ?? '—'} · med. {o.medicao ?? '—'}{o.nota ? ` · NF ${o.nota}` : ''}</span>
                    <ResultBadge result={o.resultado} />
                    {o.motivo && <span className="text-[13px] text-muted-foreground">{o.motivo}</span>}
                  </li>
                ))}
              </ul>
            )}
          </Section>
          <Section title="Etapas" description="Estado da última medição processada."><Stepper states={states} /></Section>
        </TabsContent>

        <TabsContent value="eventos">{events.loading ? <Skeleton className="h-96" /> : <Timeline events={list} height="max-h-[640px]" />}</TabsContent>
        <TabsContent value="capturas"><Gallery captures={captures.data?.capturas ?? []} /></TabsContent>

        <TabsContent value="resultados" className="space-y-5">
          {Object.keys(reports.data?.tabelas ?? {}).length === 0 ? (
            <EmptyState icon={FileSpreadsheet} title="Sem relatórios CSV" description={`Nenhum arquivo encontrado em ${reports.data?.pasta ?? 'a pasta do período'}.`} />
          ) : Object.entries(reports.data!.tabelas).map(([name, table]) => (
            <Section key={name} title={name[0].toUpperCase() + name.slice(1)} description={`${table.linhas.length} linhas`}>
              <div className="-mx-2 overflow-x-auto">
                <Table>
                  <THead><tr>{table.colunas.map((c) => <TH key={c}>{c.replaceAll('_', ' ')}</TH>)}</tr></THead>
                  <tbody>
                    {table.linhas.map((row, i) => (
                      <TR key={i}>
                        {table.colunas.map((c) => (
                          <TD key={c} className="max-w-[320px] truncate whitespace-nowrap" title={row[c]}>
                            {c === 'resultado' || c === 'situacao' ? <ResultBadge result={row[c] ?? ''} /> : row[c]}
                          </TD>
                        ))}
                      </TR>
                    ))}
                  </tbody>
                </Table>
              </div>
            </Section>
          ))}
        </TabsContent>

        <TabsContent value="acoes">
          {(actions.data?.acoes.length ?? 0) === 0 ? <EmptyState icon={MousePointerClick} title="Sem ações registradas" description="O registro de cliques e digitação fica em acoes.jsonl, por rodada." /> : (
            <div className="surface-read overflow-x-auto rounded-xl">
              <Table>
                <THead><tr>{ACTION_COLUMNS.map((c) => <TH key={c} className="px-4">{c}</TH>)}</tr></THead>
                <tbody>
                  {actions.data!.acoes.slice(0, 1000).map((a, i) => (
                    <TR key={i}>{ACTION_COLUMNS.map((c) => <TD key={c} className="num px-4 py-2 text-xs">{String(a[c] ?? '')}</TD>)}</TR>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </TabsContent>
      </Tabs>
    </div>
  )
}
