# Diário de trabalho — Observatório GEDIV

Registro curto de cada etapa de trabalho, para que qualquer pessoa ou agente de IA
retome de onde parou. Complementa o `docs/CHECKPOINT.md` (último estado verificado).

## Regras de preenchimento

- **Sem dados pessoais.** Não escreva nomes de servidores, CPF, matrícula, e-mail,
  telefone, senhas, tokens nem caminhos de pastas com dados (ex.: `C:\GEDIV\dados`).
- Em "Quem fez", use só o **papel**: `Responsável pelo projeto`, `Agente de IA (Claude)`,
  `Agente de IA (Codex)`, etc.
- Datas no formato `AAAA-MM-DD`.
- Registro mais recente **no topo**.
- Se citar um commit, use o código curto (ex.: `d276c21`).

## Modelo (copie e preencha)

```markdown
### AAAA-MM-DD — título curto da etapa

- **Quem fez:** papel (ex.: Agente de IA (Claude))
- **O que mudou:** o que foi feito, em poucas linhas; commit, se houver
- **Evidência:** testes rodados e resultado, ou "não verificado"
- **Próximo passo:** o que falta e quem precisa agir
```

---

## Registros

### 2026-12-03 — Camada de usabilidade incorporada ao painel; "confirmadas" no site completo

- **Quem fez:** Agente de IA (Claude)
- **O que mudou:** incorporada a camada de usabilidade entregue em 02/12 (`scripts/camada_usabilidade.py`, chamada no `scripts/construir_painel_unificado.py`; `index.html` regenerado, 240 cores, 0 novas, cabeçalho intocado). Acrescentado: legenda "Outros benefícios (0)" do gráfico Evolução das publicações oculta (D-46, nada apagado) e um só vocabulário no escopo confirmado ("confirmadas" em vez de "conferidas"/"Conferido"). No site completo (`publico.json`, estado PUBLICO) todas as decisões publicadas ficam no escopo confirmado: antes o escopo "pendente" escondia as já homologadas pela GEDIV e chamava as demais de "em conferência"; o quadro "Registros em conferência" fica oculto ali. O preliminar continua "em conferência", como diz a sua faixa.
- **Evidência:** `pytest` (sem `test_ocr_serie_processo.py`): 899 passaram, 21 pulados; navegador real com dados fictícios (nuvem completa, preliminar, vazio e local; celular 390 px): 0 erros de script, cabeçalho idêntico pixel a pixel. `npm test` não rodou (jsdom não instalado nesta máquina).
- **Próximo passo:** rodar `npm test` num computador com as dependências; publicar só depois do "pode publicar" da responsável.

### 2026-12-01 — novos alertas a partir da amostra de conferência (lote 1)

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **Resultado do lote 1 (20 de 30 linhas ALTA conferidas pela extensão):** 15 Sim e 5 Não. Dos 5, 1 não é erro (resenha republicada: a data do original vale, D-19), 2 são o mesmo erro de OCR no número da resenha (214 lido no lugar de 204), 1 é cargo e nome errados em tabela de Educação e 1 é cargo vazio com cargo colado ao nome. Erro real nas linhas ALTA: cerca de 4 em 20 (20%), muito acima do aceitável: a confiança ALTA ainda NÃO dispensa conferência.
- **O que mudou:** `csv_diario.alertas` ganhou "cargo ausente" (progressão sem cargo lido) e "nome contém cargo (possível junção de colunas)"; essas linhas passam a confiança BAIXA. Só alerta do CSV; a classificação não muda (sem nova `VERSAO_REGRAS`).
- **Pendente:** erro de OCR no número da resenha (0 lido como 1) ainda não gera alerta; lote 2 (linhas 22 a 31) aguarda a extensão.
- **Evidência:** pytest com 1 falha conhecida (Tesseract).

### 2026-12-01 — D-40: vacância não é da GEDIV

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** decisão registrada em `docs/DECISOES.md` (D-40) e `docs/RETOMADA.md`. Nenhum código alterado: o classificador já excluía a vacância (39 atos em `fora_escopo`).
- **Próximo passo:** na conferência, tratar qualquer linha de vacância como erro; verificar se existe teste que garanta a exclusão.

### 2026-12-01 — D-39: documento correto da amostra

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** decisão registrada em `docs/DECISOES.md` (D-39) e `docs/RETOMADA.md`: a planilha correta da amostra é "amostra-conferencia-2026-12-01-CERTO" (Drive, subpasta Auditorias). Nenhum código alterado.
- **Próximo passo:** a extensão confere as 30 linhas; depois, `consolidar-gabarito` e `medir-precisao`.

