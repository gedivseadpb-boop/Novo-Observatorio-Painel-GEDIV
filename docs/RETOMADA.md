> **DESATUALIZADO (aviso de 23/12/2026):** este arquivo é de novembro e fica só como histórico. O estado atual está em `docs/versao-unica/LEIA-PRIMEIRO.md`.

# Retomada do trabalho (para Antigravity, Claude, Codex ou outra IA)

Atualizado em 28/11/2026. Leia este arquivo inteiro antes de agir. **Para o Antigravity (ou outra IA que entre agora), leia primeiro `docs/RELATORIO_ANTIGRAVITY.md`**, que resume tudo. Depois leia, nesta ordem: `AGENTS.md`, `docs/CHECKPOINT.md`, `docs/DECISOES.md` (D-11) e `docs/BLOQUEIOS.md`.

## ORDEM COMBINADA COM A RESPONSÁVEL (27/11/2026) — leia antes de agir
1. **Primeiro: ajustar a tela.** A responsável vai preencher a planilha-modelo `docs/modelos/dicionario-e-modelo-revisao.xlsx` (dados fictícios, editável) com a organização correta dos eixos, colunas e categorias da GEDIV. A IA analisa a viabilidade, propõe as mudanças nas regras (nova versão, com homologação dela) e na interface, e implementa só com a aprovação dela.
2. **Só depois: retomar o plano e o passo a passo** já registrados: conferência das decisões (planilha de revisão, etapa B pronta), treino por grifos (C), ML de triagem (D), qualidade por campo (E), CSV público com nível de conferência (F), piloto da coleta e executor permanente (D-11).
3. **Até o ajuste da tela:** não iniciar a conferência em massa, porque os eixos podem mudar.

## Quem é a responsável
Profissional de gestão pública, **não desenvolvedora**. Responda em português, com passos numerados e um comando por bloco. Execute você mesmo o trabalho técnico. Não publique, não exclua e não mude permissões sem a autorização dela.

## Onde está cada coisa
- **Repositório oficial:** https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV (branch padrão `claude/loving-goldberg-j5zhoj`). No computador da responsável: `C:\GEDIV\repo`.
- **Dados privados (PDFs, banco, registros):** `C:\GEDIV\dados`. **Nunca** vão para o Git nem para lugar público.
- **Site público:** https://paineldoepb.centralgestaopublica.com.br, no estado "Dados oficiais em validação" (sem dados). Publicar dados reais exige a autorização dela.
- **Python:** `C:\Users\ylena\AppData\Local\Programs\Python\Python312\python.exe`. **Claude Code:** `C:\Users\ylena\.local\bin\claude.exe`. **Git:** instalado (disco D).

## O que já está comprovado (não refazer)
1. **Coleta real a partir do Brasil (P0-1):** edição de 25/11/2026 baixada íntegra, lida e classificada (`docs/evidencias/aquisicao-2026-11-25/prova-p0-1-pc-responsavel.json`).
2. **Coleta automática agendada no PC (provisória, D-11):** tarefas `ObservatorioGEDIV-Coleta-0904` e `-1404` no Agendador do Windows, sem janela; primeira execução com código 0. **Piloto de 7 dias: 26/11 a 02/12/2026.**
3. **Site no domínio próprio, com HTTPS obrigatório**, sem dados fictícios.

## Próxima tarefa: painel completo com dados reais, só no computador (não publicar)
Rode no PowerShell, em `C:\GEDIV\repo`, **fora das 09h04 e 14h04** (horários da coleta agendada), verificando cada etapa:

1. **Carga do ano direto da fonte oficial, mês a mês** (o coletor não baixa de novo o que já tem; pode parar e retomar à vontade):
```
1..11 | ForEach-Object { $i = Get-Date -Year 2026 -Month $_ -Day 1; $f = if ($_ -eq 11) { Get-Date } else { $i.AddMonths(1).AddDays(-1) }; python -m observatorio.operacao coletar-intervalo --inicio $i.ToString('yyyy-MM-dd') --fim $f.ToString('yyyy-MM-dd') --dados C:\GEDIV\dados }
```
2. **Leitura e classificação** (demorado: OCR). Retomável com `--refazer-pendentes`:
```
python -m observatorio.operacao executar --dados C:\GEDIV\dados
```
3. **Cobertura do ano** (relatório sem dados pessoais):
```
python -m observatorio.operacao cobertura --inicio 2026-01-01 --fim 2026-11-26 --dados C:\GEDIV\dados --saida C:\GEDIV\cobertura-2026.json
```
4. **Conta de administradora:** a responsável digita a senha; nunca escolha nem veja a senha dela.
```
python -m observatorio.web.usuarios --dados C:\GEDIV\dados criar ylena --nome "Ylena" --papel admin
```
5. **Abrir o painel** (deixar a janela aberta) e acessar http://127.0.0.1:8000/painel/ → "Acesso da gerência":
```
python -m observatorio.web --dados C:\GEDIV\dados
```
   Se aparecer "O painel NÃO foi aberto: a porta 8000 deste computador já está em uso.", é outra janela do painel ainda aberta (às vezes com versão antiga): feche-a, ou copie o comando do PowerShell que a própria mensagem mostra, e rode de novo o comando acima.

