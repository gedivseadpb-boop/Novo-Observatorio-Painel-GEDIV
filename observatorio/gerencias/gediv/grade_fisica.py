"""Exige a moldura própria da grade, mesmo quando o extrator junta duas tabelas."""
from hashlib import sha256
from io import BytesIO
import re


def _prova(pagina, literal, mat):
    from .classificador import PAT_ROTULO_PROCESSO, PAT_MATRICULA_NO_CABECALHO
    encontrados = []
    for tabela in pagina.find_tables():
        cab = None
        for linha, valores in zip(tabela.rows, tabela.extract()):
            a, b = [(x or "").strip() for x in (valores + ["", ""])[:2]]
            cel = linha.cells
            if len(cel) < 2 or not cel[0] or not cel[1]:
                cab = None
                continue
            x, y, meio, fim = cel[0]
            if cel[1][:2] != (meio, y) or cel[1][3] != fim:
                cab = None
                continue
            if PAT_MATRICULA_NO_CABECALHO.fullmatch(b):
                cab = None
                if PAT_ROTULO_PROCESSO.fullmatch(a):
                    cab = (y, x, meio, cel[1][2], tabela.bbox[2])
                continue
            if not cab:
                continue
            topo, esq, div, direita, borda = cab
            if (x, meio, cel[1][2]) != (esq, div, direita) or not a or not re.fullmatch(r"\d{3}\.\d{3}-\d|\d{5,7}-\d", b):
                cab = None
                continue
            if a != literal or b != mat:
                continue
            # O detector funde arestas próximas. Exigir o retângulo nativo
            # da própria grade e rejeitar outra abertura até a linha alvo.
            caixas = [r for r in pagina.rects if abs(r["x0"]-x) <= 1 and
                      abs(r["x1"]-borda) <= 1 and r["height"] > 2]
            proprias = [r for r in caixas if abs(r["top"]-topo) <= 1 and r["bottom"] >= fim-1]
            if len(proprias) == 1 and not any(topo+1 < r["top"] < fim-1 for r in caixas):
                encontrados.append(True)
    return len(encontrados) == 1


def conferir(resultado, paginas, chave, pdf):
    candidatos = [(d, d.detalhe.pop("processo_impresso")) for d in resultado.decisoes
                  if "processo_impresso" in d.detalhe]
    if not candidatos or pdf is None:
        return
    try:
        import pdfplumber
        dados = pdf.read_bytes()
        if sha256(dados).hexdigest() != chave:
            raise ValueError("fonte incompatível")
        textos = dict(paginas)
        aceitas = []
        with pdfplumber.open(BytesIO(dados)) as doc:
            for d, ev in candidatos:
                lit = ev["texto"]
                if textos[d.pagina].count(lit) != 1 or d.processo or not d.matricula:
                    continue
                p = doc.pages[d.pagina-1].filter(lambda x: x["object_type"] in ("rect","char") and x["top"] >= 0)
                if (p.extract_text() or "").count(lit) == 1 and _prova(p, lit, d.matricula):
                    aceitas.append((d, ev))
        for d, ev in aceitas:
            d.detalhe["processo_impresso"] = ev
    except Exception:
        resultado.pendencias.append("grade não verificável na fonte local, conferir")
