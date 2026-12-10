import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileClock, Search } from '@/lib/icons'
import { Skeleton } from '@/components/ui/skeleton'
import { Input } from '@/components/ui/input'
import { Segmented } from '@/components/ui/segmented'
import { Table, THead, TH, TR, TD } from '@/components/ui/table'
import { EmptyState, PageHeader, ResultBadge, SessionBadge } from '@/components/app/common'
import { api, type SessionStatus } from '@/lib/api'
import { COMMAND_LABEL, SESSION_STATUS, fmtDateTime, fmtDuration } from '@/lib/format'
import { useAsync } from '@/hooks/use-async'

const br = (iso: string | null) => (iso ? iso.split('-').reverse().join('/') : '—')

export default function History() {
  const navigate = useNavigate()
  const { data, loading } = useAsync(() => api.sessions(), [], 5000)
  const [command, setCommand] = useState<'todos' | 'lancar' | 'follow-up'>('todos')
  const [status, setStatus] = useState<SessionStatus | 'todos'>('todos')
  const [query, setQuery] = useState('')

  const sessions = useMemo(
    () => (data?.sessoes ?? []).filter((s) =>
      (command === 'todos' || s.comando === command) && (status === 'todos' || s.status === status) && (!query || `${s.id} ${br(s.inicio)} ${br(s.fim)}`.includes(query))),
    [data, command, status, query],
  )

  return (
    <div>
      <PageHeader eyebrow="Registro" title="Histórico" description="Todas as execuções, com resultado, logs, prints e relatórios." />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          value={command}
          onChange={setCommand}
          label="Tipo de execução"
          options={[{ value: 'todos', label: 'Todas' }, { value: 'lancar', label: COMMAND_LABEL.lancar }, { value: 'follow-up', label: COMMAND_LABEL['follow-up'] }]}
        />
        <Segmented
          value={status}
          onChange={setStatus}
          label="Status"
          options={[
            { value: 'todos', label: 'Qualquer status' },
            { value: 'concluida', label: 'Concluída' },
            { value: 'concluida_com_avisos', label: 'Com avisos' },
            { value: 'falhou', label: 'Falhou' },
            { value: 'incerto', label: 'Incerto' },
          ]}
        />
        <div className="relative ml-auto w-full sm:w-56">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar por data…" className="pl-8" />
        </div>
      </div>

      {loading && !data ? (
        <div className="space-y-2">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-12" />)}</div>
      ) : sessions.length === 0 ? (
        <EmptyState icon={FileClock} title="Nada por aqui" description="Nenhuma execução corresponde aos filtros." />
      ) : (
        <div className="glass overflow-x-auto rounded-xl">
          <Table>
            <THead><tr><TH className="pl-5">Execução</TH><TH>Período</TH><TH>Resultado</TH><TH>Status</TH><TH className="hidden text-right xl:table-cell">Avisos · erros</TH><TH className="pr-5 text-right">Quando</TH></tr></THead>
            <tbody>
              {sessions.map((s) => (
                <TR key={`${s.comando}${s.id}`} className="cursor-pointer" onClick={() => navigate(`/historico/${s.comando}/${s.id}`)}>
                  <TD className="pl-5 font-medium">{COMMAND_LABEL[s.comando]}{s.ensaio && <span className="ml-1.5 text-xs font-normal text-muted-foreground">ensaio</span>}</TD>
                  <TD className="num text-xs whitespace-nowrap text-muted-foreground">{br(s.inicio)} → {br(s.fim)}</TD>
                  <TD>
                    <div className="flex flex-wrap gap-1">
                      {Object.entries(s.resultados).map(([k, n]) => <ResultBadge key={k} result={k} count={n} />)}
                      {Object.keys(s.resultados).length === 0 && <span className="text-xs text-muted-foreground">—</span>}
                    </div>
                  </TD>
                  <TD><SessionBadge status={s.status} /></TD>
                  <TD className="num hidden text-right text-xs xl:table-cell">
                    <span className={s.avisos ? 'text-warning-text' : 'text-muted-foreground'}>{s.avisos}</span>
                    <span className="text-muted-foreground"> · </span>
                    <span className={s.erros ? 'text-danger-text' : 'text-muted-foreground'}>{s.erros}</span>
                  </TD>
                  <TD className="num pr-5 text-right text-xs text-muted-foreground"><div className="whitespace-nowrap">{fmtDateTime(s.ultimo_evento)}</div><div className="mt-0.5 opacity-70">{fmtDuration(s.duracao_s)}</div></TD>
                </TR>
              ))}
            </tbody>
          </Table>
        </div>
      )}
      <p className="mt-3 text-xs text-muted-foreground">{SESSION_STATUS.incerto.label}: confira a nota no Mega antes de repetir a execução.</p>
    </div>
  )
}
