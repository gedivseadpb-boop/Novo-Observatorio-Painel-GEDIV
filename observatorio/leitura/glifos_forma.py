"""Reconhecimento de glifos Type 3 por forma (sem mapa por código).

Quando um glifo /CharProcs não está no mapa por SHA-256, ele é desenhado em memória
(pypdfium2, já instalado com o pdfplumber), reduzido a uma grade 24x32 e comparado com
referências rotuladas por inspeção visual (`formas_glifos_gediv.json`).

Regra de segurança (erro 0): só devolve um caractere quando TODAS as referências que
passam o limiar (IoU >= 0,95 e caixa do glifo a menos de 0,02 em) têm o mesmo rótulo.
Qualquer dúvida devolve None e a fonte continua sem /ToUnicode (OCR assume).
Um glifo sem tinta é espaço.
"""
from __future__ import annotations

import io
import json
import re
from functools import lru_cache
from pathlib import Path

REFERENCIAS = Path(__file__).with_name("formas_glifos_gediv.json")
_ESCALA = 200  # pontos por em no desenho de teste
ESPACO = " "


@lru_cache(maxsize=1)
def _carregar() -> tuple[list[tuple[int, int, tuple[float, float, float, float], str]], float, float]:
    if not REFERENCIAS.is_file():
        return [], 1.0, 0.0
    doc = json.loads(REFERENCIAS.read_text(encoding="utf-8"))
    refs = []
    for r in doc.get("referencias", []):
        bits = int(r["h"], 16)
        refs.append((bits, bits.bit_count(), tuple(r["bb"]), r["c"]))
    return refs, float(doc.get("iou_min", 0.95)), float(doc.get("bb_max", 0.02))


def _desenhar(itens: list[tuple[bytes, list[float]]]):
    """Devolve, para cada glifo, (bits_24x32, caixa_em) ou None se não houver tinta."""
    try:
        import pypdfium2 as pdfium
        from PIL import Image
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, NameObject
    except Exception:  # dependência ausente: não reconhece nada
        return [False] * len(itens)
    w = PdfWriter()
    for dados, fm in itens:
        t = dados.decode("latin-1")
        t = re.sub(r"^[^\n]*\bd[01]\b", "", t, count=1)
        t = re.sub(r"(?m)^\s*1 i\s*$", "", t)
        a, b, c, d, e, f = fm
        pg = w.add_blank_page(width=300, height=300)
        st = DecodedStreamObject()
        st.set_data(f"q 0 g q {_ESCALA} 0 0 {_ESCALA} 40 80 cm {a} {b} {c} {d} {e} {f} cm\n{t}\nQ Q".encode("latin-1"))
        pg[NameObject("/Contents")] = w._add_object(st)
    buf = io.BytesIO()
    w.write(buf)
    doc = pdfium.PdfDocument(buf.getvalue())
    saida = []
    for i in range(len(itens)):
        img = doc[i].render(scale=1).to_pil().convert("L")
        bw = img.point(lambda v: 255 if v < 128 else 0)
        caixa = bw.getbbox()
        if caixa is None:
            saida.append(None)
            continue
        x0, y0, x1, y1 = caixa  # x1/y1 exclusivos
        reduz = bw.crop(caixa).resize((24, 32), Image.BILINEAR)
        bits = 0
        for v in reduz.getdata():
            bits = (bits << 1) | (1 if v > 100 else 0)
        bb = ((x0 - 40) / _ESCALA, (220 - (y1 - 1)) / _ESCALA, ((x1 - 1) - 40) / _ESCALA, (220 - y0) / _ESCALA)
        saida.append((bits, bb))
    return saida


def classificar(bits: int, bb: tuple[float, float, float, float]) -> str | None:
    refs, iou_min, bb_max = _carregar()
    n = bits.bit_count()
    rotulos = set()
    for rbits, rn, rbb, ch in refs:
        if max(abs(p - q) for p, q in zip(rbb, bb)) >= bb_max:
            continue
        inter = (rbits & bits).bit_count()
        uniao = rn + n - inter
        if uniao and inter / uniao >= iou_min:
            rotulos.add(ch)
    return rotulos.pop() if len(rotulos) == 1 else None


def reconhecer(itens: list[tuple[bytes, list[float]]]) -> list[str | None]:
    """Para cada (stream do glifo, FontMatrix) devolve o caractere ou None (dúvida)."""
    if not itens:
        return []
    desenhos = _desenhar(itens)
    out: list[str | None] = []
    for d in desenhos:
        if d is False:
            out.append(None)
        elif d is None:
            out.append(ESPACO)
        else:
            out.append(classificar(*d))
    return out
