"""Prova pela foto, linha por linha (22/12/2026).

Uma decisão retida porque os leitores não concordam, ou porque a página é só imagem, pode ser liberada quando alguém olha
a página do Diário e transcreve o que está impresso. A transcrição fica em <dados>/revisao/prova-foto.json e vale SÓ para
aquela linha e aqueles valores:

- o PDF é identificado pelo SHA-256 (outro PDF, a prova não vale);
- edição, página, resenha, resultado, modalidade, processo, matrícula, nome, cargo e nível/classe (ou dias e períodos)
  têm de ser IGUAIS ao que está gravado na base. Um campo diferente não libera: a linha fica barrada e vai para `divergentes`;
- linha sem processo na base (a tabela imprime "Nº do Documento", ou o número saiu impresso sem a barra): a prova leva
  `documento`, com o que está impresso, e vale para a linha com processo vazio;
- salto de nível continua retido pelas listas oficiais: só sai com `autoriza_salto`, que é decisão da
  responsável, junto de `autorizado_por` (quem e em que registro) e `autorizado_em` (data). Sem os três, continua retido.

A prova não altera nenhum valor da base e não vale para outras linhas da mesma página.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from contextlib import closing
from pathlib import Path

ARQUIVO = "prova-foto.json"
CAMPOS = ("resenha", "resultado", "modalidade", "servidor", "cargo", "anterior", "posterior", "dias", "periodo_inicial",
          "periodo_final", "parecer")
OBRIGATORIOS = ("sha256", "pagina", "resenha", "resultado", "matricula", "servidor", "autor", "quando")


def _n(v) -> str:
    t = unicodedata.normalize("NFKD", str(v if v is not None else "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", t).strip()


def _num(v) -> str:
    m = re.match(r"\s*0*(\d+)\s*/\s*(\d{4})", str(v or ""))
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _mat(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def _da_base(d: dict) -> dict:
    x = json.loads(d["detalhe"] or "{}")
    return {"resenha": _num(d["numero"]), "resultado": _n(d["resultado"]), "modalidade": _n(d["modalidade"]),
            "servidor": _n(d["servidor"]), "cargo": _n(d["cargo"]),
            "anterior": _n(x.get("nivel_anterior") or x.get("classe_anterior")),
            "posterior": _n(x.get("nivel_atual") or x.get("classe_posterior")),
            "dias": _n(x.get("dias")), "periodo_inicial": _n(x.get("periodo_inicial")),
            "periodo_final": _n(x.get("periodo_final")), "parecer": _n(x.get("ato_abono") or x.get("parecer"))}


def _da_prova(p: dict) -> dict:
    return {c: _num(p.get(c)) if c == "resenha" else _n(p.get(c)) for c in CAMPOS}


def carregar(pasta: str | Path) -> list[dict]:
    arq = Path(pasta) / "revisao" / ARQUIVO
    if not arq.is_file():
        return []
    provas = json.loads(arq.read_text(encoding="utf-8"))
    if not isinstance(provas, list) or any(not isinstance(p, dict) or any(not p.get(c) for c in OBRIGATORIOS) or not (p.get("processo") or p.get("documento"))
                                         for p in provas):
        raise ValueError(f"{arq.name}: prova incompleta; nenhuma foi usada")
    return provas


def avaliar(con, pasta: str | Path) -> dict:
    """{"provadas": ids, "saltos": ids com salto autorizado, "divergentes": {id: [campos]}, "sem_linha": [índices]}"""
    provas = carregar(pasta)
    saida = {"provadas": set(), "saltos": set(), "divergentes": {}, "sem_linha": []}
    if not provas:
        return saida
    cols = ("id", "sha256", "pagina", "processo", "matricula", "servidor", "cargo", "detalhe", "resultado", "numero", "modalidade")
    base: dict = {}
    for r in con.execute("SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, d.cargo, d.detalhe, d.resultado, "
                         "a.numero, a.modalidade FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1"):
        d = dict(zip(cols, r))
        base.setdefault((d["sha256"], int(d["pagina"]), _n(d["processo"]), _mat(d["matricula"])), []).append(d)
    vistas = set()
    for i, p in enumerate(provas):
        chave = (p["sha256"], int(p["pagina"]), _n(p.get("processo")), _mat(p["matricula"]))
        if chave in vistas:
            raise ValueError(f"{ARQUIVO}: duas provas para a mesma linha; nenhuma foi usada")
        vistas.add(chave)
        achadas = base.get(chave, [])
        if len(achadas) != 1:                      # nenhuma ou mais de uma linha: não dá para saber de qual se fala
            saida["sem_linha"].append(i)
            continue
        d, lido, visto = achadas[0], _da_base(achadas[0]), _da_prova(p)
        difere = [c for c in CAMPOS if lido[c] != visto[c]]
        if difere:
            saida["divergentes"][d["id"]] = difere
            continue
        saida["provadas"].add(d["id"])
        if p.get("autoriza_salto") is True and p.get("autorizado_por") and p.get("autorizado_em"):   # decisão da responsável, com registro
            saida["saltos"].add(d["id"])
    return saida


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Confere as provas pela foto contra a base (só contagens, sem nomes).")
    ap.add_argument("--dados", required=True)
    a = ap.parse_args(argv)
    with closing(sqlite3.connect(f"file:{(Path(a.dados) / 'observatorio.sqlite3').as_posix()}?mode=ro", uri=True)) as con:
        r = avaliar(con, a.dados)
    por_campo: dict = {}
    for campos in r["divergentes"].values():
        for c in campos:
            por_campo[c] = por_campo.get(c, 0) + 1
    print(json.dumps({"provadas": len(r["provadas"]), "saltos_autorizados": len(r["saltos"]),
                      "divergentes": len(r["divergentes"]), "campos_divergentes": por_campo,
                      "sem_linha": len(r["sem_linha"])}, ensure_ascii=False, indent=2))
    return 3 if r["divergentes"] or r["sem_linha"] else 0


if __name__ == "__main__":
    sys.exit(principal())
