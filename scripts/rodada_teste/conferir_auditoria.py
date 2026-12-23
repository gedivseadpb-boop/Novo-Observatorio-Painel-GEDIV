"""Conferência da base contra a auditoria visual independente (fonte: o próprio Diário, sem usar a saída do robô).

A referência são as contagens que a auditoria registrou por ato (edição, resenha, eixo, linhas físicas e distintas) e,
para Outras Licenças, por edição. Esta conferência NÃO corrige nada: diz, ato por ato, se a quantidade de linhas da
base bate, e enumera o que só um dos lados tem. Contagem que bate não prova que os campos batem; campos são outra
conferência (pela foto). Saída: conferencia-auditoria-gediv.csv, conferencia-auditoria-outras-licencas.csv e resumo.json.

Uso: conferir_auditoria.py <pasta dados> <referencia-gediv.json> <referencia-outras-licencas.json> <saída>"""
import argparse
import csv
import json
import sqlite3
from collections import defaultdict
from pathlib import Path


def _num(numero) -> int | None:
    t = str(numero or "").split("/")[0].strip().lstrip("0")
    return int(t) if t.isdigit() else (0 if str(numero or "").strip().startswith("0") else None)


def _ler(caminho: Path) -> list[dict]:
    """Referência em JSON ({"linhas": [...]}, a versionada) ou CSV com ';'."""
    if Path(caminho).suffix == ".json":
        return json.load(open(caminho, encoding="utf-8"))["linhas"]
    return list(csv.DictReader(open(caminho, encoding="utf-8"), delimiter=";"))


def conferir_gediv(con, referencia: list[dict]) -> list[dict]:
    atos = defaultdict(list)
    for a in con.execute(
            "SELECT a.id, substr(a.data_publicacao,1,10) AS ed, a.numero, a.eixo, a.natureza, a.pagina, "
            "(SELECT COUNT(*) FROM decisao d WHERE d.ato_id = a.id) AS linhas, "
            "(SELECT COUNT(*) FROM decisao d WHERE d.ato_id = a.id AND a.natureza = 'ORIGINAL' AND d.vigente = 1) AS contam "
            "FROM ato a WHERE a.gerencia = 'GEDIV'"):
        atos[(a[1], _num(a[2]))].append({"id": a[0], "eixo": a[3], "natureza": a[4], "pagina": a[5], "linhas": a[6],
                                          "contam": a[7]})
    usados, saida = set(), []
    for r in referencia:
        chave = (r["edicao"], _num(r["resenha"]))
        cands = [x for x in atos.get(chave, []) if x["id"] not in usados]
        if len(cands) > 1:                                    # mesmo número na mesma edição (07/01: 009 H e 009 TS)
            cands = [x for x in cands if x["eixo"] == r["eixo"]] or cands
        x = cands[0] if cands else None
        if x:
            usados.add(x["id"])
        esperado = int(r["linhas_distintas"])
        estado = ("SO_NA_AUDITORIA" if x is None else "BATE" if x["linhas"] == esperado else "DIVERGE")
        if x and x["eixo"] != r["eixo"]:
            estado = "DIVERGE_EIXO"
        saida.append({"edicao": r["edicao"], "resenha": r["resenha"], "eixo_auditoria": r["eixo"],
                      "materia_auditoria": r["materia"], "linhas_fisicas_auditoria": r["linhas_fisicas"],
                      "linhas_distintas_auditoria": esperado, "ato_id": x["id"] if x else "",
                      "pagina": x["pagina"] if x else "", "eixo_base": x["eixo"] if x else "",
                      "natureza_base": x["natureza"] if x else "", "linhas_base": x["linhas"] if x else 0,
                      "linhas_que_contam_base": x["contam"] if x else 0, "estado": estado,
                      "onde_na_auditoria": r["onde_na_auditoria"]})
    for (ed, num), lista in sorted(atos.items(), key=lambda kv: (kv[0][0], kv[0][1] or 0)):
        for x in lista:
            if x["id"] not in usados:
                saida.append({"edicao": ed, "resenha": num, "eixo_auditoria": "", "materia_auditoria": "",
                              "linhas_fisicas_auditoria": "", "linhas_distintas_auditoria": "", "ato_id": x["id"],
                              "pagina": x["pagina"], "eixo_base": x["eixo"], "natureza_base": x["natureza"],
                              "linhas_base": x["linhas"], "linhas_que_contam_base": x["contam"], "estado": "SO_NA_BASE",
                              "onde_na_auditoria": ""})
    return saida


