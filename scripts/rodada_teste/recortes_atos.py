"""Recorte fiel do ato para a lateral do painel de teste (só cópia privada).
Para cada registro do painel.csv: acha a linha do processo na página do PDF oficial, a tabela que a contém e o
cabeçalho "Resenha" acima dela na mesma coluna, e grava um JPEG com o trecho publicado (sem OCR, sem IA: é a imagem
da própria página). Quando o cabeçalho fica longe da linha, junta dois trechos (cabeçalho + linha) com um separador.
A imagem sai LIMPA, sem grifo nem marcação (bastão da Dot de 21/12/2026): a identificação (resenha, processo ou Nº do
documento) e o link da página original vão no manifesto e na legenda da lateral, não pintados sobre o documento.
Saída: <saida>/<id>.jpg e <saida>/recortes.json (id -> arquivo, página, como foi recortado, resenha, referência, link)."""
import csv, json, sys
from pathlib import Path
import pdfplumber
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.leitura.releitura_celula import _linha, _n

DPI = 150

def _verticais(pg, y):
    vs = [l for l in pg.lines + pg.rects if abs(l["x1"] - l["x0"]) < 2 and l["top"] - 2 <= y <= l["bottom"] + 2]
    vs += [r for r in pg.rects if r["top"] - 2 <= y <= r["bottom"] + 2 and r["width"] > 4]
    return vs

def _faixa(pg, w):
    """Largura da tabela pela borda horizontal da própria linha: junta os segmentos na mesma altura que se tocam e
    fica com o trecho que contém o processo (não pega a tabela da coluna vizinha)."""
    hs = [e for e in pg.edges if e["orientation"] == "h" and w["top"] - 30 <= e["top"] <= w["top"] + 1
          and e["x0"] - 1 <= w["x0"] <= e["x1"] + 1]
    if hs:
        y = max(e["top"] for e in hs)
        segs = sorted((e["x0"], e["x1"]) for e in pg.edges if e["orientation"] == "h" and abs(e["top"] - y) < 0.8)
        blocos = []
        for a, b in segs:
            if blocos and a <= blocos[-1][1] + 3:
                blocos[-1][1] = max(blocos[-1][1], b)
            else:
                blocos.append([a, b])
        for a, b in blocos:
            if a - 1 <= w["x0"] <= b + 1 and b - a > 60:
                vs = [e for e in pg.edges if e["orientation"] == "v" and a - 2 <= e["x0"] <= b + 2 and e["top"] - 2 <= w["top"] <= e["bottom"] + 2]
                return a, b, (min(e["top"] for e in vs) if vs else None)
    return max(0, w["x0"] - 20), min(pg.width, w["x0"] + 360), None

def _linha_y(pg, w, x0, x1):
    """Altura da linha: segmento horizontal mais próximo acima e abaixo que passa sobre o número do processo."""
    hs = [e["top"] for e in pg.edges if e["orientation"] == "h" and e["x0"] - 1 <= w["x0"] + 2 <= e["x1"] + 1]
    acima = [h for h in hs if h <= w["top"] + 0.5]; abaixo = [h for h in hs if h >= w["bottom"] - 0.5]
    top = max(acima) if acima and w["top"] - max(acima) < 14 else w["top"] - 2
    bot = min(abaixo) if abaixo and min(abaixo) - w["bottom"] < 14 else w["bottom"] + 2
    return top, bot

def _cabecalho(pg, w, x0, x1):
    cands = [c for c in pg.extract_words() if _n(c["text"]).startswith("RESENHA") and c["bottom"] <= w["top"]
             and x0 - 40 <= c["x0"] <= x1]
    return max(cands, key=lambda c: c["top"]) if cands else None

def _img(pg, box):
    """Trecho da própria página, como publicado: nada é desenhado por cima."""
    x0, t, x1, b = box
    box = (max(0, x0), max(0, t), min(pg.width, x1), min(pg.height, b))
    return pg.crop(box).to_image(resolution=DPI).original.convert("RGB")