**Como saber se deu certo:** a cobertura mostra os dias COMPLETO ou SEM_PUBLICACAO_LISTADA (os 3 últimos dias ficam BAIXADO_SEM_VARREDURA_COMPLETA, o que é normal: janela de suplementos); o painel abre com os números reais na área da gerência; as decisões aparecem como "em conferência".

## Regras que não podem ser quebradas
- **Não usar os PDFs do Google Drive** (pastas "Coleta automática DOE-PB (robô)" e "Acervo ... 18-11-2026"): a decisão é refazer tudo direto da fonte oficial.
- **Não publicar dados reais no site** nem enviar `C:\GEDIV\dados` ao GitHub. O site só recebe indicadores agregados e conferidos, por promoção auditada, com a autorização dela.
- **Não contornar o bloqueio da fonte** (sem VPN ou proxy): a coleta só funciona a partir do Brasil.
- **Não mudar a interface aprovada** (`observatorio/web/unificado/index.html`).
- **Regras da GEDIV (grupos, equivalências) não são decididas por IA:** só via `observatorio/gerencias/gediv/homologacoes.json`, com o ato de homologação.
- **Não mexer nas tarefas agendadas** sem pedido dela. Robô de Apps Script do Drive: sugerido desativar (`removerAgendamentos`); a decisão é dela.

## Pendências registradas (em ordem)
1. Terminar a "Próxima tarefa" acima e guardar o resumo (sem dados pessoais) em `docs/evidencias/`.
2. Acompanhar o piloto: `Get-Content C:\GEDIV\dados\rotina\agendador.log -Encoding UTF8 | Select-String "=== fim"` (esperado: 14 execuções até 02/12).
3. Trocar o executor provisório (PC) pelo definitivo (máquina gratuita da Oracle em São Paulo ou da SEAD), conforme D-11.
4. Configurar a frase-senha do backup cifrado (`docs/OPERACAO.md` §5).
5. Homologações da GEDIV (B-02) e conferência das decisões na tela de revisão.

## Ao terminar cada etapa
Atualize `docs/CHECKPOINT.md` (data, o que foi feito, evidência) e faça commit sem dados pessoais. Se não puder fazer commit, entregue à responsável o texto pronto para colar aqui na próxima sessão.