def conferir_outras(con, referencia: list[dict]) -> list[dict]:
    base = defaultdict(lambda: {"MATERNIDADE": 0, "PATERNIDADE": 0, "registros": set()})
    for ed, sub, reg in con.execute("SELECT substr(data_publicacao,1,10), subtipo, registro FROM outra_licenca"):
        base[ed][sub] += 1
        if reg:
            base[ed]["registros"].add(reg)
    saida, vistos = [], set()
    for r in referencia:
        b = base.get(r["edicao"], {"MATERNIDADE": 0, "PATERNIDADE": 0, "registros": set()})
        vistos.add(r["edicao"])
        total = b["MATERNIDADE"] + b["PATERNIDADE"]
        bate = total == int(r["total"])
        if r["divisao_explicita"] == "sim":
            bate = bate and b["MATERNIDADE"] == int(r["maternidade"]) and b["PATERNIDADE"] == int(r["paternidade"])
        saida.append({"edicao": r["edicao"], "resenhas": r["resenhas"], "maternidade_auditoria": r["maternidade"],
                      "paternidade_auditoria": r["paternidade"], "total_auditoria": r["total"],
                      "maternidade_base": b["MATERNIDADE"], "paternidade_base": b["PATERNIDADE"], "total_base": total,
                      "registros_distintos_base": len(b["registros"]),
                      "estado": ("BATE" if bate else "DIVERGE") + ("" if r["divisao_explicita"] == "sim" else
                                                                   " (só o total; divisão M/P não explícita na auditoria)"),
                      "onde_na_auditoria": r["onde_na_auditoria"]})
    for ed in sorted(set(base) - vistos):
        b = base[ed]
        saida.append({"edicao": ed, "resenhas": "", "maternidade_auditoria": "", "paternidade_auditoria": "",
                      "total_auditoria": "0", "maternidade_base": b["MATERNIDADE"], "paternidade_base": b["PATERNIDADE"],
                      "total_base": b["MATERNIDADE"] + b["PATERNIDADE"], "registros_distintos_base": len(b["registros"]),
                      "estado": "SO_NA_BASE", "onde_na_auditoria": ""})
    return saida


def _gravar(caminho: Path, linhas: list[dict]):
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0]), delimiter=";")
        w.writeheader(); w.writerows(linhas)


def principal(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("dados"); p.add_argument("ref_gediv"); p.add_argument("ref_outras"); p.add_argument("saida")
    a = p.parse_args(argv)
    saida = Path(a.saida); saida.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{Path(a.dados) / 'observatorio.sqlite3'}?mode=ro", uri=True)
    g = conferir_gediv(con, _ler(Path(a.ref_gediv)))
    o = conferir_outras(con, _ler(Path(a.ref_outras)))
    _gravar(saida / "conferencia-auditoria-gediv.csv", g)
    _gravar(saida / "conferencia-auditoria-outras-licencas.csv", o)
    cont = lambda ls: {e: sum(1 for x in ls if x["estado"].split(" ")[0] == e) for e in sorted({x["estado"].split(" ")[0] for x in ls})}
    resumo = {"gediv": {"atos_referencia": sum(1 for x in g if x["estado"] != "SO_NA_BASE"), "por_estado": cont(g),
                        "linhas_distintas_auditoria": sum(int(x["linhas_distintas_auditoria"] or 0) for x in g),
                        "linhas_base": sum(int(x["linhas_base"] or 0) for x in g),
                        "linhas_que_contam_base": sum(int(x["linhas_que_contam_base"] or 0) for x in g)},
              "outras_licencas": {"por_estado": cont(o), "total_auditoria": sum(int(x["total_auditoria"] or 0) for x in o),
                                  "total_base": sum(int(x["total_base"]) for x in o)},
              "aviso": "contagem por ato que bate não prova que os campos batem; campos são conferidos pela foto"}
    (saida / "resumo-conferencia-auditoria.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=1))
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