### 2026-12-01 — amostra com as mesmas colunas da aba "corrigida"

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** `amostra-auditoria` agora gera a amostra com as 24 colunas da aba "corrigida" da planilha de dúvidas (Resenha, Cargo, Lotação, Nível/Classe lido, "O que o sistema entendeu", Concorda (SIM/NAO), Correcao_se_NAO, Conferido_no_PDF, OBSERVAÇÃO, Numero_apos_nome), com respostas SIM/NAO e correções no formato `Campo=valor`. `medir-precisao` aceita a aba "Amostra" e `consolidar-gabarito` já a lê. A versão que o chat de Dúvidas gerou (17 colunas, sem Resenha, Cargo e Nível) fica como cópia de segurança.
- **Motivo:** quem confere (pessoa ou extensão) precisa saber o que procurar e a medição precisa usar o mesmo formato.
- **Próximo passo:** ela roda `amostra-auditoria` no PC, sobe a nova amostra para a subpasta Auditorias do Drive e a extensão confere nela.

### 2026-12-01 — D-38: Drive padrão do projeto

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** regra registrada em `docs/DECISOES.md` (D-38) e `docs/RETOMADA.md`. O link da pasta foi gravado só no documento consolidado do Drive (aba "Links"), não no repositório público. O consolidado já está na subpasta `Planilhas` do projeto.
- **Próximo passo:** quando houver arquivo novo no Drive, criá-lo na subpasta certa; os arquivos antigos (por exemplo, a planilha de pesquisa) já estão em `Planilhas`.

### 2026-12-01 — gabarito único para treinar o leitor (`consolidar-gabarito`)

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** novo comando `consolidar-gabarito [--entrada PASTA] --dados PASTA`: junta as planilhas de conferência respondidas (abas "corrigida" e "Amostra") num único `<dados>/treino/gabarito-conferencias.xlsx` (abas Resumo, Gabarito, Conflitos), sem duplicatas (vale o arquivo mais recente) e com os conflitos Sim x Não apontados. Só lê as planilhas; não altera nada. Privado (tem nomes e matrículas), fora do Git.
- **Definição:** o material definitivo de treino é (1) este gabarito de conferências, (2) o banco `observatorio.sqlite3` e (3) o acervo de PDFs. Arquivos que um comando refaz (CSVs de exportação, planilhas de dúvidas, divergências) são descartáveis; o que guarda trabalho humano (respostas, homologações, decisões) deve ser guardado.
- **Evidência:** testado com as planilhas reais (474 respostas, 237 decisões distintas, 155 Sim, 82 Não, 0 conflitos); pytest com 1 falha conhecida (Tesseract).
- **Próximo passo:** ela escolhe quais arquivos apagar ou arquivar (nada é apagado sem autorização dela).

### 2026-12-01 — aba Inconsistências atualizada e coluna Resenha_Ano na amostra

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** na planilha do Drive "GEDIV_tabelas_pesquisa_agregadas", aba "Inconsistências" (só totais, sem dados pessoais): colunas novas "Situação em 01/12/2026" e "Evidência / próximo passo" para I1 a I10, e linhas I11 a I15 (classe em fonte sem mapa; resenhas 212/237/175/238/185/234; linhas falsas; nome e matrícula ausentes; confiança sem prova em amostra). Nenhuma célula existente foi alterada. No código, a amostra de conferência ganhou a coluna `Resenha_Ano`.
- **Análise da pasta do Drive:** "Base de Dados — Observatório DOE" (modelo antigo, 26 linhas), "GEDIV_tabelas_pesquisa_agregadas" (15 abas) e "duvidas-para-conferir.xlsx". O Excel "Observatorio-GEDIV-Visão-Geral (2).xlsx" (583 KB) não foi lido.
- **Pendências que dependem dela:** respostas K1, K2 (Educação→MAG e Lei 12.455→GPC), K8 (16 ou 22 grupos), K9, K10 e K11 na aba "Consulta reduzida"; verificar as 4 edições ausentes (31/03, 23/04, 11/09, 23/09) com o comando `cobertura`.
- **Evidência:** pytest com 1 falha conhecida (Tesseract).

### 2026-12-01 — D-37: ordem expressa de publicizar os dados, ocultando só parte da matrícula

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** decisão registrada em `docs/DECISOES.md` (D-37) e em `docs/RETOMADA.md`. Nenhum código alterado, nada publicado.
- **Próximo passo:** quando ela pedir, construir o modo de publicação "com dados" (matrícula mascarada, testes de vazamento) e mostrar a ela o que irá ao ar antes do deploy.

