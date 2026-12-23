# VERSÃO ÚNICA do Observatório GEDIV — leia primeiro

Atualizado em 23/12/2026. Este arquivo vale mais que `docs/RETOMADA.md` e `docs/CHECKPOINT.md`, que são de novembro e ficam só como histórico.

## O que é
Uma cópia de teste só do código, na nuvem. Toda melhoria entra aqui, com a documentação atualizada junto, e nenhuma mudança pode piorar o que já funcionava.

## De onde veio
- Base: pacote `GEDIV-PILOTO-10D-retorno-claude-r4.zip`, de 23/12/2026, SHA-256 `bba3c8ab21b9c2d255cb331792435808cb85885d6b8b5b823c96a40028a62a60` (ANE-32 do Documento Único). É a versão mais nova e mais completa achada no Drive: já contém o código de janeiro (base `6338852`), as correções de dezembro e a revisão independente (12 pontos, ERR-29).
- Commit da cópia privada de origem: `447b8b82060d19a8ad4d4abe032312674509c62e`.
- Pacotes mais antigos (v3, v4, patches 0013-0019, BASTAO_DOT, SNAPSHOT, Candidata V7) ficam no Drive como histórico. Não usar como ponto de partida.

## Situação dos testes (nesta nuvem, 23/12/2026)
| Rodada | Testes | Passaram | Falharam | Pulados |
|---|---|---|---|---|
| Base r4, sem mudança | 1.330 | 1.291 | 1 (erro: exigia o pytesseract) | 38 |
| Versão única | 1.330 | 1.292 | 0 | 38 |
| r6 (nuvem com Tesseract) | 1.331 | 1.319 | 0 | 12 |
| r7 (nuvem com Tesseract) | 1.418 | 1.406 | 0 | 12 |

O r7 traz a revisão CC-REV-01: os consertos estão em `MUDANCAS.md`, um commit para cada. As 245 decisões e os 2 eventos de janeiro saíram idênticos ao r6. Não foi testado com PDFs reais, navegador nem produção. A versão do leitor e a das regras não mudaram.

**Antes de qualquer subida ao GitHub:** o histórico do Git deste pacote (commits anteriores ao CC-14) ainda guarda nome, matrículas e números de processo reais. Subir só os arquivos, sem o histórico.

Os 38 pulados dependem de Tesseract, PDFs oficiais ou navegador, que esta nuvem não tem. Eles não provam nem reprovam a leitura real; a prova real continua sendo o comando de `scripts/piloto_10d/README.md` com os PDFs. Para as 50 verificações, copie `prova-foto.json` e `conferencia-dot.csv` do pacote r4 para `scripts/piloto_10d/`.

## Regras que não mudam
1. Nada vai ao ar. O painel continua retido. Cabeçalho, cores e os dois eixos (Progressão Funcional; Tempo de Serviço com Abono) não mudam.
2. GitHub: nada de subir, criar branch ou fazer merge sem o sim da Ylena (DEC-29).
3. Custo zero.
4. Dados do Diário podem aparecer (DEC-12). CPF, telefone, dado bancário e senha, nunca. PDFs, bancos e os arquivos privados do piloto (`prova-foto.json`, `conferencia-dot.csv`) nunca vão para o Git: o `.gitignore` já bloqueia.
5. As automações ficam em `referencia-inativa/` de propósito, para que subir o código não ligue nada. Ligar uma automação é decisão da Ylena (PLA-27).

## Como trabalhar nesta versão
Veja `REGRAS-PARA-IAS.md`. Resumo: uma mudança por vez, teste novo junto, `python3 scripts/portao_sem_regressao.py` precisa dizer APROVADO, e `MUDANCAS.md` ganha uma linha.

## Próximos passos (na ordem do Documento Único, aba Roteiro e provas)
1. Ylena decide se sobe esta versão ao GitHub e como (`PLANO-GITHUB.md`).
2. Ensaio com cópia da base oficial, medindo antes e depois (PLA-27). Precisa do sim.
3. Dot roda o pacote no ambiente dela (PLA-30) e audita janeiro (PLA-29).
4. Ylena homologa janeiro (PLA-13). Só depois: publicar janeiro (PLA-19).