## Mudanças no passo a passo (leia isto para atualizar o documento da responsável)
- **26/11/2026 — Planilha CSV diária (D-12):** depois de `git pull`, a rotina das 09h04 e 14h04 também gera `C:\GEDIV\dados\exportacao\observatorio-completo.csv` (interno) e `observatorio-publico.csv` (só conferidos). Gerar na hora: `python -m observatorio.operacao exportar-csv --dados C:\GEDIV\dados`.
- **26/11/2026 — Coluna `Motivo_Alerta` (D-13, etapa A):** a planilha completa traz, em cada linha, o motivo para conferir (processo ou matrícula fora do padrão, página lida por OCR, possível duplicidade, conflito etc.). **Como usar:** no Excel, filtre `Motivo_Alerta` para ver primeiro as linhas com alerta. Linha sem alerta não está garantida; só não disparou nenhuma regra.
- **27/11/2026 — Revisão pela planilha (D-13, etapa B):** a rotina gera `C:\GEDIV\dados\revisao\revisao-pendente.xlsx` (só pendentes, as com alerta primeiro) e, na coleta seguinte, aplica o que a responsável preencheu, com auditoria. **Uma vez:** `python -m observatorio.operacao configurar-revisao --autor ylena --dados C:\GEDIV\dados`. **Como preencher:** Acao (Confirmar, Corrigir ou Rejeitar), Consultei_PDF = SIM, e para Corrigir: Campo_Corrigido e Valor_Corrigido; Justificativa com 5 letras ou mais. **Resultado:** relatório `revisao-relatorio-*.csv` na mesma pasta (aplicadas e recusadas, com o motivo). Para usar pelo Drive, sincronize a pasta `revisao` com o Google Drive para computador e edite o .xlsx sem converter. Inclusão de decisão omitida continua pela tela.
- **28/11/2026 — Cabeçalho e site (D-14):** painel e site com "Observatório de Dados GEDIV"; a faixa azul de aviso no topo do site foi removida (o estado "Dados oficiais em validação" segue na própria tela).
- **28/11/2026 — Escopo e conferência (D-15):** não conferir todo o acervo; conferir os 20 DOEs de treino e, no resto, só o que tiver alerta, mais uma amostra. Abono de Permanência provisório em Tempo de Serviço, até a confirmação dela.
- **29/11/2026 — Seleção das 20 edições de treino (D-13):** `python -m observatorio.operacao selecionar-treino --dados C:\\GEDIV\\dados` mostra as 20 edições mais difíceis (OCR, alertas, conflitos, campos faltando), no máximo 3 por mês, só com números e datas. Grava `C:\\GEDIV\\dados\\treino\\selecao-treino.json` (privado). Depois, a responsável confere uma edição por vez com o Claude.
- **29/11/2026 — Ficha completa de cada edição de treino (D-18):** depois de `selecionar-treino`, `python -m observatorio.operacao ficha-treino --dados C:\\GEDIV\\dados --limite 1` mostra a edição 1 com todos os dados (nome, matrícula, processo, trecho lido, alertas) e grava `treino\\ficha-01.txt`. Só no PC dela. Troque o número para ver as outras.
- **29/11/2026 — Abrir a edição de treino (ficha + PDF):** `python -m observatorio.operacao abrir-treino --dados C:\\GEDIV\\dados --limite 1` abre a ficha completa no Bloco de Notas e o PDF no navegador, na página da 1ª decisão com alerta. O PDF é copiado para `C:\\GEDIV\\dados\\treino` (privado). Troque o número para as outras edições.
- **29/11/2026 — Homologação "Técnico Administrativo = AST" (D-19):** depois de `git pull`, a próxima rotina (ou `python -m observatorio.operacao executar --dados C:\\GEDIV\\dados`) **reclassifica as 228 edições** com a nova versão das regras (`+AST`). Efeito esperado: o alerta "grupo pendente" some nas resenhas de Técnico Administrativo (ex.: Resenha 174). Nada conferido é perdido. Rodar fora das 09h04 e 14h04.
- **29/11/2026 — Republicação conta uma vez, classe lida, carimbo tolerante (D-19):** depois de `git pull`, rode `executar` (reclassifica, sem OCR) e depois `python -m observatorio.operacao relatorio-republicacao --dados C:\\GEDIV\\dados` (só contagens). Compare "decisoes_contadas_apos_consolidar" com os 3.702 que o painel mostrava. Esperado: `decisoes_duplicadas_apos_consolidar` = 0; as 47 resenhas em mais de uma edição passam a contar uma vez, datadas da publicação original; a coluna de classe passa a mostrar o destino (E, D, B) nas resenhas de Técnico Administrativo.
- **29/11/2026 — Homologação "STF = SFT" (D-19):** junto com "Técnico Administrativo = AST", a versão das regras vira `+AST+SFT`; o `executar` reclassifica as edições e os atos com "STF" (e enquadramento fiscal) passam a ter o grupo SFT.
- **29/11/2026 — Progressão Horizontal em romanos e com todos os níveis (D-22):** depois de `git pull`, rode `executar` (reclassifica, sem OCR): os níveis horizontais passam a ser gravados em romano (NÍVEL 4 = IV) e a aba Progressão Horizontal mostra o cartão "Progressões Horizontais (níveis)" com a escala I a X completa e, separado, o que ficou sem nível lido (indeferidas, deferidas sem nível lido, publicadas em classes).
- **29/11/2026 — Seção Outros e carimbo logo abaixo da tabela (D-23):** depois de `git pull`, `executar` reclassifica (versão `gediv-2026.11.29-4`). A Resenha 473/2026 e as semelhantes passam a ser reconhecidas como republicadas (inclusive "REPUBLICAR POR INCORREÇÃO" depois do "Publique-se"); a aba Outros mostra o tipo certo e sem "Deferido" nos avisos. Para conferir: `diagnostico-desconhecidos` e olhar `6_outros_publicacoes`.
- **29/11/2026 — Portarias e Atos ocultos em Outros (D-24):** depois de `git pull` e de reabrir o painel, a aba Outros deixa de listar Portarias e Atos normativos (exceto Portaria de Abono de Permanência). Os dados **não foram apagados**; ficam guardados para as futuras seções próprias.
- **Próximas mudanças previstas (ainda não feitas):** seções próprias do site para Portarias e para Atos normativos; (A) reconciliar as listas de edições (224, 228, 229, 232) e propor uma data de corte; (B) esboços das páginas "Qualidade e cobertura" e "Referência (grupos e leis)"; (C) período, fonte, versão das regras e % conferido visíveis em toda tela; treino por grifos (etapa C do D-13).
- **29/11/2026 — Resenha 415/2026 (D-25):** o PDF foi lido como "PROGRESSÃO , FUNCIONAL VERTICAL" (vírgula perdida) e o ato caiu em Outros. O reconhecedor do assunto agora tolera pontuação no meio (versão `gediv-2026.11.29-4`). Depois de `git pull`, rodar `executar`; conferir a 415 com `mostrar-ato 415/2026`.
- **29/11/2026 — Planilha de dúvidas (resumo por resenha) e conferência pela extensão:** `gerar-duvidas` gera `duvidas-resumo-por-resenha.csv` (responder este: uma resposta vale para o grupo) e `duvidas-para-conferir.csv` (detalhe). `variacoes-tec` lista as variações de TEC. ADM. A responsável colou o relatório da extensão do Chrome (≈460 de 1000 linhas conferidas); ver `docs/DIARIO.md` e `docs/RELATORIO_ANTIGRAVITY.md` seção 10.
- **29/11/2026 — Atos, normas e alteração de lei fora por enquanto (D-26):** por decisão da responsável, ficam ocultos por enquanto `PORTARIA`, `ATO_NORMATIVO`, `ALTERACAO_LEI` e `TEMA_FORA_DOS_EIXOS`, permanecendo visíveis apenas as publicações já homologadas dos 2 eixos (inclusive Abono de Permanência e avisos de republicação por incorreção). Nada foi apagado do banco.
- **29/11/2026 — Correção dos 7 erros do leitor (`gediv-2026.11.29-6`, D-10):** reclassificação executada na base local com `gediv-2026.11.29-6+AST+SFT` (231 edições, 576 atos, 4.109 decisões, 0 erros de leitura).
- **29/11/2026 — Seção "Processos (planilha)" (D-30) e handoff consolidado:** depois de `git pull` e de reabrir o painel (`python -m observatorio.web --dados C:\\GEDIV\\dados`), entre na área da gerência: aparece o cartão "Processos (planilha)" (corpo não clicável; **upload exclusivo pelo pequeno ícone no canto superior direito**, só para conta admin, pedindo arquivo + usuário + senha de novo). Pode enviar a lista completa todo dia: não duplica. Resumo completo para retomada por qualquer IA em `docs/HANDOFF_CLAUDE_2026-11-29.md`. O modelo real de Excel chega em 30/11.
- **30/11/2026 — Backup cifrado (D-33), regra de documentos (D-34), rotina para PC desligado (D-35) e dados completos sem anonimização (D-36):**
  - Backup diário leve (`--leve`, sem `acervo/`) ativo em `C:\GEDIV\backups` (retenção em simulação na 1ª semana); conferência semanal: `python -m observatorio.operacao verificar-backup --pasta C:\GEDIV\backups`. Guia completo em `docs/RECUPERACAO.md`.
  - Tarefas do Windows atualizadas com `StartWhenAvailable=true` e gatilho extra ao fazer logon (+5 min); rotina recupera todas as lacunas pela cobertura.
  - **D-36 (revisa D-17):** dados dos servidores entram completos (como publicados no DOE) nos CSVs, planilhas e painel; chat e `docs/` seguem sem dados pessoais.
  - Entregáveis prontos para a gerente (01/01 a 30/11/2026): `C:\GEDIV\dados\exportacao\observatorio-completo.csv` (3.606 decisões), `C:\GEDIV\dados\revisao\revisao-pendente.xlsx` (3.606 linhas) e `C:\GEDIV\dados\exportacao\duvidas-do-dia-2026-11-30.xlsx`.
