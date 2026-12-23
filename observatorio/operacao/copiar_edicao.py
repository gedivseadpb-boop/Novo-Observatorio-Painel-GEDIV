"""Copia, do acervo privado, o PDF de uma edição para <dados>/exportacao/ (fácil de achar e de enviar).

    python -m observatorio.operacao copiar-edicao --data 2026-04-11 --dados C:\\GEDIV\\dados

O Diário Oficial é público, mas a cópia fica só na pasta privada. Só lê o banco e o acervo; nada é alterado.
"""
from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


def copiar(dados, dia: date) -> dict:
    pasta = Path(dados)
    banco = pasta / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO"}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        achados = con.execute("SELECT DISTINCT sha256, tipo, rotulo FROM publicacao WHERE data_publicacao = ? "
                              "AND sha256 IS NOT NULL ORDER BY ordem", (dia.isoformat(),)).fetchall()
    if not achados:
        return {"situacao": "NAO_ENCONTRADA", "data": dia.isoformat()}
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    copias = []
    for n, (sha, tipo, rotulo) in enumerate(achados, 1):
        origem = pasta / "acervo" / sha[:2] / f"{sha}.pdf"
        if not origem.is_file():
            copias.append({"sha256": sha[:12], "situacao": "PDF_AUSENTE_NO_ACERVO"})
            continue
        alvo = destino / f"edicao-{dia.isoformat()}-{n}.pdf"
        shutil.copyfile(origem, alvo)
        copias.append({"arquivo": str(alvo), "tipo": tipo, "rotulo": rotulo})
    return {"situacao": "COPIADA", "data": dia.isoformat(), "arquivos": copias}
