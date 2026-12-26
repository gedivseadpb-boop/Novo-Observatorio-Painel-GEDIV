"""OCR de TABELA guiado pela geometria vetorial do PDF.

Problema real (DOE 07/11/2026, p. 7, resenhas 579 e 580): a tabela inteira está em fonte sem mapeamento de
caracteres. O texto nativo sai como "(cid:N)" e o OCR do bloco inteiro, prejudicado pelas linhas grossas da
grade, devolve só a primeira e a última coluna (matrícula, nome, cargo e nível anterior se perdem).

Solução: o próprio PDF desenha a grade da tabela. As bordas das células (linhas e retângulos vetoriais) dão as
colunas e as linhas. Cada COLUNA é recortada por dentro das bordas (sem as linhas verticais) e lida pelo
Tesseract; cada palavra reconhecida vai para a célula cuja faixa vertical a contém. Cada LINHA da tabela vira
uma única palavra posicionada (células na ordem das colunas, largura da linha inteira), de modo que a
reconstrução da página (`pagina.ler_pagina`) devolve uma linha de texto por linha da tabela e os vãos entre
células nunca são tomados por corredores entre colunas da página.

Não conhece regras de gerência. Sem tabela vetorial reconhecível no bloco, devolve None e o chamador usa o
OCR do bloco inteiro (comportamento anterior).
"""
from __future__ import annotations

import re

from . import chave_da_fonte, ocr, tabela_raster
from .pagina import Palavra

RESOLUCAO = 600          # pontos por polegada no recorte; a 400, em letra de 4 pt, "2026" saía "2028" (067/2026, DOE de 03/02/2026)
RESOLUCAO_CONFERENCIA = 800   # segunda leitura, só da coluna que tem célula duvidosa
CONFIANCA_CELULA = 70    # abaixo disto a célula é relida; fica a leitura mais segura das duas
RECUO_BORDA = 1.5        # pt recuados de cada borda vertical, para a linha da grade não entrar no recorte
MIN_LINHAS, MIN_COLUNAS = 2, 2
# Salvaguardas medidas no conjunto-ouro (12/11/2026). Em 02/10/2026, p. 5, a "tabela" encontrada era a grade de
# diagramação da coluna: 1,81 vez a área do bloco ilegível e só 62% de células ilegíveis — usá-la apagou resenhas
# legíveis. Nas tabelas reais da Polícia Civil (07/11/2026, p. 7): 1,1 vez e 95%. Limite calibrado com apenas esses
# dois casos reais (mais um sintético com cabeçalho alto, 1,31): rever quando houver mais exemplos.
MARGEM_BUSCA = 24.0      # pt acima do bloco ilegível em que a tabela é procurada (o cabeçalho das colunas costuma ser legível)
MAX_AREA_TABELA_SOBRE_BLOCO = 1.3
MIN_FRACAO_CELULAS_ILEGIVEIS = 0.8


def _tem_tabela_dentro(pagina, tabela, palavras_nativas, ilegivel) -> bool:
    """A grade achada é só a MOLDURA da resenha: outra tabela, com colunas, está inteira numa célula da largura toda dela. Lida
    como texto corrido, a tabela das pessoas se perdia (501/2026, DOE de 20/10/2026: 7 decisões). Vale também quando essa célula
    já traz, legível, um número de processo ou de matrícula: a releitura trocava a linha boa por letras soltas (553/2026, DOE
    de 10/10/2026)."""
    corridas = [linha.cells for inteira, linhas in _faixas(tabela) if inteira for linha in linhas]
    if not corridas:
        return False
    caixas = [c for celulas in corridas for c in celulas if c]
    if any(not ilegivel(w["text"]) and re.search(r"\d{5}", w["text"]) and any(
            c[0] <= (w["x0"] + w["x1"]) / 2 <= c[2] and c[1] <= (w["top"] + w["bottom"]) / 2 <= c[3] for c in caixas) for w in palavras_nativas):
        return True
    x0, topo, x1, base = tabela.bbox               # a moldura inteira: a tabela pode estar longe do trecho ilegível
    dentro = pagina.crop((max(0.0, x0), max(0.0, topo), min(float(pagina.width), x1), min(float(pagina.height), base)))
    return any(len(t.rows) >= MIN_LINHAS and max(sum(1 for c in l.cells if c) for l in t.rows) >= MIN_COLUNAS
               and any(c[0] <= t.bbox[0] and c[1] <= t.bbox[1] and t.bbox[2] <= c[2] and t.bbox[3] <= c[3] for c in caixas)
               for t in dentro.find_tables() if tuple(t.bbox) != tuple(tabela.bbox))


