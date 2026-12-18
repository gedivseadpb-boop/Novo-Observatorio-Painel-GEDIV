"""Checagem que a responsável roda no próprio computador e cola na conversa (02/12/2026).

Responde, só com contagens e datas (nenhum nome, matrícula, processo ou caminho de pasta):
1. por que a rotina terminou com aviso (código 3): qual etapa e, quando registrado, o motivo;
2. o que está pendente na base e mantém o aviso aceso de uma execução para outra;
3. se as edições de cada dia do período entraram, e se alguma entrou em duplicidade.

    python -m observatorio.operacao diagnostico --dados C:\\GEDIV\\dados --inicio 2026-11-30
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

ESTADOS_AVISO = {3: "terminou com aviso", 1: "falhou", 4: "fonte inacessível", 2: "uso incorreto"}


def _execucoes(pasta: Path, desde: date) -> list[dict]:
    saida = []
    for arq in sorted((pasta / "rotina").glob("*.json")):
        try:
            quando = datetime.strptime(arq.stem, "%Y%m%d-%H%M%S")
        except ValueError:
            continue
        if quando.date() < desde - timedelta(days=7):
            continue
        try:
            r = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saida.append({"quando": quando.strftime("%d/%m %H:%M"), "codigo": None, "erro": "registro ilegível"})
            continue
        etapas = [{k: e.get(k) for k in ("etapa", "codigo", "motivos") if e.get(k) not in (None, [])}
                  for e in r.get("etapas", []) if e.get("codigo") not in (None, 0)]
        saida.append({"quando": quando.strftime("%d/%m %H:%M"), "codigo": r.get("codigo_de_saida"),
                      "janela": r.get("janela"), "etapas_com_aviso": etapas})
    return saida


def _um(con, sql, *args):
    try:
        return con.execute(sql, args).fetchone()[0]
    except sqlite3.Error:
        return None


def _pendencias(con) -> dict:
    return {
        "leituras_com_erro": _um(con, "SELECT COUNT(*) FROM leitura WHERE situacao = 'ERRO'"),
        "leituras_com_paginas_pendentes_ou_inconsistencia": _um(
            con, "SELECT COUNT(*) FROM leitura WHERE situacao <> 'ERRO' AND (situacao = 'LIDA_COM_PENDENCIAS' "
                 "OR paginas_com_pendencia > 0 OR (inconsistencias IS NOT NULL AND inconsistencias NOT IN ('', '[]')))"),
        "releituras_com_falha": _um(con, "SELECT COUNT(*) FROM leitura WHERE situacao <> 'ERRO' AND erro IS NOT NULL"),
        "conflitos_abertos": _um(con, "SELECT COUNT(*) FROM conflito WHERE estado = 'ABERTO'"),
        "publicacoes_por_estado": dict(con.execute("SELECT estado, COUNT(*) FROM publicacao GROUP BY estado").fetchall()),
        "datas_com_leitura_pendente": [r[0] for r in con.execute(
            "SELECT DISTINCT COALESCE(l.data_edicao, '?') FROM leitura l WHERE l.situacao <> 'LIDA' "
            "OR l.paginas_com_pendencia > 0 OR l.erro IS NOT NULL ORDER BY 1 DESC LIMIT 15")],
    }


def _edicoes(con, inicio: date, fim: date) -> list[dict]:
    dias = []
    dia = inicio
    while dia <= fim:
        d = dia.isoformat()
        pubs = con.execute("SELECT estado, sha256 FROM publicacao WHERE data_publicacao = ?", (d,)).fetchall()
        shas = [p[1] for p in pubs if p[1]]
        decisoes = _um(con, "SELECT COUNT(*) FROM decisao d JOIN ato a ON a.id = d.ato_id "
                            "WHERE a.data_publicacao = ? AND d.vigente = 1", d)
        repetidas = _um(con, "SELECT COUNT(*) FROM (SELECT d.chave_logica FROM decisao d JOIN ato a ON a.id = d.ato_id "
                             "WHERE a.data_publicacao = ? AND d.vigente = 1 AND d.chave_logica IS NOT NULL "
                             "GROUP BY d.chave_logica HAVING COUNT(*) > 1)", d)
        dias.append({"data": d, "dia_da_semana": "seg ter qua qui sex sab dom".split()[dia.weekday()],
                     "publicacoes": len(pubs), "baixadas": sum(p[0] == "BAIXADA" for p in pubs),
                     "arquivos_distintos": len(set(shas)), "mesmo_arquivo_repetido": len(shas) - len(set(shas)),
                     "decisoes_vigentes": decisoes, "decisoes_em_duplicidade": repetidas})
        dia += timedelta(days=1)
    return dias


def _csv_duplicados(arquivo: Path) -> dict | None:
    if not arquivo.is_file():
        return None
    texto = arquivo.read_text(encoding="utf-8-sig")
    leitor = csv.reader(io.StringIO(texto), delimiter=";")
    cab = next(leitor, [])
    col = next((i for i, c in enumerate(cab) if c in ("ID_Decisao", "id")), None)
    ids = [l[col] for l in leitor if col is not None and len(l) > col]
    return {"linhas": len(ids), "ids_repetidos": len(ids) - len(set(ids))}


def diagnosticar(dados: str | Path, inicio: date, fim: date | None = None) -> dict:
    pasta = Path(dados)
    fim = fim or date.today()
    rel = {"gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"), "periodo": [inicio.isoformat(), fim.isoformat()],
           "execucoes": _execucoes(pasta, inicio)}
    banco = pasta / "observatorio.sqlite3"
    if not banco.is_file():
        rel["base"] = "BANCO_NAO_ENCONTRADO"
        return rel
    with closing(sqlite3.connect(f"file:{banco.resolve().as_posix()}?mode=ro", uri=True)) as con:
        rel["pendencias_na_base"] = _pendencias(con)
        rel["edicoes"] = _edicoes(con, inicio, fim)
        rel["pdfs_descartados_de_proposito"] = _um(con, "SELECT COUNT(*) FROM descarte")
    acervo = pasta / "acervo"
    rel["pdfs_guardados_no_pc"] = sum(1 for _ in acervo.rglob("*.pdf")) if acervo.is_dir() else 0
    rel["pdfs_em_quarentena"] = sum(1 for _ in (pasta / "quarentena").glob("*.pdf")) if (pasta / "quarentena").is_dir() else 0
    rel["csv"] = {nome: _csv_duplicados(pasta / "exportacao" / nome)
                  for nome in ("observatorio-completo.csv", "observatorio-publico.csv", "painel-observatorio.csv")}
    rel["leitura_do_aviso"] = _leitura(rel)
    return rel


def _leitura(rel: dict) -> list[str]:
    """Frases simples para a responsável, a partir dos números acima."""
    frases = []
    etapas: dict[str, int] = {}
    for e in rel["execucoes"]:
        for x in e.get("etapas_com_aviso", []):
            etapas[x["etapa"]] = etapas.get(x["etapa"], 0) + 1
    if etapas:
        frases.append("Etapas que deram aviso: " + ", ".join(f"{k} ({v}x)" for k, v in sorted(etapas.items())))
    p = rel.get("pendencias_na_base") or {}
    for chave, texto in (("leituras_com_paginas_pendentes_ou_inconsistencia", "leitura(s) com página pendente ou inconsistência"),
                         ("conflitos_abertos", "conflito(s) aberto(s) para a gerência"),
                         ("releituras_com_falha", "releitura(s) com falha"),
                         ("leituras_com_erro", "leitura(s) com erro")):
        if p.get(chave):
            frases.append(f"{p[chave]} {texto} na base: isso mantém o código 3 em toda execução até ser resolvido.")
    sem = [d["data"] for d in rel.get("edicoes", []) if d["dia_da_semana"] not in ("sab", "dom") and not d["baixadas"]]
    if sem:
        frases.append("Dias úteis sem edição baixada: " + ", ".join(sem))
    dup = [d["data"] for d in rel.get("edicoes", []) if d["mesmo_arquivo_repetido"] or d["decisoes_em_duplicidade"]]
    frases.append("Duplicidade nos dias do período: " + (", ".join(dup) if dup else "nenhuma"))
    return frases
