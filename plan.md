# Plano de implementação — Robô fiscal no Mega

**Estimativa inicial:** 16–18 dias úteis de trabalho.  
**Início da contagem:** após receber login/permissões, vídeo narrado, documentos de exemplo e decisões de negócio mínimas.  
**Método:** entregas curtas com gate de validação antes de avançar para ações que alterem o Mega.

## Situação atual em 23/11/2026

- A fundação local foi implementada no código: CLI, configuração segura, estado/ledger SQLite, trava de instância, leitor de PDF digital, interface OCR e adaptador simulado.
- O setup foi executado em Python 3.12.10; PyMuPDF 1.28.2 foi instalado no `.venv` e `doctor` retornou `ok: true`.
- Dry-run fictício com PDF digital, cenários simulado concluído/incerto, `status` e bloqueio de `supervised` foram percorridos manualmente sem abrir o Mega.
- Gate 2 da fundação local foi alcançado por verificação operacional; nenhuma suíte automatizada foi criada ou executada conforme a instrução do projeto.
- Gate 0 (vídeo e roteiro confirmado) e Gate 1 (prova de acesso ao Orion) continuam pendentes. Nenhuma ação real do Mega está disponível.
- Nenhuma rotina fiscal específica, chave de idempotência ou regra de negócio foi inventada.
- A instrução do projeto exclui trabalho com testes automatizados; a validação desta etapa será operacional, com entradas fictícias e diagnóstico local.

## Princípios de execução

- Primeiro comprovar que a interface pode ser observada e controlada com estabilidade; depois escolher a técnica de RPA.
- Separar regras de negócio da automação de tela.
- Não escrever no Mega até o roteiro e os critérios de validação estarem aprovados.
- Construir cada etapa com simulação, evidência e uma forma definida de confirmar o resultado.
- Em qualquer estado incerto, interromper e registrar; não repetir automaticamente uma gravação.
- A automação do MVP cobre uma rotina específica. Demandas fora dela viram backlog ou nova etapa.

## Fases e gates

| Fase | Duração | Entrega | Gate para avançar |
|---|---:|---|---|
| 0. Descoberta da rotina | 2 dias | Roteiro de telas e decisões; mapa de dados, documentos, exceções e pós-condições | Responsável da rotina confirma o roteiro e os casos de teste |
| 1. Prova técnica de acesso | 2 dias | Relatório de login manual, sessão, observabilidade DOM/acessibilidade, alternativa visual, resolução e estabilidade | Um caminho permitido de interação é comprovado; riscos conhecidos são aceitos |
| 2. Base do robô | 2 dias | Estrutura Python, configuração, CLI, logs, estados, SQLite, trava de instância única | Diagnóstico e simulação local funcionam; segredos não estão no repositório |
| 3. Leitura documental | 2–3 dias | Extração de texto, OCR sob demanda, normalização, validações e relatório de campos | Amostras aprovadas atingem os critérios acordados; campos sem confiança bloqueiam |
| 4. Fluxo de interface do Mega | 4–5 dias | Adaptador Playwright ou visual e ações somente do roteiro aprovado | Cada ação relevante tem pós-condição visível; casos de erro param com segurança |
| 5. Idempotência e resiliência | 2 dias | Proteção contra reprocessamento, recuperação de sessão/erro, evidências e retomada segura | Reexecuções e falhas simuladas não duplicam nem repetem gravação incerta |
| 6. Aceite e entrega | 2 dias | Teste acompanhado, correções finais, guia de operação e limitações | Aceite do responsável e pacote de handoff concluído |

**Total:** 16–18 dias úteis, sujeito a qualidade do acesso e disponibilidade de validação. Espera por acesso, vídeo, ambiente ou retorno não está dentro dos dias de desenvolvimento.

## Etapa 0 — Descoberta

### Atividades

- Assistir ao vídeo narrado completo e separar cada ação observável da decisão de negócio.
- Registrar entrada, tela inicial, navegação, campos, anexos, resultado esperado e mensagens de retorno.
- Marcar caminhos alternativos, exceções, campos condicionais e pontos em que a pessoa decide.
- Confirmar como o operador identifica um item elegível e como sabe que já foi processado.
- Confirmar quando o processo é considerado concluído no Mega.
- Associar cada campo de documento à origem e ao campo/tela de destino.

### Gate 0

O usuário-chave valida o mapa da rotina. Se o vídeo não esclarecer um passo, esse passo fica bloqueado para escrita no Mega até esclarecimento.

## Etapa 1 — Prova técnica

### Atividades

- Confirmar navegador, sistema operacional, permissões e fluxo manual de autenticação.
- Verificar se a aplicação expõe controles DOM acessíveis; não presumir que a tela HTML externa represente o conteúdo do RemoteApp.
- Fazer prova mínima de navegação sem gravação: localizar janela/tela, reconhecer estado e ler um valor de referência autorizado.
- Se o conteúdo for renderizado como área remota, avaliar PyAutoGUI/OpenCV, estabilidade de escala, resolução, foco e tempo de resposta.
- Medir limitações de timeout, modal, carregamento e sessão expirada.

### Gate 1

Escolher Playwright ou automação visual com evidência. Se nenhum método aprovado for confiável, revisar escopo antes de construir o fluxo.

## Etapa 2 — Base do robô

### Atividades

- Criar aplicação modular com configuração validada e comandos de diagnóstico/simulação.
- Criar máquina de estados local e ledger SQLite.
- Implementar trava para uma única execução ativa.
- Implementar logging estruturado com identificador de execução.
- Separar interfaces de entrada, parser documental, validador, Mega UI e persistência.

