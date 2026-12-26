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
from contextlib import closing
from pathlib import Path

VERSAO = "releitura-celula-2026.12.24-3"   # caminho pela imagem quando a linha não está na camada de texto
ROMANOS = {"I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"}
CLASSES = {"A", "B", "C", "D", "E", "F"}
RESOLUCOES = (300, 450)
RESOLUCAO_DA_VAZIA = 600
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
        if alt >= 0.97 * h:      # divisória da tabela que entrou no recorte (434/2026, DOE de 11/08/2026)
            continue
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


def _nivel_por_extenso(img) -> str:
    """"NÍVEL 3", como a Polícia Civil imprime (440/2026, DOE de 11/08/2026), na mesma escrita dos outros níveis."""
    from . import ocr
    lido = re.sub(r"[^0-9A-Z]", "", (ocr.texto(img, config="--psm 7") or "").upper().replace("Í", "I"))
    m = re.fullmatch(r"NIVEL([1-9]|10)", lido)
    return ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")[int(m[1]) - 1] if m else ""


def _ocr(pg, bbox, dominio, cache: dict, chave_base: str):
    """Duas leituras da célula. Se uma saiu vazia, ela é refeita em tamanho maior e só vale se repetir a outra."""
    leituras = _ler_nas_resolucoes(pg, bbox, dominio, cache, chave_base, RESOLUCOES)
    textos = [x["texto"] for x in leituras]
    if sorted(map(bool, textos)) == [False, True] and max(textos) in dominio:
        maior = _ler_nas_resolucoes(pg, bbox, dominio, cache, chave_base, (RESOLUCAO_DA_VAZIA,))[0]
        if maior["texto"] == max(textos):
            leituras[textos.index("")] = maior
    return leituras


def _ler_nas_resolucoes(pg, bbox, dominio, cache: dict, chave_base: str, resolucoes):
    lista = "IVX" if dominio is ROMANOS else "ABCDEF"
    leituras = []
    for dpi in resolucoes:
        k = hashlib.sha256(f"{chave_base}|{[round(v, 1) for v in bbox]}|{dpi}|{VERSAO}|{lista}".encode()).hexdigest()
        if k not in cache:
            img = pg.crop(bbox).to_image(resolution=dpi).original
            if dominio is ROMANOS:
                texto = _romanos_por_forma(img) or _nivel_por_extenso(img)
            else:
                from . import ocr               # porta única do Tesseract no projeto (limites de tempo e uso)
                texto = (ocr.texto(img, config=f"--psm 7 -c tessedit_char_whitelist={lista}") or "").strip()
            cache[k] = {"tinta": _tinta(img), "texto": texto}
        leituras.append(cache[k])
    return leituras


# --- caminho pela IMAGEM (20/12/2026, A/B de 09/01 p. 23, Resenha 002) ------------------------------------------------
# Quando a grade é desenhada como imagem, a linha e o cabeçalho não existem na camada de texto e a releitura acima
# marcava PENDENTE ("linha física não localizada"). Aqui, só para HORIZONTAL: o processo e o título "Niv. Ant." são
# achados pela imagem (porta única do OCR, ocr.dados); as divisórias da grade são as colunas de tinta contínua do
# título até a linha (letras não são contínuas); "Atual" é a coluna vizinha à direita de "Niv. Ant." na MESMA grade.
# O valor sai do mesmo leitor por forma dos glifos, em duas resoluções; só entra se as duas concordarem.
_DPI_IMG = 300


def _pagina_ocr(pg, cache_pag: dict, chave: str):
    if chave not in cache_pag:
        from . import ocr
        im = pg.to_image(resolution=_DPI_IMG).original.convert("L")
        cache_pag[chave] = (im, ocr.dados(im))
    return cache_pag[chave]


def _verticais_img(im, y0, y1, x_ini, x_fim):
    px = im.load(); alt = max(1, y1 - y0)
    xs = [x for x in range(max(0, x_ini), min(im.width, x_fim)) if sum(1 for y in range(y0, y1) if px[x, y] < 120) >= 0.85 * alt]
    blocos = []
    for x in xs:
        if blocos and x - blocos[-1][-1] <= 2:
            blocos[-1].append(x)
        else:
            blocos.append([x])
    return [sum(b) / len(b) for b in blocos]


