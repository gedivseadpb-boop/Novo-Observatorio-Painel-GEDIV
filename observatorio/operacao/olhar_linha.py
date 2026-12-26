"""Leitor por linha (24/12/2026): segunda olhada, só pelo código, nas decisões que a votação da página deixou retidas.

Os outros leitores procuram os valores na página INTEIRA. Quando a letra é pequena, ou a tabela é uma figura, o Tesseract troca um
algarismo e a linha certa fica presa. Este leitor não usa a camada de texto do PDF nem o que o leitor principal guardou:

1. acha as tabelas pelos traços da grade, na imagem da página;
2. amplia UMA linha por vez, sem a grade, e lê duas vezes, em tamanhos diferentes. Os três valores têm de estar na MESMA linha;
3. sobe da tabela até achar o título da resenha, na mesma coluna do jornal (ordem de leitura da responsável: a coluna da esquerda de
   cima a baixo, depois a da direita). Tabela no alto da direita, sem título, continua a do pé da esquerda; no alto da esquerda,
   continua a página anterior.

Não corrige nem completa valor nenhum: só diz se viu ou não viu o que está gravado.
"""
from __future__ import annotations

import re

RESOLUCAO = 300
AMPLIACOES = (600, 750)                   # duas leituras da mesma linha, em tamanhos diferentes
INICIO = "INICIO"
_TITULO = re.compile(r"RESENHA[^0-9/]{0,12}(\d{1,5})\s*/{1,2}\s*(20\d{2})")
_TOPO, _PE, _FOLGA_PT = 0.045, 0.93, 3               # faixa do nome do jornal, no alto da página


def _pagina(caminho, numero: int):
    """Função que devolve a página desenhada em qualquer resolução (guarda as já desenhadas)."""
    import pypdfium2 as pdfium
    guardadas = {}

    def desenhar(dpi: int):
        if dpi not in guardadas:
            documento = pdfium.PdfDocument(str(caminho))
            try:
                guardadas[dpi] = documento[numero - 1].render(scale=dpi / 72).to_pil().convert("L")
            finally:
                documento.close()
        return guardadas[dpi]
    return desenhar


def _ler(imagem, config: str) -> str:
    from .concordancia import ocr_pagina
    return ocr_pagina(imagem, config)


def textos_da_linha(desenhar, grade: dict, faixa: tuple[int, int]) -> list[str]:
    """As leituras ampliadas de uma linha da tabela, com a grade apagada e margem branca."""
    from PIL import ImageOps
    from ..leitura.tabela_raster import _apagar_grade
    x0, _, x1, _ = grade["bbox"]
    y0, y1 = faixa
    saida = []
    for dpi in AMPLIACOES:
        e = dpi / RESOLUCAO
        recorte = desenhar(dpi).crop((int(x0 * e), int(y0 * e), int(x1 * e), int(y1 * e)))
        limpo = _apagar_grade(recorte, e, {**grade, "linhas": [faixa], "bbox": (x0, y0, x1, y1)}, (x0, y0))
        saida.append(_ler(ImageOps.expand(limpo, 30, 255), "--psm 6"))
    return saida