### 2026-11-30 — comando guardado para amanhã

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** texto do pedido para 01/12 gravado em `docs/RETOMADA.md` (seção "Comando guardado para amanhã"). Nada foi executado.
- **Próximo passo:** amanhã, ler RETOMADA e CHECKPOINT e confirmar com ela o que significa "subir o painel privado" antes de agir.

### 2026-11-30 — registro de fim do dia

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto (via chat de Dúvidas).
- **O que mudou:** `docs/CHECKPOINT.md` (estado de fim do dia), `docs/RETOMADA.md` (quem é quem e próximos passos) e `docs/RESUMO_FIM_DO_DIA_2026-11-30.md` (resumo completo, sem dados pessoais).
- **Evidência:** números conferidos no repositório e nas medições dela; os de "2.492 linhas de dúvidas" e o nome da outra versão da amostra vêm do chat de Dúvidas e não foram verificados por mim.
- **Próximo passo:** ver o resumo, seção 4.

### 2026-11-30 — planilha da amostra de conferência (.xlsx) e correções do CI

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto (pedido recebido via chat de Dúvidas).
- **O que mudou:** `amostra-auditoria` agora gera `<dados>/revisao/amostra-conferencia-AAAA-MM-DD.xlsx` (fora do Git): aba "Amostra" (30 linhas ALTA sorteadas, semente fixa 20261130, um por mês; link clicável para a página do DOE; colunas "Confere? (Sim/Não)" com lista suspensa, "Campo errado" e "Observação") e aba "Resultado" (conferidas, sim, não, taxa de erro, limite de erro definido por ela e decisão automática). O escritor de .xlsx ganhou células de fórmula (`Formula`) e recálculo ao abrir. CI: f-string com aspas aninhadas corrigida (Python 3.11) e testes do pacote vazio independentes de `publicacao/preliminar.json`.
- **Evidência:** pytest com 1 falha conhecida (Tesseract); fórmulas conferidas abrindo o arquivo no LibreOffice (conferidas 3, erro 1, taxa 0,33, link "DOE p.3").
- **Próximo passo:** a responsável gera a amostra no PC, confere, define o limite de erro na aba Resultado e envia o resultado.

### 2026-11-30 — base 2026 atualizada até hoje, D-36 (dados completos sem anonimização) e correção Python 3.11

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto.
- **O que mudou:** (1) registrada **D-36** em `docs/DECISOES.md` (revisando D-17: dados dos servidores entram completos nos CSVs, planilhas e painel, conforme publicados no DOE, mantendo chat e `docs/` sem dados pessoais); (2) verificada cobertura de 01/01 a 30/11/2026 (231 edições oficiais de 06/01 a 28/11/2026, 0 novas listadas até o momento em 30/11, 100% lidas e classificadas) e gerados CSV completo (3.606 linhas), `revisao-pendente.xlsx` (3.606 linhas) e `duvidas-do-dia-2026-11-30.xlsx` (2.492 linhas / 278 grupos); (3) corrigida f-string com aspas duplas aninhadas na linha 173 de `scripts/preparar_pacote_oficial_pages.py` para compatibilidade com Python 3.11 (`test_pacote_oficial_pages` e `test_preliminar`), sem alterar comportamento; (4) cópias datadas atualizadas na pasta de documentos de leitura (D-34). Sem commit/push/publicação (aguardando OK da responsável).
- **Evidência:** testes locais (`pytest`, `unittest` e `npm test`) executados; CI do GitHub (Python 3.11) será verificado somente após autorização de commit/push.
- **Próximo passo:** aguardar OK da responsável para commit/push e decisão sobre publicação no site público.

