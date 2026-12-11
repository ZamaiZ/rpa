# Instalação e uso

## 1. Instalar

Requisitos: Windows, Python 3.11 a 3.14 disponível como `python` e acesso à internet na primeira instalação.

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
```

O setup cria `.venv`, instala `requirements.txt`, baixa o Chromium para `.local/ms-playwright`, cria `config.local.json` e `.env` sem sobrescrever arquivos existentes e roda `doctor`.

## 2. Preencher as credenciais

Abra o arquivo `.env` e preencha:

| Variável | Login |
|---|---|
| `MEGA_PORTAL_USER`, `MEGA_PORTAL_PASSWORD` | Portal Orion (primeira tela) |
| `MEGA_APP_USER`, `MEGA_APP_PASSWORD` | Mega XT (dentro da área remota) |

O `.env` é ignorado pelo Git. Não coloque senhas em `config.local.json`.

## 3. Conferir

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 doctor
```

`orion.missing_credentials` deve estar vazio.

## 4. Prova técnica no Orion (`orion-probe`)

Antes de rodar, salve e feche o que estiver aberto no Mega: o login do robô pode derrubar sua sessão.

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 orion-probe
```

O robô abre um Chromium próprio e segue esta ordem:

1. Preenche o login do portal Orion.
2. **Você resolve o CAPTCHA** na janela do navegador. O terminal avisa e espera até 5 minutos.
3. No painel Remote App, clica uma vez em **MegaERP**.
4. Preenche o login do Mega XT.
5. Em `Bem-vindo`, captura a tela e passa a aceitar comandos.

Cada senha é enviada uma única vez por execução. A janela abre maximizada; não redimensione durante a execução.

Se o endereço do portal for outro, altere `orion.url` em `config.local.json`. Para configurações criadas antes desta versão, copie a seção `orion` de `config.example.json`.

### Roteiro da prova

Somente navegação e leitura. Não confirme nem grave nada no Mega.

| Passo | Comando | O que conferir |
|---|---|---|
| Ver a tela | `ver` | Textos lidos batem com a tela |
| Favoritos | `icone favoritos` | O menu de favoritos abre |
| Abrir módulo | `clicar <nome do favorito>` | Follow Up de Medições abre |
| Acentos | clique num campo de busca e use `digitar ação ÁÉ` | O texto aparece correto. Apague depois |
| Área de transferência | selecione um texto no Mega, `tecla Control+C`, `area` | O texto aparece no terminal |
| Download | abra Anexos, Exportar, salve em `\\tsclient\WebFile` | O arquivo chega em `Downloads\Markinvest-Mega` |
| Exportar tabela | Outros, Exportação, salve em `\\tsclient\WebFile` | Anote o formato gerado |
| Envio | `enviar C:\caminho\teste.txt` | O arquivo aparece em `\\tsclient\WebFile` |

As ações que o comando não cobre podem ser feitas com o mouse na janela do robô. Depois, rode `ver` para registrar a tela.

As capturas ficam em `.local\orion-probe\`. Elas contêm dados reais da empresa: não compartilhe fora do projeto e apague quando não precisar mais.

## 5. Baixar e conferir os anexos (`follow-up`)

Somente leitura: o robô filtra as medições liberadas, pula as que já têm nota, exporta **todos** os anexos e confere o conteúdo. Nunca clica em Confirmar, Inserir ou Excluir.

Primeira vez, com uma medição só:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 follow-up --limite 1
```

Sem `--limite`, processa o período inteiro. O período padrão é de segunda a domingo da semana que vem. Para outro:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 follow-up --inicio 15/12/2026 --fim 22/12/2026
```

Não use o mouse nem o teclado na janela do robô durante a execução.

Os arquivos ficam em `Downloads\Markinvest-Mega\<período>\contrato_X_medicao_Y\`, com o `resumo.csv` na pasta do período:

| Situação | Significado |
|---|---|
| `baixado` | Todos os anexos exportados |
| `ja_tem_nota` | A medição já tem nota; nada foi baixado |
| `sem_anexo` | A medição não tem anexos |
| `erro` | O robô parou nesta medição |

### Conferência (`conferencia.csv`)

Depois de baixar, o robô lê todos os arquivos, na sua máquina, e grava `conferencia.csv` na pasta do período:

| Resultado | Significado |
|---|---|
| `apto_boleto` | Segue o padrão pagando o boleto |
| `apto_deposito` | Segue o padrão sem boleto, com a conta bancária da nota |
| `..._conferir_retencao` | Um dos dois acima, mas a nota tem retenção para conferir |
| `excecao_boleto` | Há boleto, guia ou conta, e algo impede o fluxo padrão |
| `excecao` | Outro motivo: dúvida, Pix, comprovante, arquivo que não abre, valor ou prestador diferente, NF não reconhecida, sem conta bancária |

A medição segue pelo boleto quando há NF reconhecida e exatamente um boleto bancário, com linha digitável legível e vencimento, e os valores do boleto, da nota e da medição são iguais ao centavo. A mesma linha repetida em páginas ou arquivos conta uma vez. A conta bancária na nota não é exigida.

Continuam exceção: dois boletos diferentes, valor diferente (inclusive boleto pelo líquido), conta de água, luz ou guia, comprovante de pagamento, Pix (inclusive o QR Code impresso no próprio boleto), linha ilegível, e menção a boleto ou código de barras em um arquivo onde a linha não foi lida.

Com boleto, o `vencimento` sai da linha digitável, ajustado para o próximo dia útil; sem boleto, sai da data de pagamento da medição. O CSV traz ainda `linha_digitavel`, `vencimento_original` (o do boleto, sem ajuste), `arquivo_nf` e `arquivo_boleto`.

A coluna `motivos` diz o arquivo e a página. Quando há sinal em uma página, a imagem marcada fica em `evidencias\` na pasta da medição.

Para conferir de novo sem abrir o Mega:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 analisar
```

