"""Resumo público da rodada no executor: só contagens, paridade e SHA-256 (nada nominal)."""
import hashlib, json, sys
from pathlib import Path
S = Path(sys.argv[1])
j = lambda n: json.loads((S / "provas" / n).read_text())
par = j("paridade.json")
cs = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted((S / "csv-sanitizado").glob("*.csv"))}
leit = [json.loads(l) for l in (S / "leitura.jsonl").read_text().splitlines() if l.strip()]
import sqlite3
c = sqlite3.connect(S / "dados" / "observatorio.sqlite3")
cons = dict(c.execute("SELECT situacao, COUNT(*) FROM consenso GROUP BY 1").fetchall())
print("RESUMO_RODADA " + json.dumps({"edicoes_lidas": len(leit), "situacoes_leitura": [l.get("situacao") for l in leit],
      "republicacao_pares": j("republicacao-pares.json"), "releitura_celula": j("releitura-celula.json"),
      "outras_licencas": j("outras-licencas.json"), "conferencia_entre_leituras": cons,
      "paridade_campos_divergentes": {k: v["campos_divergentes"] for k, v in par["paridade"].items()},
      "linhas_por_aba": par["linhas"], "sha256_csv_sanitizados": cs,
      "painel_csv_sha256": hashlib.sha256((S / "painel" / "painel.csv").read_bytes()).hexdigest()}, ensure_ascii=False))