### Gate 2

Execuções interrompidas podem ser inspecionadas; nenhuma configuração contém senha; a simulação informa o que faria sem tocar em dados do Mega.

## Etapa 3 — Documentos

### Atividades

- Receber arquivos pelo caminho aprovado, sem assumir e-mail, pasta ou download automático.
- Extrair texto nativo dos PDFs; acionar OCR local em páginas sem texto suficiente.
- Normalizar os campos necessários ao roteiro, preservando valor original e evidência de origem.
- Aplicar validações determinísticas e limites de confiança aprovados.
- Gerar relatório de campos: valor encontrado, origem, confiança/método e resultado da validação.

### Gate 3

Comparar com amostras de referência. Qualquer campo crítico incorreto ou ambíguo interrompe o caminho de gravação.

## Etapa 4 — Interface do Mega

### Atividades

- Implementar a sequência aprovada em funções pequenas, uma por etapa da tela.
- Aguardar estados observáveis; não usar pausas fixas como único mecanismo de sincronização.
- Antes de cada ação com efeito, validar o contexto e os dados do item.
- Depois de cada ação, verificar confirmação, campo preenchido, mudança de estado ou identificador gerado.
- Fazer inicialmente simulação; habilitar escrita somente no ambiente e com operador autorizados.

### Gate 4

Todos os passos de gravação possuem evidência posterior que confirme o resultado. Não se habilita execução automática quando a confirmação depende de interpretação incerta.

## Etapa 5 — Proteções e recuperação

### Atividades

- Definir chave idempotente com campos estáveis confirmados.
- Consultar ledger e estado visível no Mega antes de gravar.
- Tratar item existente, item em andamento e execução interrompida.
- Após timeout em ação de gravação, marcar estado incerto e exigir conferência; nunca clicar de novo automaticamente.
- Validar retomada apenas a partir de uma etapa confirmada.
- Definir retenção de arquivos e evidências com a Markinvest.

### Gate 5

Casos de duplicidade, sessão expirada, janela fechada, conexão interrompida e retorno inesperado são tratados sem repetição de ação de efeito.

## Etapa 6 — Aceite e transferência

### Atividades

- Executar casos de aceite com operador da Markinvest e documentos aprovados.
- Registrar limitações, controles operacionais, procedimento de atualização e canal para incidentes.
- Entregar código, configuração de exemplo sem segredo, guia de uso e matriz de resultados.
- Definir ambiente e responsável pela execução real.

### Gate 6

Aceite formal da rotina e do comportamento de exceção. Operação real só inicia depois que a empresa autorizar o ambiente e o modo de execução.

## Verificação operacional e validação humana

O projeto não terá suíte automatizada nesta etapa, conforme a instrução local. A verificação local permitida deve usar apenas dados sintéticos e conferir:

- `setup.ps1` instala dependências fixadas, preserva configuração existente e não muda a política global do PowerShell.
- `doctor` identifica Python/PyMuPDF e informa que OCR não está implementado; mantém Gates 0/1 pendentes.
- `dry-run` lê somente o arquivo fictício autorizado, não abre o Mega e não registra conteúdo integral de documento.
- O simulador identifica todos os cenários como fictícios e não repete resultado incerto.
- `status` consulta somente leitura e exibe estado, modo e última etapa confirmada sem conteúdo documental.

Antes de qualquer automação real, a pessoa que executa a rotina precisa confirmar o roteiro, os campos, a chave de idempotência, as pós-condições e os casos de aceite. A Markinvest deve aprovar o ambiente não produtivo e acompanhar a validação supervisionada.

## Configuração de ambiente prevista

- Windows x64 com sessão de usuário interativa para RPA visual.
- Versão de Python definida após validar compatibilidade das dependências e política da empresa.
- Ambiente virtual isolado, dependências fixadas e arquivo de configuração de exemplo.
- Chrome/Chromium ou navegador corporativo homologado, conforme o Orion permitir.
- Playwright se houver controles web acessíveis; PyAutoGUI/OpenCV se houver interação visual remota.
- PyMuPDF e Tesseract OCR local para documentos que demandarem extração/OCR.
- SQLite em pasta local restrita.
- Resolução e escala de exibição registradas para modo visual.
- Sem serviços cloud, servidor sempre ligado ou conta de serviço no MVP; execução depende de sessão de desktop autorizada.

## Riscos e respostas

| Risco | Resposta |
|---|---|
| Vídeo não explica decisões ou exceções | Registrar perguntas e não codificar regra presumida |
| RemoteApp não expõe DOM | Fazer prova visual e recalcular estabilidade/escopo |
| Interface muda | Detectar estado inesperado, parar e atualizar seletor/checkpoint |
| OCR erra campo crítico | Limite por campo; bloquear e registrar a origem |
| A ação foi enviada, mas a confirmação não apareceu | Marcar incerto e exigir consulta antes de qualquer nova tentativa |
| Mega já contém operação feita manualmente | Consultar chave/estado visível; bloquear quando não for possível concluir |
| Sessão expira ou desktop bloqueia | Pausar e pedir reautenticação/desbloqueio manual |
| Acesso ou aceite atrasam | Prazo desloca pelo tempo de espera |

## Condições para iniciar

- Login de desenvolvimento no Mega/Orion com perfil suficiente.
- Vídeo narrado e, se possível, transcrição.
- Documentos de exemplo aprovados e valores de referência.
- Nome da rotina e resultado final que caracteriza sucesso.
- Ambiente/casos de teste em que seja permitido executar sem afetar pagamento real.
- Responsável da Markinvest para validar decisões e aceite.
