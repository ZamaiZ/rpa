import type { RunEvent } from './api'

export type StageState = 'done' | 'current' | 'failed' | 'pending'

/** Stage state of the entry being processed; resets when a new measurement starts. */
export function stageStates(events: RunEvent[], active: boolean): Record<string, StageState> {
  const states: Record<string, StageState> = {}
  let lastStage: string | undefined
  for (const event of events) {
    if (event.tipo === 'medicao:apta' || event.tipo === 'passo' && event.nome === 'medicao') {
      for (const key of Object.keys(states)) if (key !== 'login') delete states[key]
    }
    const stage = event.etapa
    if (event.tipo === 'login:megaerp_clicado' || event.tipo === 'login:mega_enviado') states.login = 'done'
    if (!stage) continue
    lastStage = stage
    if (event.tipo === 'etapa:inicio') states[stage] = 'current'
    else if (event.tipo === 'etapa:fim') states[stage] = 'done'
    else if (event.tipo === 'etapa:falhou') states[stage] = 'failed'
  }
  if (!active && lastStage && states[lastStage] === 'current') states[lastStage] = 'failed'
  return states
}

export interface Outcome { contrato?: string; medicao?: string; nota?: string; resultado: string; motivo?: string; ts: string }

export function outcomes(events: RunEvent[]): Outcome[] {
  return events
    .filter((e) => e.tipo === 'resultado')
    .map((e) => ({
      contrato: e.contrato as string | undefined,
      medicao: e.medicao as string | undefined,
      nota: e.nota as string | undefined,
      resultado: String(e.resultado ?? ''),
      motivo: e.motivo ? String(e.motivo) : undefined,
      ts: e.ts,
    }))
}

export function currentEntry(events: RunEvent[]): { contrato?: string; medicao?: string; nota?: string } | null {
  for (let i = events.length - 1; i >= 0; i--) {
    const e = events[i]
    if (e.contrato || e.medicao) return { contrato: e.contrato, medicao: e.medicao, nota: e.nota as string | undefined }
  }
  return null
}

export interface MeasurementRow { contrato?: string; medicao: string; fornecedor?: string; situacao: string; tentativas: number }

/** One row per measurement the Follow-Up walked, with where it stands now. */
export function measurementRows(events: RunEvent[]): MeasurementRow[] {
  const rows = new Map<string, MeasurementRow>()
  let last: MeasurementRow | null = null
  for (const e of events) {
    const id = e.medicao
    if (e.tipo === 'medicao:inicio' && id) {
      const key = `${e.contrato ?? ''}/${id}`
      const row = rows.get(key) ?? { contrato: e.contrato, medicao: id, fornecedor: e.fornecedor as string | undefined, situacao: 'em andamento', tentativas: 0 }
      row.tentativas += 1
      row.situacao = 'em andamento'
      rows.set(key, row)
      last = row
    } else if (!last) {
      continue
    } else if (e.tipo === 'medicao:situacao_final') {
      last.situacao = String(e.situacao ?? '')
    } else if (e.tipo === 'etapa:falhou' && e.nivel === 'ERRO') {
      last.situacao = 'erro'
    } else if (e.tipo === 'medicao:pulada_apos_erro' || e.tipo === 'medicao:pulada_pelo_operador') {
      last.situacao = 'pulada'
    }
  }
  return [...rows.values()]
}
