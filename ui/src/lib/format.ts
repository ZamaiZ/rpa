import { format, parseISO, isValid } from 'date-fns'
import { ptBR } from 'date-fns/locale'
import type { SessionStatus, RobotStatus, UiLevel } from './api'
import type { Tone } from '@/components/ui/badge'

export const STAGES = [
  { id: 'login', label: 'Login' },
  { id: 'medicoes', label: 'Medições' },
  { id: 'documentos', label: 'Documentos' },
  { id: 'inserir', label: 'Inserir nota' },
  { id: 'itens', label: 'Itens' },
  { id: 'observacoes', label: 'Observações' },
  { id: 'anexos', label: 'Anexos' },
  { id: 'cpag', label: 'CPAG' },
  { id: 'parcelas', label: 'Parcelas' },
  { id: 'pagamento', label: 'Pagamento' },
  { id: 'pergunta', label: 'Confirmação' },
  { id: 'exportar', label: 'Exportar' },
] as const

export const COMMAND_LABEL: Record<string, string> = {
  lancar: 'Lançamento',
  'follow-up': 'Follow-up',
  analisar: 'Análise',
  simulate: 'Simulação',
  worker: 'Sessão do robô',
}

export const SESSION_STATUS: Record<SessionStatus, { label: string; tone: Tone }> = {
  em_andamento: { label: 'Em andamento', tone: 'primary' },
  concluida: { label: 'Concluída', tone: 'success' },
  concluida_com_avisos: { label: 'Concluída com avisos', tone: 'warning' },
  falhou: { label: 'Falhou', tone: 'danger' },
  incerto: { label: 'Incerto — conferir', tone: 'uncertain' },
  interrompida: { label: 'Interrompida', tone: 'neutral' },
}

export const ROBOT_STATUS: Record<RobotStatus, { label: string; tone: Tone }> = {
  ocioso: { label: 'Ocioso', tone: 'neutral' },
  executando: { label: 'Executando', tone: 'primary' },
  aguardando_voce: { label: 'Aguardando você', tone: 'warning' },
  captcha: { label: 'Resolva o CAPTCHA', tone: 'warning' },
  parando: { label: 'Parando…', tone: 'warning' },
  concluido: { label: 'Concluído', tone: 'success' },
  encerrado: { label: 'Encerrado com falha', tone: 'danger' },
  autenticando: { label: 'Entrando no Mega…', tone: 'primary' },
  sessao_pronta: { label: 'Sessão pronta', tone: 'success' },
  aguardando_periodo: { label: 'Escolha o período', tone: 'warning' },
}

export const LEVEL: Record<UiLevel, { label: string; tone: Tone }> = {
  info: { label: 'Info', tone: 'info' },
  sucesso: { label: 'Sucesso', tone: 'success' },
  aviso: { label: 'Aviso', tone: 'warning' },
  erro: { label: 'Erro', tone: 'danger' },
  incerto: { label: 'Incerto', tone: 'uncertain' },
}

export function resultTone(result: string): Tone {
  if (result.startsWith('ap_')) return 'success'
  if (result === 'incerto') return 'uncertain'
  if (result === 'ja_lancada' || result === 'baixado' || result === 'ja_tem_nota') return 'info'
  if (result === 'erro') return 'danger'
  return 'warning'
}

export function resultLabel(result: string): string {
  if (result.startsWith('ap_')) return `AP ${result.slice(3)}`
  return result.replaceAll('_', ' ')
}

export function parseDate(value: string | null | undefined) {
  if (!value) return null
  const date = parseISO(value)
  return isValid(date) ? date : null
}

export const fmtDate = (value: string | null | undefined) => {
  const date = parseDate(value)
  return date ? format(date, 'dd/MM/yyyy') : '—'
}
export const fmtDateTime = (value: string | null | undefined) => {
  const date = parseDate(value)
  return date ? format(date, "dd/MM/yyyy 'às' HH:mm") : '—'
}
export const fmtTime = (value: string | null | undefined) => {
  const date = parseDate(value)
  return date ? format(date, 'HH:mm:ss') : '—'
}
export const fmtWeekday = (value: string | null | undefined) => {
  const date = parseDate(value)
  return date ? format(date, 'EEE dd/MM', { locale: ptBR }) : '—'
}

export function fmtDuration(seconds: number | null | undefined) {
  if (seconds == null) return '—'
  const total = Math.round(seconds)
  if (total < 60) return `${total}s`
  const minutes = Math.floor(total / 60)
  if (minutes < 60) return `${minutes}min ${String(total % 60).padStart(2, '0')}s`
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}min`
}

export function eventSummary(event: Record<string, any>): string {
  const skip = new Set(['ts', 't', 'delta', 'nivel', 'tipo', 'ui', 'etapa', 'tentativa', 'traceback'])
  const showEntry = event.tipo === 'resultado' || event.tipo === 'medicao:apta'
  const parts = Object.entries(event)
    .filter(([key]) => !skip.has(key) && (showEntry || (key !== 'contrato' && key !== 'medicao')))
    .map(([key, value]) => `${key}=${typeof value === 'object' ? JSON.stringify(value) : String(value)}`)
  return parts.join('  ')
}