### 2026-11-30 — rotina diária para PC desligado: `StartWhenAvailable`, gatilho ao logon (+5 min) e recuperação de lacunas pela cobertura (D-35)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto.
- **O que mudou:** `observatorio/operacao/rotina.py` ganhou `janela_por_cobertura()` e `_blocos_de_coleta()` (recupera todas as lacunas desde o último dia `COMPLETO` em blocos de até 30 dias, mantendo `.rotina.lock` e idempotência), além de `xml_tarefa_windows()` e `plano_agendamento_windows()` (3 tarefas via XML oficial: 09h04, 14h04 e gatilho extra ao fazer logon com atraso de 5 minutos, todas com `StartWhenAvailable=true`, `MultipleInstancesPolicy=IgnoreNew` e `pythonw.exe`); `observatorio/operacao/__main__.py` atualizado para usar o plano XML em `agendar-windows` (simulação por padrão); testes fictícios adicionados em `tests/test_rotina_diaria.py`; registrada D-35 em `docs/DECISOES.md`. Nenhuma tarefa do Windows foi alterada ainda (aguardando "pode aplicar").
- **Evidência:** suíte completa `python -m unittest discover -s tests -t .` executada após as alterações.
- **Próximo passo:** apresentar o plano/XML exato das 3 tarefas do Windows e aguardar "pode aplicar" da responsável.

### 2026-11-30 — backup cifrado ampliado (leve/completo), cópia para Drive, retenção segura e `docs/RECUPERACAO.md` (D-33)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto.
- **O que mudou:** `observatorio/operacao/backup.py` ampliado para incluir `processos.sqlite3`, `treino/`, `revisao/` e `exportacao/`, com separação entre backup diário leve (`--leve`, sem `acervo/`) e completo (`--completo`, com `acervo/`), estimativa somente leitura (`--estimar`), cópia atômica para pasta do Drive (`GEDIV_BACKUP_DRIVE_DIR`), retenção segura (14 diários + 4 semanais, só `gediv-*.gedivbak`, nunca apaga o mais recente, aborta se verificação do último falhar, modo `--simular`) e comando semanal `verificar-backup` (restaura em pasta temporária, valida SHA-256 e contagens, e limpa); integrado em `observatorio/operacao/rotina.py` e `observatorio/operacao/__main__.py`; criado guia passo a passo `docs/RECUPERACAO.md` e registrada D-33 em `docs/DECISOES.md`. Nenhuma frase-senha gravada no Git; base privada intocada.
- **Evidência:** testes fictícios ampliados em `tests/test_backup_cifrado.py`; aguardando revisão dos resultados pela responsável antes do commit.
- **Próximo passo:** após aprovação da responsável, fazer commit/push e orientar a configuração das variáveis de ambiente no Windows.

### 2026-11-30 — confiança medida e amostra de auditoria

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **Medido no PC (base inteira, 3.606 decisões vigentes):** Confianca ALTA 2.841 (78,8%) e BAIXA 765 (21,2%). Contra as 237 linhas conferidas: das ALTA, 163 linhas, 99,4% 100% corretas; das BAIXA, 53 linhas, 28,3%. Ressalva: amostra só de dúvidas de abril e maio, logo enviesada.
- **O que mudou:** `exportar-csv` mostra `baixa_confianca_por_motivo`; novo comando `amostra-auditoria` (30 linhas ALTA sorteadas, espalhadas pelos meses, para SIM/NAO) para validar a confiança com dados novos.
- **Evidência:** pytest 813 aprovados e 1 falha conhecida (Tesseract).
- **Próximo passo:** a responsável confere a amostra; se a taxa se mantiver acima de ~95%, as linhas ALTA passam sem conferência linha a linha (decisão dela).

### 2026-11-30 — releitura de 11/04 funcionou; coluna Confianca (ALTA/BAIXA) no CSV completo

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **Resultado medido no PC (237 linhas conferidas, só dúvidas):** Cargo 72,1% → 90,9%; Nível/Classe 68,0% → 79,0%; divergências 119 → 81; Resenha 192 resolvida. `reler-edicoes` agora aceita página por página (`2230c89`).
- **Pendentes de causa (80 divergências):** resenhas 212 (níveis horizontais vazios), 237 (nome, cargo e nível), 175, 238, 185 e 234; precisam do texto/PDF dessas edições.
- **O que mudou:** `csv_diario.confianca` (ALTA = nenhuma regra de consistência disparou; BAIXA = precisa de olho humano) e novos alertas "nível/classe não lido" e "nível/classe incoerente" em progressão deferida; coluna `Confianca` só no CSV completo (privado). `medir-precisao` mostra `linhas_100pct_corretas_por_confianca`.
- **Evidência:** pytest 811 aprovados e 1 falha conhecida (Tesseract).
- **Próximo passo:** medir quanto das linhas ALTA estão 100% corretas para decidir o quanto dispensar de conferência.

### 2026-11-30 — ajuste do subtítulo do cabeçalho e da ordem dos cartões da interface

