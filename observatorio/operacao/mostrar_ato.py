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
    return {"numero": numero, "em_outros": outras, "como_ato": atos, "decisoes_lidas": decisoes}