def resenha_acima(desenhar, grade: dict, todas: list[dict]) -> str:
    """Nº da resenha impresso logo acima da tabela, na mesma coluna; INICIO na continuação do alto da página; "" sem opinião."""
    imagem = desenhar(RESOLUCAO)
    larg, alt = imagem.size
    x0, y0, x1, _ = grade["bbox"]
    if x1 - x0 > larg * 0.6:                       # tabela da página inteira: não há coluna para seguir
        return ""
    esquerda = (x0 + x1) / 2 < larg / 2
    cx0, cx1 = (0, larg // 2) if esquerda else (larg // 2, larg)
    topo = int(alt * _TOPO)
    acima = [g for g in todas if g is not grade and g["bbox"][3] <= y0 and cx0 <= (g["bbox"][0] + g["bbox"][2]) / 2 < cx1]
    inicio = max([topo] + [g["bbox"][3] for g in acima])
    vazio = y0 - inicio < _FOLGA_PT * RESOLUCAO / 72
    texto = "" if vazio else _ler(imagem.crop((cx0, inicio, cx1, y0)), "--psm 6").upper()
    titulos = _TITULO.findall(texto)
    if titulos:
        return f"{int(titulos[-1][0])}/{titulos[-1][1]}"
    if "RESENHA" in texto or acima or len(re.sub(r"\W", "", texto)) > 12:
        return ""                                  # há título que não deu para ler, outra tabela ou texto no meio: não opina
    if esquerda:
        return INICIO
    ultima = max((g for g in todas if g["bbox"][2] <= larg * 0.52), key=lambda g: g["bbox"][3], default=None)
    if ultima is None:
        return ""
    if ultima["bbox"][3] < alt * _PE:              # sobra coluna embaixo da última tabela: o título pode estar lá (150/2026)
        pe = _ler(imagem.crop((0, ultima["bbox"][3], larg // 2, alt)), "--psm 6").upper()
        titulos = list(_TITULO.finditer(pe))
        if not titulos or "RESENHA" in pe[titulos[-1].end():] or "PUBLIQUE" in pe[titulos[-1].end():]:
            return ""                              # outro texto, título que não deu para ler ou resenha que já terminou ali
        return f"{int(titulos[-1][1])}/{titulos[-1][2]}"
    return resenha_acima(desenhar, ultima, todas)


def ler_celula(caminho, numero: int, valor: str) -> list[str]:
    """As leituras, na imagem, só da célula onde o PDF imprime `valor` (o PDF dá o lugar; quem lê é a imagem). Vazia se o valor não está no
    texto da página ou aparece em mais de um lugar."""
    import pypdfium2 as pdfium
    from pathlib import Path
    from PIL import ImageOps
    from ..leitura import ocr
    if not Path(caminho).is_file():
        return []
    documento = pdfium.PdfDocument(str(caminho))
    try:
        pagina = documento[numero - 1]
        texto = pagina.get_textpage()
        busca = texto.search(valor, match_case=True)
        achado = busca.get_next()
        if not achado or busca.get_next():
            return []
        caixas = [texto.get_charbox(k) for k in range(achado[0], achado[0] + achado[1])]
        x0, x1 = min(c[0] for c in caixas) - 3, max(c[2] for c in caixas) + 3
        y0, y1 = min(c[1] for c in caixas) - 1.5, max(c[3] for c in caixas) + 1.5
        if y1 - y0 > 20:                           # partido em duas linhas: não é uma célula
            return []
        corte = (max(0, x0), max(0, y0), max(0, pagina.get_width() - x1), max(0, pagina.get_height() - y1))
        ocr.iniciar_arquivo()
        ocr.iniciar_pagina()
        return [ocr.numero(ImageOps.expand(pagina.render(scale=dpi / 72, crop=corte).to_pil().convert("L"), 20, 255)) for dpi in AMPLIACOES]
    finally:
        documento.close()


def ler_celula_da_grade(desenhar, grade: dict, faixa: tuple[int, int], digitos: str) -> list[str]:
    """As leituras só da célula da matrícula, achada pela grade quando o PDF não tem texto para dar o lugar (158/2026, DOE de 09/04/2026).
    Vale a coluna que, nas duas ampliações, traz um número do tamanho da matrícula; com mais de uma assim, não opina."""
    from PIL import ImageOps
    from ..leitura import ocr
    achadas = []
    for x0, x1 in grade["colunas"]:
        lidos = [ocr.numero(ImageOps.expand(desenhar(dpi).crop(tuple(int(v * dpi / RESOLUCAO) for v in (x0 + 3, faixa[0] + 2, x1 - 3, faixa[1] - 2))), 20, 255))
                 for dpi in AMPLIACOES]
        if all(re.fullmatch(r"[0-9][0-9.\- ]*", t) and len(re.sub(r"\D", "", t)) == len(digitos) for t in lidos):
            achadas.append(lidos)
    return achadas[0] if len(achadas) == 1 else []


def olhar(caminho, numero: int, decisoes: list[dict]) -> dict[str, dict]:
    """{id: {"resenha": ..., "achou": [[campos da 1ª leitura], [campos da 2ª]]}} das decisões cuja linha foi localizada."""
    from ..leitura.tabela_raster import grades
    from .concordancia import CAMPOS, achar
    desenhar = _pagina(caminho, numero)
    todas = grades(desenhar(RESOLUCAO), RESOLUCAO, 2)       # 2 traços: a continuação pode ter uma linha só
    saida: dict[str, dict] = {}
    repetidas = set()
    lugar: dict[str, tuple] = {}
    for grade in todas:
        titulo = None
        for faixa in grade["linhas"]:
            textos = textos_da_linha(desenhar, grade, faixa)
            if not any(re.search(r"\d", t) for t in textos):
                continue
            for d in decisoes:
                achou = [[c for c in CAMPOS if d.get(c) and _visto(c, d[c], t, achar)] for t in textos]
                juntos = set(achou[0]) | set(achou[1])
                # a linha é a da decisão quando mostra a matrícula e mais um valor: matrícula sozinha pode ter dois pedidos
                if not d.get("processo") or not {"processo", "matricula"} <= juntos and not {"processo", "servidor"} <= juntos:
                    continue
                if d["id"] in saida:
                    repetidas.add(d["id"])
                    continue
                if titulo is None:
                    titulo = resenha_acima(desenhar, grade, todas)
                saida[d["id"]] = {"resenha": titulo, "achou": achou}
                lugar[d["id"]] = (grade, faixa)
    for i in repetidas:                            # a mesma linha em dois lugares da página: não dá para saber qual é
        saida.pop(i, None)
    # Na linha inteira o Tesseract troca algarismo repetido ("177727"): a matrícula que ele não viu é relida sozinha, na célula dela.
    for d in decisoes:
        achou = (saida.get(d["id"]) or {}).get("achou")
        if achou and d.get("matricula") and not all("matricula" in a for a in achou):
            lidos = [] if any("matricula" in a for a in achou) else ler_celula(caminho, numero, d["matricula"])
            for a, texto in zip(achou, lidos or ler_celula_da_grade(desenhar, *lugar[d["id"]], re.sub(r"\D", "", d["matricula"]))):
                if "matricula" not in a and _visto("matricula", d["matricula"], texto, achar):
                    a.append("matricula")
    return saida


def _visto(campo: str, valor: str, texto: str, achar) -> bool:
    if achar(campo, valor, texto):
        return True
    if campo != "servidor":
        return False
    # letra apertada: "ANA ALICE" sai "ANAALICE" no Tesseract. Aqui só as letras contam; o espaço é conferido pelos outros leitores
    from .concordancia import _palavras
    alvo = _palavras(valor).replace(" ", "")
    return len(alvo) >= 8 and alvo in _palavras(texto).replace(" ", "")