- **Quem fez:** Agente de IA (Antigravity), por pedido explícito da Responsável pelo projeto.
- **O que mudou:** em `scripts/construir_painel_unificado.py` (e `observatorio/web/unificado/index.html` regenerado), o subtítulo abaixo de `Observatório de Dados GEDIV` passou para `"Eixos Operacionais Progressões e Tempo de Serviço"`, e a ordem dos cartões passou para `Resenhas → Processos (planilha) → Deferidos → Indeferidos → Decisões → Refeitos → Sem efeito → Processos`. Adicionado teste de regressão `test_subtitulo_e_ordem_dos_cartoes` em `tests/test_processos_planilha.py`.
- **Evidência:** `python -m unittest discover -s tests -t .` (831 executados, 14 pulados, 0 falhas) e `npm test` (5/5 aprovados); 240 cores HEX, 0 cores novas. Site público intocado.
- **Próximo passo:** recarregar o painel local para conferência visual e aguardar autorização expressa da responsável caso deseje atualizar a prévia estática ou publicar.

### 2026-11-30 — espelhamento público parcial sem lista nominal e sem botão de upload (D-31)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto.
- **O que mudou:** `observatorio/operacao/preliminar.py` passou a incluir `processos_planilha_total` (inteiro agregado, zero PII), `events` anonimizados (apenas contagens/tipos de alteração, sem dados individuais) e período completo sem `--inicio`/`--fim`; `scripts/preparar_pacote_oficial_pages.py` oculta `.right-pane` e `#kpiProcUpload` no modo público preliminar, injeta `meta.processosPlanilha`, `d.events` e `semBaseCarregada:false`; `scripts/construir_painel_unificado.py` corrige o cálculo de `Processos` para códigos pseudonimizados `P-0001`, libera `Refeitos`/`Sem efeito` em modo preliminar e renderiza `Processos (planilha)` sem botão de upload no público. Corrigido teste intermitente de timestamp ZIP em `tests/test_processos_planilha.py`.
- **Evidência:** `pytest` nos módulos afetados (27 aprovados, 21 subtestes, 0 falhas) e `npm test` (5/5 aprovados); 240 cores HEX, 0 cores novas. Site público intocado.
- **Próximo passo:** aguardar autorização expressa da responsável para gerar prévia local do espelhamento ou publicar, e receber o Excel-modelo real da seção Processos.
### 2026-11-30 — classe de origem em fonte sem mapa de caracteres (resenha 192/2026)

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **Causa achada (com o PDF do DOE de 11/04/2026, p. 4):** em tabelas de Progressão Vertical, a célula da classe de origem usa fonte sem mapa de caracteres e sai como `(cid:36)` (36 = A ... 41 = F; código do glifo = caractere - 29). O leitor tratava isso como ilegível, relia por OCR e perdia a classe (e cortava o cargo em "ADMINISTRAT"). Além disso a célula fica 2-3 pt abaixo da linha, o que invertia as letras ("E A").
- **O que mudou:** `observatorio/leitura/leitor.py` ganhou `_decodificar_classes` (só palavra inteira, de 36 a 41, e só em página com a coluna "Classe"; alinha com a classe de destino). Teste: `tests/test_classe_cid.py`. Resultado na página real: Resenha 192, 20 decisões, todas A → B/C/D/E, cargo completo, grupo AST. Novo comando `copiar-edicao` (copia o PDF de uma edição do acervo).
- **Evidência:** pytest 806 aprovados e 1 falha conhecida (Tesseract).
- **Próximo passo:** na base real, reler as edições com pendência (`executar --refazer-pendentes`) e rodar `medir-precisao` de novo; a precisão de Nível/Classe estava em 68%.

### 2026-11-30 — medição de precisão contra a conferência humana

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** novo comando `medir-precisao --arquivo <planilha.xlsx> --dados <pasta>`: lê a aba "corrigida" (SIM/NAO e correções), compara campo a campo (Servidor, Cargo, Matrícula, Processo, Nível/Classe) o que o leitor tinha lido ANTES e o que a base contém AGORA, conta regressões e linhas falsas ("não é servidor"). Só lê o banco; detalhes com nomes vão para a pasta privada de exportação. `ler_xlsx` ganhou o parâmetro `aba`.
- **Análise da planilha enviada (agregados, sem dados pessoais):** aba "corrigida" com 536 linhas; 237 conferidas (155 SIM, 82 NAO), só de abril e maio de 2026. Correções por campo: Cargo 62, Nível/Classe 58, Servidor 30, Matrícula 9, Processo 3; 16 linhas eram "não é servidor" (decisão falsa). Taxa de erro nas linhas em dúvida: 82 de 237 (35%); esta taxa NÃO vale para a base inteira (amostra enviesada para dúvidas).
- **Evidência:** pytest 802 aprovados e 1 falha conhecida (Tesseract); testes novos em `tests/test_precisao.py`.
- **Próximo passo:** a responsável roda `medir-precisao` no PC e envia o resumo; corrigir as divergências que continuarem.

