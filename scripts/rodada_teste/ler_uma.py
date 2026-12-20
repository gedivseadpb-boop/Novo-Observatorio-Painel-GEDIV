"""Replay: importa e lê UMA edição do acervo congelado na base da rodada (uso: ler_uma.py <pdf>)."""
import json, sys, time
from pathlib import Path
from observatorio.operacao import fluxo
pdf = Path(sys.argv[1]); dados = Path(sys.argv[2])
url = "https://auniao.pb.gov.br/servicos/doe/2026/janeiro/" + pdf.name
t = time.time()
r = fluxo.executar(dados, origem=pdf, url=url)
res = r.get("resultado", {})
print(json.dumps({"arquivo": pdf.name, "segundos": round(time.time() - t, 1),
                  "importacao": [{k: v for k, v in i.items() if k in ("arquivo", "data", "aceito", "motivo", "situacao", "sha256")} for i in r.get("importacao", [])],
                  "codigo": res.get("codigo"), "situacao": res.get("situacao"), "pendencias": len(res.get("pendencias") or [])},
                 ensure_ascii=False))
