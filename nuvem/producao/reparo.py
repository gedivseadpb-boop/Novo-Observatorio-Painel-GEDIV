"""Reparo da passagem para a nuvem (03/12/2026).

A base saiu do computador SEM a pasta dos PDFs (regra: "não é para armazenar os diários"). Na primeira leitura da
nuvem, a reconciliação da coleta viu as edições já lidas sem o PDF e as pôs de volta na fila para baixar de novo.
As que já foram lidas e classificadas por completo têm o registro de descarte (o PDF foi dispensado de propósito):
essas voltam a "baixada" e não são baixadas de novo. As demais continuam na fila, porque ainda precisam do PDF para
uma releitura. Idempotente: sem nada a reparar, não muda nada. Registra cada mudança na trilha de auditoria.
"""
from __future__ import annotations

from pathlib import Path

from observatorio.nucleo import banco as B

MOTIVO_FILA = "RECONCILIACAO: ARQUIVO_AUSENTE_NO_ACERVO%"


def restaurar_lidas(pasta: Path) -> dict:
    banco = B.Banco(Path(pasta) / "observatorio.sqlite3")
    try:
        con = banco.con
        ids = [r[0] for r in con.execute(
            "SELECT id FROM publicacao WHERE estado = ? AND ultimo_erro LIKE ? "
            "AND sha256 IN (SELECT sha256 FROM descarte)", (B.FALHA_DOWNLOAD, MOTIVO_FILA))]
        with con:
            for pid in ids:
                con.execute("UPDATE publicacao SET estado = ?, ultimo_erro = NULL, tentativas = 0, atualizada_em = ? "
                            "WHERE id = ?", (B.BAIXADA, B.agora(), pid))
                banco.auditar("robô (passagem para a nuvem)", "RESTAURAR_LIDA", "publicacao", str(pid),
                              {"estado": B.FALHA_DOWNLOAD}, {"estado": B.BAIXADA},
                              "edição já lida e classificada; PDF dispensado de propósito na passagem para a nuvem")
        na_fila = con.execute("SELECT COUNT(*) FROM publicacao WHERE estado = ? AND ultimo_erro LIKE ?",
                              (B.FALHA_DOWNLOAD, MOTIVO_FILA)).fetchone()[0]
    finally:
        banco.fechar()
    return {"restauradas": len(ids), "continuam_na_fila": int(na_fila)}