### 2026-11-29 — rótulos "extraídos" removidos dos cartões

- **Quem fez:** Agente de IA (Claude), a pedido da Responsável pelo projeto.
- **O que mudou:** os cartões Decisões, Deferidos e Indeferidos não mostram mais "extraídos" (nem no modo preliminar); mudança feita em `scripts/construir_painel_unificado.py` e `index.html` regenerado (240 cores, 0 novas). Aviso "só DEREH" da planilha de dúvidas **mantido** por decisão dela (há Abono de Permanência publicado só com a DEREH).
- **Evidência:** pytest 799 aprovados e 1 falha conhecida (Tesseract ausente na nuvem); `npm test` 5/5.
- **Próximo passo:** aguardar o Excel-modelo de "Processos"; planejar a medição de precisão (ver CHECKPOINT).

### 2026-11-29 — seção "Processos (planilha)": importação diária de Excel com login e senha (D-30)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto
- **O que mudou:** novo módulo `observatorio/processos/planilha.py` (importação acumulativa, histórico, vínculo com o Diário Oficial, modelo vazio), rotas da API, cartão na faixa de indicadores (livre para consulta, com ícone pequeno de upload exclusivo no canto superior direito para contas admin) e janelas de lista e de importação na interface (gerada pelo `scripts/construir_painel_unificado.py`), `Contas.confirmar` (reconfirma usuário e senha sem abrir sessão) e auditoria das importações e das recusas.
- **Evidência:** `tests/test_processos_planilha.py` (13 testes fictícios); `python -m pytest -q` 807 aprovados, 14 pulados, 0 falhas; `npm test` 5/5; teste no navegador numa base de demonstração com dados fictícios: cartão, lista, senha errada recusada, importação, busca.
- **Próximo passo:** a responsável envia o Excel-modelo real (30/11) para ajustar nomes de colunas; depois, importar na base real pelo painel.

### 2026-11-29 — D-27, D-28 (`gediv-2026.11.29-7`), planilha diária com listas em colapso e `aplicar-duvidas` (D-29)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto
- **O que mudou:** (1) registrada D-27 (DEREH superior à GEDIV na SEAD; itens dos 2 eixos homologados podem ser contados com foco na GEDIV, preservando `NAO_EXPRESSO` para auditoria); (2) implementada D-28 (`VERSAO_REGRAS_BASE` = `gediv-2026.11.29-7`): leitura completa da palavra `"republicação"` e suas flexões sem capturar `REPÚBLICA`, data original no filtro quando presente e marcação `N/A` quando ausente; (3) adicionadas listas suspensas OOXML (`<dataValidations>`) em `observatorio/painel/exportacao.py`, geração da planilha diária `duvidas-do-dia-AAAA-MM-DD.xlsx` com opções em colapso (`Concorda`, `Acao`, `Consultei_PDF`, `Campo_Corrigido`) e coluna livre `Motivo`, e criado o comando auditado `aplicar-duvidas` com trava de `Impressao_Digital` (D-29); (4) reclassificação da base local executada com autorização expressa da responsável (231 edições, 576 atos, 4.109 decisões, 0 erros) e planilha diária gerada localmente.
- **Evidência:** novos testes fictícios em `tests/test_duvidas_planilha_e_republicacao.py` aprovados; suíte completa `python -m pytest -q` com 794 aprovados, 14 pulados e 0 falhas; `npm test` 5/5 aprovados.
- **Próximo passo:** aguardar revisão da planilha diária pela responsável e autorização expressa antes de executar `aplicar-duvidas` na base real ou publicar no site.

### 2026-11-29 — correção dos 7 erros do leitor (`gediv-2026.11.29-6`) e ocultação de atos/normas fora dos 2 eixos (D-26)

