# Relatório para o Antigravity — Observatório GEDIV

Gerado em 28/11/2026 pelo chat de Resoluções (Claude Code). **Leia este arquivo inteiro e depois, nesta ordem:** `docs/RETOMADA.md` (ordem combinada e "Mudanças no passo a passo"), `AGENTS.md`, `docs/CHECKPOINT.md`, `docs/DECISOES.md` (D-11 a D-17), `docs/BLOQUEIOS.md`.

Rode `git pull` antes de agir: o repositório muda várias vezes ao dia.

## 1. Quem é a responsável e como trabalhar

Profissional de gestão pública, **não desenvolvedora**. Responda em português, com passos numerados e **um comando por bloco**. Execute você mesmo o trabalho técnico. Não publique, não exclua, não mude permissões e não faça deploy sem autorização explícita dela.

## 2. Onde está cada coisa

| O quê | Onde |
|---|---|
| Repositório | `gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV`, branch `claude/loving-goldberg-j5zhoj`. No PC dela: `C:\GEDIV\repo` |
| Dados privados (PDFs, banco, planilhas) | `C:\GEDIV\dados` — **nunca** vão ao Git nem a lugar público |
| Painel privado | `http://127.0.0.1:8000/painel/`, com login, só no PC dela |
| Site público | `https://paineldoepb.centralgestaopublica.com.br` (GitHub Pages, branch `gh-pages`, HTTPS obrigatório) |
| Python | `C:\Users\ylena\AppData\Local\Programs\Python\Python312\python.exe` · Git instalado no disco D |

## 3. O que já está pronto e comprovado (não refazer)

1. **Coleta real a partir do Brasil (P0-1)** — a fonte A União recusa acessos de fora do Brasil (403). A coleta só funciona no PC dela.
2. **Carga de 2026 completa** — 228 edições de 01/01 a 25/11, 11.816 páginas lidas (texto e OCR), 0 erros. Cobertura sem nenhuma lacuna até 23/11.
3. **Classificação GEDIV** — 595 atos, 3.821 decisões vigentes (3.702 originais no painel + 119 de republicações), todas **em conferência**. 157 conflitos abertos.
4. **Coleta automática agendada no PC** (provisória, D-11): tarefas do Windows às **09h04 e 14h04**, sem janela. Piloto de 7 dias: 26/11 a 02/12.
5. **Conta de administradora** criada por ela; painel privado funcionando com os dados reais.
6. **Site público no ar**, com o cabeçalho aprovado (D-14) e **sem nenhum dado**.
7. **Planilha CSV diária** (D-12) e **coluna `Motivo_Alerta`** (D-13 etapa A).
8. **Revisão pela planilha** (D-13 etapa B): `revisao-pendente.xlsx`, aplicada com auditoria e trava de versão.
9. **Publicação preliminar** (D-16): comando pronto e testado; **ainda não executado no PC dela**.

## 4. Decisões vigentes (resumo; o texto completo está em `docs/DECISOES.md`)

- **D-08:** nada vai ao site sem autorização dela. **D-16 abriu uma exceção só para novembro/2026.**
- **D-10:** mudança que altere classificação exige nova `VERSAO_REGRAS`. Regras da GEDIV só por homologação (`homologacoes.json`, hoje vazio).
- **D-11:** executor da coleta é provisório (PC dela); destino: servidor da SEAD ou Oracle São Paulo.
- **D-12:** CSV diário completo (interno) e público (só conferidos, iniciais, matrícula opção B = 3 primeiros dígitos).
- **D-13:** revisão pela planilha no Drive; amostragem aceita; treino por grifos em 20 DOEs; ML só ordena a fila depois de ~200 conferências.
- **D-14:** cabeçalho "Observatório de Dados GEDIV"; nome oficial "Gerência Executiva de Concessão de Direitos e Vantagens".
- **D-15:** escopo = Observatório + página de referência; 16 grupos oficiais; Abono de Permanência provisório em Tempo de Serviço; **não conferir todo o acervo**.
- **D-16:** autorizada a publicação **preliminar** dos agregados de **01/11 a 25/11/2026**, em conferência, com aviso visível, sem nomes, matrículas nem CSV.
- **D-17:** **painel privado mantém todos os dados**; a anonimização vale **só para o público**, e a forma será definida por ela.

## 5. Ordem combinada (não inverter)

1. **Primeiro, ajustar a tela.** Ela vai preencher `docs/modelos/dicionario-e-modelo-revisao.xlsx` (fictício, editável) com a organização correta dos eixos e colunas da GEDIV. Ela suspeita que **os dois eixos foram criados de forma errada**. Nada de reclassificar antes da análise e da aprovação dela.
2. **Depois**, retomar o plano: conferência, treino por grifos, ML de triagem, qualidade por campo, CSV público e executor permanente.
3. **Até o ajuste da tela, não iniciar conferência em massa.**

## 6. O que está pendente agora (em ordem)

