"""Triagem dos tipos de caso da base inteira (pedido da responsável, 02/12/2026), SEM DADO PESSOAL.

Para cada tipo de ato (eixo e subcategoria ou modalidade), conta quantas decisões caem em cada motivo de dúvida:
regras de consistência (matrícula ausente, nome com lotação ou cargo, nome colado, dígito verificador inválido,
duplicidade, cruzamentos...) e o resultado da leitura múltipla (DIVERGENTE, INCOMPLETA, ALERTA, CASO_DIFICIL...).
Cada motivo traz até 3 exemplos públicos (data, nº da resenha e página do Diário Oficial), para abrir a página e ver
o padrão. O relatório pode ser colado na conversa: não tem nome, matrícula nem número de processo.

    python -m observatorio.operacao triagem --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from . import csv_diario


def _tipo(r: dict) -> str:
    detalhe = r.get("subcategoria") or r.get("modalidade") or r.get("tipo") or "sem tipo"
    return f"{r.get('eixo') or 'sem eixo'} / {detalhe}"


def _consenso(banco: Path) -> dict[str, str]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            return {}
        return {i: (ia or s) for i, s, ia in con.execute("SELECT decisao_id, situacao, ia_situacao FROM consenso")}


def triar(dados: str | Path) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    linhas = csv_diario._linhas(banco)
    dup = csv_diario._duplicadas(linhas)
    consenso = _consenso(banco)
    por_tipo: dict[str, Counter] = defaultdict(Counter)
    exemplos: dict[tuple[str, str], list[str]] = defaultdict(list)
    totais: Counter = Counter()
    sem_problema = 0
    for r in linhas:
        tipo = _tipo(r)
        totais[tipo] += 1
        motivos = [m for m in csv_diario.alertas(r, dup) if m not in csv_diario._INFORMATIVOS]
        situacao = consenso.get(r["id"])
        if situacao and situacao not in ("CONFIRMADA", "CONFIRMADA_REANALISE"):
            motivos.append(f"leitura múltipla: {situacao}")
        elif not situacao and consenso:
            motivos.append("leitura múltipla: ainda não conferida")
        if not motivos:
            sem_problema += 1
        for m in motivos:
            por_tipo[tipo][m] += 1
            if len(exemplos[(tipo, m)]) < 3:
                exemplos[(tipo, m)].append(f"DOE {r.get('data_publicacao') or '?'}, resenha {r.get('numero') or '?'}, "
                                           f"pág. {r.get('pagina')}")
    tipos = []
    for tipo, total in totais.most_common():
        tipos.append({"tipo": tipo, "decisoes": total,
                      "motivos": [{"motivo": m, "quantidade": q, "exemplos": exemplos[(tipo, m)]}
                                  for m, q in por_tipo[tipo].most_common()]})
    geral = Counter()
    for c in por_tipo.values():
        geral.update(c)
    return {"decisoes": len(linhas), "sem_nenhum_motivo": sem_problema, "leitura_multipla_rodou": bool(consenso),
            "motivos_na_base": dict(geral.most_common()), "por_tipo_de_ato": tipos}
