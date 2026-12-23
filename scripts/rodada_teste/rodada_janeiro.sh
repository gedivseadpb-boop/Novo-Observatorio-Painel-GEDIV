#!/usr/bin/env bash
# Rodada de teste de janeiro/2026 em REPLAY (acervo congelado), ponta a ponta, numa cópia privada.
# Uso:  ACERVO=/pasta/com/os/22/pdfs  SAIDA=/pasta/privada  bash scripts/rodada_teste/rodada_janeiro.sh
# Nada é enviado à internet: lê PDFs locais, grava numa pasta privada e sobe a réplica só em 127.0.0.1.
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"; cd "$RAIZ"
: "${ACERVO:?defina ACERVO}"; : "${SAIDA:?defina SAIDA}"
export PYTHONPATH="$RAIZ" OMP_THREAD_LIMIT=1
DADOS="$SAIDA/dados"; mkdir -p "$DADOS" "$SAIDA/logs" "$SAIDA/provas"
echo "== 0. sonda de acesso à fonte oficial (só registra; não contorna bloqueio)"
python -m observatorio.sonda --saida "$SAIDA/provas/sonda.json" > /dev/null 2>&1 || true
echo "== 1. lacre do acervo (SHA-256 conferido com o manifesto, se houver)"
( cd "$ACERVO" && sha256sum *.pdf ) > "$SAIDA/provas/acervo.sha256"
if [ -f "$RAIZ/scripts/rodada_teste/acervo-janeiro.sha256" ]; then
  ( cd "$ACERVO" && sha256sum -c --ignore-missing "$RAIZ/scripts/rodada_teste/acervo-janeiro.sha256" ) > "$SAIDA/provas/acervo-conferido.txt"
fi
echo "== 2. leitura e classificação, edição a edição"
for f in "$ACERVO"/*.pdf; do python scripts/rodada_teste/ler_uma.py "$f" "$DADOS" >> "$SAIDA/logs/leitura.jsonl" 2>>"$SAIDA/logs/leitura.err"; done
cp "$DADOS/observatorio.sqlite3" "$SAIDA/saida-automatica.sqlite3"; sha256sum "$SAIDA/saida-automatica.sqlite3" > "$SAIDA/provas/lacre-saida-automatica.sha256"
echo "== 2b. republicação × original por pares processo+matrícula (republicação não cria decisão)"
python -m observatorio.gerencias.gediv.republicacao_pares --dados "$DADOS" > "$SAIDA/provas/republicacao-pares.json"
echo "== 2c. releitura dirigida de nível/classe vazios (forma dos glifos / Tesseract local, 2 resoluções, cache)"
python -m observatorio.leitura.releitura_celula --dados "$DADOS" --acervo "$ACERVO" --cache "$SAIDA/cache-releitura.json" > "$SAIDA/provas/releitura-celula.json"
echo "== 3. outras licenças (maternidade/paternidade, contagem separada)"
python -m observatorio.gerencias.gediv.outras_licencas --dados "$DADOS" --acervo "$ACERVO" > "$SAIDA/provas/outras-licencas.json"
echo "== 4. conferência entre leituras (mesma etapa da rotina)"
python -m observatorio.operacao conferir-leituras --dados "$DADOS" > "$SAIDA/provas/conferir-leituras.json"
cp "$DADOS/observatorio.sqlite3" "$SAIDA/base-antes-reanalise.sqlite3"; sha256sum "$SAIDA/base-antes-reanalise.sqlite3" > "$SAIDA/provas/lacre-antes-reanalise.sha256"
if [ "${REANALISE:-0}" = "1" ]; then
  python -m observatorio.operacao reanalisar --dados "$DADOS" > "$SAIDA/provas/reanalise.json"
  cp "$DADOS/observatorio.sqlite3" "$SAIDA/base-depois-reanalise.sqlite3"; sha256sum "$SAIDA/base-depois-reanalise.sqlite3" > "$SAIDA/provas/lacre-depois-reanalise.sha256"
fi
echo "== 5. Excel mestre → CSVs → paridade"
python -m observatorio.operacao.mestre --dados "$DADOS" --saida "$SAIDA/excel-csv" > "$SAIDA/provas/paridade.json"
echo "== 6. pacote do painel → painel.csv (única entrada da réplica)"
python - "$DADOS" "$SAIDA/painel" <<'PY'
import json, sys
from pathlib import Path
from observatorio.operacao import publico
from observatorio.operacao.mestre import painel_csv
d, out = Path(sys.argv[1]), Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
publico.exportar(d, None, None, out / "publico.json")
print(json.dumps(painel_csv(json.loads((out / "publico.json").read_text()), out / "painel.csv")["linhas"]))
PY
echo "== 6b. página estática da réplica (montada só do painel.csv) para o link privado"
python -m observatorio.replica.estatico_csv --pasta "$SAIDA/painel" --saida "$SAIDA/replica-estatica"
echo "== 7. réplica privada (127.0.0.1) e teste no navegador"
export GEDIV_REPLICA_SENHA="$(python -c 'import secrets;print(secrets.token_urlsafe(18))')"
PORTA="${PORTA:-$(python -c 'import socket;s=socket.socket();s.bind(("127.0.0.1",0));print(s.getsockname()[1])')}"
python -m observatorio.replica.servidor_csv --pasta "$SAIDA/painel" --porta "$PORTA" > "$SAIDA/logs/replica.log" 2>&1 & PID=$!
sleep 6; mkdir -p "$SAIDA/telas"
python scripts/rodada_teste/testar_replica.py "http://127.0.0.1:$PORTA" "$SAIDA/painel" "$SAIDA/telas" "$SAIDA/provas/teste-replica.json" || true
kill $PID 2>/dev/null || true
echo "== fim. Provas em $SAIDA/provas (saídas nominais ficam em $SAIDA, pasta PRIVADA)"
