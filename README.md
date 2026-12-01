# Robô de automação fiscal no Mega

Fundação local em Python para preparar e simular uma rotina futura do Mega ERP pela interface Senior Cloud Orion.

## Estado atual

Já existe a base local para diagnóstico, dry-run, simulação, status em SQLite, leitura de texto nativo de PDFs e uma demonstração de navegação web com Playwright. O adaptador OCR ainda não foi implementado; instalar Tesseract não habilita PDFs escaneados.

O fluxo real do Mega não foi automatizado. O modo supervisionado permanece bloqueado porque ainda faltam o vídeo narrado, o roteiro aprovado e a prova técnica do Orion. Esta ferramenta não deve ser apresentada como 100% pronta para lançamento real até Gate 0 e Gate 1 serem concluídos.

## Instalação rápida no Windows

Requisitos: Python 3.11, 3.12, 3.13 ou 3.14 instalado e disponível pelo comando `python`.

Na raiz do projeto, execute:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O setup cria `.venv`, instala `requirements.txt`, baixa o Chromium compatível para `.local/ms-playwright`, cria `config.local.json` somente se ainda não existir e roda `doctor`. A instalação inicial do navegador exige acesso à internet e algumas centenas de MB livres. A opção `-ExecutionPolicy Bypass` vale apenas para esse processo do PowerShell; o script não altera a política da máquina.

Se o setup falhar ao instalar dependências ou o Chromium, confira o acesso ao índice PyPI e ao download do Playwright e execute o mesmo comando novamente. Ele preserva a configuração local já criada.

## Configuração local

O setup copia `config.example.json` para `config.local.json`. Esse arquivo é local e começa com escrita desabilitada. Para a amostra fictícia, não é necessário editar a configuração. Não instale Tesseract para esta versão: `doctor` informa `ocr.available: false` até existir um adaptador OCR integrado.

PyMuPDF está fixado em `1.28.2` e Playwright em `1.65.2`. Antes de distribuir a ferramenta, a Markinvest deve confirmar se a opção de licença AGPLv3 ou comercial da Artifex é compatível com o uso pretendido.

## Comandos

```powershell
.\mega-rpa.ps1 doctor
.\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
.\mega-rpa.ps1 simulate --scenario success
.\mega-rpa.ps1 simulate --scenario uncertain
.\mega-rpa.ps1 status
.\mega-rpa.ps1 demo-supabase
.\mega-rpa.ps1 clear-supabase-session
```

Se a política do PowerShell bloquear um comando, execute o mesmo arquivo com `powershell -ExecutionPolicy Bypass -File`; isso vale só para o processo iniciado.

`dry-run` lê somente o arquivo JSON local e seus documentos relativos. O exemplo inclui um PDF inteiramente fictício; o relatório mostra metadados e não imprime o texto extraído. O hash SHA-256 e a contagem de páginas podem ser guardados no ledger. Não abre o Orion nem envia ações ao Mega. PDFs escaneados e páginas de texto sem suficiência definida ficam pendentes.

`simulate` aceita `success`, `timeout`, `session-expired`, `unexpected-response` e `uncertain`; todos os resultados ficam identificados como `simulated` e não reservam a chave idempotente real.

`demo-supabase` abre um Chromium separado com perfil persistente em `%LOCALAPPDATA%\Markinvest\SupabaseBrowserProfile`. No primeiro uso, o operador faz login manual pelo GitHub e aprova o MFA no aplicativo móvel; a demo aguarda automaticamente o retorno ao projeto, por até cinco minutos, procurando primeiro na aba original e depois nas demais abas do mesmo Chromium. Nas execuções seguintes, reutiliza a sessão enquanto ela for válida. Se aparecer, fecha o aviso inicial do SQL Editor e interage com o editor Monaco pela interface visível. Executa apenas `SELECT id, path, poster_path, name FROM public.catalog_media LIMIT 20`. Os resultados ficam visíveis no navegador; não são copiados para logs ou arquivos. O perfil contém dados sensíveis de autenticação e não deve ser copiado ou compartilhado. `clear-supabase-session` remove somente esse perfil após confirmação e não revoga sessões no servidor. Este comando é uma demonstração de automação web, não uma integração do Mega.

`supervised` existe como bloqueio de segurança, mas retorna sem executar qualquer ação enquanto a rotina, a chave idempotente, o ambiente não produtivo e o adaptador real não forem aprovados e implementados.

## Dados e segurança

- O login, CAPTCHA e MFA continuam manuais.
- Não há integração por API, e-mail, banco externo, serviços de OCR em nuvem ou LLM.
- O SQLite guarda metadados operacionais e hashes; não guarda o texto integral do PDF.
- A trava local impede duas instâncias simultâneas no mesmo desktop.
- `status` abre o ledger SQLite somente para leitura; migrações ocorrem em comandos que gravam localmente.
- A ferramenta não repete uma ação simulada de resultado incerto.
- O simulador não abre navegador nem cria uma página que imite o Orion.
- Eventos operacionais são JSON no console; o sistema não grava arquivos de log nesta etapa, enquanto a política de retenção aguarda confirmação.
- Não foram criados nem executados testes automatizados nesta etapa, conforme a instrução local do projeto.

## Arquivos de referência

- `spec.md` — requisitos, limites, segurança e aceite.
- `plan.md` — fases e gates da implementação.
- `PROMPT_EXECUCAO.md` — escopo inicial do agente de código.
- `GUIA_DE_USO.md` — passos do operador para setup e operação local.
- `DECISOES_E_PENDENCIAS.md` — decisões implementadas e pendências para a Markinvest.
- `docs/superpowers/specs/2026-11-23-fundacao-robo-mega-design.md` — desenho aprovado da fundação.
- `docs/superpowers/plans/2026-11-23-fundacao-robo-mega.md` — plano de execução desta etapa.
