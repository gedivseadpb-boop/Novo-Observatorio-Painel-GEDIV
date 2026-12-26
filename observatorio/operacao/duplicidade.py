"""Duplicidades e republicações entre as decisões que iriam ao painel (pedido dela, 03/12/2026).

Critério dela: a pessoa é a MATRÍCULA ("o nome completo pode errar"). Sem matrícula, nome sem acento/espaço + grupo +
órgão, e esses casos vão só para "conferir", nunca são juntados sem ela ver. Duas matrículas diferentes com o mesmo nome
são pessoas diferentes.

- Republicação com o mesmo número de resenha já é contada uma vez só antes daqui (``painel/republicacao.py``).
- Mesma matrícula com a MESMA progressão deferida (mesma classe/nível de e para) em atos diferentes: ninguém progride
  duas vezes para o mesmo lugar, então é o mesmo ato publicado de novo. Conta uma vez, a versão mais nova (regra dela:
  a cadeia inteira vira uma decisão só, a última). As outras ficam fora do painel com o motivo.
- Mesma matrícula e mesma progressão com PROCESSOS DIFERENTES: não é duplicidade; os dois contam, como o Diário publicou
  (DEC-39, regra dela de 22/12/2026). Vai só para a lista "conferir".
- Mesma matrícula duas vezes no MESMO ato, ou indeferimentos repetidos em atos diferentes: podem ser pedidos diferentes
  (processos diferentes). Ficam no painel e vão para a lista "conferir".
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from pathlib import Path

MOTIVO_REPETIDA = "mesma matrícula e mesma progressão publicada de novo em {resenha} de {data}: conta só a mais nova"


def _mat(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _proc(l: dict) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(l["processo"] or "").upper())


def _nome(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z]", "", s)


def _det(texto) -> dict:
    try:
        d = json.loads(texto or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _decisoes(banco: Path, ids: set[str] | None) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        linhas = [dict(r) for r in con.execute(
            "SELECT d.id, d.processo, d.matricula, d.servidor, d.resultado, d.detalhe, d.pagina, a.numero, a.sufixo, "
            "a.data_publicacao AS data, a.eixo, a.modalidade, a.subcategoria, a.grupo, a.grupo_expressao "
            "FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 AND a.gerencia = 'GEDIV'")]
    return [l for l in linhas if ids is None or l["id"] in ids]


def _pessoa(l: dict) -> tuple[str, bool]:
    m = _mat(l["matricula"])
    if m:
        return "M" + m, True
    return "N" + _nome(l["servidor"]) + "|" + str(l["grupo"] or l["grupo_expressao"] or "") + "|" + str(l["sufixo"] or ""), False


def _ato(l: dict) -> str:
    numero = l["numero"] or "?"
    if not re.search(r"\d", numero):
        numero = f"{numero} de {l['data']}"         # resenha sem número legível: a data separa uma da outra
    return f"{numero}/{l['sufixo'] or ''}"


def analisar(banco_caminho: str | Path, ids: set[str] | None = None) -> dict:
    """{"repetidas": {id: motivo}, "grupos": [{"tipo", "ids", "por_matricula"}]} entre ``ids`` (None = todas)."""
    banco = Path(banco_caminho)
    if not banco.is_file():
        return {"repetidas": {}, "grupos": []}
    por = defaultdict(list)
    for l in _decisoes(banco, ids):
        chave, tem_mat = _pessoa(l)
        if chave in ("M", "N||"):
            continue
        por[(chave, l["eixo"], l["modalidade"] or "", l["subcategoria"] or "")].append((l, tem_mat))
    repetidas: dict[str, str] = {}
    grupos: list[dict] = []
    for _, itens in por.items():
        if len(itens) < 2:
            continue
        linhas = [l for l, _ in itens]
        tem_mat = itens[0][1]
        if not tem_mat:
            grupos.append({"tipo": "sem matrícula: mesmo nome, grupo e órgão (conferir)", "ids": [l["id"] for l in linhas],
                           "por_matricula": False})
            continue
        por_ato = defaultdict(list)
        for l in linhas:
            por_ato[_ato(l)].append(l)
        for ls in por_ato.values():
            if len(ls) > 1:
                grupos.append({"tipo": "mesma matrícula duas vezes no mesmo ato (conferir; ficam no painel)",
                               "ids": [l["id"] for l in ls], "por_matricula": True})
        deferidas = defaultdict(list)
        for l in linhas:
            if l["resultado"] == "DEFERIDO" and l["eixo"] == "PROGRESSAO":
                d = _det(l["detalhe"])
                de = d.get("classe_anterior") or d.get("nivel_anterior")
                para = d.get("classe_posterior") or d.get("nivel_atual")
                if para:
                    deferidas[(str(de or ""), str(para))].append(l)
        for iguais in deferidas.values():
            if len({_ato(l) for l in iguais}) < 2:
                continue
            processos = {_proc(l) for l in iguais}
            if len(processos - {""}) > 1:
                grupos.append({"tipo": "mesma progressão em processos diferentes (contam todas; conferir)",
                               "ids": [l["id"] for l in iguais], "por_matricula": True})
        # Sem o processo impresso não há prova de pedido diferente: a linha segue comparada com todas as outras.
        por_processo = [ls for iguais in deferidas.values() for ls in (
            [iguais] if any(not _proc(l) for l in iguais) else
            [[l for l in iguais if _proc(l) == p] for p in sorted({_proc(l) for l in iguais})])]
        for ls in por_processo:
            if len({_ato(l) for l in ls}) < 2:
                continue
            ls = sorted(ls, key=lambda l: (l["data"] or "", l["id"]))
            mais_nova = ls[-1]
            for l in ls[:-1]:
                repetidas[l["id"]] = MOTIVO_REPETIDA.format(resenha=f"resenha {mais_nova['numero'] or '?'}",
                                                            data=_br(mais_nova["data"]))
            grupos.append({"tipo": f"mesma progressão publicada {len(ls)} vezes (conta 1, a mais nova)",
                           "ids": [l["id"] for l in ls], "por_matricula": True})
        indef = [l for l in linhas if l["resultado"] == "INDEFERIDO"]
        if len({_ato(l) for l in indef}) > 1:
            grupos.append({"tipo": "indeferida em atos diferentes (pedidos novos? conferir; ficam no painel)",
                           "ids": [l["id"] for l in indef], "por_matricula": True})
    return {"repetidas": repetidas, "grupos": grupos}


def _br(data) -> str:
    d = str(data or "")
    return f"{d[8:10]}/{d[5:7]}/{d[:4]}" if len(d) >= 10 else (d or "data não lida")