def _tabela_que_cobre(pagina, bloco: tuple[float, float, float, float]):
    """A MENOR tabela vetorial que contém a maior parte do bloco ilegível.

    A busca é feita numa FAIXA horizontal da página (largura inteira; altura do bloco mais uma margem):
    - largura inteira, porque o bloco ilegível pode ser só parte das colunas da tabela;
    - altura limitada, porque, na página inteira, as linhas da tabela se juntam à moldura da resenha e ao
      cabeçalho legível acima dela (07/11/2026, p. 7), e esse texto legível seria descartado.
    A menor, porque a moldura da página e grades de diagramação também são reconhecidas como tabelas."""
    x0, topo, x1, base = bloco
    regiao = pagina.crop((0.0, max(0.0, topo - MARGEM_BUSCA), float(pagina.width), min(float(pagina.height), base + 4)))
    melhor = None
    for tabela in regiao.find_tables():
        tx0, ttop, tx1, tbase = tabela.bbox
        sobreposicao = max(0.0, min(tx1, x1) - max(tx0, x0)) * max(0.0, min(tbase, base) - max(ttop, topo))
        area_bloco = max(1.0, (x1 - x0) * (base - topo))
        if sobreposicao / area_bloco >= 0.5 and len(tabela.rows) >= MIN_LINHAS:
            area = (tx1 - tx0) * (tbase - ttop)
            if melhor is None or area < melhor[0]:
                melhor = (area, tabela)
    return melhor[1] if melhor else None


def _tabela_e_do_bloco(tabela, bloco, palavras_nativas, ilegivel) -> bool:
    """A tabela é a do trecho ilegível, e não uma grade de diagramação que também envolve texto legível?

    A primeira linha da tabela (cabeçalho das colunas, legível por natureza) não entra na contagem de células e
    entra na área considerada ilegível; assim tabelas curtas não são recusadas por causa do próprio cabeçalho."""
    tx0, ttop, tx1, tbase = tabela.bbox
    dentro = lambda w, c: c[0] <= (w["x0"] + w["x1"]) / 2 <= c[2] and c[1] <= (w["top"] + w["bottom"]) / 2 <= c[3]
    ilegiveis_na_tabela = [w for w in palavras_nativas if ilegivel(w["text"]) and dentro(w, tabela.bbox)]
    if not ilegiveis_na_tabela:
        return False
    primeira = [c for c in tabela.rows[0].cells if c]
    topo_area = min([min(c[1] for c in primeira)] + [w["top"] for w in ilegiveis_na_tabela]) if primeira else \
        min(w["top"] for w in ilegiveis_na_tabela)
    area_ilegivel = ((max(w["x1"] for w in ilegiveis_na_tabela) - min(w["x0"] for w in ilegiveis_na_tabela))
                     * (max(w["bottom"] for w in ilegiveis_na_tabela) - topo_area))
    if (tx1 - tx0) * (tbase - ttop) > MAX_AREA_TABELA_SOBRE_BLOCO * max(1.0, area_ilegivel):
        return False
    ilegiveis = legiveis = 0
    for c in (c for linha in tabela.rows[1:] for c in linha.cells if c):
        palavras = [w for w in palavras_nativas if dentro(w, c)]
        if any(ilegivel(w["text"]) for w in palavras):
            ilegiveis += 1
        elif palavras:
            legiveis += 1
    return ilegiveis >= MIN_FRACAO_CELULAS_ILEGIVEIS * max(1, ilegiveis + legiveis)


def ler_tabela(pagina, bloco: tuple[float, float, float, float], palavras_nativas=(), ilegivel=lambda t: "(cid:" in t
               ) -> tuple[list[Palavra], list[float], tuple] | None:
    """(palavras — uma por linha da tabela —, confianças do OCR, área coberta pela tabela) ou None se não houver
    tabela vetorial no bloco. A área coberta substitui todo o texto nativo que estiver dentro dela."""
    tabela = _tabela_que_cobre(pagina, bloco)
    if tabela is None or not _tabela_e_do_bloco(tabela, bloco, palavras_nativas, ilegivel):
        return None
    celulas = [c for linha in tabela.rows for c in linha.cells if c]
    if len({round(x, 1) for c in celulas for x in (c[0], c[2])}) - 1 < MIN_COLUNAS or len({round(c[1], 1) for c in celulas}) < MIN_LINHAS:
        return None
    if _tem_tabela_dentro(pagina, tabela, palavras_nativas, ilegivel):
        return None
    palavras, confiancas = [], []
    for inteiras, linhas in _faixas(tabela):
        do_trecho = [c for linha in linhas for c in linha.cells if c]
        p, c = _ler_linhas_inteiras(pagina, do_trecho) if inteiras else \
            _ler_colunas(pagina, do_trecho, _faixas_pela_regua(pagina, do_trecho, palavras_nativas))
        if not inteiras:
            p, _ = chave_da_fonte.aplicar(pagina, p)
        palavras += p
        confiancas += c
    return (palavras, confiancas, tuple(tabela.bbox)) if palavras else None


