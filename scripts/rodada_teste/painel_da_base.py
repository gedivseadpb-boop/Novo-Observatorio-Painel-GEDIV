"""Gera publico.json e painel.csv da base da rodada (mesma revisão que alimenta o Excel mestre).

21/12/2026 (bastão da Dot): a réplica PRIVADA de teste passa a receber também os eventos reais da base (republicação,
retificação, tornado sem efeito) em painel.meta.json, no formato da tela. O pacote público (publico.json) continua sem
eventos. Validação do evento: VALIDADO → confirmado; REJEITADO → rejeitado; os demais (SUGERIDO, PENDENTE_VINCULACAO)
→ em conferência. A data é a do evento (a da publicação que altera), não a do ato original. A descrição é montada só
com tipo, resenha, data e estado; o texto do carimbo não vai para a tela.

Uso: painel_da_base.py <dados> <saída>"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

TIPOS = {"REPUBLICACAO": "Republicação", "RETIFICACAO": "Retificação", "CORRECAO": "Correção",
         "SEM_EFEITO": "Tornado sem efeito", "TORNADO_SEM_EFEITO": "Tornado sem efeito"}
SUBTIPOS = {"POR_INCORRECAO": "por incorreção", "POR_OMISSAO": "por omissão"}


def _validacao(estado: str | None) -> str:
    return "conferido" if estado == "VALIDADO" else "rejeitado" if estado == "REJEITADO" else "pendente"


def _data_br(iso: str | None) -> str:
    return "/".join(reversed((iso or "")[:10].split("-")))


def eventos_da_base(banco: Path) -> list[dict]:
    con = sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        saida = []
        for e in con.execute(
                "SELECT e.id, e.tipo, e.subtipo, e.estado, e.pagina, substr(e.data_publicacao,1,10) AS data, "
                "e.modificador, e.ato_id, e.ato_sugerido_id, e.ato_original_id, p.url, "
                "s.numero AS sugerido_numero, substr(s.data_publicacao,1,10) AS sugerido_data "
                "FROM evento e LEFT JOIN publicacao p ON p.sha256 = e.sha256 "
                "LEFT JOIN ato s ON s.id = e.ato_sugerido_id WHERE e.gerencia = 'GEDIV' ORDER BY 6, e.pagina"):
            tipo = TIPOS.get(e["tipo"], e["tipo"] or "Republicação")
            partes = [f"{tipo} {SUBTIPOS.get(e['subtipo'], '')}".strip() + f" da {e['modificador'] or 'resenha'}"]
            if e["ato_sugerido_id"] and e["sugerido_numero"]:
                partes.append(f"vínculo sugerido com a Resenha {e['sugerido_numero']} de {_data_br(e['sugerido_data'])}")
            elif e["ato_original_id"]:
                partes.append("vínculo com o ato original registrado")
            else:
                partes.append("original não localizado")
            partes.append({"VALIDADO": "validado pela GEDIV", "REJEITADO": "rejeitado na conferência"}.get(
                e["estado"], "aguarda validação humana"))
            saida.append({"id": e["id"], "type": tipo, "rawType": e["tipo"], "state": e["estado"],
                          "validation": _validacao(e["estado"]), "date": e["data"],
                          "act": e["ato_original_id"] or "", "suggestedAct": e["ato_sugerido_id"] or "",
                          "modificador": e["modificador"] or "", "description": "; ".join(partes) + ".",
                          "url": (e["url"] or "").split("#")[0], "page": int(e["pagina"] or 0)})
        return saida
    finally:
        con.close()


def gerar(dados: Path, saida: Path) -> dict:
    from observatorio.operacao import publico
    from observatorio.operacao.mestre import painel_csv
    saida.mkdir(parents=True, exist_ok=True)
    publico.exportar(dados, None, None, saida / "publico.json")
    painel_csv(json.loads((saida / "publico.json").read_text()), saida / "painel.csv")
    meta_caminho = saida / "painel.meta.json"
    eventos = eventos_da_base(dados / "observatorio.sqlite3")
    if meta_caminho.exists():
        meta = json.loads(meta_caminho.read_text(encoding="utf-8"))
        meta["events"] = eventos
        meta_caminho.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {"painel_csv": str(saida / "painel.csv"), "eventos_na_replica": len(eventos),
            "por_validacao": {v: sum(1 for e in eventos if e["validation"] == v) for v in ("pendente", "conferido", "rejeitado")}}


if __name__ == "__main__":
    print(json.dumps(gerar(Path(sys.argv[1]), Path(sys.argv[2])), ensure_ascii=False))
