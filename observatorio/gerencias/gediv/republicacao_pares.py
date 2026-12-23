"""Republicação × original por PARES COMPLETOS processo+matrícula (bastão de 19/12/2026, caso 022 → 007).

Regras (D-19 e 881ddfd): só o original é decisão; a republicação é EVENTO. Este passo prova o alvo original e
impede que as linhas republicadas contem como decisões novas:

- candidato = ato ORIGINAL da GEDIV citado pelo número no carimbo/evento (sem ser o próprio número da republicação),
  publicado ANTES do evento, com o mesmo eixo, subcategoria e resultado;
- cada linha da republicação precisa achar, 1 para 1, uma linha do original com o MESMO PAR (processo, matrícula)
  normalizado. Processo de uma linha com matrícula de outra (troca entre linhas) NÃO casa. Par incompleto não casa;
- carimbo SEM número e SEM data da original (regra da responsável, 22/12/2026: "tente atribuir as datas da resenha que
  ele está republicando"): procura em TODOS os atos originais anteriores, com as mesmas exigências. Achando um só, a
  republicação herda dele o número e a data, e o fundamento diz que foram atribuídos, não impressos;
- só com exatamente UM candidato que case todas as linhas: as decisões da republicação ficam vigente = 0 e
  representada_por = decisão do original; o evento recebe o ato sugerido e o fundamento com a contagem de pares.
  O estado do evento continua SUGERIDO: a validação do vínculo para os cartões segue sendo humana (regra do projeto);
- a republicação corrige alguma coisa: se nível, classe, dias, datas, parecer ou nome forem diferentes, a original fica
  marcada (`republicacao_diverge`) e fora do painel até a responsável dizer qual vale;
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


_CONTEUDO = ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior", "dias", "periodo_inicial", "periodo_final", "parecer", "ato_abono")


def _diferencas(con, rid, oid) -> list[str]:
    """Campos que a republicação traz diferentes da original (ela corrige uma incorreção). Campo vazio de um lado não conta."""
    linhas = {r["id"]: r for r in con.execute("SELECT id, servidor, detalhe FROM decisao WHERE id IN (?, ?)", (rid, oid))}
    a, b = (json.loads(linhas[i]["detalhe"] or "{}") for i in (rid, oid))
    difere = [c for c in _CONTEUDO if a.get(c) and b.get(c) and _n(a[c]) != _n(b[c])]
    # CC-15: o Parecer do Abono se chama `parecer` quando a grade do PDF provou e `ato_abono` quando não; é o mesmo dado impresso
    pa, pb = (x.get("parecer") or x.get("ato_abono") for x in (a, b))
    if pa and pb and _n(pa) != _n(pb) and not {"parecer", "ato_abono"} & set(difere):
        difere.append("parecer")
    if linhas[rid]["servidor"] and linhas[oid]["servidor"] and _n(linhas[rid]["servidor"]) != _n(linhas[oid]["servidor"]):
        difere.append("servidor")
    return difere


def _marcar(con, oid, valor) -> None:
    det = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (oid,)).fetchone()[0] or "{}")
    if det.get("republicacao_diverge") == valor:
        return
    det.pop("republicacao_diverge", None)
    if valor:
        det["republicacao_diverge"] = valor
    con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(det, ensure_ascii=False), oid))


def vincular(banco: Path) -> dict:
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res = {"eventos_examinados": 0, "vinculados_por_pares": 0, "decisoes_republicadas_nao_contadas": 0,
           "datas_atribuidas": 0, "conteudo_diferente": 0, "sem_prova": []}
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
            impressa = json.loads(ev["publicacoes_citadas"] or "[]") if "publicacoes_citadas" in ev.keys() else []
            sem_referencia = not citadas and not impressa
            rep = _pares(con, rep_ato["id"])
            candidatos = []
            for o in con.execute(
                    "SELECT * FROM ato WHERE gerencia = ? AND natureza = 'ORIGINAL' AND data_publicacao < ? "
                    "AND COALESCE(eixo,'') = COALESCE(?,'') AND COALESCE(subcategoria,'') = COALESCE(?,'') "
                    "AND COALESCE(resultado,'') = COALESCE(?,'')",
                    (rep_ato["gerencia"], rep_ato["data_publicacao"], rep_ato["eixo"], rep_ato["subcategoria"],
                     rep_ato["resultado"])):
                if not sem_referencia and _num(o["numero"]) not in citadas:
                    continue
                mapa = _casar(rep, _pares(con, o["id"]))
                if mapa:
                    candidatos.append((o, mapa))
            if len(candidatos) != 1 or not rep:
                motivo = (("carimbo sem número e sem data; nenhuma publicação anterior da base tem os mesmos pares "
                           "processo+matrícula" if sem_referencia else
                           "nenhum original citado casa todos os pares processo+matrícula") if not candidatos
                          else f"{len(candidatos)} originais casam; vínculo ambíguo")
                res["sem_prova"].append({"evento": ev["id"], "motivo": motivo})
                with con:      # 20/12/2026: a recusa fica registrada no evento (antes só ia para o resumo)
                    # o vínculo que valia e deixou de valer é desfeito: a linha volta a contar (e a marca sai da original)
                    for r in con.execute("SELECT id, representada_por FROM decisao WHERE ato_id = ? AND representada_por IS NOT NULL", (rep_ato["id"],)).fetchall():
                        if con.execute("SELECT 1 FROM decisao WHERE id = ?", (r["representada_por"],)).fetchone():
                            _marcar(con, r["representada_por"], None)
                        con.execute("UPDATE decisao SET vigente = 1, representada_por = NULL WHERE id = ?", (r["id"],))
                    con.execute("UPDATE evento SET ato_sugerido_id = NULL, fundamento = ? WHERE id = ?",
                                (f"RECUSADO pelo pareamento: {motivo}", ev["id"]))
                continue
            orig, mapa = candidatos[0]
            mudou = 0
            with con:
                for rid, oid in mapa.items():
                    con.execute("UPDATE decisao SET vigente = 0, representada_por = ? WHERE id = ?", (oid, rid))
                    difere = _diferencas(con, rid, oid)
                    _marcar(con, oid, difere)
                    mudou += bool(difere)
                fund = (f"{len(mapa)}/{len(rep)} pares processo+matrícula idênticos ao original {orig['numero']} de "
                        f"{str(orig['data_publicacao'])[:10]} (casamento 1 para 1; trocas entre linhas não casam); "
                        "republicação não cria decisão nova")
                if mudou:
                    fund += f"; ATENÇÃO: {mudou} linha(s) com conteúdo diferente da original, retidas até a responsável dizer qual vale"
                if sem_referencia:
                    fund += ("; número e data da original ATRIBUÍDOS por este casamento, porque o carimbo saiu sem eles")
                con.execute("UPDATE evento SET ato_sugerido_id = ?, estado = 'SUGERIDO', fundamento = ? WHERE id = ?",
                            (orig["id"], fund, ev["id"]))
            res["vinculados_por_pares"] += 1
            res["conteudo_diferente"] += mudou
            res["datas_atribuidas"] += int(sem_referencia)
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