def _faixas(tabela) -> list[tuple[bool, list]]:
    """Trechos seguidos da grade: (True, linhas de uma célula só, da largura toda) ou (False, linhas com colunas).
    A mesma grade pode juntar duas resenhas: cabeçalho corrido, tabela, cabeçalho corrido e outra tabela com as colunas em
    outras posições (067 e 066/2026, DOE de 03/02/2026, p. 18). Cada trecho é lido com as SUAS colunas; o texto corrido,
    sem corte nenhum. Grade sem linhas inteiras dá um trecho só."""
    x0, _, x1, _ = tabela.bbox
    faixas: list[tuple[bool, list]] = []
    for linha in tabela.rows:
        celulas = [c for c in linha.cells if c]
        if not celulas:
            continue
        inteira = len(celulas) == 1 and celulas[0][0] - x0 < 1 and x1 - celulas[0][2] < 1
        if faixas and faixas[-1][0] == inteira:
            faixas[-1][1].append(linha)
        else:
            faixas.append((inteira, [linha]))
    return faixas


def _faixas_pela_regua(pagina, celulas, palavras_nativas) -> list[tuple[float, float]] | None:
    """Linhas da tabela pelas réguas desenhadas, só quando a grade achada juntou duas: há régua de fora a fora no meio de uma
    célula e texto dos dois lados dela (607/2026, DOE de 05/12/2026: duas pessoas numa linha só). Senão, None."""
    x0, x1 = min(c[0] for c in celulas), max(c[2] for c in celulas)
    topo, base = min(c[1] for c in celulas), max(c[3] for c in celulas)
    tracos = sorted((max(x0, float(r["x0"])), min(x1, float(r["x1"])), (float(r["top"]) + float(r["bottom"])) / 2)
                    for r in [*pagina.lines, *pagina.rects] if float(r["bottom"]) - float(r["top"]) < 2)
    grupos: list[list[tuple[float, float, float]]] = []
    for t in sorted((t for t in tracos if t[1] > t[0] and topo - 2 <= t[2] <= base + 2), key=lambda t: t[2]):
        if grupos and t[2] - grupos[-1][0][2] <= 3:
            grupos[-1].append(t)
        else:
            grupos.append([t])
    reguas = []
    for g in grupos:
        coberto, fim = 0.0, x0
        for a, z, _ in sorted(g):
            coberto, fim = coberto + max(0.0, z - max(a, fim)), max(fim, z)
        if coberto >= 0.9 * (x1 - x0):
            reguas.append(sum(t[2] for t in g) / len(g))
    centros = [(w["top"] + w["bottom"]) / 2 for w in palavras_nativas if x0 <= (w["x0"] + w["x1"]) / 2 <= x1]
    if not any(t + 3 < y < b - 3 and any(t <= c < y for c in centros) and any(y < c <= b for c in centros)
               for t, b in {(c[1], c[3]) for c in celulas} for y in reguas):
        return None
    limites = sorted({*reguas, *([topo] if not reguas or reguas[0] - topo > 3 else []), *([base] if not reguas or base - reguas[-1] > 3 else [])})
    return list(zip(limites, limites[1:]))


def _palavras_do_recorte(pagina, caixa, resolucao=RESOLUCAO):
    """(texto, confiança, centro vertical em pontos, linha do OCR) de cada palavra lida no recorte."""
    imagem = pagina.crop(caixa).to_image(resolution=resolucao).original
    d = ocr.dados(imagem, config="--psm 6")
    for texto, conf, y, h, *linha in zip(d["text"], d["conf"], d["top"], d["height"], d["block_num"], d["par_num"], d["line_num"]):
        if texto.strip() and float(conf) >= 0:
            yield texto.strip(), float(conf), caixa[1] + (y + h / 2) * 72.0 / resolucao, tuple(linha)


