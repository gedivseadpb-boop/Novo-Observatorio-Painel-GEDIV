"""Mostra, só no PC da responsável, o texto que o sistema guardou de uma resenha (para entender uma dúvida).

    python -m observatorio.operacao mostrar-ato 415/2026 --dados C:\\GEDIV\\dados

Leitura apenas; não altera nada. Contém nomes: não compartilhar nem versionar a saída.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path


def gerar(dados, numero: str, limite: int = 6) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        outras = [dict(r) for r in con.execute(
            "SELECT tipo, pagina, data_publicacao, titulo, vinculo, trecho FROM outra_publicacao "
            "WHERE gerencia='GEDIV' AND titulo LIKE ?", (f"%{numero}%",))]
        atos = [dict(r) for r in con.execute(
            "SELECT tipo, numero, sufixo, pagina, data_publicacao, natureza, eixo, modalidade, grupo, pendencias, "
            "substr(texto,1,1500) AS texto FROM ato WHERE gerencia='GEDIV' AND numero = ?", (numero,))]
        decisoes = [dict(r) for r in con.execute(
            "SELECT d.pagina, d.processo, d.cargo, d.detalhe, d.resultado, d.trecho FROM decisao d JOIN ato a ON a.id = d.ato_id "
            "WHERE a.gerencia='GEDIV' AND a.numero = ? AND d.vigente = 1 ORDER BY d.rowid LIMIT ?", (numero, limite))]
        pag = con.execute(
            "SELECT a.sha256, d.pagina FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.gerencia='GEDIV' AND a.numero = ? "
            "AND d.vigente = 1 AND d.cargo IS NOT NULL ORDER BY d.rowid LIMIT 1", (numero,)).fetchone()
        texto_pagina = con.execute("SELECT metodo, colunas, texto FROM pagina WHERE sha256 = ? AND numero = ?", pag).fetchone() if pag else None
    arquivo = None
    if texto_pagina:                                       # texto bruto da página, para ver onde foram parar as colunas
        pasta = Path(dados) / "exportacao"
        pasta.mkdir(parents=True, exist_ok=True)
        arquivo = pasta / f"pagina-bruta-{numero.replace('/', '-')}.txt"
        arquivo.write_text(f"método={texto_pagina[0]} colunas={texto_pagina[1]} página={pag[1]}\n\n{texto_pagina[2]}", encoding="utf-8")
    return {"numero": numero, "em_outros": outras, "como_ato": atos, "decisoes_lidas": decisoes,
            "texto_bruto_da_pagina": str(arquivo) if arquivo else None}
