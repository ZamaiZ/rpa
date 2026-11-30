# Design — Fundação do robô fiscal no Mega

**Data:** 2026-11-23  
**Base:** `PROMPT_EXECUCAO.md`, `README.md`, `spec.md`, `plan.md`, `GUIA_DE_USO.md` e `DECISOES_E_PENDENCIAS.md`.

## Intenção

Construir a parte local do MVP que independe do vídeo narrado e do acesso ao Mega: uma CLI diagnóstica e de simulação, processamento local de PDFs, validações genéricas, estados, persistência e controles contra execução duplicada. Isso deixa o motor inspecionável sem fingir que o Orion foi comprovado.

## Abordagens consideradas

1. **Fundação local modular (selecionada):** implementar CLI, configuração, domínio, SQLite, trava, pipeline local de PDF, interfaces e adaptador simulado. Manter a execução no Mega desabilitada até os gates de rotina e acesso. Segue o escopo explícito do prompt e permite validar estados sem acesso ao ERP.
2. **Esqueleto mínimo:** implementar apenas configuração, CLI e estados e adiar documentos e simulador. Reduz código inicial, mas não entrega os componentes independentes já pedidos e tende a deixar interfaces incertas.
3. **Automação real presumida:** criar telas, campos ou sequência do Mega sem vídeo e sem sessão autorizada. Rejeitada porque inventaria regras e poderia causar gravação incorreta.

## Objetivos e limites

- Comandos locais para `doctor`, `dry-run`, `supervised` e `status`, com entrada fictícia disponível para simulação.
- Um setup PowerShell idempotente para criar o ambiente virtual, instalar dependências fixadas, preparar configuração local sem sobrescrever uma existente e rodar o diagnóstico; um wrapper CLI mantém saída UTF-8 no PowerShell.
- Estados explícitos e persistidos, migrações SQLite versionadas, ledger de idempotência e trava de instância única.
- Extração local de texto nativo de PDF via PyMuPDF e interface independente para OCR local.
- Valores tipados e validações genéricas, com origem do campo preservada.
- Adaptador Mega abstrato e um simulador claramente identificado, com cenários de sucesso e falha.
- Logs estruturados com mascaramento e sem conteúdo documental integral, credenciais, cookies ou tokens.
- Não implementar ações de tela, fluxo de negócio, gatilho, identificador, campos ou regras fiscais que dependam de confirmação.
- Não integrar APIs, serviços externos, e-mail, bancos ou múltiplas sessões.
- Não criar nem executar testes automatizados neste trabalho, conforme a instrução local do projeto.

## Estrutura proposta

```text
src/mega_rpa/
  __main__.py                 entrada da CLI
  app/cli.py                  doctor, dry-run, supervised, status
  config.py                   configuração local validada e bloqueios de segurança
  domain/models.py            item, campo extraído, origem, resultado e erro tipados
  domain/states.py            estados e transições permitidas
  domain/validation.py        validações genéricas, sem regra da Markinvest presumida
  intake/base.py              interface de origem do item/documento
  documents/pdf.py            extração de PDF digital com PyMuPDF
  documents/ocr.py            contrato desacoplado para OCR local
  adapters/mega/base.py       contrato de observação/ação da interface
  adapters/mega/simulated.py  simulador, explicitamente não conectado ao Orion
  persistence/db.py           conexão e esquema SQLite
  persistence/migrations.py   migrações numeradas/versionadas
  persistence/ledger.py       execuções, idempotência e referência/hash de arquivo
  persistence/instance_lock.py trava de processo único
  observability/logging.py    logs estruturados e mascaramento
```

As documentações atuais `GUIA_DE_USO.md` e `DECISOES_E_PENDENCIAS.md` permanecem na raiz. O `README.md` será ajustado para apontar para os caminhos reais, sem mover ou apagar os arquivos existentes.

## Comportamento e decisões técnicas

