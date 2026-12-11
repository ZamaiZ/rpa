# Robô de lançamento de AP no Mega

Automação em Python do lançamento de autorizações de pagamento a partir de medições no Mega ERP, acessado pelo Senior Cloud Orion.

O Mega chega por uma área remota (TSplus HTML5) desenhada num canvas. O robô usa Playwright para o navegador, OpenCV e OCR local para ler a tela (o OCR do Windows em pt-BR primeiro; o RapidOCR quando o primeiro não confirma o esperado), e mouse e teclado para operar.

## Estado atual

- Pronto: login no portal Orion, login no Mega XT, leitura da tela, clique, digitação e captura de downloads (`orion-probe`).
- Login completo comprovado no Orion real.
- `follow-up` baixa os anexos das medições liberadas e confere boleto, nota e valores; `analisar` repete a conferência sem o Mega.
- `lancar` lança uma, N ou todas as medições aptas e **grava no Mega**. Conferido somente contra prints; ainda não rodou no Orion (ver GUIA_DE_USO.md).

O desenho aprovado está em `docs/superpowers/specs/2026-12-08-robo-ap-mega-design.md`.

## Instalação rápida no Windows

Requisitos: Python 3.11, 3.12, 3.13 ou 3.14 instalado e disponível pelo comando `python`.

Na raiz do projeto, execute:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O setup cria `.venv`, instala `requirements.txt`, baixa o Chromium compatível para `.local/ms-playwright`, cria `config.local.json` e `.env` somente se ainda não existirem e roda `doctor`. A instalação inicial do navegador exige acesso à internet e algumas centenas de MB livres. A opção `-ExecutionPolicy Bypass` vale apenas para esse processo do PowerShell; o script não altera a política da máquina.

Se o setup falhar ao instalar dependências ou o Chromium, confira o acesso ao índice PyPI e ao download do Playwright e execute o mesmo comando novamente. Ele preserva a configuração local já criada.

## Linux / VPS (Docker)

Esta branch também roda num contêiner Linux, com painel, CAPTCHA pelo navegador (noVNC) e login opcional. Passo a passo em `GUIA_VPS.md`. O Windows continua como acima.

```bash
cp .env.example .env && docker compose up -d --build
```

## Configuração local

O setup copia `config.example.json` para `config.local.json`. Esse arquivo é local e começa com escrita desabilitada. As senhas ficam só no `.env`. Para a amostra fictícia, não é necessário editar a configuração. Não instale Tesseract para esta versão: `doctor` informa `ocr.available: false` até existir um adaptador OCR integrado.

PyMuPDF está fixado em `1.28.2` e Playwright em `1.65.2`. Antes de distribuir a ferramenta, a Markinvest deve confirmar se a opção de licença AGPLv3 ou comercial da Artifex é compatível com o uso pretendido.

## Comandos

```powershell
.\mega-rpa.ps1 doctor
.\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
.\mega-rpa.ps1 simulate --scenario success
.\mega-rpa.ps1 simulate --scenario uncertain
.\mega-rpa.ps1 status
.\mega-rpa.ps1 orion-probe
.\mega-rpa.ps1 follow-up --limite 1
```

Se a política do PowerShell bloquear um comando, execute o mesmo arquivo com `powershell -ExecutionPolicy Bypass -File`; isso vale só para o processo iniciado.

`dry-run` lê somente o arquivo JSON local e seus documentos relativos. O exemplo inclui um PDF inteiramente fictício; o relatório mostra metadados e não imprime o texto extraído. O hash SHA-256 e a contagem de páginas podem ser guardados no ledger. Não abre o Orion nem envia ações ao Mega. PDFs escaneados e páginas de texto sem suficiência definida ficam pendentes.

`simulate` aceita `success`, `timeout`, `session-expired`, `unexpected-response` e `uncertain`; todos os resultados ficam identificados como `simulated` e não reservam a chave idempotente real.

`orion-probe` está descrito em `GUIA_DE_USO.md`.

`supervised` existe como bloqueio de segurança, mas retorna sem executar qualquer ação enquanto a rotina, a chave idempotente, o ambiente não produtivo e o adaptador real não forem aprovados e implementados.

## Dados e segurança

- Os dois logins são automáticos com credenciais do `.env`. CAPTCHA é sempre resolvido por uma pessoa.
- Não há integração por API, e-mail, banco externo, serviços de OCR em nuvem ou LLM.
- O SQLite guarda metadados operacionais e hashes; não guarda o texto integral do PDF.
- A trava local impede duas instâncias simultâneas no mesmo desktop.
- `status` abre o ledger SQLite somente para leitura; migrações ocorrem em comandos que gravam localmente.
- A ferramenta não repete uma ação simulada de resultado incerto.
- O simulador não abre navegador. As capturas do `orion-probe` contêm dados reais e ficam em `.local`.
- Eventos operacionais são JSON no console; o sistema não grava arquivos de log nesta etapa, enquanto a política de retenção aguarda confirmação.
- Os testes automatizados ficam em `tests/` e rodam com `.venv\Scripts\python.exe -m pytest` (definindo `PYTHONPATH=src`). Eles usam telas e navegador simulados; nada é testado contra o Mega real.
- O painel pode manter uma sessão do robô aberta (login uma vez) e controlar a execução: ver a seção 8 do `GUIA_DE_USO.md`.

## Arquivos de referência

- `spec.md` — requisitos, limites, segurança e aceite.
- `plan.md` — fases e gates da implementação.
- `PROMPT_EXECUCAO.md` — escopo inicial do agente de código.
- `GUIA_DE_USO.md` — passos do operador para setup e operação local.
- `DECISOES_E_PENDENCIAS.md` — decisões implementadas e pendências para a Markinvest.
- `docs/superpowers/specs/2026-11-23-fundacao-robo-mega-design.md` — desenho aprovado da fundação.
- `docs/superpowers/plans/2026-11-23-fundacao-robo-mega.md` — plano de execução desta etapa.
