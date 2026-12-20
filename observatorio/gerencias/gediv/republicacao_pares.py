"""Republicação × original por PARES COMPLETOS processo+matrícula (bastão de 19/12/2026, caso 022 → 007).

Regras (D-19 e 881ddfd): só o original é decisão; a republicação é EVENTO. Este passo prova o alvo original e
impede que as linhas republicadas contem como decisões novas:

- candidato = ato ORIGINAL da GEDIV citado pelo número no carimbo/evento (sem ser o próprio número da republicação),
  publicado ANTES do evento, com o mesmo eixo, subcategoria e resultado;
- cada linha da republicação precisa achar, 1 para 1, uma linha do original com o MESMO PAR (processo, matrícula)
  normalizado. Processo de uma linha com matrícula de outra (troca entre linhas) NÃO casa. Par incompleto não casa;
- só com exatamente UM candidato que case todas as linhas: as decisões da republicação ficam vigente = 0 e
  representada_por = decisão do original; o evento recebe o ato sugerido e o fundamento com a contagem de pares.
  O estado do evento continua SUGERIDO: a validação do vínculo para os cartões segue sendo humana (regra do projeto);
- sem prova, nada muda além do registro do motivo no fundamento do evento (nada é completado por chute).
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path


def _n(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _num(v) -> str:
    m = re.match(r"\s*0*(\d+)\s*(?:/\s*(\d{4}))?", str(v or ""))
    return f"{int(m.group(1))}/{m.group(2) or ''}" if m else ""


def _pares(con, ato_id) -> list[tuple[str, str, str]]:
    return [(r[0], _n(r[1]), _n(r[2])) for r in con.execute(
        "SELECT id, processo, matricula FROM decisao WHERE ato_id = ? ORDER BY rowid", (ato_id,))]


def _casar(rep, orig) -> dict | None:
    """Casamento 1 para 1 por par completo. Devolve {id_rep: id_orig} ou None."""
    livres = list(orig)
    mapa = {}
    for rid, p, m in rep:
        if not p or not m:
            return None
        achado = next((o for o in livres if o[1] == p and o[2] == m), None)
        if achado is None:
            return None
        livres.remove(achado)
        mapa[rid] = achado[0]
    return mapa


def vincular(banco: Path) -> dict:
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res = {"eventos_examinados": 0, "vinculados_por_pares": 0, "decisoes_republicadas_nao_contadas": 0, "sem_prova": []}
    try:
        eventos = con.execute("SELECT * FROM evento WHERE tipo = 'REPUBLICACAO' AND ato_id IS NOT NULL "
                              "AND estado IN ('PENDENTE_VINCULACAO', 'SUGERIDO')").fetchall()
        for ev in eventos:
            res["eventos_examinados"] += 1
            rep_ato = con.execute("SELECT * FROM ato WHERE id = ?", (ev["ato_id"],)).fetchone()
            if rep_ato is None or rep_ato["natureza"] != "REPUBLICACAO":
                continue
            proprio = _num(rep_ato["numero"])
            citadas = {_num(x) for x in json.loads(ev["resenhas_citadas"] or "[]")} - {proprio, ""}
            rep = _pares(con, rep_ato["id"])
            candidatos = []
            for o in con.execute(
                    "SELECT * FROM ato WHERE gerencia = ? AND natureza = 'ORIGINAL' AND data_publicacao < ? "
                    "AND COALESCE(eixo,'') = COALESCE(?,'') AND COALESCE(subcategoria,'') = COALESCE(?,'') "
                    "AND COALESCE(resultado,'') = COALESCE(?,'')",
                    (rep_ato["gerencia"], rep_ato["data_publicacao"], rep_ato["eixo"], rep_ato["subcategoria"],
                     rep_ato["resultado"])):
                if _num(o["numero"]) not in citadas:
                    continue
                mapa = _casar(rep, _pares(con, o["id"]))
                if mapa:
                    candidatos.append((o, mapa))
            if len(candidatos) != 1 or not rep:
                motivo = ("nenhum original citado casa todos os pares processo+matrícula" if not candidatos
                          else f"{len(candidatos)} originais casam; vínculo ambíguo")
                res["sem_prova"].append({"evento": ev["id"], "motivo": motivo})
                continue
            orig, mapa = candidatos[0]
            with con:
                for rid, oid in mapa.items():
                    con.execute("UPDATE decisao SET vigente = 0, representada_por = ? WHERE id = ?", (oid, rid))
                fund = (f"{len(mapa)}/{len(rep)} pares processo+matrícula idênticos ao original {orig['numero']} de "
                        f"{str(orig['data_publicacao'])[:10]} (casamento 1 para 1; trocas entre linhas não casam); "
                        "republicação não cria decisão nova")
                con.execute("UPDATE evento SET ato_sugerido_id = ?, estado = 'SUGERIDO', fundamento = ? WHERE id = ?",
                            (orig["id"], fund, ev["id"]))
            res["vinculados_por_pares"] += 1
            res["decisoes_republicadas_nao_contadas"] += len(mapa)
    finally:
        con.close()
    return res


def principal(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Vincula republicações ao original por pares processo+matrícula")
    ap.add_argument("--dados", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(vincular(Path(a.dados) / "observatorio.sqlite3"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
