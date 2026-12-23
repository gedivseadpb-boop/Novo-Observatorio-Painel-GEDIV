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
    # Presença documental por par completo, sem validar vínculo ou atribuir efeito.
    def chave(r, data):
        return (r["tipo"], r["numero"], r["sufixo"], r["eixo"], data, r["processo"], r["matricula"])
    chaves = [chave(r, r["data_publicacao"]) for r in originais_finais]
    presentes = set(chaves)
    com_original = sum(1 for r in reps if r["processo"] and r["matricula"] and republicacao.data_original(r)
                       and chave(r, republicacao.data_original(r)) in presentes)
    return {
        "situacao": "GERADO",
        "atos_republicados": len(ids),
        "decisoes_em_republicacao": len(reps),
        "decisoes_originais_sem_consolidar": len(originais_brutas),
        "decisoes_contadas_apos_consolidar": len(originais_finais),
        "diferenca": len(originais_finais) - len(originais_brutas),
        "republicadas_com_original_no_acervo": com_original,
        "republicadas_sem_original_no_acervo": len(reps) - com_original,
        "decisoes_duplicadas_apos_consolidar": len(chaves) - len(set(chaves)),
    }
