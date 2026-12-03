"""Regra dos níveis da responsável (03/12/2026, palavras dela).

"Os níveis só vão de 1 para 2 na progressão horizontal. Na vertical, a pessoa pode estar no A e ir para qualquer outro
[...] ela pode ir do A para o B, do A para o C, do C para o B." E: só o GAJ (Polícia Penal) tem regra diferente.

Daqui sai a lista das progressões HORIZONTAIS deferidas cuja leitura pula mais de um nível (ex.: II → IV) ou volta
(ex.: III → II), fora do GAJ. Pela regra dela isso é leitura a conferir: a decisão fica FORA do painel até ela marcar
SIM na conferência. A vertical não entra aqui: qualquer classe para outra diferente é válida.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
GRUPOS_COM_REGRA_PROPRIA = {"GAJ"}
MOTIVO = "progressão horizontal sobe 1 nível por vez; a leitura achou {de} → {para}"


def _numero(v) -> int | None:
    t = str(v or "").strip().upper()
    if t.isdigit():
        return int(t)
    return ROMANOS.get(t)


def salto_irregular(nivel_anterior, nivel_atual) -> bool:
    a, p = _numero(nivel_anterior), _numero(nivel_atual)
    return a is not None and p is not None and p - a != 1


def saltos_horizontais(banco_caminho: str | Path) -> dict[str, tuple[str, str]]:
    """{id da decisão: (nível anterior, nível novo)} das horizontais deferidas, fora do GAJ, que não sobem exatamente
    1 nível. Sem a base, devolve vazio."""
    banco = Path(banco_caminho)
    if not banco.is_file():
        return {}
    saida: dict[str, tuple[str, str]] = {}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for did, detalhe, grupo in con.execute(
                "SELECT d.id, d.detalhe, a.grupo FROM decisao d JOIN ato a ON a.id = d.ato_id "
                "WHERE d.vigente = 1 AND a.modalidade = 'HORIZONTAL' AND d.resultado = 'DEFERIDO'"):
            if str(grupo or "").upper() in GRUPOS_COM_REGRA_PROPRIA:
                continue
            try:
                det = json.loads(detalhe or "{}")
            except ValueError:
                continue
            if not isinstance(det, dict):
                continue
            de, para = det.get("nivel_anterior"), det.get("nivel_atual")
            if salto_irregular(de, para):
                saida[did] = (str(de), str(para))
    return saida
