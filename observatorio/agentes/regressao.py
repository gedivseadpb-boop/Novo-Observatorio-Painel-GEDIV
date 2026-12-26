"""Agente 3 - Regressão: o leitor atual, relendo o texto guardado, ainda acha as decisões que estão na base?

Compara pela chave (edição, processo, matrícula). Decisão sumida = ALERTA (pode ser perda); decisão nova = aviso.
"""
from __future__ import annotations

import collections
import re

from ._base import reclassificar


def _chave(sha, processo, matricula):
    # Ponto e traço da matrícula são só escrita: a releitura da célula grava 111111-1 onde o texto guardado traz 1111111.
    return (sha, (processo or "").replace(" ", ""), re.sub(r"[\s.\-]", "", matricula or ""))


def fora_sem_substituta(conn) -> list[dict]:
    """Decisões que a base deixou de contar sem apontar a que ficou no lugar, em resenha que só existe num arquivo (24/12/2026, 493/2026:
    20 linhas sumiam caladas). Com outra versão do PDF, a saída pode ser legítima e já vira conflito para a gerência."""
    colunas = {r[1] for r in conn.execute("pragma table_info(decisao)")}
    if not {"representada_por", "ato_id"} <= colunas:
        return []
    return [{"edicao": sha[:12], "situacao": "FORA_SEM_SUBSTITUTA", "quantidade": n} for sha, n in conn.execute(
        "select d.sha256, count(*) from decisao d join ato a on a.id = d.ato_id where d.vigente = 0 and d.representada_por is null "
        "and not exists (select 1 from ato b where b.chave_logica = a.chave_logica and b.sha256 <> a.sha256) group by 1")]


def comparar(conn, classificar) -> dict:
    # Conta por quantidade: duas linhas iguais na base e uma só na releitura são uma linha perdida.
    guardadas = collections.Counter(_chave(*r) for r in conn.execute(
        "select sha256, processo, matricula from decisao where vigente = 1 and coalesce(origem,'') in ('', 'EXTRAIDA')"))
    relidas, processadas, erros = collections.Counter(), set(), 0
    for sha, _data, r in reclassificar(conn, classificar):
        if isinstance(r, Exception):
            erros += 1
            continue
        processadas.add(sha)        # edição relida com zero linhas também foi processada
        relidas.update(_chave(sha, d.processo, d.matricula) for d in r.decisoes)
    novas = relidas - guardadas
    sobra = novas.copy()
    casos = collections.Counter()
    for (sha, processo, matricula), n in sorted((guardadas - relidas).items()):
        if sha not in processadas:
            continue
        for _ in range(n):
            # ALTERADA: uma linha nova da mesma edição tem o mesmo processo ou a mesma matrícula.
            # SUMIU: não há linha nova que a explique - possível perda real.
            par = next((k for k, q in sobra.items() if q > 0 and k[0] == sha
                        and ((processo and k[1] == processo) or (matricula and k[2] == matricula))), None)
            if par:
                sobra[par] -= 1
            casos[(sha[:12], "ALTERADA" if par else "SUMIU")] += 1
    fora = fora_sem_substituta(conn)
    return {"publico": {"fora_sem_substituta": sum(c["quantidade"] for c in fora), "decisoes_na_base": guardadas.total(), "decisoes_relidas": relidas.total(),
                        "sumiram": sum(n for (_, t), n in casos.items() if t == "SUMIU"),
                        "alteradas": sum(n for (_, t), n in casos.items() if t == "ALTERADA"),
                        "novas": novas.total(), "edicoes_com_erro": erros},
            "privado": [{"edicao": e, "situacao": t, "quantidade": n} for (e, t), n in sorted(casos.items())] + fora}