def _horizontais_img(im, x0, x1, y_ref, alcance):
    px = im.load(); larg = max(1, x1 - x0)
    return [y for y in range(max(0, y_ref - alcance), min(im.height, y_ref + alcance))
            if sum(1 for x in range(x0, x1) if px[x, y] < 120) >= 0.85 * larg]


SEM_COLUNA = "SEM_COLUNA"      # a grade do ato foi achada e não tem coluna de nível/classe: NAO_PUBLICADO


def _grade_da_linha(im, d, il, cache_pag: dict, chave: str):
    """Colunas da grade à direita do processo da linha `il`, cada uma com o título lido por OCR local SÓ na célula
    de título (o OCR da página inteira perde títulos pequenos ou quebrados em duas linhas, ex.: "Niv." / "Ant.").
    Devolve (colunas, fechada): colunas = [(x_esq, x_dir, titulo_normalizado)]; fechada = a grade termina na última
    coluna (a seguinte não tem título ou não há mais divisória). None quando a grade não é achada."""
    from . import ocr
    k = _DPI_IMG / 72
    yL, hL, xL, wL = d["top"][il], d["height"][il], d["left"][il], d["width"][il]
    tit = [j for j, t in enumerate(d["text"]) if _n(t or "").endswith(("PROCESSO", "DOCUMENTO", "MATRICULA")) and d["top"][j] < yL
           and abs((d["left"][j] + d["width"][j] / 2) - (xL + wL / 2)) < 250]
    if not tit:
        return None
    jt = max(tit, key=lambda j: d["top"][j])
    yt, ht = d["top"][jt], d["height"][jt]
    v = [x for x in _verticais_img(im, yt, yL + hL, 0, im.width) if x > xL + wL / 2]
    if len(v) < 2:
        return None
    hs = _horizontais_img(im, int(v[0]) + 3, int(v[1]) - 3, (yt + yL) // 2, (yL - yt) // 2 + int(20 * k))
    topo = max([y for y in hs if y < yt], default=None)
    base = min([y for y in hs if yt + ht < y <= yL], default=None)      # linha logo abaixo dos títulos
    if topo is None or base is None:
        return None
    chave_g = (chave, "grade", int(yt), tuple(int(x) for x in v))
    if chave_g not in cache_pag:
        colunas = []
        for a, b in zip(v, v[1:]):
            if b - a > 200 * k:                                              # coluna "Nome" chega a ~130 pt
                break
            titulo = _n(ocr.texto(im.crop((int(a) + 4, int(topo) + 3, int(b) - 4, int(base) - 2)), "--psm 6"))
            if not titulo:
                break
            colunas.append((a, b, titulo))
        # fechada = prova física: a linha de topo dos títulos NÃO continua à direita da última coluna lida
        fim = colunas[-1][1] if colunas else v[0]
        px = im.load()
        trecho = range(int(fim) + 6, min(im.width, int(fim) + int(15 * k)))
        fechada = bool(colunas) and not any(
            sum(1 for x in trecho if px[x, y] < 120) >= 0.85 * max(1, len(trecho)) for y in range(int(topo) - 2, int(topo) + 3))
        cache_pag[chave_g] = (colunas, fechada, topo, base)
    return cache_pag[chave_g]


def _papel(titulo: str) -> str | None:
    if "ANT" in titulo and ("NIV" in titulo or "NV" in titulo):
        return "nivel_anterior"
    if "ATU" in titulo:
        return "nivel_atual"
    if re.match(r"P[/I1L]?CLAS", titulo):                # a barra de "P/Classe" sai lida como letra ("PICLASSE", 311 e 338/2026)
        return "classe_posterior"
    if titulo.startswith("CLASSE"):
        return "classe_anterior"
    return None


def _linha_na_imagem(d: dict, processo: str | None, matricula: str | None) -> int | None:
    """Posição da palavra que identifica a linha: o processo, se só aparece uma vez na página; senão a matrícula, também única
    (o mesmo Nº do Documento se repete em todas as linhas da 440/2026, DOE de 11/08/2026)."""
    from . import ocr
    def achar(alvo, ajuste):
        return [i for i, t in enumerate(d["text"]) if re.sub(r"\D", "", ajuste(t or "")) == alvo] if len(alvo) >= 5 else []
    pelo_processo = achar(re.sub(r"\D", "", processo or ""), ocr.corrigir_serie_processo)
    if len(pelo_processo) == 1:
        return pelo_processo[0]
    pela_matricula = achar(re.sub(r"\D", "", matricula or ""), str)
    if len(pela_matricula) == 1:
        return pela_matricula[0]
    return pelo_processo[0] if pelo_processo and not matricula else None


def celula_pela_imagem(pg, processo: str, campo: str, cache_pag: dict, chave: str, matricula: str | None = None):
    """Caixa (pt) da célula `campo` da linha do `processo`, achada pela IMAGEM da página e pela estrutura da grade.
    SEM_COLUNA só quando todas as colunas da grade têm título lido, a grade termina ali e nenhum título é de
    nível/classe (ex.: tabela de indeferimento sem destino); None quando falta qualquer prova. Nada é inventado."""
    k = _DPI_IMG / 72
    im, d = _pagina_ocr(pg, cache_pag, chave)
    il = _linha_na_imagem(d, processo, matricula)
    if il is None:
        return None
    grade = _grade_da_linha(im, d, il, cache_pag, chave)
    if grade is None:
        return None
    colunas, fechada, _, base = grade
    papeis = [_papel(t) for _, _, t in colunas]
    if campo not in papeis:
        nomes = " ".join(t for _, _, t in colunas)
        if fechada and len(colunas) >= 3 and not any(papeis) and "MATRIC" in nomes and "NOME" in nomes \
                and "CLAS" not in nomes and "NIV" not in nomes:
            return SEM_COLUNA
        return None
    if papeis.count(campo) != 1:
        return None
    n = papeis.index(campo)
    a, b, _ = colunas[n]
    if b - a > 60 * k:
        return None
    yL, hL = d["top"][il], d["height"][il]
    # A coluna pode não ter o traço entre as linhas (158/2026, DOE de 09/04/2026): vale o da coluna vizinha da mesma grade.
    for va, vb, _ in [colunas[n], *colunas[n + 1:n + 2], *colunas[max(0, n - 1):n]]:
        hs = _horizontais_img(im, int(va) + 3, int(vb) - 3, yL + hL // 2, int(45 * k))
        cima = max([y for y in hs if base - 3 <= y <= yL], default=None)
        baixo = min([y for y in hs if y >= yL + hL], default=None)            # linha pode ter duas alturas
        if cima is not None and baixo is not None:
            break
    else:
        return None
    return (a / k + 1.2, cima / k + 0.8, b / k - 1.2, baixo / k - 0.8)   # mesma margem do caminho pelo texto



def _tentar_pela_imagem(pg, processo, campo, dominio, cache: dict, cache_pag: dict, chave: str, anterior: dict,
                        matricula: str | None = None) -> dict | None:
    """O recorte pelo texto deu leituras diferentes (a borda da célula entrou): tenta a célula medida na imagem. Só aceita duas
    leituras iguais e válidas; fora disso, None, e a pendência continua."""
    bbox = celula_pela_imagem(pg, processo, campo, cache_pag, chave, matricula)
    if not isinstance(bbox, tuple):
        return None
    l1, l2 = _ocr(pg, bbox, dominio, cache, chave)
    if l1["texto"] != l2["texto"] or l1["texto"] not in dominio:
        return None
    return {**anterior, "metodo": "releitura-local-celula-pela-imagem", "recorte_pt": [round(v, 1) for v in bbox], "estado": "LIDO_POR_OCR_LOCAL",
            "literal": [l1["texto"], l2["texto"]], "tinta": [l1["tinta"], l2["tinta"]], "literal_do_recorte_pelo_texto": anterior.get("literal"),
            "motivo": "recorte pelo texto pegou a borda; célula medida pela grade da imagem", "valor": l1["texto"]}


def _nivel_por_dois_metodos(pg, bbox) -> tuple[str, str]:
    """(pela forma do desenho, pelo Tesseract): cada um só opina quando as duas resoluções dizem o mesmo nível."""
    from . import ocr
    forma, tess = [], []
    for dpi in RESOLUCOES:
        img = pg.crop(bbox).to_image(resolution=dpi).original
        forma.append(_romanos_por_forma(img))
        tess.append(re.sub(r"[^IVX]", "", (ocr.texto(img, config="--psm 7 -c tessedit_char_whitelist=IVX") or "").upper()))
    um = lambda v: v[0] if v[0] == v[1] and v[0] in ROMANOS else ""
    return um(forma), um(tess)


def niveis_na_celula(pg, processo, matricula, det: dict, cache_pag: dict, chave: str) -> dict[str, list[str]]:
    """Os dois níveis lidos na célula da própria linha, para conferir pulo de nível. {"celula": [de, para]} pela forma do desenho e
    {"celula_ocr": ...} pelo Tesseract. O campo que já tinha sido lido pela forma precisa também do Tesseract: um método não confirma
    a si mesmo."""
    forma, tess = [], []
    for campo in ("nivel_anterior", "nivel_atual"):
        bbox = celula_pela_imagem(pg, processo, campo, cache_pag, chave, matricula)
        if not isinstance(bbox, tuple) and not isinstance(bbox, str) or bbox == SEM_COLUNA:
            return {}
        f, t = _nivel_por_dois_metodos(pg, bbox)
        relido = ((det.get("releitura_celula") or {}).get(campo) or {}).get("estado") == "LIDO_POR_OCR_LOCAL"
        if not f or (relido and t != f):
            return {}
        forma.append(f)
        tess.append(t)
    return {"celula": forma, **({"celula_ocr": tess} if tess == forma else {})}


def _conferir_letra_isolada(pg, processo, det: dict, reg: dict, cache: dict, cache_pag: dict, chave: str) -> None:
    """A leitura trouxe uma letra só e o classificador a guardou como classe de destino, com o aviso de que a anterior faltava.
    Lida a anterior na imagem, o aviso sai. Se as duas ficaram iguais, a letra isolada era a anterior: o destino é lido na célula dele."""
    if not det.get("classe_anterior") or not det.pop("classe_anterior_nao_lida", False) or det["classe_anterior"] != det.get("classe_posterior"):
        return
    lido = _tentar_pela_imagem(pg, processo, "classe_posterior", CLASSES, cache, cache_pag, chave, {"literal": [det["classe_posterior"]]})
    if lido and lido["valor"] != det["classe_posterior"]:
        det["classe_posterior"] = lido.pop("valor")
        reg["classe_posterior"] = {**lido, "motivo": "a letra isolada lida na linha era a classe anterior; destino lido na célula dele"}
        det["classe_posterior_estado"] = "LIDO_POR_OCR_LOCAL"


def _pdfs(acervo) -> dict:
    """PDFs da pasta (e das subpastas, como a do robô), pelo SHA-256 do conteúdo."""
    return {hashlib.sha256(f.read_bytes()).hexdigest(): f for f in sorted(Path(acervo).rglob("*.pdf"))}


MEMORIA = "releituras.json"
SO_COM_O_PDF = ("processo_impresso", "parecer")      # evidência que a classificação tira da grade do PDF e perde se ele já foi descartado


def _linhas_memoria(con):
    return con.execute("SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, d.detalhe FROM decisao d JOIN ato a ON a.id = d.ato_id "
                       "WHERE a.gerencia = 'GEDIV'").fetchall()


def _chave(d) -> str:
    return "|".join(str(v or "") for v in (d["sha256"], d["pagina"], _n(d["processo"]), re.sub(r"\D", "", d["matricula"] or ""), _n(d["servidor"])))


def guardar_memoria(pasta: Path) -> int:
    """O que foi relido na imagem fica guardado fora da base: reclassificar tudo apaga o detalhe, e o PDF já pode ter sido
    descartado (revisão independente, 22/12/2026)."""
    arq = Path(pasta) / MEMORIA
    mem = json.loads(arq.read_text(encoding="utf-8")) if arq.is_file() else {}
    con = sqlite3.connect(Path(pasta) / "observatorio.sqlite3")
    con.row_factory = sqlite3.Row
    try:
        for d in _linhas_memoria(con):
            det = json.loads(d["detalhe"] or "{}")
            reg = {c: r for c, r in (det.get("releitura_celula") or {}).items() if isinstance(r, dict) and r.get("estado")}
            extras = {c: det[c] for c in SO_COM_O_PDF if det.get(c)}
            if reg or extras or det.get("matricula_relida"):
                mem[_chave(d)] = {"extras": extras, "campos": {c: {"valor": det.get(c), "registro": r} for c, r in reg.items()},
                                  **({"matricula": d["matricula"], "matricula_relida": det["matricula_relida"]} if det.get("matricula_relida") else {})}
    finally:
        con.close()
    temp = arq.with_suffix(".tmp")
    temp.write_text(json.dumps(mem, ensure_ascii=False), encoding="utf-8")
    temp.replace(arq)
    return len(mem)


def aplicar_memoria(pasta: Path) -> int:
    """Devolve à base o que já tinha sido relido, só em campo VAZIO da mesma linha (mesmo PDF, página, processo, matrícula e
    nome). Duas linhas com a mesma chave: nenhuma é tocada."""
    arq = Path(pasta) / MEMORIA
    if not arq.is_file():
        return 0
    mem, n = json.loads(arq.read_text(encoding="utf-8")), 0
    con = sqlite3.connect(Path(pasta) / "observatorio.sqlite3")
    con.row_factory = sqlite3.Row
    try:
        linhas: dict = {}
        for d in _linhas_memoria(con):
            linhas.setdefault(_chave(d), []).append(d)
        for chave, ds in linhas.items():
            m = mem.get(chave)
            if not m or len(ds) != 1:
                continue
            d, det = ds[0], json.loads(ds[0]["detalhe"] or "{}")
            antes, matricula = json.dumps(det, sort_keys=True), d["matricula"]
            for c, x in (m.get("campos") or {}).items():
                if det.get(c) or det.get(c + "_estado"):
                    continue
                if x["valor"]:
                    det[c] = x["valor"]
                det[c + "_estado"] = x["registro"]["estado"]
                det.setdefault("releitura_celula", {})[c] = x["registro"]
            for c, v in (m.get("extras") or {}).items():
                if c != "parecer":
                    det.setdefault(c, v)
                elif "parecer" not in det and det.get("ato_abono") == v:
                    # CC-03: sem o PDF, a classificação volta a chamar de `ato_abono` o que a grade provou ser o Parecer. Só o nome
                    # do campo muda, e só se a leitura nova trouxe o mesmo valor; valor diferente ou ausente fica como foi lido.
                    det["parecer"] = det.pop("ato_abono")
            if m.get("matricula") and "-" not in (matricula or ""):
                matricula, det["matricula_relida"] = m["matricula"], m["matricula_relida"]
            if json.dumps(det, sort_keys=True) != antes:
                con.execute("UPDATE decisao SET matricula = ?, detalhe = ? WHERE id = ?", (matricula, json.dumps(det, ensure_ascii=False), d["id"]))
                n += 1
        con.commit()
    finally:
        con.close()
    return n


def etapa_da_rotina(pasta: Path) -> dict:
    """Depois de ler e classificar, antes da conferência das leituras e do descarte dos PDFs: releituras já feitas de volta
    à base, releitura do que ainda está vazio nas edições com PDF e, com tudo lido, republicações por pares."""
    from ..gerencias.gediv import grupo_por_lei, republicacao_pares
    pasta = Path(pasta)
    banco = pasta / "observatorio.sqlite3"
    r = {"devolvidas_da_memoria": aplicar_memoria(pasta)}
    r["celulas"] = reler(banco, pasta / "acervo", pasta / "releitura-cache.json")
    r["tracos"] = reler_tracos(banco, pasta / "acervo")
    # CC-15: por último, para comparar a republicação com a original já com o que foi relido (antes, um nível só da memória
    # parecia vazio, a diferença não era vista e a linha corrigida pela republicação ia ao painel até a rotina seguinte)
    r["republicacao"] = republicacao_pares.vincular(banco)
    with closing(sqlite3.connect(banco)) as con:
        r["grupo_pela_lei"] = grupo_por_lei.aplicar(con)
    r["na_memoria"] = guardar_memoria(pasta)
    return r


def reler(banco: Path, acervo: Path, cache_arq: Path | None = None) -> dict:
    import pdfplumber
    from . import ocr
    cache = json.loads(cache_arq.read_text()) if cache_arq and cache_arq.is_file() else {}
    pdfs = _pdfs(acervo)
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res = {"versao": VERSAO, "campos_vazios_examinados": 0, "lidos_por_ocr": 0, "nao_publicado": 0,
           "pendente_de_leitura": 0, "linha_nao_localizada": 0, "por_motivo": {}}
    abertos = {}
    pagina_atual = None
    cache_pag: dict = {}
    try:
        linhas = con.execute(
            "SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.detalhe, a.modalidade FROM decisao d "
            "JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV' AND a.eixo = 'PROGRESSAO' AND a.natureza = 'ORIGINAL'"
        ).fetchall()
        for d in linhas:
            det = json.loads(d["detalhe"] or "{}")
            reg0 = det.get("releitura_celula") or {}
            campos = [(c, h) for c, h in CAMPOS.get(d["modalidade"], ()) if not det.get(c) and (
                not det.get(c + "_estado") or (det.get(c + "_estado") == "PENDENTE_DE_LEITURA"
                                              and "não localizada" in ((reg0.get(c) or {}).get("motivo") or "")))]
            if not campos:
                continue
            reg = det.setdefault("releitura_celula", {})
            f = pdfs.get(d["sha256"])
            if f is None or not d["pagina"]:
                continue
            if f not in abertos:
                abertos[f] = pdfplumber.open(f)
            pg = abertos[f].pages[int(d["pagina"]) - 1]
            if (f, d["pagina"]) != pagina_atual:           # o limite de OCR é por página; sem isto ele somava todas (r2, 8 edições)
                ocr.iniciar_arquivo()
                ocr.iniciar_pagina()
                pagina_atual = (f, d["pagina"])
            # Uma página lenta não derruba as outras: o que faltou da linha fica pendente (revisão independente, 22/12/2026).
            try:
                w = _linha(pg, d["processo"], d["matricula"])
                for campo, _ in campos:
                    res["campos_vazios_examinados"] += 1
                    if w is None:
                        bbox = celula_pela_imagem(pg, d["processo"], campo, cache_pag, f"{d['sha256']}|{d['pagina']}", d["matricula"])
                        if bbox == SEM_COLUNA:
                            reg[campo] = {"estado": "NAO_PUBLICADO", "metodo": "releitura-local-celula-pela-imagem",
                                          "motivo": "a linha de títulos da grade (lida pela imagem) não tem coluna de nível/classe"}
                            det[campo + "_estado"] = "NAO_PUBLICADO"; res["nao_publicado"] += 1
                            res["por_motivo"]["NAO_PUBLICADO"] = res["por_motivo"].get("NAO_PUBLICADO", 0) + 1
                            continue
                        if bbox is None:
                            reg[campo] = {"estado": "PENDENTE_DE_LEITURA", "motivo": "linha física não localizada pelo processo/matrícula impressos"}
                            det[campo + "_estado"] = "PENDENTE_DE_LEITURA"
                            res["linha_nao_localizada"] += 1
                            continue
                        dominio = ROMANOS if d["modalidade"] == "HORIZONTAL" else CLASSES
                        l1, l2 = _ocr(pg, bbox, dominio, cache, f"{d['sha256']}|{d['pagina']}")
                        registro = {"metodo": "releitura-local-celula-pela-imagem",
                                    "motor": "forma dos glifos I/V/X (determinístico)" if dominio is ROMANOS else "Tesseract local, só A–F",
                                    "resolucoes": list(RESOLUCOES), "recorte_pt": [round(v, 1) for v in bbox],
                                    "literal": [l1["texto"], l2["texto"]], "tinta": [l1["tinta"], l2["tinta"]],
                                    "motivo": "linha fora da camada de texto; linha e coluna achadas pela imagem"}
                        if l1["tinta"] < 8 and l2["tinta"] < 18:
                            registro["estado"] = "NAO_PUBLICADO"; res["nao_publicado"] += 1
                        elif l1["texto"] == l2["texto"] and l1["texto"] in dominio:
                            registro["estado"] = "LIDO_POR_OCR_LOCAL"; det[campo] = l1["texto"]; res["lidos_por_ocr"] += 1
                        else:
                            registro["estado"] = "PENDENTE_DE_LEITURA"; res["pendente_de_leitura"] += 1
                        det[campo + "_estado"] = registro["estado"]
                        reg[campo] = registro
                        res["por_motivo"][registro["estado"]] = res["por_motivo"].get(registro["estado"], 0) + 1
                        continue
                    cabs = [c for nome, c in _cabecalhos(pg, d["modalidade"]) if nome == campo and c["top"] < w["top"] and _mesma_coluna(pg, c, w)]
                    if not cabs:
                        # Título da grade fora da camada de texto (160 e 405/2026): a célula é procurada pela imagem antes de concluir.
                        pela_imagem = _tentar_pela_imagem(pg, d["processo"], campo, ROMANOS if d["modalidade"] == "HORIZONTAL" else CLASSES,
                                                          cache, cache_pag, f"{d['sha256']}|{d['pagina']}", {}, d["matricula"])
                        if pela_imagem:
                            det[campo] = pela_imagem.pop("valor")
                            det[campo + "_estado"] = pela_imagem["estado"]
                            reg[campo] = {**pela_imagem, "motivo": "título da grade fora da camada de texto; célula medida pela imagem"}
                            res["lidos_por_ocr"] += 1
                            continue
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
                        pela_imagem = _tentar_pela_imagem(pg, d["processo"], campo, dominio, cache, cache_pag, f"{d['sha256']}|{d['pagina']}", registro)
                        if pela_imagem:
                            det[campo] = pela_imagem.pop("valor")
                            registro = pela_imagem
                            res["lidos_por_ocr"] += 1
                        else:
                            res["pendente_de_leitura"] += 1
                        det[campo + "_estado"] = registro["estado"]
                    reg[campo] = registro
                    res["por_motivo"][registro["estado"]] = res["por_motivo"].get(registro["estado"], 0) + 1
                _conferir_letra_isolada(pg, d["processo"], det, reg, cache, cache_pag, f"{d['sha256']}|{d['pagina']}")
            except ocr.OcrEsgotado:
                for campo, _ in campos:
                    if not det.get(campo + "_estado"):
                        reg[campo] = {"estado": "PENDENTE_DE_LEITURA", "motivo": "linha não localizada a tempo: o OCR da página passou do limite"}
                        det[campo + "_estado"] = "PENDENTE_DE_LEITURA"
                res["ocr_esgotado"] = res.get("ocr_esgotado", 0) + 1
            con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(det, ensure_ascii=False), d["id"]))
        con.commit()
    finally:
        con.close()
        for p in abertos.values():
            p.close()
        if cache_arq:
            cache_arq.write_text(json.dumps(cache))
    return res


