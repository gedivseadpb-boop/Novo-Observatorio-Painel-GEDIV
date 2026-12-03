"""Chamadas ao Tesseract com limite de tempo e sem disputa de threads.

Achado de 14/11/2026: seis leituras simultâneas (uma por processo, 4 núcleos) ficaram 24 minutos presas numa única
chamada ao Tesseract, que por padrão abre várias threads OpenMP por processo; as mesmas seis leituras com uma thread
por chamada terminaram em 44 s. Sem limite de tempo, uma chamada travada parava o robô indefinidamente.
"""
from __future__ import annotations

import os
import re

# O processo do Tesseract herda o ambiente. Quem já definiu a variável (operador, executor) prevalece.
os.environ.setdefault("OMP_THREAD_LIMIT", "1")

TEMPO_MAXIMO_PADRAO = 120  # segundos por chamada; uma página inteira a 300 dpi leva poucos segundos


class OcrEsgotado(RuntimeError):
    """O Tesseract não respondeu dentro do tempo máximo. A página vira pendência; nada é aceito sem leitura."""


def tempo_maximo() -> float:
    try:
        valor = float(os.environ.get("GEDIV_OCR_TEMPO_MAXIMO", TEMPO_MAXIMO_PADRAO))
    except ValueError:
        return TEMPO_MAXIMO_PADRAO
    return valor if valor > 0 else TEMPO_MAXIMO_PADRAO


# ---------------------------------------------------------------------------------------------------------------
# Etapa 05.3.4 — limites por PÁGINA e por ARQUIVO. O limite por chamada não basta: uma página com dezenas de trechos
# ilegíveis faz dezenas de chamadas, cada uma dentro do seu tempo, e o arquivo pode levar horas. Estourado o limite, a
# próxima chamada levanta OcrEsgotado: a página fica com o texto nativo e vira pendência (nova tentativa com
# `--refazer-pendentes`); nada é aceito sem leitura e o robô segue adiante.
# ---------------------------------------------------------------------------------------------------------------
TEMPO_PAGINA_PADRAO = 300      # segundos de OCR por página
TEMPO_ARQUIVO_PADRAO = 1800    # segundos de OCR por arquivo
CHAMADAS_PAGINA_PADRAO = 80    # chamadas ao Tesseract por página (trechos, colunas de tabela, palavras, linhas)
_uso = {"pagina": 0.0, "arquivo": 0.0, "chamadas": 0}


def _limite(variavel: str, padrao: float) -> float:
    try:
        valor = float(os.environ.get(variavel, padrao))
    except ValueError:
        return padrao
    return valor if valor > 0 else padrao


def iniciar_arquivo() -> None:
    _uso.update(pagina=0.0, arquivo=0.0, chamadas=0)


def iniciar_pagina() -> None:
    _uso.update(pagina=0.0, chamadas=0)


def uso() -> dict:
    return dict(_uso)


def _folga() -> float:
    """Segundos que a próxima chamada ainda pode usar; levanta OcrEsgotado se algum limite já foi atingido."""
    pagina = _limite("GEDIV_OCR_TEMPO_PAGINA", TEMPO_PAGINA_PADRAO) - _uso["pagina"]
    arquivo = _limite("GEDIV_OCR_TEMPO_ARQUIVO", TEMPO_ARQUIVO_PADRAO) - _uso["arquivo"]
    if _uso["chamadas"] >= _limite("GEDIV_OCR_CHAMADAS_PAGINA", CHAMADAS_PAGINA_PADRAO):
        raise OcrEsgotado("limite de chamadas de OCR por página atingido")
    if pagina <= 0:
        raise OcrEsgotado("limite de tempo de OCR por página atingido")
    if arquivo <= 0:
        raise OcrEsgotado("limite de tempo de OCR por arquivo atingido")
    return min(tempo_maximo(), pagina, arquivo)


def _chamar(funcao, imagem, **k):
    import time
    folga = _folga()
    inicio = time.monotonic()
    try:
        return _executar(funcao, imagem, folga, **k)
    finally:
        gasto = time.monotonic() - inicio
        _uso["pagina"] += gasto
        _uso["arquivo"] += gasto
        _uso["chamadas"] += 1


def _executar(funcao, imagem, folga, **k):
    try:
        return funcao(imagem, timeout=folga, **k)
    except RuntimeError as e:
        # pytesseract sinaliza o estouro com RuntimeError("Tesseract process timeout")
        if "timeout" in str(e).lower():
            raise OcrEsgotado(f"OCR excedeu {folga:g} s") from e
        raise


