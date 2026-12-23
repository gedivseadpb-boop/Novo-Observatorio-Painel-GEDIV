"""Identidade de cada caderno (edição regular ou suplemento) do acervo lacrado: arquivo, URL oficial, SHA-256, bytes,
páginas, data e número impressos na capa, e se é suplemento pela capa (não pelo nome). Nunca deduplica por data/número.
Uso: cadernos.py <pasta com PDFs> [banco do coletor] > cadernos.json"""
import hashlib, json, re, sqlite3, sys
from pathlib import Path
import pdfplumber

MESES = "janeiro fevereiro março marco abril maio junho julho agosto setembro outubro novembro dezembro".split()

def capa(pdf):
    with pdfplumber.open(pdf) as d:
        n = len(d.pages); t = (d.pages[0].extract_text() or "")
    tl = " ".join(t.split())
    m = re.search(r"(\d{1,2})\s+de\s+(" + "|".join(MESES) + r")\s+de\s+(\d{4})", tl, re.I)
    num = re.search(r"N[º°o]\s*([\d.]{4,7})", tl)
    return n, {"data_capa": (f"{int(m.group(1)):02d}/{m.group(2).lower()}/{m.group(3)}" if m else None),
               "numero_capa": (num.group(1) if num else None),
               "suplemento_na_capa": bool(re.search(r"SUPLEMENTO", tl, re.I))}

def principal(pasta, banco=None):
    urls = {}
    if banco and Path(banco).exists():
        c = sqlite3.connect(banco)
        for sha, url, data in c.execute("SELECT sha256, url, data_publicacao FROM publicacao WHERE sha256 IS NOT NULL"):
            urls[sha] = {"url": url, "data_listagem": data}
    out = []
    for f in sorted(Path(pasta).glob("*.pdf")):
        b = f.read_bytes(); sha = hashlib.sha256(b).hexdigest(); n, cp = capa(f)
        out.append({"caderno_id": sha[:16], "arquivo": f.name, "sha256": sha, "bytes": len(b), "paginas": n, **cp,
                    "url_oficial": urls.get(sha, {}).get("url") or "https://auniao.pb.gov.br/servicos/doe/2026/janeiro/" + f.name,
                    "url_origem": "banco do coletor" if sha in urls else "nome do arquivo (não conferido na listagem nesta execução)",
                    "suplemento_no_nome": "suplemento" in f.name.lower()})
    print(json.dumps(out, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    principal(*sys.argv[1:3])