def _tem_traco(im) -> bool:
    """O traço antes do último algarismo, pela FORMA: um trecho de colunas com tinta só na faixa do meio (o Tesseract o perde ou
    o inventa conforme a resolução). `im`: recorte em tons de cinza, justo ao número."""
    larg, alt = im.size
    px = im.load()
    escuro = [[px[x, y] < 140 for y in range(alt)] for x in range(larg)]
    com_tinta = [sum(escuro[x][y] for x in range(larg)) for y in range(alt)]
    faixas, atual = [], []
    for y in range(alt):                                   # a régua da tabela (tinta de ponta a ponta) separa as faixas
        if 0 < com_tinta[y] < 0.8 * larg:
            atual.append(y)
        elif atual:
            faixas.append(atual); atual = []
    linhas = max([*faixas, atual], key=len)
    cols = [x for x in range(larg) if any(escuro[x][y] for y in linhas)]
    if not linhas or not cols:
        return False
    topo, h = linhas[0], linhas[-1] - linhas[0] + 1
    esq, w = cols[0], cols[-1] - cols[0] + 1
    corrida = 0
    for x in range(esq + int(0.65 * w), esq + int(0.93 * w)):
        ys = [y - topo for y in linhas if escuro[x][y]]
        no_meio = bool(ys) and ys[-1] - ys[0] < 0.28 * h and 0.40 * h < (ys[0] + ys[-1]) / 2 < 0.78 * h
        corrida = corrida + 1 if no_meio else 0
        if corrida >= 0.18 * h:
            ini = x - corrida + 1                          # o braço do 4 ou do 7 é colado ao algarismo; o traço vem depois de um vão
            return any(not any(escuro[c][y] for y in linhas) for c in range(max(0, ini - max(2, int(0.12 * h))), ini))
    return False


