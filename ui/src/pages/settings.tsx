import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, Plus, RotateCcw, Save, ShieldCheck, Trash2, X } from '@/lib/icons'
import { toast } from 'sonner'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Switch } from '@/components/ui/switch'
import { Badge } from '@/components/ui/badge'
import { Segmented } from '@/components/ui/segmented'
import { Skeleton } from '@/components/ui/skeleton'
import { PageHeader, Section } from '@/components/app/common'
import { api, ApiError, type SettingsView } from '@/lib/api'
import { useAsync } from '@/hooks/use-async'
import { useSidebar } from '@/hooks/sidebar'
import { cn } from '@/lib/utils'

type Config = Record<string, any>
const ENVS = [
  { value: 'development', label: 'Desenvolvimento' },
  { value: 'non-production', label: 'Não produção' },
  { value: 'production', label: 'Produção' },
]
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v))

export default function SettingsPage() {
  const { data, loading, reload } = useAsync(() => api.settings(), [])
  const { collapsed } = useSidebar()
  const [draft, setDraft] = useState<Config | null>(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [holiday, setHoliday] = useState('')
  const [advanced, setAdvanced] = useState(false)

  useEffect(() => { if (data) setDraft(clone(data.config)) }, [data])
  const dirty = useMemo(() => data && draft && JSON.stringify(data.config) !== JSON.stringify(draft), [data, draft])

  if (loading && !data) return <div className="space-y-4"><Skeleton className="h-24 w-1/2" /><Skeleton className="h-48" /><Skeleton className="h-48" /></div>
  if (!data || !draft) return null

  const set = (path: string[], value: unknown) => {
    setDraft((prev) => {
      const next = clone(prev ?? {})
      let node = next
      for (const key of path.slice(0, -1)) node = node[key] ??= {}
      node[path[path.length - 1]] = value
      return next
    })
  }
  const orion = draft.orion ?? {}
  const holidays: string[] = orion.holidays ?? []
  const aliases: [string, string][] = Object.entries(orion.spe_aliases ?? {})

  const save = async () => {
    setSaving(true)
    setError(null)
    try {
      const saved: SettingsView = await api.saveSettings(draft)
      toast.success('Configurações salvas')
      setDraft(clone(saved.config))
      await reload()
    } catch (e) {
      const message = e instanceof ApiError ? e.message : 'Falha ao salvar.'
      setError(message)
      toast.error(message)
    } finally { setSaving(false) }
  }

  return (
    <div className="pb-24">
      <PageHeader eyebrow="Sistema" title="Configurações" description={<span className="num text-xs">{data.arquivo}{!data.salvo && ' (ainda não salvo, usando o exemplo)'}</span>} />

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title="Ambiente" description="Aparece como selo no menu lateral.">
          <Segmented value={draft.environment ?? 'development'} onChange={(v) => set(['environment'], v)} options={ENVS} label="Ambiente" />
        </Section>

        <Section title="Credenciais" description="Ficam no arquivo .env. O painel nunca lê nem grava senhas.">
          <div className="flex flex-wrap gap-2">
            {['MEGA_PORTAL_USER', 'MEGA_PORTAL_PASSWORD', 'MEGA_APP_USER', 'MEGA_APP_PASSWORD'].map((name) => {
              const missing = data.credenciais_faltando.includes(name)
              return <Badge key={name} tone={missing ? 'danger' : 'success'} className="num">{missing ? <X /> : <ShieldCheck />}{name}</Badge>
            })}
          </div>
        </Section>

        <Section title="Orion e downloads" description="Endereço do portal e pasta onde os anexos de cada semana são salvos." className="lg:col-span-2">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="URL do Orion" hint="Precisa começar com https://"><Input value={orion.url ?? ''} onChange={(e) => set(['orion', 'url'], e.target.value)} className="num text-[13px]" /></Field>
            <Field label="Pasta de downloads"><Input value={orion.download_dir ?? ''} onChange={(e) => set(['orion', 'download_dir'], e.target.value)} className="num text-[13px]" /></Field>
          </div>
        </Section>

        <Section title="Feriados extras" description="Entram no cálculo do próximo dia útil do vencimento.">
          <div className="space-y-4">
            <div className="flex gap-2">
              <Input type="date" value={holiday} onChange={(e) => setHoliday(e.target.value)} />
              <Button variant="outline" disabled={!holiday || holidays.includes(holiday)} onClick={() => { set(['orion', 'holidays'], [...holidays, holiday].sort()); setHoliday('') }}><Plus /> Adicionar</Button>
            </div>
            <div className="flex min-h-7 flex-wrap gap-2">
              {holidays.length === 0 && <span className="text-[13px] text-muted-foreground">Nenhum feriado extra.</span>}
              {holidays.map((h) => (
                <Badge key={h} className="num h-6 gap-1.5 pr-1">
                  {h.split('-').reverse().join('/')}
                  <button type="button" aria-label={`Remover ${h}`} className="rounded p-0.5 hover:bg-accent" onClick={() => set(['orion', 'holidays'], holidays.filter((x) => x !== h))}><X /></button>
                </Badge>
              ))}
            </div>
          </div>
        </Section>

        <Section title="Apelidos de SPE" description="Nome na nota fiscal → nome na janela do Mega.">
          <div className="space-y-2.5">
            {aliases.length === 0 && <span className="text-[13px] text-muted-foreground">Nenhum apelido cadastrado.</span>}
            {aliases.map(([from, to], i) => (
              <div key={i} className="flex items-center gap-2">
                <Input value={from} onChange={(e) => { const next = aliases.map((a, j) => (j === i ? [e.target.value, a[1]] : a)); set(['orion', 'spe_aliases'], Object.fromEntries(next as [string, string][])) }} placeholder="Na nota" className="num text-[13px]" />
                <span className="text-muted-foreground">→</span>
                <Input value={to} onChange={(e) => set(['orion', 'spe_aliases', from], e.target.value)} placeholder="No Mega" className="num text-[13px]" />
                <Button variant="ghost" size="icon-sm" aria-label="Remover apelido" onClick={() => set(['orion', 'spe_aliases'], Object.fromEntries(aliases.filter((_, j) => j !== i)))}><Trash2 /></Button>
              </div>
            ))}
            <Button variant="outline" size="sm" disabled={aliases.some(([k]) => k === '')} onClick={() => set(['orion', 'spe_aliases'], { ...(orion.spe_aliases ?? {}), '': '' })}><Plus /> Adicionar apelido</Button>
          </div>
        </Section>

        <section className="glass rounded-xl lg:col-span-2">
          <button type="button" onClick={() => setAdvanced((v) => !v)} aria-expanded={advanced} className="flex w-full items-center justify-between rounded-xl px-5 py-4 text-left outline-none focus-visible:ring-[3px] focus-visible:ring-ring/35">
            <span>
              <span className="block text-sm font-semibold tracking-tight">Avançado</span>
              <span className="mt-0.5 block text-[13px] text-muted-foreground">Pastas locais, banco e travas legadas do modo supervisionado.</span>
            </span>
            <ChevronDown className={cn('size-4 text-muted-foreground transition-transform', advanced && 'rotate-180')} />
          </button>
          {advanced && (
            <div className="grid gap-4 border-t p-5 sm:grid-cols-3">
              <Field label="Pasta de dados"><Input value={draft.paths?.data_dir ?? ''} onChange={(e) => set(['paths', 'data_dir'], e.target.value)} className="num text-[13px]" /></Field>
              <Field label="Banco SQLite"><Input value={draft.paths?.database ?? ''} onChange={(e) => set(['paths', 'database'], e.target.value)} className="num text-[13px]" /></Field>
              <Field label="Pasta de entradas"><Input value={draft.paths?.input_root ?? ''} onChange={(e) => set(['paths', 'input_root'], e.target.value)} className="num text-[13px]" /></Field>
              {(['writes_enabled', 'flow_approved', 'non_production_confirmed'] as const).map((key) => (
                <label key={key} className="flex items-center justify-between gap-3 rounded-lg border bg-background/30 p-3 text-[13px]">
                  <span className="num">{key}</span>
                  <Switch checked={Boolean(draft.execution?.[key])} onCheckedChange={(v) => set(['execution', key], v)} />
                </label>
              ))}
            </div>
          )}
        </section>
      </div>

      {error && <p className="mt-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-[13px] text-danger-text">{error}</p>}

      <div className={cn('glass-strong fixed right-4 bottom-4 left-4 z-20 rounded-xl px-4 py-3 transition-all duration-200 md:left-auto', collapsed ? 'md:left-[5.5rem]' : 'md:left-[18.5rem]', dirty ? 'translate-y-0 opacity-100' : 'pointer-events-none translate-y-6 opacity-0')}>
        <div className="mx-auto flex max-w-[1320px] items-center justify-between gap-3">
          <span className="text-[13px] text-muted-foreground">Você tem alterações não salvas.</span>
          <div className="flex gap-2">
            <Button variant="ghost" onClick={() => { setDraft(clone(data.config)); setError(null) }}><RotateCcw /> Descartar</Button>
            <Button onClick={() => void save()} disabled={saving}><Save /> Salvar</Button>
          </div>
        </div>
      </div>
    </div>
  )
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <label className="block text-[13px]">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-xs text-muted-foreground">{hint}</span>}
    </label>
  )
}
