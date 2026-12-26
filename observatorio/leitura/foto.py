"""Página que chegou como FOTO de pouca nitidez, no lugar do PDF oficial (25/12/2026).

Problema real: sem o PDF, chegaram fotos da página, com 75 a 120 pontos por polegada (a imagem do Diário costuma ter 250 ou mais). O
Tesseract, que faz a primeira leitura, perdia quase tudo, e o RapidOCR só era chamado depois, para conferir o que já tinha sido achado.
Medido em duas páginas conhecidas, reduzidas ao tamanho das fotos: de 17 decisões saíam 4.

Aqui, só nesse caso, o RapidOCR lê desde o começo:
1. as bordas da tabela são achadas por `tabela_raster.grades`, que funciona mesmo na foto pequena;
2. cada célula é recortada da imagem ORIGINAL, ampliada em dois tamanhos e lida por dois modelos de gerações diferentes;
3. o valor só é aceito quando os DOIS modelos o leram, e nenhum outro valor também foi lido pelos dois. Senão a célula sai "?" e conta
   como dúvida: ninguém escolhe por palpite;
4. o texto fora das tabelas é lido linha a linha.

A página de foto NUNCA sai como "OK": o que ela traz fica retido para conferência. Sem o RapidOCR instalado, nada muda. Página nítida
segue o leitor de sempre. Não conhece regras de gerência."""
from __future__ import annotations

import math
import os
import re

from . import modelos, tabela_raster
from .pagina import Palavra

NITIDEZ_MINIMA = 200.0         # pontos por polegada; em 2026 nenhuma página digitalizada do Diário ficou abaixo de 250
COBERTURA_MINIMA = 0.9         # fração da página coberta pela foto
AMPLIACOES = (2, 3)            # vezes a imagem original
LARGURA_DO_TEXTO = 2400        # pontos; a foto é ampliada até perto disto para ler o texto corrido
RESOLUCAO_DA_GRADE = 300
CONFIANCA_DA_CELULA = 90.0
_motores: dict[str, object] = {}


def disponivel() -> bool:
    if os.environ.get("GEDIV_LEITOR_DE_FOTO") == "0":
        return False
    try:
        import rapidocr  # noqa: F401
        return True
    except Exception:
        return False


def _figura(pagina):
    """A imagem que cobre a página, ou None."""
    area = float(pagina.width) * float(pagina.height)
    for im in pagina.images:
        if (im["x1"] - im["x0"]) * (im["bottom"] - im["top"]) >= COBERTURA_MINIMA * area:
            return im
    return None


def e_foto(pagina) -> bool:
    im = _figura(pagina)
    return im is not None and im["srcsize"][0] / (im["x1"] - im["x0"]) * 72 < NITIDEZ_MINIMA


def _motor(nome: str):
    if nome not in _motores:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
        idioma, versao, tipo = {"latino": (LangRec.LATIN, OCRVersion.PPOCRV5, ModelType.MOBILE),
                                "novo": (LangRec.CH, OCRVersion.PPOCRV6, ModelType.SMALL)}[nome]
        _motores[nome] = RapidOCR(params={"Rec.model_path": str(modelos.LATINO) if nome == "latino" else None,
                                          "Rec.lang_type": idioma, "Rec.ocr_version": versao, "Rec.model_type": tipo,
                                          "Global.max_side_len": 4000, "EngineConfig.onnxruntime.intra_op_num_threads": 1,
                                          "Global.log_level": "critical"})
    return _motores[nome]


def _ler_celulas(nome: str):
    def ler(celulas) -> list[str]:
        import numpy as np
        from ..operacao.lupa_celula import ler_celula

        def tira(imagem) -> str:
            lido = _motor(nome)(np.array(imagem.convert("RGB")), use_det=False, use_cls=False, use_rec=True)
            return lido.txts[0] if lido.txts else ""
        return [ler_celula(c, tira) for c in celulas]
    return ler


def _chave(texto: str) -> str:
    return re.sub(r"\s", "", texto)


def decidir(um: list[str], outro: list[str]) -> str | None:
    """O único valor lido pelos dois modelos; None quando não há, ou quando há mais de um. Espaço comido não é discordância."""
    comuns = {_chave(t) for t in um} & {_chave(t) for t in outro}
    if len(comuns) > 1:
        comuns.discard("")
    if len(comuns) != 1:
        return None
    formas = [t.strip() for t in um + outro if _chave(t) == next(iter(comuns))]
    return max(formas, key=lambda t: t.count(" "))


