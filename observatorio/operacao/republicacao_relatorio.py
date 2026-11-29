"""Relatório de republicações (D-19), SÓ com contagens (nenhum nome, matrícula ou processo).

    python -m observatorio.operacao relatorio-republicacao --dados C:\\GEDIV\\dados

Compara as decisões originais "brutas" com as contadas depois da consolidação (uma decisão republicada conta uma vez, com
a data do original). Rode depois de `executar` (reclassificação) e compare com os 3.702 que o painel mostrava antes.
"""
from __future__ import annotations

from pathlib import Path

from ..painel import republicacao
from . import csv_diario as X


def gerar(dados) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO"}
    brutas = X._linhas_brutas(banco)
    finais = republicacao.consolidar(brutas, republicacao.CAMPOS_PLANILHA)
    originais_brutas = [r for r in brutas if r["natureza"] == "ORIGINAL"]
    originais_finais = [r for r in finais if r["natureza"] == "ORIGINAL"]
    reps = [r for r in brutas if r["natureza"] == "REPUBLICACAO" and republicacao._eh_republicacao_de_correcao(r)]
    ids = {(r["tipo"], r["numero"], r["sufixo"]) for r in reps}
    chaves = [(r["tipo"], r["numero"], r["sufixo"], r["processo"] or r["matricula"]) for r in originais_finais]
    return {
        "situacao": "GERADO",
        "atos_republicados": len(ids),
        "decisoes_em_republicacao": len(reps),
        "decisoes_originais_sem_consolidar": len(originais_brutas),
        "decisoes_contadas_apos_consolidar": len(originais_finais),
        "diferenca": len(originais_finais) - len(originais_brutas),
        "republicadas_com_original_no_acervo": sum(1 for r in originais_finais if r.get("republicada") and r.get("original_no_acervo")),
        "republicadas_sem_original_no_acervo": sum(1 for r in originais_finais if r.get("republicada") and not r.get("original_no_acervo")),
        "decisoes_duplicadas_apos_consolidar": len(chaves) - len(set(chaves)),
    }
