import { CheckCircle2, RefreshCw, XCircle, MinusCircle } from '@/lib/icons'
import { Button } from '@/components/ui/button'
import { Table, THead, TH, TR, TD } from '@/components/ui/table'
import { Skeleton } from '@/components/ui/skeleton'
import { Badge } from '@/components/ui/badge'
import { EmptyState, PageHeader, Section } from '@/components/app/common'
import { api } from '@/lib/api'
import { fmtDateTime } from '@/lib/format'
import { useAsync } from '@/hooks/use-async'

type Check = { label: string; ok: boolean | null; detail?: string }

function checks(r: any): Check[] {
  if (!r) return []
  const vision = r.vision ?? {}
  return [
    { label: 'Python', ok: r.python?.supported, detail: `versão ${r.python?.version}` },
    { label: 'PyMuPDF (leitura de PDF)', ok: r.pymupdf?.installed },
    { label: 'Playwright', ok: r.browser?.playwright_installed },
    { label: 'Chromium', ok: r.browser?.chromium_installed, detail: r.browser?.reason },
    { label: 'OpenCV', ok: vision.cv2 },
    { label: 'RapidOCR', ok: vision.rapidocr_onnxruntime },
    { label: 'OCR do Windows', ok: vision.windows_ocr?.available ? true : null, detail: vision.windows_ocr?.available ? vision.windows_ocr.language : 'opcional — sem ele a leitura da tela fica mais lenta' },
    { label: 'Credenciais do .env', ok: (r.orion?.missing_credentials ?? []).length === 0, detail: (r.orion?.missing_credentials ?? []).join(', ') || undefined },
    { label: 'Arquivo de configuração', ok: r.configuration?.loaded, detail: r.configuration?.path ?? 'usando padrões' },
  ]
}

export default function Diagnostics() {
  const doctor = useAsync(() => api.doctor(), [])
  const ledger = useAsync(() => api.ledger(), [])
  const list = checks(doctor.data?.relatorio)
  const failed = list.filter((c) => c.ok === false).length

  return (
    <div>
      <PageHeader
        eyebrow="Sistema"
        title="Diagnóstico"
        description="Verifica se o ambiente está pronto antes de rodar o robô."
        actions={<Button variant="outline" onClick={() => { void doctor.reload(); void ledger.reload() }}><RefreshCw className={doctor.loading ? 'animate-spin' : ''} /> Verificar de novo</Button>}
      />

      <div className="space-y-5">
        <Section
          title="Ambiente"
          description={doctor.data ? `Verificado em ${fmtDateTime(doctor.data.em)}` : 'Verificando…'}
          actions={doctor.data?.relatorio && <Badge tone={failed ? 'danger' : 'success'}>{failed ? `${failed} pendência(s)` : 'Tudo certo'}</Badge>}
        >
          {doctor.loading && !doctor.data ? <div className="space-y-2">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-10" />)}</div>
            : !doctor.data?.relatorio ? <EmptyState icon={XCircle} title="Não consegui rodar o diagnóstico" description={doctor.data?.erro ?? doctor.error?.message} />
            : (
              <ul className="-my-3 divide-y">
                {list.map((c) => (
                  <li key={c.label} className="flex items-center gap-3 py-3">
                    {c.ok === true && <CheckCircle2 className="size-4 shrink-0 text-success" />}
                    {c.ok === false && <XCircle className="size-4 shrink-0 text-danger" />}
                    {c.ok == null && <MinusCircle className="size-4 shrink-0 text-muted-foreground" />}
                    <span className="text-[13px] font-medium">{c.label}</span>
                    {c.detail && <span className="num ml-auto truncate text-xs text-muted-foreground">{c.detail}</span>}
                  </li>
                ))}
              </ul>
            )}
        </Section>

        <Section title="Registro local (ledger)" description="Execuções gravadas no SQLite. “Incerto” significa conferir no Mega antes de repetir.">
          {ledger.loading && !ledger.data ? <Skeleton className="h-24" /> : (ledger.data?.execucoes.length ?? 0) === 0 ? (
            <p className="py-6 text-center text-[13px] text-muted-foreground">Nenhum registro no banco ainda.</p>
          ) : (
            <div className="-mx-2 overflow-x-auto">
              <Table>
                <THead><tr>{['criado', 'modo', 'item', 'status', 'última etapa'].map((h) => <TH key={h}>{h}</TH>)}</tr></THead>
                <tbody>
                  {ledger.data!.execucoes.map((run) => (
                    <TR key={run.run_id}>
                      <TD className="num text-xs">{fmtDateTime(run.created_at)}</TD>
                      <TD>{run.mode}</TD>
                      <TD className="num text-xs">{run.item_id}</TD>
                      <TD><Badge tone={run.status === 'concluido' ? 'success' : run.status === 'incerto' ? 'uncertain' : run.status === 'executando' ? 'primary' : 'neutral'}>{run.status}</Badge></TD>
                      <TD className="num text-xs text-muted-foreground">{run.last_confirmed_stage ?? '—'}</TD>
                    </TR>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </Section>
      </div>
    </div>
  )
}
