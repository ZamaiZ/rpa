# Instalação e uso

## 1. Instalar

Requisitos: Windows, Python 3.11–3.14 disponível como `python` e acesso ao índice de pacotes na primeira instalação.

Abra o PowerShell na pasta do projeto e rode:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O setup cria `.venv`, instala `requirements.txt`, copia `config.example.json` para `config.local.json` sem sobrescrever um arquivo existente, cria `.local` e executa `doctor`. Não precisa instalar Tesseract nesta versão. O script restaura as variáveis e a codificação do PowerShell ao terminar e não muda a política global.

## 2. Confirmar

O setup termina com `ok: true` quando encontra Python suportado e PyMuPDF. Para repetir o diagnóstico:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 doctor
```

`ocr.available` permanece `false`: o adaptador OCR ainda não foi implementado. PDFs escaneados ficam pendentes. Páginas com texto nativo também ficam pendentes até Gate 0 definir os campos que comprovam suficiência.

## 3. Usar somente dados fictícios

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 simulate --scenario success
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 status
```

O primeiro comando lê somente a amostra fictícia e nunca abre o Mega. `simulate` aceita `success`, `timeout`, `session-expired`, `unexpected-response` e `uncertain`; nenhum cenário acessa o Orion. `status` consulta o SQLite em modo somente leitura. Uma execução real incerta exige conferência manual e não pode ser repetida; um cenário incerto fica identificado como simulado.

## 4. Configuração

Para o uso fictício, não é necessário editar `config.local.json`. Mantenha as opções de escrita desabilitadas. A ferramenta rejeita chaves que pareçam conter senhas, tokens, cookies ou credenciais.

Não habilite `supervised` nem altere os gates. A execução real depende do vídeo e roteiro aprovados (Gate 0), da prova técnica autorizada no Orion sem gravação (Gate 1), da definição da chave idempotente e do adaptador real do Mega. Esses itens não estão implementados nesta fundação.

## Se algo falhar

- `Python was not found`: instale Python 3.11–3.14, marque a opção de adicionar Python ao `PATH` e abra um novo PowerShell.
- Falha ao instalar dependências: confirme acesso ao índice de pacotes e rode novamente o comando de instalação.
- `doctor` com `ok: false`: corrija a dependência indicada antes de usar os comandos.
- `dry-run` pendente: leia `reasons`; OCR e suficiência de documentos não são inferidos nesta fase.
