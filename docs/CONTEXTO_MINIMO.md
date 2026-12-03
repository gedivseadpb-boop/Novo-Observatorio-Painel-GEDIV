# Contexto mínimo — leia ISTO primeiro (atualizado em 03/12/2026)

Sem dados pessoais. Para um chat ou agente novo entender o projeto em 5 minutos. Detalhes: `docs/RETOMADA.md`, `docs/CHECKPOINT.md`, `docs/DECISOES.md` (só se precisar de um tema específico) e `docs/DIARIO.md` (histórico).

## 1. O projeto
Observatório GEDIV: lê o Diário Oficial da Paraíba (DOE-PB) de 2026, extrai as decisões da Gerência Executiva de Concessão de Direitos e Vantagens (GEDIV) em **dois eixos** (Progressão Funcional e Tempo de Serviço/Contribuição) e as mostra num painel. Repositório único `gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV`, branch `claude/loving-goldberg-j5zhoj`. Dados privados (PDFs, banco, planilhas) ficam em `C:\GEDIV\dados`, nunca no Git.

## 2. Como trabalhar com a responsável
Gestora pública, **não desenvolvedora**. Português do Brasil, curto, passos numerados, **um comando por bloco** (ou uma linha com `;`). Você executa o trabalho técnico; ela só roda comandos no PC e cola o resultado. Não inventar resultados; separar o que foi testado na nuvem do que foi no PC dela. **Sem merge, deploy, publicação no site, exclusão ou mudança de permissões sem autorização expressa.** Custo zero.

## 3. Quem é quem
- **Resoluções** (Claude Code na nuvem): código, testes, GitHub. Não alcança o PC dela.
- **Dúvidas**: explica e encaminha. **Antigravity** (no PC dela): coleta, backup, tarefas do Windows; também envia ao GitHub. **Extensão do Claude no Chrome**: confere linhas no DOE e preenche planilhas do Drive.
- A ponte entre todos é o repositório (estes documentos). Antes de mexer: `git pull`.

## 4. Regras que não se quebram
- Nada de nomes, matrículas, processos, PDFs, bancos ou senhas no Git (repositório **público**). Link do Drive também não.
- A fonte do DOE só responde do Brasil (403 fora); não contornar. A coleta roda no PC dela (09h04 e 14h04).
- Regras da GEDIV não são decididas por IA: só por homologação (`homologacoes.json`). Mudar classificação exige nova `VERSAO_REGRAS` (D-10). Interface aprovada só muda por pedido dela.
- **Decisões recentes:** TEC. ADM = AST e STF = SFT (homologadas); republicação conta uma vez, com a data do original (D-19); DEREH conta (D-27); **vacância NÃO é da GEDIV (D-40)**; dados dos servidores completos nos arquivos locais (D-36); **ordem expressa D-37: publicizar os dados escondendo só parte da matrícula, mas só com o "pode publicar" dela depois de ver o que vai ao ar**; **Drive padrão = pasta do projeto (D-38)**; **amostra correta = planilha "amostra-conferencia-2026-12-01-CERTO", subpasta Auditorias (D-39)**.

## 5. Estado em 03/12/2026
- 231 edições lidas (06/01 a 28/11); **3.606 decisões**; confiança **ALTA 2.789 e BAIXA 817** (30/11 e 01/12).
- Leitor medido contra 237 linhas conferidas (só dúvidas): Cargo 72→91%, Nível/Classe 68→79%. Causa corrigida: classe em fonte sem mapa `(cid:N)`.
- **Amostra sorteada (30 linhas ALTA) conferida pela extensão: 25 Sim e 5 Não (16,7%).** Dos 5 Não: 1 é falso (republicação, a data do original vale), 2 são o mesmo erro de OCR no número da resenha (0 lido como 1), 2 são cargo/nome errados. Erro real nas ALTA: cerca de 13%. **A confiança ALTA ainda NÃO dispensa conferência.** O limite de erro aceito é decisão dela (ainda não informado).
- Site público: prévia de novembro só com totais (202 registros). Dados com nomes só depois do "pode publicar" dela; o modo "com dados" do site ainda não existe.
- CI do GitHub verde.

## 6. Comandos úteis (a partir de `C:\GEDIV\repo`, depois de `git pull`)
`exportar-csv` · `medir-precisao --arquivo <planilha.xlsx>` · `consolidar-gabarito` · `amostra-auditoria` · `gerar-duvidas` · `mostrar-ato N/AAAA` · `copiar-edicao --data AAAA-MM-DD` · `reler-edicoes --inicio --fim` (depois `executar`) · `cobertura` · `diagnostico-desconhecidos`. Sempre `python -m observatorio.operacao <comando> --dados C:\GEDIV\dados`.

## 7. Pendências, em ordem
1. **Releitura do ano inteiro** (`reler-edicoes` 01/01 a 30/11 + `executar` + `exportar-csv`, cerca de 1h30): resultado ainda não recebido; deve reduzir os 530 "nível/classe não lido".
2. Ela define o **limite de erro** da amostra e decide se a ALTA passa por amostragem.
3. Alerta para número de resenha com OCR trocado (0→1) ainda não existe.
4. Resenhas 212, 237, 175, 238, 185 e 234 (divergências) precisam do texto ou do PDF.
5. Modo de publicação "com dados" do site (D-37); painel privado fora do PC; verificar 4 edições possivelmente ausentes (31/03, 23/04, 11/09, 23/09); homologações restantes (Educação→MAG, Lei 12.455→GPC); K1 a K11 da Consulta reduzida.
