"""Mostra o resultado das últimas tentativas de leitura de cada edição de um período (sem dados pessoais).

    python -m observatorio.operacao tentativas --inicio 2026-04-01 --fim 2026-05-10 --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


def listar(dados, inicio: date, fim: date) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO"}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        datas = {r["sha256"]: r["data_publicacao"] for r in con.execute(
            "SELECT sha256, MIN(data_publicacao) AS data_publicacao FROM publicacao WHERE sha256 IS NOT NULL "
            "AND data_publicacao BETWEEN ? AND ? GROUP BY sha256", (inicio.isoformat(), fim.isoformat()))}
        saida = []
        for sha, dia in sorted(datas.items(), key=lambda kv: kv[1]):
            t = con.execute("SELECT versao_leitor, situacao, resultado, aceita, paginas, detalhe, momento FROM tentativa_leitura "
                            "WHERE sha256 = ? ORDER BY id DESC LIMIT 1", (sha,)).fetchone()
            leit = con.execute("SELECT situacao, versao_leitor FROM leitura WHERE sha256 = ?", (sha,)).fetchone()
            saida.append({"data": dia, "ultima_tentativa": t["resultado"] if t else None, "aceita": bool(t["aceita"]) if t else None,
                          "momento": t["momento"] if t else None, "detalhe": (t["detalhe"] or "")[:400] if t else None,
                          "leitura_valida": f"{leit['situacao']} ({leit['versao_leitor']})" if leit else None})
    return {"situacao": "OK", "edicoes": len(saida),
            "nao_neutras": [x for x in saida if x["ultima_tentativa"] != "NEUTRA"],
            "datas_neutras": [x["data"] for x in saida if x["ultima_tentativa"] == "NEUTRA"]}