- **29/11/2026 — D-27, D-28 e Planilha diária `.xlsx` com listas em colapso + `aplicar-duvidas` (`gediv-2026.11.29-7`):** `classificador.py` e `republicacao.py` leem por completo `"republicação"` e suas flexões, colocam a data original no filtro quando existe e marcam `N/A` quando ausente (D-28); DEREH reconhecida como superior à GEDIV na SEAD com foco nos 2 eixos (D-27); `gerar-duvidas` passa a gerar `duvidas-do-dia-AAAA-MM-DD.xlsx` com listas suspensas (`Concorda`, `Acao`, `Consultei_PDF`, `Campo_Corrigido`) e coluna livre `Motivo`; novo comando `aplicar-duvidas --arquivo <planilha> --autor <usuario> --dados <pasta>` aplica respostas com trava de `Impressao_Digital` e trilha de auditoria (só rodar na base real com autorização expressa da responsável).

## Quem é quem (leia primeiro se você é um chat novo)
- **Resoluções** (Claude Code na nuvem): mexe no código, testa e envia ao GitHub; não alcança o PC dela.
- **Dúvidas** (outro chat): explica, organiza e encaminha pedidos ao de Resoluções.
- **Antigravity** (no PC dela): faz o que depende da máquina dela e também envia ao GitHub.
- **A ponte é o repositório** (`CHECKPOINT`, `RETOMADA`, `DIARIO`, `DECISOES`): o que não está lá, o outro chat não sabe. Resumo do dia: `docs/RESUMO_FIM_DO_DIA_2026-11-30.md`.