# Achado de 24/11/2026 (Tesseract 5.4, idioma por): em fonte pequena, a série "OFI" do número de processo da Polícia
# Civil (SDS-OFI-AAAA-NNNNN) sai como "OF1"/"OFl"/"OF|", e o processo deixa de ser reconhecido. A correção é restrita
# à posição da série (entre o prefixo do órgão e o ano de 4 dígitos) e às trocas letra↔dígito conhecidas; nenhum
# outro texto é tocado.
_SERIE_PROCESSO_OCR = re.compile(r"\b([A-Z]{2,6}-)(0F[1lI|!]|OF[1l|!]|0FI|PS3|P5E|P53)(-[0-9O]{4}[/-])")
_SERIE_CORRIGIDA = {"PS3": "PSE", "P5E": "PSE", "P53": "PSE"}
_ZERO_COMO_O_PROCESSO_OCR = re.compile(r"\b([A-Z]{2,6}-(?:PSE|PRC|OFI)-)((?:19|2[0O])[0-9O]{2}[/-][0-9O]{3,9})\b")


def corrigir_serie_processo(texto_ocr: str) -> str:
    """Corrige a série lida errada pelo OCR e zeros lidos como 'O' num número de processo do OCR."""
    if not texto_ocr:
        return texto_ocr
    corrigido = _SERIE_PROCESSO_OCR.sub(
        lambda m: m.group(1) + _SERIE_CORRIGIDA.get(m.group(2), "OFI") + m.group(3),
        texto_ocr,
    )
    return _ZERO_COMO_O_PROCESSO_OCR.sub(lambda m: m.group(1) + m.group(2).replace("O", "0"), corrigido)


# Grade de tabela DESENHADA DENTRO da imagem (DOE 05/09/2026, p. 4: resenhas 489 a 494 da Polícia Civil, tabelas em
# figura). Com as linhas da grade, o Tesseract lia só o cabeçalho e devolvia "E E E" no lugar de 120 linhas. Só traços
# retos e longos somem (bem maiores que qualquer letra); o texto fica intacto.
GRADE_HORIZONTAL_MIN = 100   # px seguidos de tinta numa linha (a 300 dpi, ~8 mm)
GRADE_VERTICAL_MIN = 60      # px seguidos de tinta numa coluna (a 300 dpi, ~5 mm; maior que uma letra de título)


def _trechos_longos(tinta, comprimento: int, eixo: int):
    """Máscara dos pixels que pertencem a uma sequência de tinta de pelo menos `comprimento` px ao longo de `eixo`."""
    import numpy as np
    t = np.moveaxis(tinta, eixo, -1).astype(np.int32)
    if t.shape[-1] < comprimento:
        return np.zeros_like(tinta, dtype=bool)
    acumulado = np.concatenate([np.zeros(t.shape[:-1] + (1,), np.int32), np.cumsum(t, axis=-1)], axis=-1)
    inicio = (acumulado[..., comprimento:] - acumulado[..., :-comprimento]) == comprimento     # sequência começa em x
    marcas = np.concatenate([np.zeros(t.shape[:-1] + (1,), np.int32), np.cumsum(inicio, axis=-1, dtype=np.int32)], axis=-1)
    n = inicio.shape[-1]
    idx = np.arange(t.shape[-1])
    alto = np.minimum(idx + 1, n)
    baixo = np.clip(idx - comprimento + 1, 0, n)
    coberto = (marcas[..., alto] - marcas[..., baixo]) > 0
    return np.moveaxis(coberto, -1, eixo)


def sem_grade(imagem):
    """Cópia da imagem sem as linhas retas e longas (grade de tabela, molduras). Sem numpy, devolve a própria imagem."""
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return imagem
    if not hasattr(imagem, "convert"):        # não é imagem PIL (ex.: dublê de teste): nada a limpar
        return imagem
    cinza = np.asarray(imagem.convert("L"))
    tinta = cinza < 128
    mascara = _trechos_longos(tinta, GRADE_HORIZONTAL_MIN, 1) | _trechos_longos(tinta, GRADE_VERTICAL_MIN, 0)
    if not mascara.any():
        return imagem
    limpa = np.array(imagem.convert("L"))
    limpa[mascara] = 255
    return Image.fromarray(limpa)


def dados(imagem, config: str = ""):
    import pytesseract
    imagem = sem_grade(imagem)
    resultado = _chamar(pytesseract.image_to_data, imagem, lang="por", config=config, output_type=pytesseract.Output.DICT)
    if isinstance(resultado, dict) and "text" in resultado:
        resultado["text"] = [corrigir_serie_processo(t) if isinstance(t, str) else t for t in resultado["text"]]
    return resultado


def texto(imagem, config: str = "") -> str:
    import pytesseract
    imagem = sem_grade(imagem)
    return corrigir_serie_processo(_chamar(pytesseract.image_to_string, imagem, lang="por", config=config))
