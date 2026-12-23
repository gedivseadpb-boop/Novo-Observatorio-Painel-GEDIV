"""Paridade da projeção da tela (painel.csv) com a aba decisoes do Excel mestre REABERTO, por ID e campo.
Falha (código 1) com a diferença identificada, não só com total. Uso: paridade_tela.py <painel.csv> <decisoes.csv>"""
import csv, json, sys

PARES = {"date": "data_publicacao", "page": "pagina", "process": "processo", "server": "servidor", "cargo": "cargo",
         "act": "ato_id", "merit": "resultado", "levelFrom": "nivel_ou_classe_de", "levelTo": "nivel_ou_classe_para"}
# Na tela, o nível HORIZONTAL viaja em detalhe (nivel_anterior/nivel_atual); a classe vertical em levelFrom/levelTo.


def principal(painel, decisoes):
    P = {r["id"]: r for r in csv.DictReader(open(painel, encoding="utf-8-sig"), delimiter=";")}
    D = {r["id"]: r for r in csv.DictReader(open(decisoes, encoding="utf-8-sig"), delimiter=";")}
    sem_no_excel = sorted(set(P) - set(D))
    nao_conta = sorted(k for k in P if k in D and D[k]["conta_como_decisao"] != "SIM")
    difs = []
    for k, r in P.items():
        if k not in D:
            continue
        for cp, ce in PARES.items():
            a, b = (r.get(cp) or "").strip(), (D[k].get(ce) or "").strip()
            if cp in ("levelFrom", "levelTo") and r.get("modality") == "Horizontal":
                det = json.loads(r.get("detalhe") or "{}")
                a = (det.get("nivel_anterior" if cp == "levelFrom" else "nivel_atual") or "").strip()
            if cp == "merit":
                a, b = a.upper(), b.upper()
            if a != b:
                difs.append({"id": k, "campo": cp})
    out = {"linhas_painel": len(P), "ids_sem_linha_no_excel": sem_no_excel, "ids_no_painel_que_nao_contam": nao_conta,
           "campos_divergentes": len(difs), "exemplos": difs[:20]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 1 if (sem_no_excel or nao_conta or difs) else 0


if __name__ == "__main__":
    sys.exit(principal(*sys.argv[1:3]))
