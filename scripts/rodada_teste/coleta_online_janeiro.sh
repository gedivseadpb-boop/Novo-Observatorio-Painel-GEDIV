#!/usr/bin/env bash
# Disparo ÚNICO de teste (autorizado em 20/12/2026): coleta de janeiro/2026 em A União pela porta Supabase (identidade
# OIDC do próprio repositório) e, NO MESMO EXECUTOR, leitura → pares → releitura → Outras licenças → conferência →
# Excel → CSV → painel.csv. Não grava no Drive, não publica, não agenda nada. Nos registros só saem contagens e SHA-256:
# PDFs, base, Excel e CSVs nominais ficam no disco temporário do executor e somem ao fim do job.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"
export PYTHONPATH="$RAIZ" OMP_THREAD_LIMIT=1
T="${RUNNER_TEMP:-/tmp}/gediv"; D="$T/coleta"; S="$T/rodada"; mkdir -p "$D" "$S/dados" "$S/provas" "$T/acervo"
: "${GEDIV_PORTA_URL:?porta não configurada}"
echo "::group::1. descobrir janeiro na A União (pela porta)"
python -m observatorio.coleta descobrir --dados "$D" --inicio 2026-01-01 --fim 2026-01-31 --fonte auniao > "$T/descobrir.json" 2> "$T/descobrir.err" || echo "descobrir terminou com código $?"
echo "::endgroup::"
echo "::group::2. piloto (5 edições) e depois os lotes de janeiro (até 10 cada)"
python -m observatorio.coleta piloto --dados "$D" --fonte auniao > "$T/piloto.json" 2> "$T/piloto.err" || echo "piloto terminou com código $?"
python -m observatorio.coleta lote --dados "$D" --mes 2026-01 --fonte auniao --tamanho 10 --lotes 3 --pausa 4 --pausa-entre-lotes 15 > "$T/lote.json" 2> "$T/lote.err" || echo "lote terminou com código $?"
for e in descobrir piloto lote; do echo "-- $e (últimas linhas de erro, sem conteúdo do Diário):"; tail -n 5 "$T/$e.err" | cut -c1-300; done
python -m observatorio.coleta inventario --dados "$D" --inicio 2026-01-01 --fim 2026-01-31 --fonte auniao > "$T/inventario.json" 2> "$T/inventario.err" || true
echo "::endgroup::"
python scripts/rodada_teste/resumo_coleta.py "$D" "$T" "$T/acervo" scripts/rodada_teste/acervo-janeiro.sha256
ls "$T"/acervo/*.pdf >/dev/null 2>&1 || { echo "Nenhum PDF íntegro baixado: rodada interrompida aqui."; exit 1; }
echo "::group::3. leitura e etapas seguintes no mesmo executor"
for f in "$T"/acervo/*.pdf; do python scripts/rodada_teste/ler_uma.py "$f" "$S/dados" >> "$S/leitura.jsonl" 2>>"$S/leitura.err"; done
python -m observatorio.gerencias.gediv.republicacao_pares --dados "$S/dados" > "$S/provas/republicacao-pares.json"
python -m observatorio.leitura.releitura_celula --dados "$S/dados" --acervo "$T/acervo" > "$S/provas/releitura-celula.json"
python -m observatorio.gerencias.gediv.outras_licencas --dados "$S/dados" > "$S/provas/outras-licencas.json"
python -m observatorio.operacao conferir-leituras --dados "$S/dados" > "$S/provas/conferir-leituras.json"
python -m observatorio.operacao.mestre --dados "$S/dados" --saida "$S/excel-csv" > "$S/provas/paridade.json"
python - "$S/dados" "$S/painel" <<'PY'
import json, sys
from pathlib import Path
from observatorio.operacao import publico
from observatorio.operacao.mestre import painel_csv
d, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
publico.exportar(d, None, None, out / "publico.json")
painel_csv(json.loads((out / "publico.json").read_text()), out / "painel.csv")
PY
python scripts/rodada_teste/sanitizar.py "$S/excel-csv" "$S/csv-sanitizado" > /dev/null
echo "::endgroup::"
python scripts/rodada_teste/resumo_rodada.py "$S"
