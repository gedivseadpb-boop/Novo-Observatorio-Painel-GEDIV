"""Releitura dirigida de célula de NÍVEL (horizontal) ou CLASSE (vertical) que ficou vazia na leitura nativa.

Regra (bastão de 19/12/2026, "célula vazia, deslocada ou quebrada"):
1. a linha física é localizada pelo PROCESSO impresso (ou, sem processo, pela matrícula) na própria página;
   o cabeçalho efetivo é o da mesma coluna da página, o mais próximo ACIMA da linha ("Niv. Ant."/"Atual" ou
   "Classe"/"P/Classe"); a célula é a interseção da faixa da linha com a faixa da coluna, limitada pelas divisórias;
2. sem a coluna no cabeçalho → NAO_PUBLICADO; célula sem tinta → NAO_PUBLICADO (branco legítimo, não é zero);
3. com tinta: OCR LOCAL gratuito (Tesseract) só no recorte, em DUAS resoluções, com lista restrita ao domínio
   (I–X para nível, A–F para classe). Só aceita se as duas leituras forem iguais e válidas; senão PENDENTE_DE_LEITURA;
4. nunca sobrescreve valor já lido, nunca copia valor de linha ou coluna vizinha, não usa histórico nem planilha;
5. cache por (sha256, página, recorte, resolução, parâmetros): rerrodar não repete OCR nem cria linhas.
Tudo o que for decidido fica registrado em detalhe["releitura_celula"] com recorte, motor, resoluções, motivo e literal.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

VERSAO = "releitura-celula-2026.12.19-1"
ROMANOS = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}
CLASSES = {"A", "B", "C", "D", "E", "F"}
RESOLUCOES = (300, 450)
CAMPOS = {"HORIZONTAL": (("nivel_anterior", ("ANT",)), ("nivel_atual", ("ATUAL",))),
          "VERTICAL": (("classe_anterior", ("CLASSE",)), ("classe_posterior", ("P/CLASSE", "PCLASSE")))}


def _n(s) -> str:
    return re.sub(r"[^0-9A-Z/]", "", str(s or "").upper())


def _linha(pg, processo: str | None, matricula: str | None):
    alvo = _n(processo) or _n(matricula)
    if not alvo or len(alvo) < 5:
        return None
    for w in pg.extract_words(keep_blank_chars=False):
        if _n(w["text"]) == alvo:
            return w
    return None


def _cabecalhos(pg, modalidade: str):
    ws = pg.extract_words()
    out = []
    for i, w in enumerate(ws):
        t = _n(w["text"])
        if modalidade == "HORIZONTAL":
            if t in ("ANT", "ANT.") and i and _n(ws[i - 1]["text"]).startswith(("NIV", "NV")):
                out.append(("nivel_anterior", w))
            elif t == "ATUAL":
                out.append(("nivel_atual", w))
        else:
            if t == "CLASSE" and not (i and _n(ws[i - 1]["text"]).endswith("P/")):
                out.append(("classe_anterior", w))
            elif t in ("P/CLASSE", "PCLASSE"):
                out.append(("classe_posterior", w))
    return out


def _mesma_coluna(pg, cab, linha) -> bool:
    """O cabeçalho pertence à mesma grade da linha: à direita do processo e dentro da largura de uma grade."""
    return linha["x0"] - 5 <= cab["x0"] <= linha["x0"] + 360


def _faixa_coluna(pg, cab, linha_y):
    """Limites horizontais da coluna: divisórias verticais mais próximas do cabeçalho; sem elas, ±10 pt."""
    cx = (cab["x0"] + cab["x1"]) / 2
    xs = sorted({round(l["x0"], 1) for l in pg.lines if abs(l["x0"] - l["x1"]) < 0.5
                 and min(l["top"], l["bottom"]) <= linha_y <= max(l["top"], l["bottom"])})
    esq = max([x for x in xs if x < cab["x0"] - 0.5], default=cab["x0"] - 10)
    dir_ = min([x for x in xs if x > cab["x1"] + 0.5], default=cab["x1"] + 10)
    if dir_ - esq > 80:                                   # divisória improvável: restringe ao cabeçalho
        esq, dir_ = cx - 20, cx + 20
    return esq, dir_


def _faixa_linha(pg, w, x0, x1):
    ys = sorted({round(l["top"], 1) for l in pg.lines if abs(l["top"] - l["bottom"]) < 0.5
                 and min(l["x0"], l["x1"]) <= x0 + 1 and max(l["x0"], l["x1"]) >= x1 - 1})
    cima = max([y for y in ys if y <= w["top"] + 0.5], default=w["top"] - 2.5)
    baixo = min([y for y in ys if y >= w["bottom"] - 0.5], default=w["bottom"] + 2.5)
    if baixo - cima > 3 * (w["bottom"] - w["top"]) + 6:
        cima, baixo = w["top"] - 2.5, w["bottom"] + 2.5
    return cima, baixo


def _tinta(img) -> int:
    g = img.convert("L")
    return sum(1 for p in g.getdata() if p < 140)


def _romanos_por_forma(img) -> str:
    """Leitura determinística de I/V/X pela forma (sem IA): separa glifos pela projeção vertical da tinta e
    classifica cada um pela proporção largura/altura e pela tinta na base (V: um apoio central; X: dois apoios)."""
    g = img.convert("L")
    w, h = g.size
    px = g.load()
    tinta = [[px[x, y] < 128 for x in range(w)] for y in range(h)]
    cols = [any(tinta[y][x] for y in range(h)) for x in range(w)]
    glifos, ini = [], None
    for x, c in enumerate(cols + [False]):
        if c and ini is None:
            ini = x
        elif not c and ini is not None:
            glifos.append((ini, x - 1)); ini = None
    saida = ""
    for x0, x1 in glifos:
        linhas = [y for y in range(h) if any(tinta[y][x] for x in range(x0, x1 + 1))]
        if not linhas:
            continue
        y0, y1 = min(linhas), max(linhas)
        alt, larg = y1 - y0 + 1, x1 - x0 + 1
        if alt < h * 0.25:                                   # ruído ou traço
            return ""
        if larg / alt < 0.35:
            saida += "I"
            continue
        def apoios(y):
            seg, dentro = 0, False
            for x in range(x0, x1 + 1):
                if tinta[y][x] and not dentro:
                    seg += 1; dentro = True
                elif not tinta[y][x]:
                    dentro = False
            return seg
        base = apoios(y1 - max(1, alt // 12))
        topo = apoios(y0 + max(1, alt // 12))
        if topo == 2 and base == 1:
            saida += "V"
        elif topo == 2 and base == 2:
            saida += "X"
        else:
            return ""
    return saida


def _ocr(pg, bbox, dominio, cache: dict, chave_base: str):
    lista = "IVX" if dominio is ROMANOS else "ABCDEF"
    leituras = []
    for dpi in RESOLUCOES:
        k = hashlib.sha256(f"{chave_base}|{[round(v, 1) for v in bbox]}|{dpi}|{VERSAO}|{lista}".encode()).hexdigest()
        if k not in cache:
            img = pg.crop(bbox).to_image(resolution=dpi).original
            if dominio is ROMANOS:
                texto = _romanos_por_forma(img)
            else:
                from . import ocr               # porta única do Tesseract no projeto (limites de tempo e uso)
                texto = (ocr.texto(img, config=f"--psm 7 -c tessedit_char_whitelist={lista}") or "").strip()
            cache[k] = {"tinta": _tinta(img), "texto": texto}
        leituras.append(cache[k])
    return leituras


def reler(banco: Path, acervo: Path, cache_arq: Path | None = None) -> dict:
    import pdfplumber
    cache = json.loads(cache_arq.read_text()) if cache_arq and cache_arq.is_file() else {}
    pdfs = {}
    for f in Path(acervo).glob("*.pdf"):
        pdfs[hashlib.sha256(f.read_bytes()).hexdigest()] = f
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res = {"versao": VERSAO, "campos_vazios_examinados": 0, "lidos_por_ocr": 0, "nao_publicado": 0,
           "pendente_de_leitura": 0, "linha_nao_localizada": 0, "por_motivo": {}}
    abertos = {}
    try:
        linhas = con.execute(
            "SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.detalhe, a.modalidade FROM decisao d "
            "JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV' AND a.eixo = 'PROGRESSAO' AND a.natureza = 'ORIGINAL'"
        ).fetchall()
        for d in linhas:
            det = json.loads(d["detalhe"] or "{}")
            campos = [(c, h) for c, h in CAMPOS.get(d["modalidade"], ()) if not det.get(c) and not det.get(c + "_estado")]
            if not campos:
                continue
            reg = det.setdefault("releitura_celula", {})
            f = pdfs.get(d["sha256"])
            if f is None or not d["pagina"]:
                continue
            if f not in abertos:
                abertos[f] = pdfplumber.open(f)
            pg = abertos[f].pages[int(d["pagina"]) - 1]
            w = _linha(pg, d["processo"], d["matricula"])
            for campo, _ in campos:
                res["campos_vazios_examinados"] += 1
                if w is None:
                    reg[campo] = {"estado": "PENDENTE_DE_LEITURA", "motivo": "linha física não localizada pelo processo/matrícula impressos"}
                    det[campo + "_estado"] = "PENDENTE_DE_LEITURA"
                    res["linha_nao_localizada"] += 1
                    continue
                cabs = [c for nome, c in _cabecalhos(pg, d["modalidade"]) if nome == campo and c["top"] < w["top"] and _mesma_coluna(pg, c, w)]
                if not cabs:
                    reg[campo] = {"estado": "NAO_PUBLICADO", "motivo": "grade sem a coluna no cabeçalho acima da linha"}
                    det[campo + "_estado"] = "NAO_PUBLICADO"
                    res["nao_publicado"] += 1
                    continue
                cab = max(cabs, key=lambda c: c["top"])
                x0, x1 = _faixa_coluna(pg, cab, (w["top"] + w["bottom"]) / 2)
                y0, y1 = _faixa_linha(pg, w, x0, x1)
                bbox = (x0 + 1.2, y0 + 0.8, x1 - 1.2, y1 - 0.8)        # sem as divisórias
                dominio = ROMANOS if d["modalidade"] == "HORIZONTAL" else CLASSES
                l1, l2 = _ocr(pg, bbox, dominio, cache, f"{d['sha256']}|{d['pagina']}")
                registro = {"metodo": "releitura-local-celula",
                            "motor": "forma dos glifos I/V/X (determinístico)" if dominio is ROMANOS else "tesseract psm7 lista A-F",
                            "resolucoes": list(RESOLUCOES), "recorte_pt": [round(v, 1) for v in bbox],
                            "literal": [l1["texto"], l2["texto"]], "tinta": [l1["tinta"], l2["tinta"]],
                            "motivo": "campo vazio após leitura nativa"}
                if l1["tinta"] < 8 and l2["tinta"] < 18:
                    registro["estado"] = "NAO_PUBLICADO"
                    det[campo + "_estado"] = "NAO_PUBLICADO"
                    res["nao_publicado"] += 1
                elif l1["texto"] == l2["texto"] and l1["texto"] in dominio:
                    registro["estado"] = "LIDO_POR_OCR_LOCAL"
                    det[campo] = l1["texto"]
                    det[campo + "_estado"] = "LIDO_POR_OCR_LOCAL"
                    res["lidos_por_ocr"] += 1
                else:
                    registro["estado"] = "PENDENTE_DE_LEITURA"
                    det[campo + "_estado"] = "PENDENTE_DE_LEITURA"
                    res["pendente_de_leitura"] += 1
                reg[campo] = registro
                res["por_motivo"][registro["estado"]] = res["por_motivo"].get(registro["estado"], 0) + 1
            con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(det, ensure_ascii=False), d["id"]))
        con.commit()
    finally:
        con.close()
        for p in abertos.values():
            p.close()
        if cache_arq:
            cache_arq.write_text(json.dumps(cache))
    return res


def principal(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Releitura dirigida de nível/classe vazios (OCR local por célula)")
    ap.add_argument("--dados", required=True)
    ap.add_argument("--acervo", required=True)
    ap.add_argument("--cache", default=None)
    a = ap.parse_args(argv)
    print(json.dumps(reler(Path(a.dados) / "observatorio.sqlite3", Path(a.acervo), Path(a.cache) if a.cache else None),
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
