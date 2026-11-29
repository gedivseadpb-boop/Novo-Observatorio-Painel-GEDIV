"""Seleção das edições de TREINO (D-13): as mais difíceis de ler e com mais dúvida, para a responsável conferir.

    python -m observatorio.operacao selecionar-treino --dados C:\\GEDIV\\dados [--quantidade 20]

Pontua cada edição por dificuldade (páginas por OCR, alertas de consistência, conflitos abertos, campos faltando) e
escolhe as N piores, no máximo 3 por mês para variar os casos. Grava <dados>/treino/selecao-treino.json (PRIVADO) e
imprime uma tabela só com contagens, número e data da edição: nenhum nome, matrícula ou processo.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import csv_diario as X

PESOS = {"ocr": 2.0, "alerta": 1.5, "conflito": 3.0, "faltando": 2.5}
MINIMO_DECISOES = 5
MAXIMO_POR_MES = 3


def pontuar(banco: Path) -> list[dict]:
    linhas = [r for r in X._linhas(banco) if r["natureza"] == "ORIGINAL"]
    dup = X._duplicadas(linhas)
    por: dict[str, dict] = defaultdict(lambda: {"decisoes": 0, "ocr": 0, "alertas": 0, "conflitos": 0, "faltando": 0,
                                                "motivos": Counter()})
    meta: dict[str, dict] = {}
    for r in linhas:
        e = por[r["sha256"]]
        meta[r["sha256"]] = {"edicao": r["numero_edicao"], "data": r["data_publicacao"], "url": r["url"]}
        motivos = X.alertas(r, dup)
        e["decisoes"] += 1
        e["ocr"] += "página lida por OCR" in motivos
        e["conflitos"] += "conflito aberto" in motivos
        e["faltando"] += any(m.endswith("ausente") or m.endswith("pendente") or m == "resultado não informado" for m in motivos)
        e["alertas"] += bool(motivos)
        e["motivos"].update(motivos)
    saida = []
    for sha, e in por.items():
        n = e["decisoes"]
        if n < MINIMO_DECISOES:
            continue
        pct = {k: e[k] / n for k in ("ocr", "alertas", "conflitos", "faltando")}
        pontos = (PESOS["ocr"] * pct["ocr"] + PESOS["alerta"] * pct["alertas"] + PESOS["conflito"] * pct["conflitos"]
                  + PESOS["faltando"] * pct["faltando"]) * min(n, 40) ** 0.5
        saida.append({"sha256": sha, **meta[sha], "decisoes": n, "pontos": round(pontos, 2),
                      "decisoes_com_ocr": e["ocr"], "decisoes_com_alerta": e["alertas"], "conflitos": e["conflitos"],
                      "com_campo_faltando": e["faltando"], "principais_motivos": dict(e["motivos"].most_common(4))})
    return sorted(saida, key=lambda x: -x["pontos"])


def selecionar(dados, quantidade: int = 20) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO", "edicoes": []}
    escolhidas, por_mes = [], Counter()
    for e in pontuar(banco):
        mes = (e["data"] or "")[:7]
        if por_mes[mes] >= MAXIMO_POR_MES:
            continue
        por_mes[mes] += 1
        escolhidas.append(e)
        if len(escolhidas) == quantidade:
            break
    for i, e in enumerate(escolhidas, 1):
        e["ordem"] = i
    pasta = Path(dados) / "treino"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "selecao-treino.json").write_text(json.dumps(
        {"gerado_em": datetime.now().isoformat(timespec="seconds"), "criterio": PESOS, "edicoes": escolhidas},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return {"situacao": "GERADO", "arquivo": str(pasta / "selecao-treino.json"), "edicoes": escolhidas}


def tabela(res: dict) -> str:
    cab = f"{'#':>2}  {'Data':10}  {'Edição':>7}  {'Decisões':>8}  {'OCR':>4}  {'Alerta':>6}  {'Confl.':>6}  {'Falta':>5}  Principais motivos"
    linhas = [cab]
    for e in res["edicoes"]:
        linhas.append(f"{e['ordem']:>2}  {e['data']:10}  {str(e['edicao'] or ''):>7}  {e['decisoes']:>8}  {e['decisoes_com_ocr']:>4}  "
                      f"{e['decisoes_com_alerta']:>6}  {e['conflitos']:>6}  {e['com_campo_faltando']:>5}  "
                      + "; ".join(f"{m} ({n})" for m, n in e["principais_motivos"].items()))
    return "\n".join(linhas)
