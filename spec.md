# Especificação — Robô de automação fiscal no Mega

**Status:** especificação inicial para orientar o MVP.  
**Versão:** 1.0 — 23/11/2026.

## 1. Objetivo

Construir uma automação em Python que execute uma rotina fiscal/financeira no Mega ERP, acessado pelo Senior Cloud Orion em navegador, e interprete os documentos que fazem parte dessa rotina. O robô deve reproduzir as ações observadas na interface, verificar o resultado de cada etapa e impedir duplicidades ou gravações quando o estado do sistema estiver incerto.

O processo exato do Mega ainda depende do vídeo narrado por quem executa a rotina e do acesso de desenvolvimento. Esta especificação define a arquitetura e os controles; não inventa a sequência de telas, campos, botões ou regras de negócio que ainda não foram demonstrados.

## 2. Resultado esperado do MVP

- Abrir e validar a sessão do Mega/Orion com login automático a partir de credenciais locais.
- Identificar ou receber o item de trabalho conforme o gatilho que será confirmado no vídeo.
- Ler os documentos necessários à rotina, extrair texto nativo de PDF e aplicar OCR a páginas digitalizadas quando necessário.
- Organizar e validar os campos identificados com regras explícitas e rastreáveis.
- Executar na interface do Mega apenas as ações demonstradas e aprovadas para o MVP.
- Conferir o estado final visível no Mega e registrar o resultado localmente.
- Interromper o processamento diante de duplicidade, divergência, baixa confiança, sessão expirada ou mudança inesperada na interface.

No fluxo normal, o robô deve concluir as ações previstas sem aprovação humana item a item. O login é automático; CAPTCHA, se aparecer, é resolvido por uma pessoa. Exceções e estados ambíguos exigem intervenção operacional.

## 3. Escopo

### Incluído

- Uma rotina específica do Mega, a ser delimitada pelo vídeo narrado.
- Interface web do Mega via Senior Cloud Orion.
- Automação pela interface visível; escolha entre controles DOM/acessibilidade e automação visual após prova técnica.
- Interpretação local de PDFs fornecidos ou acessíveis no caminho confirmado.
- Extração de texto de PDFs digitais e OCR para documentos escaneados, se os exemplos confirmarem essa necessidade.
- Regras determinísticas para campos, consistência, valores e estados, documentadas após a descoberta.
- Persistência local de execuções e chave de idempotência.
- Logs operacionais, evidências técnicas com retenção definida e relatório de resultado.
- Modos de diagnóstico, simulação e execução supervisionada.
- Testes unitários, testes com interface simulada e aceite em ambiente autorizado.

### Fora do MVP

- Contorno de CAPTCHA ou MFA. (Desde 08/12/2026 o login é automático, com senhas somente no `.env` local.)
- APIs do Mega ou do INMETA, endpoints internos, acesso direto ao banco de dados ou engenharia reversa.
- INMETA, BigQuery/Lakehouse, n8n, webhooks e integração com outros sistemas.
- Notas fiscais de materiais e serviços como processo completo, salvo a rotina específica que o vídeo vier a delimitar.
- Internet banking, execução de pagamentos, Open Finance ou conciliação bancária.
- Leitura de caixa de e-mail ou recebimento automático de documentos por e-mail.
- Decisões de negócio tomadas por modelo generativo, ou envio de documentos para serviços externos de IA.
- Execução paralela de sessões ou robôs.
- Operação em produção sem aceite, configuração e ambiente autorizados pela Markinvest.

## 4. Premissas e dependências

1. A Markinvest fornecerá login do Mega/Orion com permissões adequadas para desenvolvimento e validação. Não é necessário, por princípio, um computador da empresa para desenvolver; o ambiente usado precisa ser autorizado pela empresa.
2. Para operação real, a automação deve rodar em um computador Windows aprovado, com sessão gráfica interativa, navegador configurado e estabilidade de rede. Uma VM sem desktop interativo ou sessão bloqueada pode impedir a automação visual.
3. A pessoa que executa a rotina fornecerá vídeo narrado, incluindo contexto, decisões, exceções e resultado esperado. Gravações sem dados sensíveis são preferíveis.
4. Serão fornecidos documentos de exemplo autorizados, com dados anonimizados sempre que possível, e valores esperados para comparar a extração.
5. A Markinvest definirá quais operações podem ser gravadas em ambiente de teste e quais exigem execução supervisionada.
6. Não se presume que o conteúdo de uma tabela ou tela do Orion esteja acessível ao DOM. A viabilidade será verificada na prova técnica.
7. O prazo estimado de 16 a 18 dias úteis começa depois da entrega dos acessos, vídeo, amostras e retorno às decisões necessárias.

## 5. Arquitetura proposta

