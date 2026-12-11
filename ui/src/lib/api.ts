export type RobotStatus =
  | 'ocioso' | 'executando' | 'aguardando_voce' | 'captcha' | 'parando' | 'concluido' | 'encerrado'
  | 'autenticando' | 'sessao_pronta' | 'aguardando_periodo'

export interface Question {
  id: string
  prompt: string
  alert: boolean
  options: { value: string; label: string }[]
  /** When set, the robot also accepts typed text (label of the field). */
  campo?: string
}
export interface ConsoleLine { n: number; t: number; texto: string }
/** A measurement the robot left as exception, with the reason; can be retried from the panel. */
export interface SkippedMeasurement {
  medicao: string
  contrato: string
  nota: string
  motivo: string
  inicio: string
  fim: string
}
export interface RobotState {
  estado: RobotStatus
  acao: string | null
  modo?: 'sessao' | 'execucao'
  ultimo_codigo?: number | null
  periodo?: { inicio: string; fim: string } | null
  argumentos?: string[]
  inicio?: number
  fim?: number | null
  codigo_saida?: number | null
  sessao?: string | null
  pergunta?: Question | null
  puladas?: SkippedMeasurement[]
  parada_pedida_em?: number | null
  console?: ConsoleLine[]
  console_ultimo?: number
}
export interface AppState {
  robo: RobotState
  ambiente: 'development' | 'non-production' | 'production'
  hoje: string
  credenciais_faltando: string[]
  tela_remota?: string | null
}

export type UiLevel = 'info' | 'sucesso' | 'aviso' | 'erro' | 'incerto'
export interface RunEvent {
  ts: string
  t: number
  delta: number
  nivel: 'INFO' | 'WARN' | 'ERRO'
  tipo: string
  ui: UiLevel
  etapa?: string
  tentativa?: number
  contrato?: string
  medicao?: string
  [key: string]: unknown
}

export type SessionStatus =
  | 'em_andamento' | 'concluida' | 'concluida_com_avisos' | 'falhou' | 'incerto' | 'interrompida'
export interface SessionSummary {
  id: string
  comando: 'lancar' | 'follow-up'
  status: SessionStatus
  inicio: string | null
  fim: string | null
  limite: number | null
  medicao: string | null
  ensaio: boolean
  resultados: Record<string, number>
  avisos: number
  erros: number
  eventos: number
  etapas_concluidas: string[]
  etapa_atual: string | null
  falhou: boolean
  finalizada: boolean
  ultimo_evento: string | null
  duracao_s: number | null
  pasta?: string
}
export interface Capture {
  nome: string
  tipo: 'acao' | 'falha' | 'passo'
  caminho: string
  tamanho: number
  modificado: number
}
export interface ReportTable { colunas: string[]; linhas: Record<string, string>[] }
export interface Reports { pasta: string | null; tabelas: Record<string, ReportTable> }
export interface WeekInfo { inicio: string; fim: string; inicio_br: string; fim_br: string; offset: number }

export interface SettingsView {
  arquivo: string
  salvo: boolean
  config: Record<string, any>
  efetiva: { environment: string; data_dir: string; download_dir: string; orion_url: string; feriados: string[]; apelidos_spe: Record<string, string> }
  credenciais_faltando: string[]
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...init.headers } : init?.headers,
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const message = data?.erro ?? (typeof data?.detail === 'string' ? data.detail : null) ?? `Falha ${response.status}`
    throw new ApiError(message, response.status)
  }
  return data as T
}

const post = <T>(url: string, body?: unknown) =>
  request<T>(url, { method: 'POST', body: JSON.stringify(body ?? {}) })

export const api = {
  state: (consoleAfter = 0) => request<AppState>(`/api/estado?console_after=${consoleAfter}`),
  week: (offset: number) => request<WeekInfo>(`/api/semana?offset=${offset}`),
  start: (payload: Record<string, unknown>) => post<RobotState>('/api/execucoes', payload),
  command: (payload: Record<string, unknown>) => post<RobotState>('/api/sessao/comando', payload),
  answer: (resposta: string) => post('/api/execucao/responder', { resposta }),
  stop: () => post('/api/execucao/parar'),
  pause: () => post('/api/execucao/pausar'),
  kill: () => post('/api/execucao/encerrar'),
  sessions: () => request<{ sessoes: SessionSummary[] }>('/api/sessoes'),
  session: (cmd: string, id: string) => request<SessionSummary>(`/api/sessoes/${cmd}/${id}`),
  events: (cmd: string, id: string, after = 0) =>
    request<{ eventos: RunEvent[]; proximo: number }>(`/api/sessoes/${cmd}/${id}/eventos?after=${after}`),
  captures: (cmd: string, id: string) => request<{ capturas: Capture[] }>(`/api/sessoes/${cmd}/${id}/capturas`),
  actions: (cmd: string, id: string) => request<{ acoes: Record<string, unknown>[] }>(`/api/sessoes/${cmd}/${id}/acoes`),
  reports: (cmd: string, id: string) => request<Reports>(`/api/sessoes/${cmd}/${id}/relatorios`),
  settings: () => request<SettingsView>('/api/configuracoes'),
  saveSettings: (config: unknown) => request<SettingsView>('/api/configuracoes', { method: 'PUT', body: JSON.stringify({ config }) }),
  doctor: () => request<{ codigo: number; relatorio: any; erro: string | null; em: string }>('/api/diagnostico'),
  ledger: () => request<{ codigo: number; execucoes: any[]; erro: string | null }>('/api/ledger'),
}

export const fileUrl = (path: string) => `/api/arquivo?rel=${encodeURIComponent(path)}`
export const logUrl = (cmd: string, id: string) => `/api/sessoes/${cmd}/${id}/log`
