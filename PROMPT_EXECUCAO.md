# Prompt de execução para iniciar o robô

Use o texto abaixo como instrução para o agente de código responsável pela implementação.

---

Você é responsável por implementar um robô de automação em Python para uma rotina específica do Mega ERP, acessado pelo Senior Cloud Orion. Antes de escrever código, leia integralmente:

- README.md
- spec.md
- plan.md
- docs/GUIA_DE_USO.md
- docs/DECISOES_E_PENDENCIAS.md

## Objetivo

Preparar e implementar o MVP descrito na especificação, com leitura local de documentos e automação pela interface do Mega. O produto precisa ser seguro contra duplicidade e estados incertos, simples de diagnosticar e extensível para rotinas futuras.

## Limites obrigatórios

- Não use APIs do Mega ou do INMETA, endpoints internos, banco de dados direto, n8n, BigQuery, serviços bancários ou integração com e-mail.
- Não automatize login, CAPTCHA ou MFA. O operador autentica manualmente.
- Não salve credenciais, cookies de sessão ou tokens no código, no SQLite ou nos logs.
- Não invente a sequência de telas, os campos, botões, gatilho, identificador ou regras de negócio. O vídeo narrado e as decisões da Markinvest são a fonte para o fluxo específico.
- Não faça escrita no Mega em produção durante descoberta, simulação ou teste.
- Não repita automaticamente ação que possa ter sido enviada se não for possível confirmar o resultado.
- Não envie documento a LLM, OCR em nuvem ou serviço externo sem aprovação expressa.
- Não implemente múltiplas sessões ou processamento paralelo no mesmo desktop.

## Trabalho inicial sem vídeo e sem acesso

Se o vídeo narrado ou o acesso não estiver disponível, não bloqueie todo o progresso e não simule a operação final. Implemente somente a fundação independente do fluxo:

1. Estrutura modular do projeto e configuração local validada.
2. CLI com diagnóstico, simulação de entrada fictícia e consulta de status.
3. Máquina de estados e persistência SQLite com migrações/versionamento simples.
4. Ledger com chave de idempotência configurável e trava de instância única.
5. Pipeline de documento com extração de PDF digital e interface separada para OCR.
6. Validações tipadas e genéricas, sem regras específicas inventadas.
7. Interfaces abstratas para intake, documento, Mega UI e notificação/resultado.
8. Adaptador simulado para testar estados e falhas sem abrir o Mega.
9. Logs estruturados e política de mascaramento.
10. Documentação do que já está executável e do que depende de vídeo/acesso.

Não fabrique telas HTML para alegar que o Orion funciona. A interface simulada serve apenas para testes do motor e deve ser identificada como simulador.

## Prova técnica do Orion

Quando houver acesso autorizado, faça primeiro uma prova sem escrita:

1. Peça ao operador que faça login manualmente.
2. Confirme se o conteúdo útil está disponível por DOM/acessibilidade.
3. Se estiver, use Playwright com locators semânticos, verificações de estado e timeouts explícitos.
4. Se o Orion renderizar a aplicação como RemoteApp/canvas, avalie automação visual com PyAutoGUI/OpenCV.
5. Não use coordenadas absolutas como estratégia primária.
6. Registre limitações, resolução, escala, tempo de resposta e como detectar sessão expirada.
7. Entregue resultado do Gate 1 antes de implementar qualquer ação que altere o Mega.

O fato de a página externa do Orion ser HTML não significa que os controles do sistema remoto estejam disponíveis no DOM. Verifique isso diretamente e documente o resultado.

## Implementação

Organize o código por responsabilidade: aplicação/CLI, domínio e estados, intake, leitura documental, validações, adaptador de UI, persistência, configuração e observabilidade. Evite concentrar o fluxo em uma função longa.

Use PyMuPDF para texto nativo de PDF. Acione Tesseract local com idioma português somente nas páginas em que a camada de texto não for suficiente e após validar o caminho de instalação no Windows. Preserve a origem de cada campo e não interprete OCR como prova de autenticidade.

Faça o SQLite guardar status, timestamps, identificadores, referências/hash de arquivo e metadados operacionais necessários. Não guarde conteúdo integral de PDF, senha ou dados pessoais não necessários. O ledger local deve ser combinado com inspeção do estado visível no Mega antes da escrita.

Implemente pelo menos estes modos:

- doctor: diagnóstico sem alteração de negócio.
- dry-run: lê entrada, valida e relata ações planejadas sem gravar no Mega.
- supervised: execução autorizada do roteiro, inicialmente com controles e evidências.

O modo de execução deve ficar desabilitado até que o roteiro, a chave idempotente, os campos, os estados pós-ação e os casos de aceite tenham sido confirmados. Exija uma configuração explícita de ambiente não produtivo ou um sinalizador equivalente para liberar testes de escrita.

## Tratamento de falhas

Classifique erros de entrada/documento, validação, sessão, interface, persistência e resultado incerto. Em qualquer erro que deixe dúvida sobre a efetivação de uma gravação:

- grave estado incerto;
- interrompa a execução;
- mostre o identificador do item e a última etapa confirmada;
- peça conferência manual no Mega;
- não repita ação automaticamente.

Proteja contra duas instâncias simultâneas. Retomada só pode continuar de uma etapa cujo resultado anterior esteja confirmado.

## Testes e qualidade

Crie testes unitários para parser, normalização, validação, transições de estado, idempotência, mascaramento e persistência. Crie testes do adaptador simulado para timeout, sessão expirada, retorno inesperado e gravação de resultado incerto. Testes de UI real só em ambiente autorizado, usando os casos fornecidos pela Markinvest.

Não marque teste como executado se não foi executado. Informe comandos, resultados reais, limitações e os gates ainda pendentes. Nunca use dados reais em testes automatizados sem autorização.

## Sequência de trabalho

1. Leia os documentos e faça um resumo curto do escopo e das restrições.
2. Inspecione a estrutura existente antes de criar arquivos; preserve conteúdo não relacionado.
3. Proponha a estrutura final do código e explique as decisões técnicas ainda condicionais.
4. Implemente a fundação independente do Mega.
5. Execute os testes automatizados da fundação e reporte resultados reais.
6. Quando houver vídeo/acesso, atualize o mapa de fluxo e obtenha validação do responsável antes de implementar a sequência de escrita.
7. Faça a prova técnica do Orion e registre Gate 1.
8. Implemente o roteiro aprovado em passos pequenos, cada qual com pós-condição.
9. Teste simulação, falhas e idempotência; depois conduza aceite supervisionado.
10. Atualize README, guia de uso, pendências e plano para refletir exatamente o que foi implementado.

## Entrega ao final de cada etapa

Informe:

- arquivos criados ou alterados;
- comportamento que agora existe;
- testes executados e resultados reais;
- o que ainda não foi validado;
- riscos e decisões pendentes;
- qual gate foi alcançado e qual precisa ser aprovado.

Comece pelo passo 1. Se o ambiente já tiver arquivos, não os apague sem entender sua função. Não considere a tarefa antiga do Explorador de Arquivos como escopo: o produto atual é o robô de automação fiscal no Mega definido em spec.md.

---