def qualidade(sem_leitura: int) -> str:
    return "LEITURA_INCOMPLETA" if sem_leitura else "BAIXA_CONFIANCA"


def ler_tabelas(original, pontos: float, leitores) -> list[tuple]:
    """[(uma palavra por linha da tabela, confianças, caixa em pontos da página, células em dúvida)]. `pontos`: nitidez da foto."""
    from PIL import Image

    from ..operacao.lupa_celula import colunas
    escala = RESOLUCAO_DA_GRADE / pontos                       # da foto para a imagem em que a grade é procurada
    grande = original.convert("L").resize((round(original.width * escala), round(original.height * escala)), Image.BICUBIC)
    ampliadas = [(k, original.convert("L").resize((original.width * k, original.height * k), Image.LANCZOS)) for k in AMPLIACOES]
    pt, saida = 72.0 / RESOLUCAO_DA_GRADE, []
    for grade in tabela_raster.grades(grande, RESOLUCAO_DA_GRADE):
        x0, y0, x1, y1 = grade["bbox"]
        palavras, duvidas = [], 0
        for topo, base in grade["linhas"]:
            textos = []
            for a, b in colunas(grade):
                recortes = []
                for k, im in ampliadas:
                    f = k / escala
                    recortes.append(im.crop((int(a * f) + k, int(topo * f) + 1, max(int(a * f) + k + 1, int(b * f) - k),
                                             max(int(topo * f) + 2, int(base * f) - 1))))
                valor = decidir(leitores[0](recortes), leitores[1](recortes))
                duvidas += valor is None
                textos.append(tabela_raster.DUVIDA if valor is None else valor)
            if any(textos):
                palavras.append(Palavra(x0 * pt, x1 * pt, (topo + base) / 2 * pt, " ".join(t for t in textos if t)))
        if palavras:
            saida.append((palavras, [CONFIANCA_DA_CELULA] * len(palavras), (x0 * pt, y0 * pt, x1 * pt, y1 * pt), duvidas))
    return saida


def _texto_corrido(original, pontos: float) -> list[tuple[Palavra, float]]:
    import numpy as np
    from PIL import Image
    k = max(1, math.ceil(LARGURA_DO_TEXTO / original.width))
    lido = _motor("novo")(np.array(original.resize((original.width * k, original.height * k), Image.LANCZOS).convert("RGB")),
                          use_det=True, use_cls=False, use_rec=True)     # explícito: o motor guarda o modo da chamada anterior
    pt, saida = 72.0 / (pontos * k), []
    for caixa, texto, nota in zip(lido.boxes if lido.boxes is not None else (), lido.txts or (), lido.scores or ()):
        xs, ys = [float(p[0]) for p in caixa], [float(p[1]) for p in caixa]
        if texto.strip():
            saida.append((Palavra(min(xs) * pt, max(xs) * pt, (min(ys) + max(ys)) / 2 * pt, texto.strip()), 100.0 * float(nota)))
    return saida


def ler(pagina) -> tuple[list[Palavra], float | None, int]:
    """(palavras, confiança média, células sem leitura) da página que é uma foto."""
    im = _figura(pagina)
    pontos = im["srcsize"][0] / (im["x1"] - im["x0"]) * 72
    vista = pagina.to_image(resolution=pontos).original        # a foto no tamanho em que chegou, como a página a mostra
    tabelas = ler_tabelas(vista, pontos, (_ler_celulas("latino"), _ler_celulas("novo")))
    dentro = lambda p: any(c[0] <= (p.x0 + p.x1) / 2 <= c[2] and c[1] <= p.topo <= c[3] for _, _, c, _ in tabelas)
    fora = [(p, n) for p, n in _texto_corrido(vista, pontos) if not dentro(p)]
    palavras = [p for p, _ in fora] + [p for t in tabelas for p in t[0]]
    notas = [n for _, n in fora] + [n for t in tabelas for n in t[1]]
    return palavras, (round(sum(notas) / len(notas), 1) if notas else None), sum(t[3] for t in tabelas)