_LIDAS = {}


def _dados(pg, chave, dpi, regiao=None):
    """OCR da página uma vez só por resolução: com muitas linhas na mesma página o limite por arquivo se esgotava e as
    últimas ficavam sem recorte (22/12/2026: 49 linhas)."""
    if (chave, dpi, regiao) not in _LIDAS:
        from observatorio.leitura import ocr
        ocr.iniciar_arquivo()
        ocr.iniciar_pagina()
        _LIDAS[(chave, dpi, regiao)] = ocr.dados((pg.crop(regiao) if regiao else pg).to_image(resolution=dpi).original.convert("RGB"))
    return _LIDAS[(chave, dpi, regiao)]


def _imagem_da_linha(pg, w):
    """Tabela colada como figura: a largura do recorte é a da própria figura (não corta colunas nem pega a vizinha)."""
    figs = [i for i in pg.images if i["x0"] - 1 <= w["x0"] and w["x1"] <= i["x1"] + 1 and i["top"] - 1 <= w["top"] and w["bottom"] <= i["bottom"] + 1
            and 100 < i["x1"] - i["x0"] < 0.9 * float(pg.width)]
    return min(figs, key=lambda i: i["x1"] - i["x0"]) if figs else None


def _tentativas(pg):
    """Página inteira em duas resoluções; se a linha não aparecer, só as figuras sem texto (leitura mais fina)."""
    yield from ((300, None), (400, None))
    if pg is not None:
        from observatorio.leitura.leitor import _imagens_sem_texto
        for r in _imagens_sem_texto(pg, pg.extract_words()):
            yield from ((300, tuple(r)), (400, tuple(r)))


def _linha_ocr(pg, processo, chave, servidor=""):
    """Quando a camada de texto não tem a linha (tabela desenhada/imagem), acha pela IMAGEM da página o processo; se a
    tabela não publica processo (Nº do Documento se repete em todas as linhas), acha o nome do servidor. Devolve a caixa
    em pontos do PDF. Sem achar, devolve None (sem recorte)."""
    import re
    from observatorio.leitura import ocr
    alvo = re.sub(r"\D", "", processo or "")
    nome = [_n(t) for t in (servidor or "").split()]
    pares = {tuple(nome[j:j + 2]) for j in range(len(nome) - 1) if min(map(len, nome[j:j + 2])) > 2}
    if len(alvo) < 5 and not pares:
        return None
    for dpi, regiao in _tentativas(pg):            # a primeira que achar vale
        k = dpi / 72
        dx, dy = (regiao[0], regiao[1]) if regiao else (0, 0)
        d = _dados(pg, chave, dpi, regiao)
        lidas = [_n(t or "") for t in d["text"]]
        # dois nomes seguidos, e só se aparecerem UMA vez na página: uma palavra mal lida não perde a linha, e não há palpite
        unicos = [p for p in pares if sum(1 for j in range(len(lidas) - 1) if (lidas[j], lidas[j + 1]) == p) == 1]
        for i, txt in enumerate(d["text"]):
            if len(alvo) >= 5:
                if re.sub(r"\D", "", ocr.corrigir_serie_processo(txt or "")) != alvo:
                    continue
            elif tuple(lidas[i:i + 2]) not in unicos:
                continue
            x, y, w, h = d["left"][i], d["top"][i], d["width"][i], d["height"][i]
            # título do MESMO ato pela imagem: "SECRETARIA"/"RESENHA" mais próximo acima da linha (nunca o texto de
            # outra matéria que esteja na camada de texto)
            cab = [d["top"][j] for j, tj in enumerate(d["text"]) if (tj or "").upper().startswith(("SECRETARIA", "RESENHA"))
                   and d["top"][j] < y]
            topo = None
            if cab:
                perto = max(cab)
                topo = min(c for c in cab if perto - c < 15 * k) / k + dy
            return {"text": txt, "x0": x / k + dx, "x1": (x + w) / k + dx, "top": y / k + dy, "bottom": (y + h) / k + dy, "cab_top": topo}
    return None