- **Quem fez:** Agente de IA (Antigravity), a pedido da Responsável pelo projeto
- **O que mudou:** (1) ampliada a ocultação temporária de tela e planilhas derivadas (`OUTRAS_OCULTAS_POR_ENQUANTO`) para `PORTARIA`, `ATO_NORMATIVO`, `ALTERACAO_LEI` e `TEMA_FORA_DOS_EIXOS` (D-26), mantendo apenas publicações dos dois eixos homologados (inclusive Abono de Permanência e avisos de republicação por incorreção), sem apagar nenhum registro do banco; (2) reproduzidos com texto 100% fictício e corrigidos no leitor/classificador os 7 tipos de erro apontados na conferência documental (lotação antes/colada à matrícula sem falso "matrícula ausente" em Abono; bordas verticais da grade coladas ao nome/cargo/classe; cargos `ASSESSOR` e `PRESTACAO DE SERVICO`, continuação truncada `ADMINISTRAT` e limpeza de ruído de OCR no fim do cargo/nome; leitura da classe anterior quando havia traço de grade e rejeição de pares fora de escala sem nenhuma letra A–F; separação conservadora de prenomes colados sem quebrar prenomes únicos; normalização de zero lido como letra "O" em matrícula, colunas numéricas de dias/períodos e OCR de número de processo; encerramento de resenha antes de portarias/órgãos vizinhos e carimbos finais sem ler rodapé como linha); (3) `VERSAO_REGRAS_BASE` elevada para `gediv-2026.11.29-6` (`VERSAO_REGRAS` = `gediv-2026.11.29-6+AST+SFT`, conforme D-10). Nenhuma questão normativa pendente da GEDIV foi decidida pela IA.
- **Evidência:** novos testes fictícios em `tests/test_erros_leitor_extensao.py` confirmados falhando antes da correção e aprovados depois; suíte completa `python -m pytest -q` com 789 aprovados, 14 pulados e 0 falhas; `npm test` 5/5 aprovados.
- **Próximo passo:** no computador da responsável, fazer `git pull` e rodar `executar` (reclassifica a base com `gediv-2026.11.29-6+AST+SFT` sem refazer OCR) e `gerar-duvidas`; aguardar deliberação da responsável sobre as questões normativas listadas no registro anterior e autorização antes de aplicar planilha revisada.

### 2026-11-29 — conferência da planilha de dúvidas pela extensão do Chrome (relatório recebido)

- **Quem fez:** Agente de IA (Claude na extensão do Chrome), a pedido da Responsável pelo projeto; registro feito pelo chat de Resoluções.
- **O que mudou:** a extensão conferiu, linha a linha no PDF oficial, a aba "corrigida" da planilha "duvidas-para-conferir" (Drive da responsável) e gravou só as colunas Concorda, Correção e Conferido_no_PDF. Linhas conferidas até a 1000: cerca de 460 de 1000; faltam cerca de 540 (principalmente 108–560 em trechos, 584–716, 739–779, 835–952, 980–1000). Nada foi apagado, movido, publicado nem enviado ao Git por ela.
- **Erros reais do leitor achados (tipos, sem dados pessoais):** lotação no lugar do nome e matrícula colada; cargo cortado e classe não lida; só a classe nova lida (classe anterior perdida); nomes colados; zero lido como "O"; fim da tabela lido como linha; alerta falso de "matrícula ausente" nas tabelas de Abono (órgão antes da matrícula).
- **Dúvidas que dependem da responsável (regra da GEDIV; não decidir sozinho):** (a) resenhas cujo cabeçalho cita só a DEREH (96, 141, 145, 159, 160, 212, 239) contam como GEDIV? (b) Res. 259: republicação difere do original; (c) Res. 275/276/277: carimbo com data posterior (14/06/2026), provável erro de digitação; (d) Res. 292/2026 e 009/2026 (data original em branco); (e) linha com nível III → VI como impresso; (f) 47 linhas de Técnico Administrativo com grupo vazio e 20 progressões deslocadas; (g) duas pessoas no PDF que não estão na planilha.
- **Pendência técnica:** a extensão fez, só no ambiente temporário dela, uma correção do classificador (Abono, "órgão antes da matrícula") com teste; **não foi enviada ao GitHub** e pode ser perdida. VERSAO_REGRAS_BASE já está em `gediv-2026.11.29-5` (commit `7a2126b`); a correção nova exigiria `-6` (D-10).
- **Evidência:** relatório da extensão, não verificado de forma independente. A planilha tem nomes e matrículas e **não** entra no repositório; o identificador da planilha também não é registrado aqui (repositório público).
- **Próximo passo:** ver `docs/RELATORIO_ANTIGRAVITY.md`, seção 10.

### 2026-11-29 — republicação conta uma vez, classe como letra, homologação TEC. ADM. = AST

