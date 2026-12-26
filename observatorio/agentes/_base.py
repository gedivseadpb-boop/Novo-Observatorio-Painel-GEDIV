from __future__ import annotations

import sqlite3
from typing import Callable, Iterable

Paginas = list[tuple[int, str]]


def edicoes_lidas(conn: sqlite3.Connection) -> list[tuple[str, str]]:
    return conn.execute("select sha256, coalesce(data_edicao,'') from leitura "
                        "where situacao != 'ERRO' order by data_edicao, sha256").fetchall()


def paginas(conn: sqlite3.Connection, sha: str) -> Paginas:
    return [(n, t or "") for n, t in conn.execute(
        "select numero, texto from pagina where sha256 = ? order by numero", (sha,))]


def reclassificar(conn: sqlite3.Connection, classificar: Callable) -> Iterable[tuple[str, str, object]]:
    """Relê o texto congelado de cada edição com o leitor atual. Falha numa edição não para as outras."""
    for sha, data in edicoes_lidas(conn):
        try:
            yield sha, data, classificar(paginas(conn, sha), sha)
        except Exception as erro:  # noqa: BLE001 - registrado como código, sem conteúdo
            yield sha, data, erro
