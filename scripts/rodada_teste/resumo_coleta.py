"""Resumo público da coleta (sem conteúdo): o que foi listado e baixado, com bytes, páginas, SHA-256 e se o SHA confere
com o acervo congelado usado no replay. Copia os PDFs válidos para a pasta de leitura (disco temporário do executor)."""
import hashlib, json, shutil, sys
from pathlib import Path
from pypdf import PdfReader
D, T, A, manif = map(Path, sys.argv[1:5])
esperados = {l.split()[0]: l.split()[1] for l in manif.read_text().splitlines() if l.strip()}
def carregar(p):
    try: return json.loads(p.read_text())
    except Exception: return {"erro_ao_ler": p.name, "trecho": p.read_text()[-400:] if p.exists() else ""}
linhas = []
for f in sorted(D.rglob("*.pdf")):
    b = f.read_bytes(); sha = hashlib.sha256(b).hexdigest()
    try: pags = len(PdfReader(str(f)).pages)
    except Exception as e: pags = f"ilegível: {type(e).__name__}"
    ok = b[:5] == b"%PDF-" and b"%%EOF" in b[-2048:]
    linhas.append({"arquivo": f.name, "bytes": len(b), "paginas": pags, "sha256": sha, "pdf_integro": ok,
                   "igual_ao_acervo_congelado": esperados.get(sha)})
    if ok:
        shutil.copy2(f, A / f.name)
inv = carregar(T / "inventario.json")
resumo = {"pdfs_baixados": len(linhas), "integros": sum(l["pdf_integro"] for l in linhas),
          "iguais_ao_acervo_congelado": sum(bool(l["igual_ao_acervo_congelado"]) for l in linhas),
          "acervo_congelado_total": len(esperados),
          "acervo_congelado_nao_baixado": sorted(set(esperados.values()) - {l["igual_ao_acervo_congelado"] for l in linhas}),
          "cobertura": inv.get("cobertura") if isinstance(inv, dict) else None, "totais": inv.get("totais") if isinstance(inv, dict) else None,
          "dias": [{k: d.get(k) for k in ("data", "situacao", "estado", "publicacoes", "baixadas", "motivo") if k in d} for d in (inv.get("dias") or [])] if isinstance(inv, dict) else None,
          "pdfs": linhas,
          "descobrir": carregar(T / "descobrir.json"), "piloto": carregar(T / "piloto.json"), "lote_resumo": {k: v for k, v in carregar(T / "lote.json").items() if not isinstance(v, list)} if isinstance(carregar(T / "lote.json"), dict) else None}
print("RESUMO_COLETA " + json.dumps(resumo, ensure_ascii=False))
