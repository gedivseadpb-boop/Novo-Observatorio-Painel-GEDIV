"""Grupo não publicado, dado pela lei do cargo (DEC-71, 25/12/2026: 455/2026, DOE de 11/09/2026).

Só vale para ato de progressão que não traz grupo nem expressão de grupo, e só se TODOS os cargos das linhas dele estão escritos na mesma lei
(`catalogo.CARGOS_NA_LEI`). O campo `grupo` continua vazio, porque o Diário não publicou; a expressão diz de qual lei ele veio, e
`catalogo.grupo_efetivo` responde o código. Um cargo fora da lista e o ato inteiro continua esperando.
"""
from __future__ import annotations

import sqlite3

from . import catalogo as C


def aplicar(con: sqlite3.Connection) -> int:
    """Rodar de novo dá o mesmo resultado; se um cargo for corrigido depois, a marca é refeita."""
    n = 0
    with con:
        for ato, expressao in con.execute(
                "SELECT id, COALESCE(grupo_expressao, '') FROM ato WHERE gerencia = 'GEDIV' AND eixo = ? AND COALESCE(grupo, '') = ''", (C.PROGRESSAO,)).fetchall():
            if expressao and expressao not in C.CARGOS_NA_LEI:
                continue
            cargos = {C.normalizar(r[0] or "").strip() for r in con.execute("SELECT cargo FROM decisao WHERE ato_id = ?", (ato,))}
            leis = [lei for lei, lista in C.CARGOS_NA_LEI.items() if cargos and cargos <= lista]
            nova = leis[0] if len(leis) == 1 else ""
            if nova != expressao:
                con.execute("UPDATE ato SET grupo_expressao = ? WHERE id = ?", (nova or None, ato))
            n += bool(nova)
    return n
