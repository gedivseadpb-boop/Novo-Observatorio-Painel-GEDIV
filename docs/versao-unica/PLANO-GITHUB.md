# Plano para subir ao GitHub (só com o sim da Ylena)

Nada disto foi feito. É o passo a passo para quando ela autorizar (DEC-29, PLA-03).

## Recomendação
Subir esta versão como um ramo novo e limpo, por exemplo `versao-unica-2026-12-23`, no repositório `Novo-Observatorio-Painel-GEDIV`, sem mexer no ramo padrão e sem merge. Assim o GitHub bagunçado não piora: entra um ramo só, com tudo dentro, e os antigos continuam como estão até ela decidir arquivá-los.

## Antes de subir (a IA confere)
1. `python3 scripts/portao_sem_regressao.py` diz APROVADO.
2. `git status --ignored` mostra que `prova-foto.json`, `conferencia-dot.csv`, PDFs e bancos estão fora.
3. Não existe pasta `.github/workflows`: as automações estão em `referencia-inativa/`, então subir não liga nada.
4. SHA-256 do ZIP conferido com o do Drive.

## Depois de subir
- Abrir um pull request em rascunho, só para mostrar a diferença. Sem merge.
- Ligar a automação nova é outra decisão (PLA-27), depois do ensaio com a cópia da base.

## Boas práticas já no pacote
README, AGENTS.md (regras para IAs), testes automáticos, `.gitignore` de dados privados, `.gitattributes`, `pyproject.toml`, registro de mudanças e linha de base dos testes.
