"""Resumo do teste de leitura na nuvem: só contagens, nunca nomes, matrículas ou processos.

    python nuvem/teste/resumo_leitura.py <pasta de dados> <código da coleta> <código da leitura> <código do descarte>
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path


def contar(con, sql: str, *args) -> int:
    return int(con.execute(sql, args).fetchone()[0] or 0)


def principal() -> int:
    pasta = Path(sys.argv[1])
    codigos = dict(zip(("coleta", "leitura", "descarte"), sys.argv[2:5]))
    con = sqlite3.connect(f"file:{(pasta / 'observatorio.sqlite3').as_posix()}?mode=ro", uri=True)
    r = {
        "codigo_coleta": codigos["coleta"],
        "codigo_leitura": codigos["leitura"],
        "codigo_descarte": codigos["descarte"],
        "edicoes_baixadas": contar(con, "SELECT COUNT(*) FROM publicacao WHERE estado = 'BAIXADA'"),
        "arquivos_lidos": contar(con, "SELECT COUNT(*) FROM leitura WHERE erro IS NULL"),
        "erros_de_leitura": contar(con, "SELECT COUNT(*) FROM leitura WHERE erro IS NOT NULL"),
        "paginas": contar(con, "SELECT COUNT(*) FROM pagina"),
        "atos_gediv": contar(con, "SELECT COUNT(*) FROM ato WHERE gerencia = 'GEDIV'"),
        "decisoes_vigentes": contar(con, "SELECT COUNT(*) FROM decisao WHERE vigente = 1"),
        "pdfs_na_pasta_temporaria": sum(1 for p in (pasta / "acervo").rglob("*") if p.is_file()) if (pasta / "acervo").exists() else 0,
    }
    ok = (r["codigo_coleta"] in ("0", "3") and r["edicoes_baixadas"] > 0 and r["arquivos_lidos"] > 0
          and r["erros_de_leitura"] == 0 and r["pdfs_na_pasta_temporaria"] == 0)
    r["ok"] = ok
    print("RESUMO_LEITURA " + json.dumps(r, ensure_ascii=True), flush=True)
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write("## Leitura na nuvem\n\n| Item | Valor |\n|---|---|\n")
            for k, v in r.items():
                f.write(f"| {k} | {v} |\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(principal())
