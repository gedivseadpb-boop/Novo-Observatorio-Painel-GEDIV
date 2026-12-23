# Handoff para continuidade (Claude / Antigravity) — 29/11/2026

**Repositório:** `gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV` · **Branch:** `claude/loving-goldberg-j5zhoj`
**Último commit de código:** `fefd333` · **Versão de regras vigente:** `gediv-2026.11.29-7+AST+SFT`
**Sem dados pessoais neste arquivo.**

---

## 1. O que foi feito e verificado em 29/11/2026

1. **D-26 (`4f1133e`) — Escopo focado nos 2 eixos homologados:**
   - `PORTARIA`, `ATO_NORMATIVO`, `ALTERACAO_LEI` e `TEMA_FORA_DOS_EIXOS` ocultos na tela (`outras_publicacoes` / `_resumo_outras_publicacoes`) e em `gerar-duvidas`, sem apagar nada do SQLite (`incluir_ocultas=True` preserva tudo para seções futuras).
   - Permanecem visíveis: Progressão Funcional, Tempo de Serviço/Contribuição (inclusive Abono de Permanência) e avisos `REPUBLICADO_POR_INCORRECAO`.

2. **Correção dos 7 erros do leitor da conferência (`4f1133e`, `gediv-2026.11.29-6`):**
   - Lotação antes/colada à matrícula sem falso `"matrícula ausente"` em Abono; bordas verticais da tabela (`|`, `[`, `]`, `!`); cargos `ASSESSOR` / `PRESTACAO DE SERVICO` / `ADMINISTRAT` e limpeza de ruído OCR; classe anterior preservada com traço de grade e rejeição de pares fora de `A–F`; separação conservadora de prenomes colados; zero lido como `"O"` em matrícula, dias/períodos e OCR de processo; delimitação do fim da resenha antes de portarias/órgãos vizinhos.
   - Testes fictícios em `tests/test_erros_leitor_extensao.py`.

3. **D-27, D-28 e D-29 (`a8ba008`, `gediv-2026.11.29-7`):**
   - **D-27 (DEREH/GEDIV):** DEREH é superior à GEDIV na SEAD; atos dos 2 eixos homologados que citam só DEREH podem ser contados, mantendo o foco na GEDIV e a marcação `NAO_EXPRESSO` para auditoria.
   - **D-28 (`"republicação"` completa + `N/A`):** reconhecedor cobre todas as flexões de `"republicação"` (sem capturar `"República"`); republicações com data original vão para o filtro com a data original; republicações sem data original recebem `"N/A"` em `data_original`, em `Outras publicações` e na coluna `Data_Original_Republicacao` da planilha diária.
   - **D-29 (planilha diária `.xlsx` com listas em colapso + `aplicar-duvidas`):**
     - `observatorio/painel/exportacao.py` suporta `<dataValidations>` OOXML nativo (listas suspensas sem dependências externas).
     - `gerar-duvidas` gera `duvidas-do-dia-AAAA-MM-DD.xlsx` (com `Impressao_Digital`, `Data_Original_Republicacao`, listas suspensas em `Concorda`, `Acao`, `Consultei_PDF`, `Campo_Corrigido`, e coluna livre `Motivo`) além dos CSVs anteriores.
     - Novo comando `aplicar-duvidas --arquivo <planilha> --autor <usuario> --dados <pasta>` com trava de `Impressao_Digital` e trilha de auditoria via `observatorio.revisao.servico` (**nunca rodar na base real sem autorização expressa da responsável**).
   - Testes fictícios em `tests/test_duvidas_planilha_e_republicacao.py`.

4. **Reclassificação local executada com autorização (29/11/2026):**
   - Base local reclassificada em `gediv-2026.11.29-7+AST+SFT`: **231** edições (06/01/2026 a 28/11/2026), **576** atos, **4.109** decisões, **19** eventos, **35** outras publicações (**11** visíveis após D-26), **0 erros**.
   - `gerar-duvidas` gerou a planilha diária `.xlsx` na pasta privada de exportação: **246** grupos no resumo (**2.278** decisões em dúvida, sendo **2.084** apenas o aviso `"apenas DEREH"`).