def _ler_linhas_inteiras(pagina, celulas) -> tuple[list[Palavra], list[float]]:
    """Texto corrido dentro da grade: uma palavra por linha impressa, com a largura inteira."""
    x0, topo, x1, base = min(c[0] for c in celulas), min(c[1] for c in celulas), max(c[2] for c in celulas), max(c[3] for c in celulas)
    linhas: dict[tuple, list] = {}
    for texto, conf, centro, linha in _palavras_do_recorte(pagina, (x0 + RECUO_BORDA, topo, x1 - RECUO_BORDA, base)):
        linhas.setdefault(linha, []).append((texto, conf, centro))
    palavras, confiancas = [], []
    for lidas in linhas.values():
        if not any(ch.isalnum() for t, _, _ in lidas for ch in t):
            continue                                       # traço da moldura, não texto
        centros = sorted(y for _, _, y in lidas)
        palavras.append(Palavra(x0 + RECUO_BORDA, x1 - RECUO_BORDA, centros[len(centros) // 2], " ".join(t for t, _, _ in lidas)))
        confiancas += [c for _, c, _ in lidas]
    return palavras, confiancas


_LIDO_NO_LUGAR_DE_HASTES = [[t] for t in (*tabela_raster._HASTES, *tabela_raster._HASTES_UNIDAS)]


def _nivel_pelas_hastes(pagina, caixa) -> str | None:
    """"I", "II" ou "III" quando a célula tem só hastes retas e separadas, no centro, iguais nas duas resoluções (088/2026, DOE
    de 10/03/2026: a coluna "Niv. Ant." inteira sem leitura). Qualquer outro desenho dá None e a célula fica como o OCR deixou."""
    if caixa[2] - caixa[0] < 4 or caixa[3] - caixa[1] < 3:
        return None
    lidos = set()
    for resolucao in (RESOLUCAO, RESOLUCAO_CONFERENCIA):
        imagem = pagina.crop(caixa).to_image(resolution=resolucao).original.convert("L")
        tinta = imagem.point(lambda v: 255 if v < tabela_raster.LIMIAR_TINTA else 0)
        box = tinta.getbbox()
        if not box or box[3] - box[1] < 14 or abs(box[0] + box[2] - imagem.width) > .25 * imagem.width:
            return None
        lidos.add(tabela_raster._contar_hastes(tinta, box))
    return lidos.pop() if len(lidos) == 1 else None


def _ler_colunas(pagina, celulas, faixas_y=None) -> tuple[list[Palavra], list[float]]:
    bordas_x = sorted({round(c[0], 1) for c in celulas} | {round(c[2], 1) for c in celulas})
    faixas_y = faixas_y or sorted({(round(c[1], 1), round(c[3], 1)) for c in celulas})
    topo, base = min(c[1] for c in celulas), max(c[3] for c in celulas)
    lidas: dict[tuple[int, int], list[tuple[str, float]]] = {}

    def por_linha(caixa, **opcoes):
        saida: dict[int, list[tuple[str, float]]] = {}
        for texto, conf, centro, _ in _palavras_do_recorte(pagina, caixa, **opcoes):
            linha = next((i for i, (t, b) in enumerate(faixas_y) if t - 1 <= centro <= b + 1), None)
            if linha is not None:
                saida.setdefault(linha, []).append((texto, conf))
        return saida

    def seguranca(celula):
        return min((c for t, c in celula if any(ch.isalnum() for ch in t)), default=0.0)
    for coluna, (a, z) in enumerate(zip(bordas_x, bordas_x[1:])):
        if z - a < 2 * RECUO_BORDA + 2:
            continue
        caixa = (a + RECUO_BORDA, topo, z - RECUO_BORDA, base)
        primeira = por_linha(caixa)
        duvidosas = [l for l, celula in primeira.items() if seguranca(celula) < CONFIANCA_CELULA]
        if duvidosas:
            segunda = por_linha(caixa, resolucao=RESOLUCAO_CONFERENCIA)
            for l in duvidosas:
                if seguranca(segunda.get(l, [])) > seguranca(primeira[l]):
                    primeira[l] = segunda[l]
        for l, (t, b) in enumerate(faixas_y):          # "II" e "III" sozinhos na célula: o OCR não lê ou une as hastes
            if l not in primeira or [x for x, _ in primeira[l]] in _LIDO_NO_LUGAR_DE_HASTES:
                nivel = _nivel_pelas_hastes(pagina, (a + RECUO_BORDA, t + RECUO_BORDA, z - RECUO_BORDA, b - RECUO_BORDA))
                if nivel:
                    primeira[l] = [(nivel, 100.0)]
        lidas.update({(l, coluna): celula for l, celula in primeira.items()})
    # Uma palavra por LINHA da tabela, com as células na ordem das colunas e a largura da linha inteira: os vãos
    # entre células não podem parecer corredores entre colunas da página (o que partiria a tabela ao meio).
    palavras = []
    for linha in sorted({l for l, _ in lidas}):
        da_linha = [" ".join(t for t, _ in lidas[(linha, c)]) for c in range(len(bordas_x) - 1) if (linha, c) in lidas]
        t, b = faixas_y[linha]
        palavras.append(Palavra(bordas_x[0] + RECUO_BORDA, bordas_x[-1] - RECUO_BORDA, (t + b) / 2, " ".join(da_linha)))
    return palavras, [c for celula in lidas.values() for _, c in celula]
