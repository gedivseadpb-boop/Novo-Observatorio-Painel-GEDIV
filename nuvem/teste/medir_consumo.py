"""Medição do consumo (pedido dela, 04/12/2026: avaliar riscos e limites gratuitos antes de executar).

Só LÊ a base real (nunca regrava). Imprime só números: quantos PDFs passaram pela porta e quantos MB, por mês e
por dia, e o tamanho médio de uma edição. Nenhum nome, processo ou matrícula.
"""
from __future__ import annotations

import sqlite3
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import estado  # noqa: E402


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        dados = Path(tmp) / "dados"
        estado.baixar(dados)
        con = sqlite3.connect(dados / estado.BANCO)
        q = lambda s, *a: con.execute(s, a).fetchall()  # noqa: E731
        print("BASE_MB", round(sum(p.stat().st_size for p in dados.rglob("*") if p.is_file()) / 1e6, 1))
        print("EDICOES_NA_BASE", q("SELECT COUNT(*), ROUND(AVG(tamanho)/1e6,2), ROUND(MAX(tamanho)/1e6,2) FROM arquivo")[0])
        for linha in q("SELECT substr(iniciado_em,1,7) m, transporte, COUNT(*), ROUND(SUM(COALESCE(bytes,0))/1e6,1) "
                       "FROM download GROUP BY m, transporte ORDER BY m DESC LIMIT 12"):
            print("DOWNLOAD_POR_MES", linha)
        for linha in q("SELECT substr(iniciado_em,1,10) d, COUNT(*), ROUND(SUM(COALESCE(bytes,0))/1e6,1) FROM download "
                       "WHERE iniciado_em >= '2026-12-01' GROUP BY d ORDER BY d"):
            print("DOWNLOAD_DEZEMBRO_POR_DIA", linha)
        for linha in q("SELECT substr(registrado_em,1,10) d, COUNT(*), ROUND(SUM(COALESCE(tamanho,0))/1e6,1) FROM lote_item "
                       "WHERE registrado_em >= '2026-12-01' GROUP BY d ORDER BY d"):
            print("LOTE_DEZEMBRO_POR_DIA", linha)
        for linha in q("SELECT substr(data_publicacao,1,7) m, COUNT(DISTINCT data_publicacao) FROM ato "
                       "WHERE data_publicacao >= '2026-09' GROUP BY m ORDER BY m"):
            print("EDICOES_COM_ATO_POR_MES", linha)


if __name__ == "__main__":
    main()
