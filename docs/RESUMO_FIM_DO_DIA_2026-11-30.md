# Resumo do fim do dia — 30/11/2026

Sem dados pessoais. Versão oficial: este arquivo, no repositório. Cópia de leitura em `C:\GEDIV\documentos` (D-34).

## 1. Onde estamos
- **Site público no ar** com a prévia de novembro (01/11 a 25/11), **só totais**: 202 registros agregados, publicação manual feita às 22h03 (UTC), commit `c08b31a`. Nada de nomes, matrículas ou processos no site.
- **Base de 2026:** 231 edições lidas (06/01 a 28/11), sem erro de leitura. **3.606 decisões** na visão final (4.103 brutas, menos cópias e republicações unificadas, D-19). Confiança **ALTA 2.841** e **BAIXA 765**. Planilha de dúvidas informada pelo chat de Dúvidas com **2.492 linhas** (a maior parte só por citar a DEREH).
- **Dados dos servidores completos nos arquivos locais, sem anonimização** (D-36, revisa D-17). O que vai ao site público continua dependendo do "pode publicar" dela, e eu mostro a ela o que irá ao ar antes.
- **CI do GitHub (Testes, Python 3.11 e 3.13) verde** desde `7a5bdc3`: um erro de sintaxe do 3.11 e 5 testes do pacote vazio foram corrigidos.

## 2. Leitor: o que melhorou (medido no PC dela, 237 linhas conferidas, só dúvidas)
| Campo | Antes | Agora |
|---|---|---|
| Cargo | 72,1% | 90,9% |
| Nível/Classe | 68,0% | 79,0% |
| Servidor | 89,8% | 91,7% |
| Divergências abertas | 119 | 81 |
- Causa principal: a letra da classe de origem vinha em fonte sem mapa de caracteres (`(cid:36)` = A). O leitor agora a decodifica. A releitura aceita página por página.
- **Pendente de causa:** resenhas 212 (nível horizontal vazio), 237, 175, 238, 185 e 234. Precisam do texto ou do PDF das edições.
- **Releitura do ano inteiro** (para reduzir os 530 "nível/classe não lido"): comando enviado a ela; resultado ainda não recebido.

## 3. Confiança por linha e amostra de conferência (D-13/D-15)
- A coluna `Confianca` (ALTA ou BAIXA) está no CSV completo. Nas linhas conferidas, ALTA teve 99,4% de linhas 100% corretas e BAIXA 28,3% (amostra enviesada: só dúvidas de abril e maio).
- **Amostra sorteada de 30 linhas ALTA** (semente fixa 20261130), planilha `.xlsx` com aba "Resultado" (taxa de erro e decisão). Gerada pelo comando `amostra-auditoria` (`C:\GEDIV\dados\revisao\`). O chat de Dúvidas informou outra versão (`amostra-auditoria-D15-2026-11-30.xlsx`). **Conferência pela responsável: amanhã.**
- **O limite de erro que decide se as linhas ALTA passam por amostragem é dela** e ainda não foi informado.

## 4. O que ela precisa fazer amanhã
1. Rodar o resultado da releitura do ano (se ainda não rodou) e colar o resultado no chat de Resoluções.
2. Conferir a amostra de 30 linhas (Sim/Não) e escolher o limite de erro na aba "Resultado".
3. Dizer "pode publicar" só se quiser publicar dados no site (e ler antes o que irá ao ar).
4. Itens antigos: confirmar as 3 tarefas do Windows, guardar a 2ª cópia da frase-senha, homologações restantes da GEDIV, decidir o painel privado fora do PC (opções a estudar: Google Drive ou Cloudflare Access), atualizar o resumo da gerência (3.606).

## 5. Papel de cada chat
- **Chat de Resoluções (este, Claude Code na nuvem):** é quem **mexe no código**, corrige o leitor, escreve os testes e envia ao GitHub. Não alcança o computador dela: ela roda os comandos e cola o resultado.
- **Chat de Dúvidas:** é quem **tira dúvidas**, explica, organiza pedidos e encaminha para o de Resoluções.
- **Antigravity (no PC dela):** roda no computador dela, faz o que depende da máquina (coleta, backup, tarefas do Windows, painel local) e também envia ao GitHub.
- **A ponte entre todos é o repositório:** `docs/CHECKPOINT.md`, `docs/RETOMADA.md`, `docs/DIARIO.md` e `docs/DECISOES.md`. O que não está lá, o outro chat não sabe.