- Usar `argparse`, `sqlite3` e `logging` da biblioteca padrão para manter simples a aplicação local; fixar PyMuPDF em `1.28.2` para extração de PDF.
- O Python local observado é 3.12.10. O setup aceita versões 3.11–3.14; a versão autorizada pela Markinvest ainda deve ser confirmada antes da operação.
- A configuração não conterá campos de senha ou sessão. Valores que dependam da Markinvest (origem de entrada, chaves, campos e regras) ficam ausentes por padrão e impedem o modo correspondente.
- `doctor` verifica configuração e dependências locais sem abrir ou alterar registros do Mega. `status` consulta apenas metadados locais em modo somente leitura e não aplica migrações. `dry-run` processa apenas a entrada local configurada e não escreve no Mega.
- `dry-run` registra o resultado como execução de modo próprio (`dry-run`), sem reservar a chave idempotente de negócio. `status` sempre mostra o modo para que uma simulação não pareça uma gravação real.
- `supervised` recusa iniciar enquanto roteiro, chave idempotente, ambiente não produtivo e evidências de confirmação não estiverem configurados e aprovados. Nenhum adaptador de produção será fornecido nesta etapa.
- O comando `simulate --scenario ...` usa apenas item fictício e o adaptador simulado. Cenários como sucesso, timeout, sessão expirada, retorno inesperado e resultado incerto percorrem os mesmos estados de domínio sem abrir navegador ou criar HTML. Registros simulados não reservam chave de negócio e `status` os identifica pelo modo.
- O SQLite usará `PRAGMA user_version` e migrações SQL pequenas. Armazenará status, datas, identificadores confirmados, hash SHA-256 do arquivo e quantidade de páginas, sem texto ou caminho absoluto do documento.
- A trava Windows usa um mutex nomeado por sessão e libera automaticamente com o encerramento do processo, independente da configuração ou banco escolhidos.
- PyMuPDF é usado para texto digital. OCR permanece atrás de uma interface sem adaptador executável; instalar Tesseract não habilita OCR nesta fase.
- A fundação considera uma camada de texto vazia como página que pode exigir OCR. Se houver algum texto mas a suficiência não puder ser determinada sem regras/campos aprovados, registra `sufficiency_unknown` e bloqueia; não inventa um limite de densidade.
- `setup.ps1` não muda a política global de execução do PowerShell, não instala Tesseract e não acessa o Orion. O uso local começa com `powershell -ExecutionPolicy Bypass -File .\setup.ps1`.
- Erro após uma ação de gravação fica `incerto`, registra identificador e última etapa confirmada, interrompe e pede conferência manual. A retomada nunca repete uma etapa cujo resultado não foi confirmado.
- Nesta etapa, `status` apresenta um item incerto e instrui a conferência manual; não haverá comando para limpar, repetir ou reconciliar esse estado. Uma forma de registrar reconciliação só será definida junto com o fluxo confirmado e os estados visíveis do Mega.

## Condições pendentes e gates

Não há vídeo narrado, acesso ao Orion, documentos autorizados, valores de referência, regra de gatilho, campos de destino, chave de duplicidade ou ambiente de homologação disponíveis neste checkout. Portanto, esta fundação não alcança os Gates 0 ou 1 e não habilita escrita no Mega. Esses dados ainda são necessários antes de implementar qualquer roteiro real.

O setup local usa Python 3.11–3.14 e PyMuPDF 1.28.2, mas isso não substitui a confirmação do ambiente operacional. OCR e seu adaptador ainda precisam ser implementados se as amostras aprovadas exigirem leitura de páginas escaneadas. A licença do PyMuPDF oferece AGPLv3 ou licença comercial da Artifex; a Markinvest deve confirmar a compatibilidade antes de distribuir a ferramenta. A política de retenção de evidências e documentos também segue pendente.

O `setup.ps1` e o wrapper `mega-rpa.ps1` são os pontos de entrada no Windows. O setup instala somente PyMuPDF; o wrapper prepara `PYTHONPATH` e UTF-8 apenas para o processo iniciado.

## Aprovação

Este desenho cobre somente a fundação independente do fluxo e mantém o Mega bloqueado. A implementação começa após aprovação deste documento. A aprovação não dispensa os Gates 0 e 1 para qualquer integração que possa alterar o Mega.
