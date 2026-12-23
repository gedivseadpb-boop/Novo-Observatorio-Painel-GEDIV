"""Fila das decisões não confirmadas, classificada por CAUSA, por ID e campo (sem nomes, matrículas nem processos).
Uso: fila_divergencias.py <base.sqlite3> <saída.csv>  → imprime contagens por causa e grava a fila."""
import csv, json, sqlite3, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.operacao import concordancia as K

TEXTO = set(K.LEITORES_TEXTO)


def causa(sit, div, nomes, metodo, regiao_ok):
    if sit == "INCOMPLETA":
        return "CAMPO_AUSENTE"
    if sit == "ALERTA":
        return "ALERTA_DE_REGRA"
    if regiao_ok:
        return "REGIAO_IMAGEM_TEXTO_SEM_LINHA (solta pela regra; conferida na imagem)"
    regras = " ".join(x for v in div.values() for x in v if x not in nomes)
    if "nível/classe não lido" in regras:
        return "NIVEL_OU_CLASSE_NAO_LIDO"
    if "processo ausente" in regras:
        return "PROCESSO_NAO_PUBLICADO (nº do documento no lugar)"
    if "mesmo número de resenha em outra data" in regras:
        return "RESENHA_HOMONIMA_EM_OUTRA_DATA"
    if "nome contém lotação" in regras:
        return "NOME_COM_LOTACAO (coluna a mais)"
    if "pendência do classificador" in regras:
        return "PENDENCIA_DO_CLASSIFICADOR"
    falhos = {x for v in div.values() for x in v}
    if falhos <= {"ocr_psm4"}:
        return "SO_OCR_PSM4_DISCORDA (segmentação do 2º OCR)"
    if falhos <= {"ocr", "ocr_psm4"}:
        return "OS_DOIS_OCR_DISCORDAM"
    if falhos & TEXTO and not falhos & {"ocr", "ocr_psm4", "leitor_principal"}:
        return "TEXTO_PARCIAL (camada de texto viu parte da linha)"
    return "MISTA (texto e OCR discordam)"


def principal(base, saida):
    c = sqlite3.connect(base); c.row_factory = sqlite3.Row
    metodo = dict(c.execute("SELECT d.id, p.metodo FROM decisao d JOIN pagina p ON p.sha256=d.sha256 AND p.numero=d.pagina"))
    soltas = K.soltas_na_regiao_imagem(base)
    rows, cont = [], Counter()
    for r in c.execute("""SELECT k.decisao_id, k.situacao, k.leitores, k.divergencias, substr(a.data_publicacao,1,10) d,
                          a.numero, dd.pagina FROM consenso k JOIN decisao dd ON dd.id = k.decisao_id JOIN ato a ON a.id = dd.ato_id
                          WHERE k.situacao <> 'CONFIRMADA' ORDER BY d, dd.pagina"""):
        div, nomes = json.loads(r["divergencias"] or "{}"), json.loads(r["leitores"] or "[]")
        cz = causa(r["situacao"], div, nomes, metodo.get(r["decisao_id"]), r["decisao_id"] in soltas)
        cont[cz] += 1
        rows.append([r["decisao_id"], r["d"], r["numero"], r["pagina"], r["situacao"],
                     "CONFIRMADA_REGIAO_IMAGEM" if r["decisao_id"] in soltas else r["situacao"], cz,
                     ",".join(sorted(div)), ",".join(sorted({x for v in div.values() for x in v}))])
    Path(saida).parent.mkdir(parents=True, exist_ok=True)
    with open(saida, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["decisao_id", "data_publicacao", "resenha", "pagina", "situacao_antes", "situacao_depois", "causa",
                    "campos", "leitores_ou_regras_que_discordam"]); w.writerows(rows)
    print(json.dumps({"nao_confirmadas_antes": len(rows), "soltas_regiao_imagem": len(soltas), "por_causa": cont}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    principal(*sys.argv[1:3])
