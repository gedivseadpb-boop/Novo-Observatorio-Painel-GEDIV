#!/usr/bin/env bash
# Coleta de janeiro/2026 em A União pela porta Supabase + rodada no mesmo executor, pela ENTRADA ÚNICA rodar_janeiro.py.
# Cada etapa e cada caderno são registrados no momento em que começam e terminam (provas/etapas.jsonl e linhas
# "ETAPA" no log); uma falha sai com código 1 e com o erro sanitizado, nunca em silêncio. Só contagens e SHA-256 no log.
# Correção de 20/12/2026: a execução 50639007204 copiou os PDFs com o nome por SHA, o leitor recusou as 22 edições
# (sem data no nome) e saiu 0; agora a cópia usa o nome da URL oficial e a data da listagem do coletor.
set -uo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"
: "${GEDIV_PORTA_URL:?porta não configurada}"
python scripts/rodada_teste/rodar_janeiro.py --modo online --saida "${RUNNER_TEMP:-/tmp}/gediv"
