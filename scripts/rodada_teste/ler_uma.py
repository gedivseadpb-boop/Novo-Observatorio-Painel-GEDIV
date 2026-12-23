"""Importa e lê UMA edição na base da rodada.
Uso: ler_uma.py <pdf> <dados> [--data AAAA-MM-DD] [--url URL_OFICIAL]
Sai com código 1 se a importação for recusada ou a leitura falhar (antes saía 0 e a falha passava em silêncio)."""
import argparse
import json, sys, time
from pathlib import Path
from observatorio.operacao import fluxo
from datetime import date
ap = argparse.ArgumentParser(); ap.add_argument("pdf"); ap.add_argument("dados"); ap.add_argument("--data"); ap.add_argument("--url")
a = ap.parse_args(); pdf = Path(a.pdf); dados = Path(a.dados)
url = a.url or ("https://auniao.pb.gov.br/servicos/doe/2026/janeiro/" + pdf.name)
quando = date.fromisoformat(a.data) if a.data else None
t = time.time()
r = fluxo.executar(dados, origem=pdf, url=url, data=quando)
res = r.get("resultado", {})
print(json.dumps({"arquivo": pdf.name, "segundos": round(time.time() - t, 1),
                  "importacao": [{k: v for k, v in i.items() if k in ("arquivo", "data", "aceito", "motivo", "situacao", "sha256")} for i in r.get("importacao", [])],
                  "codigo": res.get("codigo"), "situacao": res.get("situacao"), "pendencias": len(res.get("pendencias") or [])},
                 ensure_ascii=False))
recusados = [i for i in r.get("importacao", []) if not i.get("aceito")]
sys.exit(1 if recusados or res.get("codigo") in (1, 2, 4) else 0)