- **Quem fez:** Agente de IA (Claude), a pedido da responsável pelo projeto
- **O que mudou:** homologação "Técnico Administrativo = AST"; carimbo de republicação tolerante ao OCR com data original; classe de destino lida sem a anterior; consolidação `painel/republicacao.py`; comando `relatorio-republicacao`; ferramentas de treino (`selecionar-treino`, `ficha-treino`, `abrir-treino`)
- **Evidência:** suíte 755+ aprovados (1 falha conhecida sem Tesseract); 11 testes novos em `tests/test_republicacao.py`, inclusive o erro "EXPEDIENTE" lido como carimbo, achado e corrigido
- **Próximo passo:** a responsável faz `git pull`, `executar` e `relatorio-republicacao` no PC e compara com os 3.702 anteriores

### 2026-11-28 — relatório de situação para o Antigravity

- **Quem fez:** Agente de IA (Claude), a pedido da responsável pelo projeto
- **O que mudou:** criado `docs/RELATORIO_ANTIGRAVITY.md` (estado, decisões D-11 a D-17, ordem combinada, pendências, comandos e regras de registro); publicação preliminar de novembro (D-16) e anonimização só no público (D-17) implementadas e registradas
- **Evidência:** suíte 739 aprovados (1 falha conhecida sem Tesseract); site público conferido no ar com o cabeçalho aprovado e sem dados
- **Próximo passo:** a responsável roda `exportar-preliminar` no PC e envia `publicacao/preliminar.json`; depois, ajuste dos eixos pela planilha-modelo

### 2026-11-26 — reconciliação em somente leitura entre banco (3.821 vigentes) e painel (3.702 originais)

- **Quem fez:** Agente de IA (Antigravity), a pedido da responsável pelo projeto
- **O que mudou:** consulta em somente leitura (`?mode=ro` + `PRAGMA query_only=ON`) explicou a diferença exata de 119 decisões entre as 3.821 vigentes do banco e os 3.702 registros primários do painel (494 resenhas originais): 100% das 119 pertencem a 14 resenhas de `REPUBLICACAO` (94 em Progressão e 25 em Tempo de Serviço; 0 bloqueios por `versao_regras`, `revisao_leitura`, leitura em erro ou outra gerência); evidência agregada salva em `docs/evidencias/aquisicao-2026-11-25/reconciliacao-painel-2026-11-26.json` e registrada em `docs/CHECKPOINT.md` e `docs/CATALOGO_CONQUISTAS.md` (C-31)
- **Evidência:** varredura automática de privacidade no JSON de evidência (0 nomes, 0 CPFs, 0 matrículas, 0 processos, 0 caminhos privados); contagens conferidas soma a soma (2.877 − 102 = 2.775 deferidos; 942 − 17 = 925 indeferidos; 2 − 0 = 2 não informados)
- **Próximo passo:** acompanhar o piloto agendado de 7 dias e executar `configurar-revisao` para iniciar a conferência humana pela planilha

### 2026-11-27 — revisão pela planilha (etapa B)

- **Quem fez:** Agente de IA (Claude), a pedido da responsável pelo projeto
- **O que mudou:** comandos `configurar-revisao`, `gerar-revisao` e `aplicar-revisao`; etapas na rotina diária; trava de versão por impressão digital da linha
- **Evidência:** 6 testes novos aprovados (edição simulada como no Excel); suíte 736 aprovados, 1 falha conhecida só na nuvem (sem Tesseract)
- **Próximo passo:** responsável roda `git pull` e `configurar-revisao` no PC; depois, etapa C (grifos)

### 2026-11-26 — planilha CSV diária e coluna de alertas

- **Quem fez:** Agente de IA (Claude), a pedido da responsável pelo projeto
- **O que mudou:** CSV diário completo e público (D-12, `8761a95`); coluna `Motivo_Alerta` (D-13 etapa A, `6448158`)
- **Evidência:** 9 testes do CSV aprovados; gerado no PC da responsável (3.821 linhas no completo, 0 no público)
- **Próximo passo:** etapa B, revisão pela planilha no Drive (Agente de IA)

### 2026-11-26 — criação do diário

- **Quem fez:** Agente de IA (Claude), a pedido da responsável pelo projeto
- **O que mudou:** criado este arquivo `docs/DIARIO.md` com o modelo de registro
- **Evidência:** só documentação; nenhuma regra ou interface alterada
- **Próximo passo:** registrar aqui cada nova etapa, junto com a atualização do `docs/CHECKPOINT.md`
