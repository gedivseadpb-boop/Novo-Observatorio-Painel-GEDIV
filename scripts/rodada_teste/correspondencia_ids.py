"""Correspondência de IDs de decisão entre duas revisões da base (sem nomes): IGUAL, CAMPOS_ALTERADOS (só os nomes
dos campos), SO_ANTIGA, SO_NOVA, com data, resenha e página; mais checagem de órfãos e colisões.
Uso: correspondencia_ids.py <base_antiga.sqlite3> <base_nova.sqlite3> <saída.csv>"""
import csv, json, sqlite3, sys
from collections import Counter

CAMPOS = ("ato_id", "pagina", "processo", "matricula", "servidor", "cargo", "resultado", "vigente", "representada_por", "detalhe")
SQL = ("SELECT d.id, substr(a.data_publicacao,1,10), a.numero, d.pagina, " + ", ".join("d." + c for c in CAMPOS) +
       " FROM decisao d JOIN ato a ON a.id = d.ato_id")


def ler(b):
    c = sqlite3.connect(b)
    linhas = {r[0]: r for r in c.execute(SQL)}
    orfas = c.execute("SELECT COUNT(*) FROM decisao WHERE ato_id NOT IN (SELECT id FROM ato)").fetchone()[0]
    ev_orf = c.execute("SELECT COUNT(*) FROM evento WHERE ato_original_id IS NOT NULL AND ato_original_id NOT IN (SELECT id FROM ato)").fetchone()[0]
    return linhas, {"decisoes": len(linhas), "decisoes_orfas_de_ato": orfas, "eventos_com_original_inexistente": ev_orf}


def principal(a, b, saida):
    A, ia = ler(a); B, ib = ler(b)
    rows, cont = [], Counter()
    for k in sorted(set(A) | set(B)):
        x, y = A.get(k), B.get(k)
        r = y or x
        if x and y:
            mud = [CAMPOS[i] for i in range(len(CAMPOS)) if x[4 + i] != y[4 + i]]
            sit = "CAMPOS_ALTERADOS" if mud else "IGUAL"
        else:
            mud, sit = [], ("SO_NOVA" if y else "SO_ANTIGA")
        cont[sit] += 1
        rows.append([k, sit, r[1], r[2], r[3], ",".join(mud)])
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(["id", "situacao", "data_publicacao", "resenha", "pagina", "campos_alterados"]); w.writerows(rows)
    print(json.dumps({"antiga": ia, "nova": ib, "correspondencia": cont}, ensure_ascii=False))


if __name__ == "__main__":
    principal(*sys.argv[1:4])
