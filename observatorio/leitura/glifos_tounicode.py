"""Decodificador vetorial de glifos Type 3 sem /ToUnicode (Caso 002 — Erro 0).

Injeta um mapa /ToUnicode CMap exclusivamente em CÓPIA EM MEMÓRIA do PDF a partir
do hash SHA-256 exato dos streams /CharProcs em `mapa_glifos_gediv.json`, sem
nunca modificar o PDF original em disco. Glifos desconhecidos nunca são chutados:
são devolvidos explicitamente em `glifos_desconhecidos` para acionar revisão/OCR.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
from pathlib import Path
from typing import Mapping, Sequence

MAPA_PADRAO = Path(__file__).with_name("mapa_glifos_gediv.json")

# Âncoras verificadas byte a byte na Resenha 023/2026 (13/01/2026 p. 6, fonte /T1)
ANCORAS_VERIFICADAS: dict[str, str] = {
    "d1cc85417be66b87": "S",
    "fdcd409f5dc618fa": "A",
    "17882a4a6aeaf8f9": "D",
    "a8db06115ac5329c": "-",
    "06c30088d44cd934": "P",
    "3b64b4e191991f54": "E",
    "8ac7e82da427a05c": "2",
    "2f79c01366148459": "0",
    "a3f7f5514351ba64": "5",
    "76ef9c6aeaf06b3f": "/",
    "7dd48b72a6ff436e": "I",
    "ee4dbbbffd5a80d0": "V",
}


@dataclass
class ResultadoDecodificacaoPagina:
    pagina: int
    texto: str
    fontes_type3_injetadas: int
    glifos_mapeados: int
    glifos_desconhecidos: list[str] = field(default_factory=list)


def carregar_mapa_glifos(caminho: str | Path | None = None) -> dict[str, str]:
    """Carrega o dicionário SHA-256 -> caractere e aplica âncoras verificadas."""
    arq = Path(caminho) if caminho else MAPA_PADRAO
    mapa: dict[str, str] = {}
    if arq.is_file():
        raw = json.loads(arq.read_text(encoding="utf-8"))
        # Em fontes Type 3 sem serifa do DOE-PB, a barra vertical isolada "|" é sempre "I"
        mapa = {k: ("I" if v == "|" else v) for k, v in raw.items()}
    # Reforça âncoras verificadas (prefixo 16 hex -> aplica em qualquer chave completa correspondente)
    for pref, ch in ANCORAS_VERIFICADAS.items():
        encontrado = False
        for k in list(mapa.keys()):
            if k.startswith(pref):
                mapa[k] = ch
                encontrado = True
        if not encontrado:
            mapa[pref] = ch
    return mapa


def construir_cmap_tounicode(codigo_para_char: Mapping[int, str]) -> bytes:
    """Constrói stream CMap /ToUnicode padrão PDF a partir do mapa de códigos 0..255."""
    linhas = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (GEDIV) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /GEDIV-ToUnicode def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<00> <FF>",
        "endcodespacerange",
    ]
    itens = [
        (c, ch)
        for c, ch in sorted(codigo_para_char.items())
        if 0 <= c <= 255 and len(ch) == 1
    ]
    for i in range(0, len(itens), 100):
        bloco = itens[i : i + 100]
        linhas.append(f"{len(bloco)} beginbfchar")
        for c, ch in bloco:
            linhas.append(f"<{c:02X}> <{ord(ch):04X}>")
        linhas.append("endbfchar")
    linhas += [
        "endcmap",
        "CMapName currentdict /CMap defineresource pop",
        "end",
        "end",
    ]
    return "\n".join(linhas).encode("ascii")


def _buscar_char(sha_hex: str, mapa: Mapping[str, str]) -> str | None:
    if sha_hex in mapa:
        return mapa[sha_hex]
    pref = sha_hex[:16]
    return mapa.get(pref)


def decodificar_paginas_em_memoria(
    pdf_path: str | Path,
    paginas: Sequence[int],
    mapa_glifos: Mapping[str, str] | None = None,
) -> dict[int, ResultadoDecodificacaoPagina]:
    """Injeta /ToUnicode em cópia em memória do PDF e extrai texto nativo limpo."""
    import pdfplumber
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    mapa = dict(mapa_glifos) if mapa_glifos is not None else carregar_mapa_glifos()
    reader = PdfReader(str(pdf_path))
    resultados: dict[int, ResultadoDecodificacaoPagina] = {}

    for pnum in paginas:
        writer = PdfWriter()
        writer.add_page(reader.pages[pnum - 1])
        pg = writer.pages[0]
        resources = pg.get("/Resources") or {}
        if hasattr(resources, "get_object"):
            resources = resources.get_object()
        fonts = resources.get("/Font") or {}
        if hasattr(fonts, "get_object"):
            fonts = fonts.get_object()

        injetadas = 0
        mapeados = 0
        desconhecidos: list[str] = []

        for _, fref in fonts.items():
            fobj = fref.get_object() if hasattr(fref, "get_object") else fref
            if str(fobj.get("/Subtype")) != "/Type3" or "/CharProcs" not in fobj:
                continue
            cp = fobj["/CharProcs"].get_object()
            enc = fobj.get("/Encoding")
            if not enc:
                continue
            eobj = enc.get_object() if hasattr(enc, "get_object") else enc
            if not isinstance(eobj, dict) or "/Differences" not in eobj:
                continue
            c2ch: dict[int, str] = {}
            cur = 0
            for item in eobj["/Differences"]:
                if isinstance(item, int):
                    cur = item
                else:
                    gn = str(item)
                    if gn in cp:
                        raw = cp[gn].get_object().get_data()
                        sha = hashlib.sha256(raw).hexdigest()
                        ch = _buscar_char(sha, mapa)
                        if ch is not None:
                            c2ch[cur] = ch
                            mapeados += 1
                        else:
                            desconhecidos.append(sha[:16])
                    cur += 1
            if c2ch:
                st = DecodedStreamObject()
                st.set_data(construir_cmap_tounicode(c2ch))
                fobj[NameObject("/ToUnicode")] = writer._add_object(st)
                injetadas += 1

        buf = io.BytesIO()
        writer.write(buf)
        buf.seek(0)
        with pdfplumber.open(buf) as doc:
            texto = doc.pages[0].extract_text() or ""

        resultados[pnum] = ResultadoDecodificacaoPagina(
            pagina=pnum,
            texto=texto,
            fontes_type3_injetadas=injetadas,
            glifos_mapeados=mapeados,
            glifos_desconhecidos=sorted(set(desconhecidos)),
        )

    return resultados


def reparar_pdf_tounicode_em_memoria(
    pdf_path: str | Path,
    mapa_glifos: Mapping[str, str] | None = None,
) -> tuple[io.BytesIO | None, dict[int, int]]:
    """Injeta CMaps /ToUnicode em cópia em memória para todas as páginas com Type 3 sem /ToUnicode.

    Retorna `(None, {})` se o PDF não tiver fontes Type 3 recuperáveis (custo zero no caso comum),
    ou `(BytesIO, {pagina: qtd_fontes_injetadas})` sem nunca modificar o arquivo original em disco.
    """
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject

    reader = PdfReader(str(pdf_path))
    paginas_alvo: list[int] = []
    for idx, page in enumerate(reader.pages, start=1):
        res = page.get("/Resources") or {}
        if hasattr(res, "get_object"):
            res = res.get_object()
        fonts = res.get("/Font") or {}
        if hasattr(fonts, "get_object"):
            fonts = fonts.get_object()
        for fref in fonts.values():
            fobj = fref.get_object() if hasattr(fref, "get_object") else fref
            if (
                str(fobj.get("/Subtype")) == "/Type3"
                and "/ToUnicode" not in fobj
                and "/CharProcs" in fobj
            ):
                paginas_alvo.append(idx)
                break
    if not paginas_alvo:
        return None, {}

    mapa = dict(mapa_glifos) if mapa_glifos is not None else carregar_mapa_glifos()
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)

    injetadas_por_pagina: dict[int, int] = {}
    for pnum in paginas_alvo:
        pg = writer.pages[pnum - 1]
        res = pg.get("/Resources") or {}
        if hasattr(res, "get_object"):
            res = res.get_object()
        fonts = res.get("/Font") or {}
        if hasattr(fonts, "get_object"):
            fonts = fonts.get_object()
        qtd = 0
        for fref in fonts.values():
            fobj = fref.get_object() if hasattr(fref, "get_object") else fref
            if (
                str(fobj.get("/Subtype")) != "/Type3"
                or "/ToUnicode" in fobj
                or "/CharProcs" not in fobj
            ):
                continue
            cp = fobj["/CharProcs"].get_object()
            enc = fobj.get("/Encoding")
            if not enc:
                continue
            eobj = enc.get_object() if hasattr(enc, "get_object") else enc
            if not isinstance(eobj, dict) or "/Differences" not in eobj:
                continue
            c2ch: dict[int, str] = {}
            cur = 0
            for item in eobj["/Differences"]:
                if isinstance(item, int):
                    cur = item
                else:
                    gn = str(item)
                    if gn in cp:
                        sha = hashlib.sha256(cp[gn].get_object().get_data()).hexdigest()
                        ch = _buscar_char(sha, mapa)
                        if ch is not None:
                            c2ch[cur] = ch
                    cur += 1
            if c2ch:
                st = DecodedStreamObject()
                st.set_data(construir_cmap_tounicode(c2ch))
                fobj[NameObject("/ToUnicode")] = writer._add_object(st)
                qtd += 1
        if qtd:
            injetadas_por_pagina[pnum] = qtd

    if not injetadas_por_pagina:
        return None, {}

    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)
    return buf, injetadas_por_pagina
