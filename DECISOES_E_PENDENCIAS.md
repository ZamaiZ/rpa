# Decisões e pendências

Este arquivo separa o que está combinado do que precisa ser demonstrado ou confirmado antes de automatizar a rotina no Mega.

## Decisões de 08/12/2026

- Rotina definida: lançamento de AP a partir de medições liberadas.
- Mega confirmado como área remota em canvas (TSplus 8.85): automação visual com Playwright, OpenCV e OCR local.
- Período do Follow Up: semana seguinte, de segunda a domingo.
- Lançamento: o processo completo vai até o "Sim" de exportação; a trava de hierarquia do usuário barra o financeiro, e a nota fica gravada sem financeiro.
- Nota já existente: não há conferência prévia. Se o Mega avisar que a nota já existe no preenchimento ou no Confirmar, usar a série `-` e seguir.
- Anexos saem por `\\tsclient\WebFile`.
- Não há homologação. A demonstração Supabase foi removida.
- Fluxo de acesso: portal (com CAPTCHA em todo login), painel Remote App, item MegaERP, login do Mega XT.
- O CAPTCHA é resolvido por uma pessoa. Para a VM sem operador, pedir à Senior um usuário de integração ou liberação do IP.

- Follow-Up: período padrão é a semana que vem; Liberada é filtrada na aba Filtros; exporta todos os anexos e confere o conteúdo. Retenção segue pelo bruto, sinalizada. Vencimento em dia não útil vai para o próximo dia útil.
- Boleto bancário faz parte do fluxo padrão: um único boleto, com valor igual ao centavo ao da nota e ao da medição. O vencimento é o do boleto e a conta bancária da nota não é exigida. Guia, conta de consumo, comprovante, Pix, valor diferente, mais de um boleto ou dúvida viram exceção.
- No lançamento: anexar a NF com descrição `nf` e o boleto com descrição `bol`; forma de pagamento sempre eletrônica; com boleto, digitar a linha digitável na aba Boleto.

- Comando `lancar`: fila de uma, N (`--limite`) ou todas (`--todas`); só a SPE que já vem selecionada; o Confirmar após Receber todos grava a nota e a janela fica aberta.
- Busca em Medições e Documentos: muda só o Campo.
- Número de nota citado na justificativa diferente da NF baixada: exceção, antes de gravar.
- Nota menor que a medição com um único item deve ter o valor digitado; fica como exceção até haver exemplo de Quantidade NF e Valor NF.
- Condição de pagamento "À VISTA". Depois dos anexos, responder Sim a "Grava as alterações efetuadas?".

Pendente: rodar o `lancar` no Orion (ensaio, um boleto, um depósito); confirmar que os arquivos continuam em `\\tsclient\WebFile` até o fim da fila; prints da pergunta final da exportação, da mensagem de nota já existente e de um caso de valor parcial; saber se o Mega pergunta algo ao fechar a nota depois do erro de hierarquia.

## Estado da fundação local (23/11/2026)

- Implementada a fundação independente do fluxo: CLI local, estados, configuração segura, SQLite/ledger, trava de instância, leitura de texto de PDF, interface OCR, simulador e mascaramento de logs.
- `setup.ps1` prepara um ambiente virtual, instala a dependência fixada, cria a configuração local sem sobrescrever arquivo existente e roda `doctor`.
- O setup foi executado em Python 3.12.10; PyMuPDF 1.28.2 foi instalado no `.venv` e `doctor` retornou `ok: true`.
- Playwright 1.65.2 e Chromium operam o navegador.
- O dry-run leu um PDF sintético de uma página; o ledger SQLite está na versão de esquema 2 e guarda somente o hash SHA-256 e a contagem de páginas.
- O simulador local exibiu cenários concluído e incerto; `status` mostrou modo, estado e última etapa confirmada. `supervised` permaneceu bloqueado, sem ação no Mega.
- Logs operacionais saem em JSON pelo console; nenhum arquivo de log é guardado enquanto a política de retenção não estiver definida.
- O Python disponível no ambiente de desenvolvimento é 3.12.10. O OCR não está implementado; não é necessário instalar Tesseract nesta etapa e documentos escaneados permanecem pendentes.
- `status` abre o SQLite somente para leitura e orienta conferência manual em registros `incerto`. O bloqueio de instância usa um mutex global da sessão Windows, independente do caminho de configuração.
- Nenhuma tela, campo, gatilho, identificador de negócio ou regra fiscal foi presumida. `supervised` continua bloqueado; Gate 0 e Gate 1 continuam pendentes.
- Nenhum teste automatizado foi criado ou executado nesta etapa, conforme a instrução local do projeto.
- PyMuPDF foi fixado em 1.28.2. Antes de distribuir o aplicativo, confirmar a compatibilidade da licença AGPLv3 ou da licença comercial da Artifex com o modelo de uso da Markinvest.

