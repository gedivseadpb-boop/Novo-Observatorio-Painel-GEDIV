"""Releitura na nuvem das edições antigas que ficaram sem PDF na passagem para a nuvem (03/12/2026).

Na passagem, os PDFs ficaram no computador ("não é para armazenar os diários"). As edições já lidas e com consenso
foram mantidas (reparo.py). As outras precisam do PDF para a leitura múltipla terminar: este módulo baixa um LOTE
delas pela porta de São Paulo, antes da rotina. A rotina lê, confere e apaga o PDF como sempre.

Depois da rotina, ``encerrar_lidas`` registra que a edição já foi lida na nuvem mesmo quando alguma decisão dela não
teve consenso (essas decisões continuam FORA do painel). Sem isso, como a nuvem não guarda PDF, a mesma edição seria
baixada de novo a cada leitura, para sempre.

Só contagens saem daqui; nenhum nome, processo ou endereço.
"""
from __future__ import annotations

import os
from pathlib import Path

from observatorio.coleta import coletor
from observatorio.coleta.fontes import FONTES
from observatorio.nucleo import banco as B
from observatorio.nucleo.acervo import Acervo
from observatorio.operacao.concordancia import VERSAO as VERSAO_CONSENSO

MOTIVO_FILA = "RECONCILIACAO: ARQUIVO_AUSENTE_NO_ACERVO%"
MOTIVO_ENCERRADA = "LIDO_NA_NUVEM_SEM_GUARDAR_PDF"
LOTE_PADRAO = 24        # 26/12: perto de 1 minuto por Diário com todas as conferências; cabe na hora que a entrada no Drive vale


def _lote() -> int:
    try:
        return max(0, int(os.environ.get("GEDIV_RELEITURA_LOTE") or LOTE_PADRAO))
    except ValueError:
        return LOTE_PADRAO


def na_fila(banco: B.Banco, limite: int) -> list:
    """Edições que voltaram à fila só porque o PDF não veio na passagem; as que esperam há mais tempo primeiro."""
    return banco.con.execute(
        "SELECT * FROM publicacao WHERE estado = ? AND ultimo_erro LIKE ? ORDER BY atualizada_em, data_publicacao, id "
        "LIMIT ?", (B.FALHA_DOWNLOAD, MOTIVO_FILA, limite)).fetchall()


def baixar_lote(pasta: Path, limite: int | None = None, fonte=None, politica=None, transporte=None) -> dict:
    """Baixa até ``limite`` edições da fila. Leituras que ficaram "sem PDF" voltam a ser conferidas pela rotina."""
    limite = _lote() if limite is None else limite
    banco, acervo = B.Banco(pasta / "observatorio.sqlite3"), Acervo(pasta / "acervo")
    resumo = {"na_fila": 0, "tentadas": 0, "baixadas": 0, "falharam": 0}
    try:
        resumo["na_fila"] = int(banco.con.execute(
            "SELECT COUNT(*) FROM publicacao WHERE estado = ? AND ultimo_erro LIKE ?",
            (B.FALHA_DOWNLOAD, MOTIVO_FILA)).fetchone()[0])
        linhas = na_fila(banco, limite) if limite else []
        if not linhas:
            return resumo
        fonte = fonte or FONTES["auniao"]()
        guarda = coletor.Guarda(banco, fonte.sigla)
        p = coletor.politica_da(fonte, politica)
        if politica is None:
            primeira = linhas[0]["data_publicacao"] or "2026-01-01"
            guarda.robots(fonte.url_mes(int(primeira[:4]), int(primeira[5:7])), p)
            if guarda.suspensa:
                resumo["fonte_suspensa"] = True
                return resumo
            p = guarda.politica_protegida(p)
        baixadas = []
        for linha in linhas:
            if guarda.suspensa:
                resumo["fonte_suspensa"] = True
                break
            resumo["tentadas"] += 1
            d = coletor.baixar_publicacao(fonte, banco, acervo, p, linha, transporte, guarda)
            if d.resultado in ("NOVO", "IGUAL", "ALTERADO", "DUPLICADO"):
                resumo["baixadas"] += 1
                baixadas.append(d.sha256)
            else:
                resumo["falharam"] += 1
        if baixadas and banco.con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            with banco.con:              # a conferência feita sem o PDF não valeu: refaz com o PDF presente
                banco.con.executemany("DELETE FROM consenso WHERE sha256 = ? AND situacao = 'SEM_PDF'",
                                      [(s,) for s in baixadas])
    finally:
        banco.fechar()
    return resumo


def encerrar_lidas(pasta: Path) -> int:
    """PDFs que ainda estão na pasta temporária no fim da leitura: se a edição já foi lida e todas as decisões GEDIV
    dela foram conferidas com o PDF presente (com ou sem consenso), registra que foi lida na nuvem. A pasta temporária
    some no fim da execução; assim a edição não volta à fila. Leitura com erro fica para a próxima vez."""
    acervo = Acervo(pasta / "acervo")
    banco = B.Banco(pasta / "observatorio.sqlite3")
    feitas = 0
    try:
        tem_consenso = bool(banco.con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone())
        descartados = banco.descartados()
        for (sha,) in banco.con.execute("SELECT sha256 FROM arquivo ORDER BY sha256").fetchall():
            if sha in descartados or not acervo.caminho(sha).is_file():
                continue
            lida = banco.con.execute("SELECT 1 FROM leitura WHERE sha256 = ? AND situacao IN ('LIDA', 'LIDA_COM_PENDENCIAS')",
                                     (sha,)).fetchone()
            classificada = banco.con.execute("SELECT 1 FROM classificacao WHERE sha256 = ? AND gerencia = 'GEDIV'",
                                             (sha,)).fetchone()
            if not lida or not classificada:
                continue
            if tem_consenso:
                falta = banco.con.execute(
                    "SELECT 1 FROM decisao d JOIN ato t ON t.id = d.ato_id LEFT JOIN consenso k ON k.decisao_id = d.id "
                    "WHERE d.sha256 = ? AND d.vigente = 1 AND t.gerencia = 'GEDIV' "
                    "AND (k.decisao_id IS NULL OR k.situacao = 'SEM_PDF' OR k.versao <> ?) LIMIT 1",
                    (sha, VERSAO_CONSENSO)).fetchone()
                if falta:
                    continue
            banco.registrar_descarte(sha, MOTIVO_ENCERRADA)
            feitas += 1
    finally:
        banco.fechar()
    return feitas