### 5.1 Orquestrador local

Componente Python que controla o ciclo de uma execução: valida configuração e sessão, inicia o item, chama leitura documental, aplica regras, aciona o adaptador de interface, confirma o resultado e grava o estado.

### 5.2 Adaptador de interface do Mega

Uma única interface de automação abstrai as interações com o Mega:

- **Caminho preferencial:** Playwright com seletores semânticos e verificações de estado, se a tela disponibilizar DOM acessível de forma suportada.
- **Alternativa:** automação visual com PyAutoGUI e OpenCV, se o Orion renderizar a aplicação como área remota/canvas ou se os controles não forem expostos ao navegador.
- A escolha deve sair de uma prova de viabilidade, não de preferência antecipada.
- Decisão de 2026-12-09: a tela do Mega é imutável, então coordenadas calibradas (`.local/coords.local.json`, por tamanho de área remota) são o caminho principal; template/OCR é fallback e calibração (a posição achada por visão é gravada para a próxima vez). Se a área remota tiver tamanho diferente do calibrado, o robô para e pede recalibração. Cada ação (alvo, origem, destino, distância, tempo, fonte) vai para `acoes.jsonl` e aparece na tela como overlay. Passos que gravam dados mantêm as guardas existentes.
- Confirmar cada ação relevante pela leitura do estado posterior. Um clique enviado não é prova de que a ação foi concluída.

### 5.3 Leitura documental

- PyMuPDF para extrair texto nativo e metadados de PDFs.
- Tesseract com idioma português para OCR local em páginas escaneadas quando a extração de texto não for suficiente.
- Normalização separada da extração: datas, CNPJ, valores e identificadores devem manter valor original e valor normalizado.
- Cada campo extraído deve carregar origem (arquivo/página/trecho ou região), método (texto/OCR), confiança quando disponível e resultado da validação.
- OCR não é confirmação de autenticidade ou validade jurídica. O robô apenas compara conteúdo com critérios fornecidos pela empresa.

### 5.4 Estado, idempotência e retomada

SQLite local registra execuções, etapas, tentativas, chave de negócio, estado final e referências técnicas aos arquivos. Por padrão, não armazena conteúdo integral de documento, senha ou dados pessoais desnecessários.

Estados mínimos:

| Estado | Significado |
|---|---|
| recebido | Item identificado, ainda não analisado |
| em_analise | Extração e validações em andamento |
| pronto | Validações passaram; pode iniciar a interação autorizada |
| executando | A automação iniciou ações no Mega |
| concluido | Estado final conferido na interface |
| pendente | Falta documento, dado ou condição necessária |
| divergente | Dados ou regras não conferem |
| bloqueado | Sessão, interface ou permissão não permite continuar |
| incerto | Não foi possível confirmar se uma ação foi aplicada |

Uma chave idempotente deve combinar os identificadores estáveis que forem confirmados para a rotina. Antes de gravar, o robô consulta seu histórico local e verifica a situação atual exibida pelo Mega. Se não houver identificador confiável ou a consulta visual não for suficiente para descartar duplicidade, a execução para.

**Limite importante:** o ledger local evita repetição pelo próprio robô, mas não bloqueia sozinho lançamentos manuais de outras pessoas. A prevenção completa depende de um identificador e de uma verificação de estado visível no Mega.

### 5.5 Evidências e logs

- Registrar início/fim, etapa, identificador de execução, duração, resultado e erro técnico.
- Não registrar senha, token, conteúdo integral de documento ou dados pessoais além do necessário.
- Capturas de tela apenas em falha ou checkpoint definido, com acesso e retenção aprovados pela Markinvest.
- Relatórios devem permitir relacionar resultado, item de negócio e execução sem copiar dados sensíveis desnecessariamente.

## 6. Fluxo operacional conceitual

1. O robô faz o login no Orion e no Mega. Se houver CAPTCHA, o operador resolve.
2. O robô verifica se a tela e a sessão esperadas estão disponíveis.
3. O gatilho seleciona o item conforme regra a confirmar: seleção manual, fila/tela do Mega ou pasta autorizada.
4. A automação identifica os documentos disponíveis e extrai os campos definidos.
5. Validações determinísticas verificam obrigatoriedade, formato, consistência cruzada, limites e correspondência com o registro visível.
6. O ledger e a tela do Mega são consultados para impedir processamento repetido.
7. Em simulação, o robô apresenta as ações e valores que faria, sem gravar.
8. Em execução supervisionada, realiza somente as ações do roteiro aprovado, na ordem registrada.
9. Confere o resultado visível no Mega e os dados essenciais da operação.
10. Registra concluído somente após confirmação. Caso contrário, marca incerto/bloqueado e não repete ações potencialmente financeiras.

