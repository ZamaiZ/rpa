# Plano: robô de lançamento de AP no Mega (via Orion)

## Contexto

O Supabase foi só um teste. O projeto passa a ser 100% o Mega.

O Mega chega por área remota do TSplus 8.85. O navegador só tem o canvas `JWTS_myCanvas`, sem DOM dos controles. O portal de login do Orion, antes do canvas, é uma página web normal.

Fontes: `__REF_MEGA/PROCESSOS/` (`processo.md`, `transcript.md`, `resumo transcript.md`) e `print_1.png` a `print_8.png`.

**Entrega da primeira versão:** o robô faz login, encontra as medições elegíveis, baixa os anexos, lê a nota, copia a justificativa, preenche o documento, confere e **cancela antes de gravar**.

## Decisões suas

- Período do Follow Up: semana que vem, de segunda a domingo (08/12 resulta em 14/12 a 20/12). Pode ser informado outro ao rodar.
- Primeira versão não grava nada.
- Nota "já existente": trocar a série para `-` somente com checagem.
- Dois logins automáticos, com credenciais em `.env`. Sem MFA.
- Anexos saem por `\\tsclient\WebFile`.
- Roda no seu PC. Depois, em VM, sozinho.

## Como o robô opera a tela

| Necessidade | Como |
|---|---|
| Login 1 (portal Orion) | Playwright com campos HTML |
| Login 2 e telas do Mega | Screenshot do canvas, OpenCV para ícones, OCR local (RapidOCR) para textos |
| Clicar e digitar | `page.mouse` e `page.keyboard`, com viewport fixo |
| Baixar anexos | No "Salvar como", clicar Rede > `tsclient` > `WebFile` > pasta `medicao_<número>` e capturar o download no Playwright (caminho digitado é bloqueado pelo servidor) |
| Ler a tabela de medições | Primeiro tentar **Outros > Exportação** (dados exatos). Se não servir, OCR e cor da linha (verde é Liberada) |
| Confirmar cada passo | Esperar a tela esperada. Se não aparecer, parar |

## Fases

Cada fase termina com uma execução acompanhada por você antes da próxima.

### 0. Limpeza e base

- Rodar `.\mega-rpa.ps1 clear-supabase-session`, que pede confirmação, antes de apagar o comando.
- Apagar `demos/` e os comandos Supabase em `app/cli.py`. Limpar as menções em `README.md`, `GUIA_DE_USO.md`, `DECISOES_E_PENDENCIAS.md` e `setup.ps1`.
- `.gitignore`: `__REF_MEGA/` (tem dados reais e identificadores de sessão) e `.env`.
- `.env.example` com `MEGA_PORTAL_USER`, `MEGA_PORTAL_PASSWORD`, `MEGA_APP_USER`, `MEGA_APP_PASSWORD`. Você preenche o `.env`. Valores nunca vão para log.
- Atualizar `spec.md`: login automático passa a ser permitido. CAPTCHA continua manual.
- `requirements.txt`: `opencv-python-headless`, `numpy`, `rapidocr-onnxruntime`.
- Seção `orion` em `config.py`: URL do portal, viewport e pasta de download (padrão `Downloads\Markinvest-Mega`).

### 1. Login e prova da tela

- `browser/session.py`: viewport fixo e área de transferência. `browser/profile.py`: `orion_profile_directory()`.
- Novos em `adapters/mega/`: `vision.py` (achar e ler), `screen.py` (capturar, esperar, clicar, digitar), `login.py`.
- Comando `orion-probe`: dois logins, abrir um favorito, testar acentos, área de transferência, exportação, download e **envio de arquivo de volta** para o `WebFile`.

### 2. Follow Up de Medições (somente leitura)

- Filtrar período e situação Liberada.
- Elegível: Detalhes > Notas Fiscais vazio.
- Outros > Anexos > Exportar todos, numa pasta por `contrato_medicao`.
- Gerar um relatório da fila com contrato, medição, fornecedor, valor e anexos.

### 3. Leitura da nota e regras

- `documents/pdf.py` (`extract_pdf`) para PDF digital. OCR local para digitalizado.
- Identificar qual anexo é a NF e o boleto pelo conteúdo, não só pelo nome.
- Extrair número, série, emissão, valor bruto, CNPJ do prestador e do tomador, retenções, dados bancários e parcelas.

### 4. Medições e Documentos (sem gravar)

- Medições: filtrar contrato, abrir a medição, aba Liberação, copiar a justificativa.
- Documentos: inserir, vincular a medição, preencher:
  - Número da NF. Tipos fiscal e financeiro `NFES`.
  - Entrada e emissão iguais à emissão da NFS-e. Competência é a data de hoje.
  - Itens da medição: "receber todos" só com um item.
  - Observações: justificativa. Anexo: a NF, descrição `nf`.
- Conferir os campos relidos na tela, salvar evidência e **Cancelar**.
- Não clicar em **Gerar CPAG/TRF** nem em botão cujo efeito de gravação não esteja comprovado.

## Exceções: o robô para o item, registra e segue

- Parcelado ou mais de um boleto.
- Retenção de imposto ou caução.
- Mais de um item na medição, ou uma medição para várias notas.
- Valor bruto diferente entre medição, nota e boleto, mesmo por centavos.
- CNPJ do tomador diferente da empresa do lançamento.
- Conta bancária ausente na nota ou não cadastrada. Pagamento por Pix.
- Justificativa vazia ou sem período.
- NF não identificada com certeza entre os anexos.

### Nota já existente

A opção que você escolheu falava em fornecedor diferente, mas na duplicidade o fornecedor costuma ser o mesmo. Regra ajustada: trocar a série para `-` somente se o robô **localizar a nota anterior** e a **data de emissão for diferente**. Valor igual é aceito, porque há serviço mensal recorrente. Se não localizar (por exemplo, nota em outra SPE) ou a data for igual, vira exceção.

## Reaproveitado

`RunLedger`, `InstanceLock`, estados (`pendente`, `divergente`, `bloqueado`, `incerto`), `validate_required` e o contrato `MegaUi` em `adapters/mega/base.py`. Chave de duplicidade proposta: contrato, medição, número da nota e CNPJ do prestador.

## Verificação

Sem suíte automatizada, conforme `plan.md`.

1. Sem Orion: `vision.py` lê os textos e acha os ícones em `print_5.png` e `print_6.png`.
2. `.\mega-rpa.ps1 doctor` retorna `ok: true`.
3. Fase 1: três execuções seguidas do `orion-probe` com o mesmo resultado.
4. Fase 2: comparar a fila do robô com a sua conferência manual.
5. Fase 3: comparar os campos extraídos com os valores reais das notas.
6. Fase 4: acompanhar na tela e confirmar depois que nada foi gravado no Mega.

## Para depois

Gravação, CPAG e parcelas (vencimento em fim de semana vai para segunda), número da AP, checagem de impostos, impressão da AP com a nota e VM sem operador.

## Riscos e pendências

- O portal usa reCAPTCHA. Se houver desafio, o robô para e você resolve. Isso pode impedir a execução sozinha na VM.
- O login do robô pode derrubar sua sessão aberta. O ideal é um usuário próprio para ele.
- O envio da NF de volta para o Mega ainda não foi comprovado.
- Preciso de 3 a 5 conjuntos reais (NF e boleto) para a fase 3, com um caso normal e um com retenção.
- Suposição: a linha final da justificativa ("05/12/2026 Liberação Normal") é do sistema e não será colada.
- Feriado no vencimento: definir antes de liberar a gravação.
