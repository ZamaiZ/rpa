# Instalação e uso

## 1. Instalar

Requisitos: Windows, Python 3.11–3.14 disponível como `python` e acesso ao índice de pacotes na primeira instalação.

Abra o PowerShell na pasta do projeto e rode:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O setup cria `.venv`, instala `requirements.txt`, baixa o Chromium compatível para `.local/ms-playwright`, copia `config.example.json` para `config.local.json` sem sobrescrever um arquivo existente, cria `.local` e executa `doctor`. A primeira instalação do Chromium precisa de internet e algumas centenas de MB livres. Não precisa instalar Tesseract nesta versão. O script restaura as variáveis e a codificação do PowerShell ao terminar e não muda a política global.

## 2. Confirmar

O setup termina com `ok: true` quando encontra Python suportado, PyMuPDF, Playwright e Chromium. Para repetir o diagnóstico:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 doctor
```

`ocr.available` permanece `false`: o adaptador OCR ainda não foi implementado. PDFs escaneados ficam pendentes. Páginas com texto nativo também ficam pendentes até Gate 0 definir os campos que comprovam suficiência.

## 3. Demonstração web no Supabase

Execute:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 demo-supabase
```

O Chromium usa um perfil dedicado em `%LOCALAPPDATA%\Markinvest\SupabaseBrowserProfile`, fora do workspace. No primeiro uso, conclua o login pelo GitHub e aprove o MFA no aplicativo móvel. A demo aguarda automaticamente até cinco minutos o retorno ao painel, primeiro na aba original e depois nas outras abas do mesmo Chromium; não pressione Enter durante o login. A sessão fica no perfil para as próximas execuções. Se estiver válida, a demo pula o login; se expirar ou for revogada, pedirá autenticação novamente. A ferramenta navega até SQL Editor; se aparecer o aviso “Snippets no longer save automatically”, confirma “Understood” automaticamente. Depois preenche e envia somente:

```sql
SELECT id, path, poster_path, name
FROM public.catalog_media
LIMIT 20;
```

O projeto está marcado como produção; o comando tem a consulta fixa acima e não executa escrita. Os resultados ficam no navegador e não são gravados em arquivo, log ou SQLite. Ao fechar a janela, o perfil de autenticação continua salvo localmente. Trate essa pasta como dado sensível e não a copie nem compartilhe. Para apagá-la e exigir novo login, execute:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 clear-supabase-session
```

O comando pede confirmação e remove somente o perfil da demo. Isso apaga o estado local, mas não revoga uma sessão no servidor Supabase/GitHub. Pressione Enter no PowerShell após conferir a grade para encerrar a sessão.

## 4. Usar os fluxos locais

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 simulate --scenario success
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 status
```

O primeiro comando lê somente a amostra fictícia e nunca abre o Mega. `simulate` aceita `success`, `timeout`, `session-expired`, `unexpected-response` e `uncertain`; nenhum cenário acessa o Orion. `status` consulta o SQLite em modo somente leitura. Uma execução real incerta exige conferência manual e não pode ser repetida; um cenário incerto fica identificado como simulado.

## 5. Configuração

Para o uso fictício, não é necessário editar `config.local.json`. Mantenha as opções de escrita desabilitadas. A ferramenta rejeita chaves que pareçam conter senhas, tokens, cookies ou credenciais.

Não habilite `supervised` nem altere os gates. A execução real depende do vídeo e roteiro aprovados (Gate 0), da prova técnica autorizada no Orion sem gravação (Gate 1), da definição da chave idempotente e do adaptador real do Mega. Esses itens não estão implementados nesta fundação.

A demonstração do Supabase valida o ciclo de navegador gerenciado, autenticação manual com perfil persistente, navegação e espera de resultado. Ela não automatiza o Senior Orion nem substitui a prova técnica do Gate 1.

## Se algo falhar

- `Python was not found`: instale Python 3.11–3.14, marque a opção de adicionar Python ao `PATH` e abra um novo PowerShell.
- Falha ao instalar dependências: confirme acesso ao índice de pacotes e rode novamente o comando de instalação.
- `doctor` com `ok: false`: corrija a dependência indicada antes de usar os comandos. Para baixar Chromium, o setup precisa alcançar o CDN do Playwright.
- `dry-run` pendente: leia `reasons`; OCR e suficiência de documentos não são inferidos nesta fase.
- Editor SQL não reconhecido: a demonstração para sem repetir a consulta e mantém a janela aberta para inspeção; reporte o detalhe exibido no PowerShell.