5. **D-30 (`ab7f39e`, `429dc77`, `fefd333`) — Seção `"Processos (planilha)"`:**
   - Módulo `observatorio/processos/planilha.py` (banco próprio privado `processos.sqlite3`, fora do Git): importação acumulativa de Excel/CSV sem duplicar processos, histórico de campos alterados, vínculo automático com resenhas publicadas no DOE, reconhecimento de colunas por sinônimos + colunas extras preservadas, modelo vazio `.xlsx`.
   - Rotas em `observatorio/web/servidor.py`: `GET /api/processos`, `GET /api/processos/historico`, `GET /api/processos/modelo.xlsx`, `POST /api/admin/processos/importar`.
   - **Segurança:** invisível no modo público; importar exige conta nominal **admin** logada **e** reconfirmação de **usuário + senha** no envio (`Contas.confirmar`), com bloqueio por tentativas erradas e auditoria de sucessos e recusas.
   - **Interface (`scripts/construir_painel_unificado.py` → `observatorio/web/unificado/index.html`, 0 cores novas):**
     - Cartão **`Processos (planilha)`** na faixa de indicadores (somente após login gerencial).
     - **Corpo do cartão não é clicável**; a ação ocorre **exclusivamente no pequeno ícone de upload** no canto superior direito (visível só para `admin`), que abre a janela de login/senha + upload do Excel.
   - Testes fictícios em `tests/test_processos_planilha.py` + teste visual no navegador em base de demonstração.

---

## 2. Estado dos testes verificados

- `python -m pytest -q`: **807 aprovados**, 14 pulados (dados privados), **0 falhas**.
- `npm test`: **5/5 aprovados** (acessibilidade estrutural do Painel Unificado).
- Verificação de paleta: **240 cores HEX originais, 0 cores novas**.
- Site público: **intocado** (continua em `"Dados oficiais em validação"`, sem publicação).

---

## 3. O que ficou pendente / depende da responsável (em ordem)

1. **Excel-modelo real da seção `Processos` (previsto para 30/11/2026):** a responsável vai enviar o modelo real de colunas para ajustar os sinônimos em `observatorio/processos/planilha.py` se necessário e importar a planilha real pelo ícone de upload.
2. **Rótulo `"Registros extraídos"` / `"· extraídos"` nos cartões:** a responsável questionou quem autorizou esses rótulos (estavam no código desde o commit inicial de migração `45742fa`, aparecendo no escopo `"Em conferência"`). Aguarda confirmação dela se quer remover `"extraídos"` para mostrar sempre `Decisões`, `Deferidos` e `Indeferidos`.
3. **Aviso `"só DEREH"` na planilha de dúvidas:** **2.084** das **2.278** linhas em `duvidas-do-dia-2026-11-29.xlsx` aparecem apenas por citarem só a DEREH. Como D-27 autorizou contar itens dos 2 eixos citando só a DEREH, aguarda um `"sim"` dela para deixar esse aviso fora da planilha de dúvidas (mantendo `NAO_EXPRESSO` no banco para auditoria).
4. **Conferência da planilha diária `.xlsx` e aplicação auditada:** após a responsável revisar a planilha diária e autorizar expressamente, rodar `aplicar-duvidas`.
5. **Demais itens do roadmap:** acompanhar piloto de 7 dias da coleta (26/11 a 02/12), migrar para executor permanente no Brasil (D-11), configurar frase-senha do backup cifrado e decidir questões normativas pontuais ainda abertas (Res. 259, carimbos das Res. 275/276/277, seções futuras de Portarias e Atos Normativos).

---

## 4. Regras obrigatórias de continuidade

- A responsável é gestora pública (não desenvolvedora): português simples, passos numerados, **um comando por bloco**.
- **Nunca** colocar dados pessoais em respostas, código, testes, docs ou Git; **nunca** tocar na pasta privada de dados sem pedido explícito dela.
- **Nunca** fazer merge, deploy, publicação no site, exclusão ou mudança de permissões sem autorização expressa.
- **Nunca** alterar a interface aprovada (`observatorio/web/unificado/index.html`) sem pedido explícito; qualquer mudança nela passa por `scripts/construir_painel_unificado.py` mantendo **0 cores novas**.
- Antes de qualquer commit: `git pull`, rodar `python -m pytest -q` (ou `unittest`) e `npm test`, e atualizar `docs/CHECKPOINT.md` e `docs/DIARIO.md`.
