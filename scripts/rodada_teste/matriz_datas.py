"""Matriz das 31 datas de janeiro: listagem na A União (coleta em nuvem), cadernos (capa, nº, páginas, SHA),
leitura, atos GEDIV, decisões que contam, no painel de teste e Outras licenças. Sem nomes.
Uso: matriz_datas.py <coleta-nuvem-janeiro.json> <cadernos.json> <base.sqlite3> <painel.csv> <saída.csv>"""
import csv, json, sqlite3, sys
from collections import Counter, defaultdict
from datetime import date, timedelta

DIAS = "seg ter qua qui sex sáb dom".split()


def principal(coleta, cadernos, base, painel, saida):
    col = json.load(open(coleta)); cad = json.load(open(cadernos))
    listagem = {d["data"]: d["situacao"] for d in col.get("dias") or []}
    porcad = defaultdict(list)
    for c in cad:
        dd, mm, aa = c["data_capa"].split("/") if c.get("data_capa") else (None, None, None)
        porcad[c["arquivo"][15:25][6:10] + "-" + c["arquivo"][15:25][3:5] + "-" + c["arquivo"][15:25][0:2]].append(c)
    con = sqlite3.connect(base)
    lida = {s: st for s, st in con.execute("SELECT sha256, situacao FROM leitura")}
    atos = Counter(r[0] for r in con.execute("SELECT substr(data_publicacao,1,10) FROM ato WHERE gerencia='GEDIV'"))
    conta = Counter(r[0] for r in con.execute("SELECT substr(a.data_publicacao,1,10) FROM decisao d JOIN ato a ON a.id=d.ato_id "
                                              "WHERE a.gerencia='GEDIV' AND a.natureza='ORIGINAL' AND d.vigente=1"))
    ol = Counter(r[0] for r in con.execute("SELECT data_publicacao FROM outra_licenca")) if con.execute(
        "SELECT 1 FROM sqlite_master WHERE name='outra_licenca'").fetchone() else Counter()
    pain = Counter(r["date"] for r in csv.DictReader(open(painel, encoding="utf-8-sig"), delimiter=";"))
    out = []
    d = date(2026, 1, 1)
    while d.month == 1:
        k = d.isoformat(); cs = porcad.get(k, [])
        out.append([k, DIAS[d.weekday()], listagem.get(k, "NAO_INFORMADO"),
                    " + ".join(("suplemento" if c["suplemento_na_capa"] else "regular") for c in cs) or "sem edição listada",
                    " ".join(sorted({c["numero_capa"] or "" for c in cs})), sum(c["paginas"] for c in cs),
                    " ".join(c["sha256"][:16] for c in cs), " ".join(lida.get(c["sha256"], "NAO_LIDA") for c in cs),
                    atos.get(k, 0), conta.get(k, 0), pain.get(k, 0), ol.get(k, 0)])
        d += timedelta(days=1)
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["data", "dia", "listagem_a_uniao", "cadernos", "numero_capa", "paginas", "caderno_ids", "leitura",
                    "atos_gediv", "decisoes_que_contam", "no_painel_de_teste", "outras_licencas"]); w.writerows(out)
    print(json.dumps({"datas": len(out), "com_edicao": sum(1 for r in out if r[5]), "sem_edicao_listada": sum(1 for r in out if not r[5]),
                      "paginas": sum(r[5] for r in out)}, ensure_ascii=False))


if __name__ == "__main__":
    principal(*sys.argv[1:6])