Limites: o leitor de NF só entende o DANFSe nacional e a NFS-e da Prefeitura de São Paulo, com texto no PDF. A busca de boleto não é infalível; confira à mão as primeiras rodadas. Em página escaneada deitada ou de cabeça para baixo, a linha pode não ser lida, e a medição vira exceção. O vencimento considera fins de semana, feriados nacionais, Carnaval e Corpus Christi; acrescente os locais em `orion.holidays` (`AAAA-MM-DD`) no `config.local.json`.

O terminal mostra cada passo com o tempo gasto. A captura de cada passo fica em `.local\follow-up\<data-hora>\` (contém dados reais).

Se o robô parar, o navegador continua aberto. Digite `r` para recarregar o código do robô e tentar de novo na mesma sessão, sem novo login nem CAPTCHA. Enter fecha. Medições já baixadas são puladas.

No "Salvar como", o robô navega por cliques (o servidor bloqueia o caminho digitado): Rede, `tsclient`, `WebFile`, pasta `medicao_<número>` (cria se não existir) e Salvar. Se o mesmo arquivo já estiver nessa pasta, de uma tentativa anterior, ele é substituído. Se o servidor responder "Acesso negado", o robô fecha o aviso e tenta de novo: a segunda vez com o mesmo nome, depois com o prefixo `v2_` e `v3_`. Um arquivo salvo assim mantém o prefixo no WebFile e no anexo do Mega; a cópia local fica com o nome original.

Os atalhos usados são `Alt+U` e `D` (Detalhes), `Alt+U` e `N` (Anexos) e `Alt+E` (Exportar). Se um atalho não funcionar no navegador, o robô clica no botão; isso leva alguns segundos a mais.

## 6. Lançar medições (`lancar`)

**Grava de verdade no Mega.** Não há homologação: a nota e os anexos ficam gravados. O financeiro é barrado pela hierarquia do usuário depois do "Sim".

As telas de Medições, Documentos e CPAG foram escritas a partir de prints e ainda não rodaram no Orion. Acompanhe as primeiras execuções.

Primeiro o ensaio, que para antes do primeiro Confirmar, cancela e não grava:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 lancar --ate itens
```

Depois o lançamento. Comece por uma medição paga por boleto:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 lancar
```

Sem opção, processa **uma** medição: baixa, confere e lança se estiver apta. Se não estiver, para nela; use `--medicao` ou um limite maior. Para mais:

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 lancar --limite 3
```

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 lancar --todas
```

Antes de exportar, o robô olha a lista de anexos no Mega. Se nenhuma descrição ou nome de arquivo citar NF (`NF`, `NFS-e`, `DANFE`, `Nota fiscal`...), a medição é desconsiderada: nada é baixado, ela não conta no limite, aparece como `sem_nf` em `resumo.csv` e o print da lista fica em `evidencias\sem_nf.png` na pasta da medição. Listas longas, com rolagem, são sempre exportadas.

O robô baixa e confere os candidatos no Follow-Up e depois faz Medições, Documentos e CPAG de cada apto. `--medicao <número>` restringe a uma; `--inicio` e `--fim` funcionam como no `follow-up`.

A SPE é a que já vem selecionada no Mega; medição de outra SPE fica pendente.

Cada medição vai para `lancamentos.csv`, na pasta do período, com o resultado:

| Resultado | Significado | A fila |
|---|---|---|
| `nota_gravada_financeiro_barrado` | caminho normal: hierarquia barrou o financeiro | segue |
| `ap_<número>` | o financeiro foi gerado; o robô avisa | segue |
| `pendente` | nada foi gravado; o motivo está na linha | segue |
| `nota_gravada_sem_financeiro` | conta da nota não cadastrada no fornecedor | segue |
| `incerto` | tela não reconhecida depois de gravar; confira no Mega | para |

Nota com valor diferente da medição, ou total diferente no "Receber todos", fica pendente: o preenchimento do valor à mão ainda não foi implementado.

Anexos baixados numa execução anterior são reaproveitados quando a medição está apta e o valor e a data de pagamento não mudaram. O ensaio não exporta nada; o lançamento real exporta de novo só a nota e o boleto, porque o WebFile é esvaziado a cada login. Para forçar a exportação completa, mova a pasta da medição para outro lugar.

Se o robô parar, o navegador continua aberto e `r` retoma na etapa que falhou. O que já foi clicado para gravar (Confirmar da nota, Confirmar dos anexos e "Sim") nunca é clicado de novo: o robô só confere a tela. Enter depois de uma gravação registra a execução como `incerto`; confira a nota no Mega. A mesma nota não é lançada de novo por este computador, mesmo que a gravação tenha sido recusada pelo Mega.

Capturas de cada etapa ficam em `.local\lancar\` (contêm dados reais).

## 7. Fluxos locais sem o Mega

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 run --mode dry-run --input examples\fictitious_input.json
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 simulate --scenario success
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 status
```