## 7. Requisitos funcionais

- **RF-01:** iniciar em modo explícito (diagnóstico, simulação ou execução supervisionada).
- **RF-02:** autenticar com credenciais locais, enviando cada senha uma vez; detectar sessão expirada.
- **RF-03:** suportar a fonte de item/documento que for confirmada na descoberta.
- **RF-04:** extrair texto de PDF e acionar OCR local quando apropriado.
- **RF-05:** produzir campos tipados e normalizados com rastreabilidade até a fonte.
- **RF-06:** aplicar validações determinísticas configuráveis, sem inferir regra de negócio.
- **RF-07:** bloquear envio ou gravação se houver campo obrigatório ausente, divergência ou confiança abaixo do limite aprovado.
- **RF-08:** verificar a existência de processamento anterior antes da ação de gravação.
- **RF-09:** executar as ações do Mega pelo adaptador escolhido e confirmar o resultado posterior.
- **RF-10:** nunca repetir automaticamente uma ação de resultado incerto.
- **RF-11:** registrar status, eventos, erros e referência às evidências autorizadas.
- **RF-12:** permitir retomada segura a partir de estados conhecidos, sem repetir etapas concluídas.
- **RF-13:** apresentar resumo da execução e motivo de interrupção em linguagem operacional clara.

## 8. Requisitos não funcionais

- Falhar fechado: na dúvida, não gravar.
- Uma sessão e um worker por vez.
- Segredos somente fora do repositório, por gerenciador aprovado ou configuração local ignorada pelo Git.
- Não persistir senha do Mega fora do `.env` local.
- OCR e processamento documental locais por padrão.
- Código modular, tipado onde agrega segurança, com dependências fixadas e logs estruturados.
- Recuperação explícita após queda, travamento de tela ou encerramento do processo.
- Parâmetros de confiança e tolerâncias configurados por campo após validação com amostras; sem limites inventados.
- Evidências e dados sujeitos a política de acesso, retenção e descarte definida pela empresa.

## 9. Segurança e privacidade

- Armazenar credenciais somente no `.env` local, ignorado pelo Git, e nunca registrá-las em log.
- Não contornar controles de acesso, CAPTCHA, MFA, políticas de sessão ou proteção do Orion.
- Usar apenas conta e ambiente formalmente autorizados.
- Restringir a pasta de trabalho e a base SQLite ao usuário operador.
- Minimizar cópias de documentos; manter arquivos em local aprovado.
- Definir prazo de retenção de logs, PDFs temporários e capturas antes do piloto.
- Não enviar documentos a LLM, OCR em nuvem ou terceiros sem aprovação explícita e avaliação de privacidade.
- Remover dados de amostra do ambiente de desenvolvimento após o período acordado.

## 10. Critérios de aceite do MVP

O MVP será aceito quando:

1. O roteiro exato do vídeo estiver registrado e aprovado pelo responsável da rotina.
2. A prova técnica identificar o modo de interação suportado (DOM/acessibilidade ou visual) e suas limitações.
3. Documentos de teste acordados forem lidos, com campos e validações comparados ao valor esperado.
4. O modo de simulação produzir um resumo correto sem gravar no Mega.
5. A execução supervisionada completar os casos aprovados e confirmar o estado final.
6. Reexecução do mesmo item não criar duplicidade nos cenários verificados.
7. Divergência, falta de campo, sessão expirada, tela inesperada e resultado incerto interromperem o fluxo com estado e motivo registrados.
8. Logs não expuserem credenciais nem conteúdo documental desnecessário.
9. A Markinvest validar o resultado em ambiente autorizado e aceitar o guia operacional e as limitações conhecidas.

## 11. Decisões ainda necessárias

Ver a lista detalhada em DECISOES_E_PENDENCIAS.md. As decisões críticas são: rotina e gatilho exatos, origem de documentos, campos, chave de duplicidade, pós-condições de cada ação, interface técnica disponível, ambiente de teste e regra de aceite.

## 12. Referências técnicas

- Playwright Python — locators: https://playwright.dev/python/docs/locators
- Playwright — actionability e auto-waiting: https://playwright.dev/python/docs/actionability
- PyAutoGUI: https://pyautogui.readthedocs.io/en/latest/
- PyAutoGUI — screenshots: https://pyautogui.readthedocs.io/en/latest/screenshot.html
- PyMuPDF — extração de texto: https://pymupdf.readthedocs.io/en/latest/recipes-text.html
- PyMuPDF — OCR: https://pymupdf.readthedocs.io/en/latest/ocr/index.html
- Tesseract OCR: https://github.com/tesseract-ocr/tessdoc
- Python sqlite3: https://docs.python.org/3/library/sqlite3.html
