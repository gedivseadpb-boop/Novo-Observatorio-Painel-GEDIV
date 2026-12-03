"""Checagem automática antes do painel (proposta aceita por ela em 03/12/2026).

Toda decisão dos 2 eixos entra primeiro na aba "Entrada". Só passa para a aba "Publicada" (e só ela pode ir ao painel)
a que, além de confirmada pelas leituras, tiver cada campo dentro da lista oficial:

- Eixo: Progressão ou Tempo de serviço.
- Progressão: grupo da lista dos grupos GEDIV; tipo Vertical ou Horizontal.
- Vertical deferida: classe anterior e nova lidas, de A a F e diferentes (qualquer classe para outra vale).
- Horizontal deferida: nível anterior e novo lidos (I a X) e subindo 1 nível por vez (fora do GAJ, que tem regra
  própria).
- Tempo de serviço: tipo da lista oficial (TS-01 a TS-07 e Abono de Permanência).

A linha que não passa fica na Entrada com o motivo em português, sem travar as outras. A conferência dela (SIM na
planilha mãe) vale mais que a checagem: linha com SIM dela não é barrada aqui.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from . import regra_niveis

CLASSES = ("A", "B", "C", "D", "E", "F")
NIVEIS = tuple(regra_niveis.ROMANOS)


def _det(texto) -> dict:
    try:
        d = json.loads(texto or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def motivo(eixo, modalidade, resultado, grupo, grupo_expressao, subcategoria, detalhe: dict) -> str | None:
    """Por que a decisão não pode ir ao painel (None = passa)."""
    if eixo == C.PROGRESSAO:
        g = C.grupo_efetivo(grupo, grupo_expressao or "") or ""
        if g not in C.GRUPO_POR_CODIGO:
            return "grupo fora da lista oficial dos grupos GEDIV"
        if modalidade not in (C.VERTICAL, C.HORIZONTAL):
            return "não se sabe se a progressão é vertical ou horizontal"
        if resultado != "DEFERIDO":
            return None
        if modalidade == C.VERTICAL:
            de = str(detalhe.get("classe_anterior") or "").strip().upper()
            para = str(detalhe.get("classe_posterior") or "").strip().upper()
            if para not in CLASSES:
                return "classe nova não lida ou fora de A a F"
            if de not in CLASSES:
                return "classe anterior não lida ou fora de A a F"
            if de == para:
                return f"classe anterior igual à nova ({de})"
            return None
        de = str(detalhe.get("nivel_anterior") or "").strip().upper()
        para = str(detalhe.get("nivel_atual") or "").strip().upper()
        if de not in NIVEIS or para not in NIVEIS:
            return "nível anterior ou novo não lido (I a X)"
        if g not in regra_niveis.GRUPOS_COM_REGRA_PROPRIA and regra_niveis.salto_irregular(de, para):
            return regra_niveis.MOTIVO.format(de=de, para=para)
        return None
    if eixo == C.TEMPO:
        if subcategoria not in C.SUBCATEGORIA_POR_CODIGO:
            return "tipo de tempo de serviço fora da lista oficial"
        return None
    return "fora dos 2 eixos"


def barradas(banco_caminho: str | Path) -> dict[str, str]:
    """{id: motivo} das decisões vigentes da GEDIV que a checagem não deixa ir ao painel."""
    banco = Path(banco_caminho)
    if not banco.is_file():
        return {}
    saida: dict[str, str] = {}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for did, eixo, mod, res, grupo, gexp, sub, det in con.execute(
                "SELECT d.id, a.eixo, a.modalidade, d.resultado, a.grupo, a.grupo_expressao, a.subcategoria, d.detalhe "
                "FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 AND a.gerencia = 'GEDIV'"):
            m = motivo(eixo, mod, res, grupo, gexp, sub, _det(det))
            if m:
                saida[did] = m
    return saida