### Comandos locais de setup

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 doctor
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
```

O setup não muda a política global do PowerShell e não instala Tesseract. Se a configuração local já existir, o setup a preserva.

## Decisões consideradas fechadas para este MVP

- O escopo é uma rotina fiscal/financeira específica no Mega ERP, acessado pelo Senior Cloud Orion.
- A automação será desenvolvida em Python e atuará pela interface.
- Login automático com credenciais do `.env`. Não contornar CAPTCHA ou MFA.
- O login do Mega/Orion é necessário para construir e validar. Não há exigência automática de usar um computador da Markinvest durante o desenvolvimento.
- Para operar em ambiente real, usar computador ou VM aprovados com desktop interativo.
- Não usar APIs do Mega/INMETA, acesso direto ao banco, n8n, BigQuery/Lakehouse ou banking neste MVP.
- Documentos serão interpretados localmente; PDF digital primeiro, OCR local quando necessário.
- Uma execução por sessão; estado local em SQLite e proteção de idempotência.
- Ambiguidade, divergência, duplicidade ou retorno incerto interrompem a execução.
- A automação deve reduzir interações no caminho normal e deixar a intervenção humana para autenticação, exceções e decisões que não puderem ser determinadas por regras aprovadas.

## Pendências que dependem do vídeo narrado

| Pendência | Por que muda a implementação | Como fechar |
|---|---|---|
| Qual é exatamente a rotina do Mega e onde começa? | Define telas, navegação e fronteira do MVP | Vídeo narrado e walkthrough do operador |
| Qual é o gatilho? | Define como o robô encontra trabalho sem acessar APIs | Demonstrar seleção manual, fila/tela ou outra fonte autorizada |
| Qual o critério de item elegível? | Evita tocar em registro errado | Regra escrita pelo responsável da rotina |
| Quais ações são feitas e em que ordem? | Determina o roteiro de RPA | Vídeo com explicação de cada ação e decisão |
| Quais campos são lidos, editados ou gerados? | Define extração, validações e mapeamento | Matriz campo de origem → campo no Mega |
| Que documentos entram e de onde vêm? | Define intake e tratamento de PDF | Mostrar fluxo real dos arquivos; não presumir e-mail ou pasta |
| Qual é o estado final que comprova sucesso? | Necessário para confirmar pós-condição | Identificador, status, mensagem ou tela a verificar |
| O que exige decisão humana? | Delimita automação e exceções | Listar situações e responsável por cada decisão |
| Quais mensagens indicam erro ou bloqueio? | Permite detectar e parar corretamente | Exemplos de cada mensagem no ambiente autorizado |

## Pendências da Markinvest

### Acesso e ambiente

- Perfil de Mega/Orion para desenvolvimento: somente leitura no primeiro gate, se possível; permissão de escrita apenas para testes autorizados.
- Navegador e sistema operacional homologados.
- Existe ambiente de homologação/teste separado da produção?
- Quais operações podem ser executadas com dado de teste?
- Restrições para gravação de tela, screenshots, logs e armazenamento local.

### Dados e documentos

- Amostras autorizadas, preferencialmente anonimizadas, de cada formato.
- Valores de referência para validar extração.
- Campos críticos e tolerância/confiança mínima por campo.
- Pasta ou local aprovado para entrada, temporários e banco SQLite.
- Política de retenção e descarte de documento, OCR, log e evidência.

### Regras de negócio e duplicidade

- Identificadores estáveis para formar chave idempotente.
- Como verificar no Mega se o registro já existe ou foi parcialmente processado.
- Qual registro ou status é considerado fonte de verdade após ação.
- O que fazer quando o mesmo item aparece em uma execução incompleta.
- Quais diferenças podem ser toleradas e quais bloqueiam o lançamento.
- Quem trata pendências e quem autoriza retomada.

### Operação

- Quem abre a sessão e inicia a execução.
- Quem recebe a notificação de bloqueio/erro.
- Horários permitidos e volume esperado.
- Máquina aprovada para operação real e forma de manter a sessão ativa.
- Canal de suporte e procedimento para mudança na interface.

## Decisões técnicas a fechar no Gate 1

- Playwright semântico se os controles necessários estiverem disponíveis e forem estáveis.
- PyAutoGUI/OpenCV se o conteúdo do Mega for exibido como RemoteApp visual sem DOM acessível.
- Se a interação visual for necessária: resolução, escala, posição de janela, timeout e checkpoints.
- Versão do Python e dependências compatíveis com a política do computador.
- Formato de configuração e localização protegida do SQLite.
- Estratégia de captura de evidência aprovada.

## Critérios para não seguir sem esclarecimento

- Não há forma confiável de reconhecer item elegível.
- Não há chave ou consulta visual suficiente para tratar duplicidade.
- A rotina exige uma decisão de negócio não documentada.
- A tela não oferece um estado verificável após gravar.
- Não há ambiente/dados autorizados para validar as ações de escrita.
- O OCR não consegue ler campo crítico com confiabilidade suficiente.

Se qualquer condição aparecer, a decisão é revisar o desenho, obter esclarecimento ou manter aquela etapa manual. Não se deve preencher lacunas com suposição do agente de código.