def _matricula_na_imagem(pg, digitos: str, cache_pag: dict, chave: str) -> str | None:
    """Acha a célula da matrícula na imagem (no máximo um algarismo diferente, e um só candidato) e olha se há traço."""
    im, d = _pagina_ocr(pg, cache_pag, chave)
    def igual(t):
        n = re.sub(r"\D", "", t or "")
        return len(n) == len(digitos) and sum(a != b for a, b in zip(n, digitos)) <= 1
    achados = [i for i, t in enumerate(d["text"]) if igual(t)]
    if len(achados) != 1:
        return None
    i, k = achados[0], _DPI_IMG / 72
    caixa = (max(0, d["left"][i] / k - 1), max(0, d["top"][i] / k - 1), (d["left"][i] + d["width"][i]) / k + 1, (d["top"][i] + d["height"][i]) / k + 1)
    if all(_tem_traco(pg.crop(caixa).to_image(resolution=dpi).original.convert("L")) for dpi in (600, 900)):
        return f"{digitos[:-1]}-{digitos[-1]}"
    return None


def reler_tracos(banco: Path, acervo: Path) -> dict:
    """Traço da matrícula perdido na leitura (057 de 11/02/2026, itens 37 e 41 da conferência da Dot). Só examina a linha sem
    traço quando outra linha do MESMO ato tem traço; o traço só entra se a imagem da própria célula mostrar. Nada é deduzido."""
    import pdfplumber
    pdfs = _pdfs(acervo)
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res, cache_pag = {"examinadas": 0, "traco_lido": 0, "continuam_como_lidas": 0}, {}
    try:
        for d in con.execute("SELECT d.id, d.sha256, d.pagina, d.matricula, d.detalhe FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV' "
                             "AND d.matricula GLOB '[0-9]*' AND instr(d.matricula, '-') = 0 AND EXISTS "
                             "(SELECT 1 FROM decisao x WHERE x.ato_id = d.ato_id AND instr(x.matricula, '-') > 0)").fetchall():
            f = pdfs.get(d["sha256"])
            if f is None or not d["pagina"]:
                continue
            res["examinadas"] += 1
            from . import ocr
            ocr.iniciar_arquivo()
            ocr.iniciar_pagina()
            try:
                with pdfplumber.open(f) as doc:
                    novo = _matricula_na_imagem(doc.pages[int(d["pagina"]) - 1], d["matricula"], cache_pag, f"{d['sha256']}|{d['pagina']}")
            except ocr.OcrEsgotado:      # uma página lenta não derruba as outras linhas
                res["ocr_esgotado"] = res.get("ocr_esgotado", 0) + 1
                continue
            if not novo:
                res["continuam_como_lidas"] += 1
                continue
            det = json.loads(d["detalhe"] or "{}")
            det["matricula_relida"] = {"antes": d["matricula"], "metodo": "forma do traço na célula, em duas resoluções", "motivo": "traço perdido na leitura"}
            con.execute("UPDATE decisao SET matricula = ?, detalhe = ? WHERE id = ?", (novo, json.dumps(det, ensure_ascii=False), d["id"]))
            res["traco_lido"] += 1
        con.commit()
    finally:
        con.close()
    return res


def principal(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Releitura dirigida de nível/classe vazios (OCR local por célula)")
    ap.add_argument("--dados", required=True)
    ap.add_argument("--acervo", required=True)
    ap.add_argument("--cache", default=None)
    a = ap.parse_args(argv)
    banco = Path(a.dados) / "observatorio.sqlite3"
    r = reler(banco, Path(a.acervo), Path(a.cache) if a.cache else None)
    r["matricula_traco"] = reler_tracos(banco, Path(a.acervo))
    from ..gerencias.gediv import grupo_por_lei, republicacao_pares
    r["republicacao"] = republicacao_pares.vincular(banco)      # CC-15: a mesma ordem da rotina
    with closing(sqlite3.connect(banco)) as con:
        r["grupo_pela_lei"] = grupo_por_lei.aplicar(con)
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
