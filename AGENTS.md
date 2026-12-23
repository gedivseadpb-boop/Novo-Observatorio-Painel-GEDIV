# Instruções para agentes de IA (Claude, Codex, Gemini, ChatGPT e outros)

Este é o **repositório-mãe único** do Observatório GEDIV. Antes de alterar qualquer coisa, leia `docs/versao-unica/LEIA-PRIMEIRO.md` e `docs/versao-unica/REGRAS-PARA-IAS.md`: valem mais que qualquer documento abaixo.
Consulta, quando precisar: `docs/DECISOES.md` (decisões técnicas), `docs/GOAL.md`, `docs/BLOQUEIOS.md` e `docs/MATRIZ_MIGRACAO.md`. `docs/RETOMADA.md` e `docs/CHECKPOINT.md` são de novembro e ficam só como histórico.

## Versão única (desde 23/12/2026)
Toda entrega passa pelo portão `python3 scripts/portao_sem_regressao.py` (precisa dizer APROVADO) e ganha uma linha em `docs/versao-unica/MUDANCAS.md`.

## A responsável pelo projeto
Profissional de gestão pública, **não desenvolvedora**. Responda em português do Brasil, em linguagem clara. Execute você mesmo o trabalho técnico; peça a ela só o que exige a conta, a autorização ou uma decisão de negócio, com passos numerados e exatos.

## Regras invioláveis
1. **Nunca versionar** PDFs, bancos `.sqlite3`, backups, `.env`, frases-senha, tokens ou dados pessoais (`.gitignore` já bloqueia os formatos). PDFs oficiais de teste ficam fora do Git (`GEDIV_PDFS_OURO`).
2. **Não declarar sucesso sem evidência.** Testes pulados, workflows vermelhos ou dados sintéticos não comprovam coleta real. Diferencie local, GitHub Actions e produção.
3. **Não contornar** bloqueios de acesso da fonte oficial (sem proxies, VPN de terceiros ou troca de identidade). Respeite o `robots.txt` (RFC 9309).
4. **Não alterar a interface aprovada** (`observatorio/web/unificado/`) sem pedido explícito. O `index.html` gerado deve manter o SHA-256 registrado em `docs/CATALOGO_CONQUISTAS.md` (C-05) e a paleta de 240 cores.
5. **Regras normativas da GEDIV não são decididas por IA.** Equivalências só entram via `observatorio/gerencias/gediv/homologacoes.json`, com o ato de homologação.
6. Sem merge, deploy, exclusão de repositório ou mudança de permissões sem autorização expressa da responsável.
7. Toda mudança de regra que altere a classificação muda `VERSAO_REGRAS` (ver D-10) e exige teste.

- **Drive padrão (D-38):** tudo que for criado no Google Drive vai para a pasta do projeto ou para uma de suas subpastas (`Planilhas`, `Auditorias`, `documentos`, `backups`), nunca fora dela. Não mova nem apague nada no Drive sem autorização. O link da pasta NÃO está neste repositório (público): peça à responsável se você não o tiver.

## Portões de qualidade (antes de cada commit)
```bash
python -m unittest discover -s tests -t .                 # 0 falhas
npm test                                                   # interface (jsdom)
GEDIV_PDFS_OURO=/pasta/pdfs python -m unittest tests.test_leitura_correcoes.TesteConjuntoOuro   # 5/5, quando houver os PDFs
```
Ao mexer na interface, rode também `node tests/test_acessibilidade_navegador.cjs --static-dir <pacote>`.

## Continuidade
Ao terminar uma etapa, atualize `docs/CHECKPOINT.md` (data, commit, testes, o que falta) e o catálogo de conquistas. Retome sempre do último estado verificado, nunca de memória.