| # | Pendência | Quem faz |
|---|---|---|
| 1 | **Publicar o preliminar de novembro:** rodar `exportar-preliminar` no PC e enviar `publicacao/preliminar.json` ao Git | Ela, com apoio de uma IA |
| 2 | **Ligar a revisão pela planilha:** `configurar-revisao` e `gerar-revisao` (já rodados em 26/11) | Feito; falta ela preencher |
| 3 | **Planilha-modelo com os eixos corretos** | Ela |
| 4 | **Painel privado no ar com login** (B-08): escolher entre servidor da SEAD e Oracle São Paulo. Ela quer usar o mesmo domínio, o que exige sair do GitHub Pages | Decisão dela |
| 5 | Piloto de 7 dias da coleta (até 02/12) | Acompanhar o `agendador.log` |
| 6 | Frase-senha do backup cifrado | Ela |
| 7 | Homologações da GEDIV (B-02) e conferência das decisões | Ela |
| 8 | (A) reconciliar listas de edições; (B) páginas "Qualidade e cobertura" e "Referência"; (C) período, fonte, versão das regras e % conferido em toda tela | IA, com esboço aprovado antes |

## 7. Comandos úteis (sempre a partir de `C:\GEDIV\repo`)

Rotina completa, igual à agendada:
```
python -m observatorio.operacao rotina-diaria --dados C:\GEDIV\dados
```
Planilhas CSV e planilha de revisão:
```
python -m observatorio.operacao exportar-csv --dados C:\GEDIV\dados
```
```
python -m observatorio.operacao gerar-revisao --dados C:\GEDIV\dados
```
```
python -m observatorio.operacao aplicar-revisao --dados C:\GEDIV\dados
```
Agregados preliminares para o site (D-16):
```
python -m observatorio.operacao exportar-preliminar --inicio 2026-11-01 --fim 2026-11-25 --dados C:\GEDIV\dados --saida C:\GEDIV\repo\publicacao\preliminar.json
```
Painel privado:
```
python -m observatorio.web --dados C:\GEDIV\dados
```
Conferir o piloto da coleta:
```
Get-Content C:\GEDIV\dados\rotina\agendador.log -Encoding UTF8 | Select-String "=== fim"
```

## 8. Regras que não podem ser quebradas

- **Nada de `C:\GEDIV\dados` no Git**: sem PDFs, banco, CSV com nomes, backups ou senhas.
- **Nada publicado no site** sem autorização expressa dela (D-08; D-16 vale só para novembro/2026).
- **Não contornar o bloqueio da fonte** (sem VPN nem proxy).
- **Não alterar a interface aprovada** (`observatorio/web/unificado/index.html`) sem pedido dela.
- **Regras da GEDIV não são decididas por IA.**
- **Não mexer nas tarefas agendadas** sem pedido dela.
- Rode a suíte de testes antes de qualquer commit: `python -m pytest -q` (hoje: 739 aprovados; 1 falha só em ambiente sem Tesseract, conhecida).

## 9. Como registrar o trabalho (obrigatório)

Ao terminar **cada** etapa:
1. Atualize `docs/CHECKPOINT.md` (data, o que foi feito, o que foi testado, o que falta).
2. Acrescente um registro no topo de `docs/DIARIO.md` (data, quem fez, o que mudou, evidência, próximo passo).
3. Faça commit e push na branch `claude/loving-goldberg-j5zhoj`, **sem dados pessoais**.
4. Se o passo a passo dela mudar, acrescente uma linha na seção **"Mudanças no passo a passo"**, no fim de `docs/RETOMADA.md`.

É por esses arquivos que o chat de Resoluções e o chat de dúvidas acompanham o que você faz. O que ficar só no PC, sem push, ninguém vê.

## 10. Atualização de 29/11/2026 (conferência da planilha de dúvidas)

**Faça `git pull` e releia `docs/DIARIO.md` (entrada de 29/11 sobre a extensão do Chrome) e `docs/CHECKPOINT.md`.**

Estado: o classificador está em `gediv-2026.11.29-5` (`a268275`, `7a2126b`, `dcac4cd`). A extensão do Chrome conferiu ≈460 de 1000 linhas da planilha de dúvidas no Drive (colunas Concorda, Correção, Conferido_no_PDF), sem tocar no Git. **Não use a planilha do Drive nem seus dados no repositório** (nomes e matrículas; repositório público).

O que fazer, em ordem, **sem decidir regra da GEDIV e sem publicar nada**:
1. Rodar `python -m pytest -q` e conferir 770+ aprovados (1 falha só sem Tesseract).
2. Na nuvem (sem dados reais), reproduzir com texto fictício os erros do leitor relatados: lotação no lugar do nome, cargo cortado, só a classe nova lida, nomes colados, zero lido como "O", fim da tabela lido como linha, falso "matrícula ausente" em tabela de Abono (órgão antes da matrícula). Para cada um: teste que falha, correção mínima, teste que passa. Qualquer mudança de classificação exige subir `VERSAO_REGRAS_BASE` (D-10, próximo: `-6`).
3. Não decidir: se resenhas só com DEREH contam como GEDIV; Res. 259; carimbos 275/276/277; 292; 009. Elas dependem da responsável (listadas no DIARIO).
4. Registrar cada etapa em CHECKPOINT, DIARIO e RETOMADA; commit e push na branch; sem dados pessoais.
5. Quando a responsável enviar a planilha preenchida (CSV), propor um comando `aplicar-duvidas` separado, com trava e auditoria, e só rodar com a autorização dela.
