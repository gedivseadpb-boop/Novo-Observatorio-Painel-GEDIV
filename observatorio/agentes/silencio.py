"""Agente 1 - Auditor de silêncio: em cada resenha GEDIV original, há matrículas impressas sem decisão extraída?"""
from __future__ import annotations

import collections
import re

from ._base import reclassificar

MATRICULA = re.compile(r"(?<![\d./-])(\d{2,3}\.\d{3}-[\dXx]|\d{6,7}-[\dXx])(?![\d/])")
# Abono e tempo de serviço imprimem a matrícula sem traço (473/2026: 12 linhas na página, 1 lida, nenhum alerta).
MATRICULA_SEM_TRACO = re.compile(r"(?<![\d./-])\d{7}(?![\d./-])")
PROCESSO = re.compile(r"\b(?:PSE|PRC|OFI)\s*-\s*(20\d{2}\s*[/-]\s*\d{5})(?!\d)")
COLUNA = re.compile(r"\bMATR[IÍ]CULA\b", re.I)


def _impressas(texto: str) -> int:
    """Quantas pessoas a tabela mostra. O que vem antes do cabeçalho (o número da portaria, por exemplo) não entra."""
    coluna = COLUNA.search(texto)
    tabela = texto[coluna.end():] if coluna else ""
    return max(len(set(MATRICULA.findall(texto))), len(set(MATRICULA_SEM_TRACO.findall(tabela))), len(set(PROCESSO.findall(tabela))))


def auditar(conn, classificar) -> dict:
    tot, casos = collections.Counter(), []
    for sha, data, r in reclassificar(conn, classificar):
        if isinstance(r, Exception):
            tot["edicoes_com_erro"] += 1
            continue
        por_ato = collections.Counter(d.ato_id for d in r.decisoes)
        for a in r.atos:
            if getattr(a, "tipo", "") != "RESENHA" or getattr(a, "natureza", "") != "ORIGINAL":
                continue
            impressas, lidas = _impressas(a.texto or ""), por_ato[a.id]
            tot["atos"] += 1
            if impressas > lidas:
                tot["atos_com_falta"] += 1
                tot["linhas_faltando_estimadas"] += impressas - lidas
                casos.append({"edicao": sha[:12], "data": data, "ato": a.numero, "pagina": a.pagina,
                              "matriculas_impressas": impressas, "decisoes_lidas": lidas})
    return {"publico": dict(tot), "privado": casos}