- **30/11/2026 — Fim do dia:** site com prévia de novembro só totais; 3.606 decisões; CI verde; leitor melhorou (Cargo 90,9%, Nível/Classe 79,0%); amostra de 30 linhas ALTA para ela conferir amanhã. **Amanhã, em ordem:** (1) colar o resultado da releitura do ano; (2) conferir a amostra e informar o limite de erro; (3) "pode publicar" só se quiser publicar dados.

## Comando guardado para amanhã (01/12/2026) — NÃO executar antes do pedido dela
Texto guardado como a responsável enviou (30/11/2026, chegou cortado no fim):

> Leia docs/RETOMADA.md e docs/CHECKPOINT.md e suba o painel privad

- **Leitura provável:** "…e suba o painel privado" (o texto terminou em "privad"). Ao receber o pedido amanhã, confirmar com ela o que "subir" significa (ligar o painel local em `http://127.0.0.1:8000/painel/` ou colocar o painel privado no ar fora do PC, que ainda está em estudo: Google Drive ou Cloudflare Access) antes de agir.
- **Não fazer sem autorização dela:** deploy, mudança de DNS ou infraestrutura, e publicar dados no site.

- **01/12/2026 — D-37 (ordem expressa):** publicizar os dados como no DOE, escondendo apenas parte da matrícula (3 primeiros dígitos visíveis, opção B, salvo outro padrão que ela escolha). **Nada foi publicado.** Antes do deploy: mostrar a ela o que irá ao ar e aguardar o "pode publicar" (D-36). O modo de publicação "com dados" ainda não existe no pacote do site (hoje ele recusa nome e matrícula).

- **01/12/2026 — D-38 (Drive padrão):** tudo que for criado no Drive vai para a pasta do projeto (subpastas `backups`, `documentos`, `Auditorias`, `Planilhas`, `DOCS GERADOS YLENA`). O link da pasta não fica no repositório público: está no documento consolidado do Drive (aba "Links"). Pergunte a ela se um chat novo não o tiver.

- **01/12/2026 — D-39 (documento correto):** a amostra de conferência é a planilha nativa **"amostra-conferencia-2026-12-01-CERTO"** (subpasta Auditorias do Drive). Não use o `.xlsx` sem "-CERTO" nem o `amostra-auditoria-D15-2026-11-30.xlsx`. Respostas só nas colunas Q, R e S. Conferência em andamento pela extensão do Chrome; depois: `consolidar-gabarito` e `medir-precisao`.

- **01/12/2026 — D-40:** vacância NÃO é da GEDIV (fora dos dois eixos, fora de "Outros" e dos indicadores). O classificador já a exclui (`fora_escopo` VACANCIA). Se uma linha de vacância aparecer numa conferência, marcar como erro.