def recortar(pdf, pagina, processo, servidor=""):
    with pdfplumber.open(pdf) as doc:
        if not (1 <= pagina <= len(doc.pages)):
            return None, "pagina_inexistente"
        pg = doc.pages[pagina - 1]
        w = _linha(pg, processo, None)
        via = ""
        if not w:
            w = _linha_ocr(pg, processo, (str(pdf), pagina), servidor)
            via = "_pela_imagem"
        if not w:
            return None, "linha_nao_localizada"
        fig = _imagem_da_linha(pg, w) if via else None
        x0, x1, topo_tab = (fig["x0"], fig["x1"], None) if fig else _faixa(pg, w)
        if topo_tab is not None and topo_tab < 0:          # borda da tabela desenhada fora da página (04/02/2026, p. 3): não há título a mostrar
            topo_tab = None
        lt, lb = _linha_y(pg, w, x0, x1)
        cab = _cabecalho(pg, w, x0, x1) if not via else ({"top": w["cab_top"]} if w.get("cab_top") else None)
        if cab and lb - cab["top"] <= 520:
            return _img(pg, (x0 - 4, cab["top"] - 6, x1 + 4, lb + 4)), "bloco_inteiro" + via
        partes = []
        if cab:
            partes.append(_img(pg, (x0 - 4, cab["top"] - 6, x1 + 4, cab["top"] + 110))); como = "cabecalho+linha"
        elif topo_tab is not None and lt - topo_tab > 4:
            partes.append(_img(pg, (x0 - 4, topo_tab - 2, x1 + 4, min(topo_tab + 34, lt)))); como = "titulos_da_tabela+linha"
        else:
            como = "so_linha"
        partes.append(_img(pg, (x0 - 4, lt - 2, x1 + 4, lb + 2)))
        larg = max(p.width for p in partes); sep = 14
        alt = sum(p.height for p in partes) + sep * (len(partes) - 1)
        out = Image.new("RGB", (larg, alt), "white"); y = 0
        for i, p in enumerate(partes):
            out.paste(p, (0, y)); y += p.height
            if i < len(partes) - 1:
                d = ImageDraw.Draw(out)
                for x in range(0, larg, 12):
                    d.line([(x, y + sep // 2), (x + 6, y + sep // 2)], fill=(150, 150, 150), width=2)
                y += sep
        return out, como + via

def principal(csv_painel, acervo, saida):
    saida = Path(saida); saida.mkdir(parents=True, exist_ok=True); man = {}
    for r in csv.DictReader(open(csv_painel, encoding="utf-8-sig"), delimiter=";"):
        pdf = Path(acervo) / r["url"].rsplit("/", 1)[-1]
        try:
            img, como = recortar(pdf, int(r["page"] or 0), r["process"], r.get("server") or "") if pdf.exists() else (None, "pdf_ausente")
        except Exception as e:
            img, como = None, f"erro:{type(e).__name__}"
        if img is not None:
            img.save(saida / f"{r['id']}.jpg", quality=72)
        processo = (r.get("process") or "").strip()
        documento = (r.get("document") or r.get("documento") or "").strip()
        man[r["id"]] = {"arquivo": f"{r['id']}.jpg" if img is not None else None, "pagina": r["page"], "como": como,
                        "resenha": r.get("resenha") or "",
                        "referencia_tipo": "Processo" if processo else ("Nº do Documento" if documento else ""),
                        "referencia": processo or documento,
                        "link": f"{r['url']}#page={r['page']}" if r.get("url") and r.get("page") else "",
                        "grifo": False}
    (saida / "recortes.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    from collections import Counter
    print(json.dumps(Counter(v["como"] for v in man.values()), ensure_ascii=False))

if __name__ == "__main__":
    principal(*sys.argv[1:4])