## 8. Painel web (`ui`)

```powershell
powershell -ExecutionPolicy Bypass -File .\mega-rpa.ps1 ui
```

Abre `http://localhost:8765` (só aceita acesso local). No painel você:

- escolhe a semana de pagamento (padrão: a que vem, segunda a domingo; setas ±semana e calendário para qualquer intervalo) e a quantidade de medições;
- inicia `lancar`, `follow-up`, `analisar` ou uma simulação. `lancar` pede confirmação, porque grava no Mega real;
- acompanha ao vivo etapas, eventos, console e prints. CAPTCHA, "retomar/fechar" e o fim da execução viram avisos e botões na tela, no lugar do `input()` do terminal;
- usa **Parar com segurança**: o robô termina no próximo ponto seguro e, se uma nota estava sendo gravada, ela fica `incerto`. **Encerrar à força** só se isso travar;
- revisa o histórico (logs, capturas, CSVs, ações), edita `config.local.json` e vê o diagnóstico.

O painel nunca lê nem grava senhas: elas continuam só no `.env`. O robô roda como processo separado e continua exigindo a janela do navegador visível; não mexa nela durante a execução. Só uma execução por vez.

### Sessão do robô: entrar uma vez e controlar a execução

Em **Nova execução**, o botão **Conectar sessão (login uma vez)** abre o navegador e entra no Mega. O CAPTCHA e o login acontecem uma só vez. A sessão fica aberta até você clicar em **Encerrar sessão e fechar o navegador** (tela Ao vivo). Enquanto ela está aberta:

- cada **Iniciar** reaproveita o login, sem novo CAPTCHA. Dá para rodar `follow-up` e `lancar` quantas vezes quiser, com outras datas, quantidade ou medição;
- **Recarregar código** aplica uma correção no código das telas sem refazer o login;
- sem sessão aberta, tudo funciona como antes: cada execução abre e fecha o navegador;
- `analisar` e `simulate` não usam a sessão e só rodam com ela fechada.

**Quando algo falha**, a execução pausa e o painel mostra a etapa, o erro, os últimos eventos e a captura da tela. As opções dependem do comando:

- `follow-up`: tentar a medição de novo, pular a medição, voltar e filtrar de novo, mudar o período ou parar. "Voltar" reabre o módulo, filtra e percorre desde a primeira linha; as medições já baixadas são reaproveitadas;
- `lancar`: retomar daqui (não repete o que já gravou), voltar ao início da medição, pular a medição ou voltar ao painel. **Voltar e pular só aparecem enquanto nada foi gravado no Mega para aquela medição.** Depois da primeira gravação só restam retomar ou sair, e sair deixa a nota como `incerto` para você conferir.

**Pausar** (aparece enquanto o robô executa) faz o robô parar antes da próxima medição e oferece continuar, pular, voltar e filtrar de novo, mudar o período ou parar.

**Mudar o período** (somente no `follow-up`) abre um aviso com início e fim. Cada período é um lote novo, com a própria pasta em Downloads e o próprio `resumo.csv`; o lote anterior fica intacto. Se o período não tiver nenhuma medição liberada, o robô pergunta se quer filtrar de novo ou mudar as datas.

Limites atuais: o `lancar` não tem "mudar o período" no meio da execução (termine ou pare e inicie outra, na mesma sessão); as etapas do painel não são clicáveis e a tabela de medições é só de leitura. Repetir, pular e voltar valem para a medição em curso, pela pausa ou pelo aviso de falha.

Opções: `--port 8766` muda a porta; `--no-open` não abre o navegador sozinho. O front já vem compilado em `src\mega_rpa\ui\dist`. Para alterá-lo (precisa de Node):

```powershell
cd ui
npm install
npm run dev      # http://localhost:5173, com proxy para o painel em :8765
npm run build    # recompila para src\mega_rpa\ui\dist
```

Dados fictícios para ver o painel cheio: `python -m mega_rpa.ui.demo_seed` (e `--clean` para apagar).

## Se algo falhar

- `Python was not found`: instale o Python marcando a opção de adicionar ao `PATH` e abra um novo PowerShell.
- `Preencha no arquivo .env`: faltam variáveis no `.env`.
- `A área remota não abriu`: confira `orion.url`, a senha do portal e se há tela intermediária. O robô não repete o login.
- `A tela de login do Mega não apareceu` ou `A tela esperada não apareceu`: rode `ver` e envie a captura correspondente.
