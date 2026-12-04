"""Modo "sem acervo" (decisão de 02/12/2026: "não é para armazenar os diários").

Depois que um PDF do DOE foi lido e classificado com sucesso, ele é apagado do computador. Continuam guardados no
banco o SHA-256, o tamanho, a verificação estrutural, o texto das páginas e as decisões extraídas — é o que garante
que a mesma edição não seja baixada nem contada duas vezes. O PDF oficial continua acessível pelo link do DOE.

Só é apagado o PDF que:
- está no acervo e confere com o SHA-256 registrado;
- teve a estrutura verificada (ESTRUTURA_VERIFICADA ou com alerta);
- foi lido por esta versão do leitor, sem erro, sem página pendente e sem inconsistência;
- já está classificado pela versão vigente das regras GEDIV.
Qualquer outro fica para a próxima execução (por exemplo, para a leitura ser refeita).

    python -m observatorio.operacao descartar-pdfs --dados C:\\GEDIV\\dados [--simular]
"""
from __future__ import annotations

from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..leitura.leitor import VERSAO as VERSAO_LEITOR
from ..nucleo import banco as B
from ..nucleo.acervo import Acervo
from .concordancia import VERSAO as VERSAO_CONSENSO

MOTIVO = "LIDO_E_CLASSIFICADO"


def candidatos(banco: B.Banco) -> list[str]:
    aceitas = tuple(sorted(B.INTEGRIDADES_ACEITAS))
    sem_classificacao = {r[0] for r in banco.arquivos_sem_classificacao("GEDIV", C.VERSAO_REGRAS)}
    linhas = banco.con.execute(
        "SELECT a.sha256 FROM arquivo a "
        "JOIN leitura l ON l.sha256 = a.sha256 "
        "JOIN verificacao_arquivo v ON v.sha256 = a.sha256 "
        "JOIN classificacao c ON c.sha256 = a.sha256 AND c.gerencia = 'GEDIV' "
        f"WHERE v.integridade IN ({','.join('?' * len(aceitas))}) "
        "AND l.situacao = 'LIDA' AND l.versao_leitor = ? AND l.erro IS NULL AND l.paginas_com_pendencia = 0 "
        "AND (l.inconsistencias IS NULL OR l.inconsistencias IN ('', '[]')) "
        "AND c.versao_regras = ? "
        "AND NOT EXISTS (SELECT 1 FROM descarte x WHERE x.sha256 = a.sha256) "
        # leitura múltipla (02/12/2026): só apaga o PDF quando TODAS as decisões dele tiveram consenso; o que ainda
        # aguarda reanálise ou é caso difícil precisa da página para ser relido
        "AND NOT EXISTS (SELECT 1 FROM decisao d JOIN ato t ON t.id = d.ato_id "
        "LEFT JOIN consenso k ON k.decisao_id = d.id AND k.versao = ? "
        "WHERE d.sha256 = a.sha256 AND d.vigente = 1 AND t.gerencia = 'GEDIV' AND (k.decisao_id IS NULL OR "
        "NOT (k.situacao = 'CONFIRMADA' OR k.ia_situacao = 'CONFIRMADA_REANALISE'))) "
        "ORDER BY a.sha256", (*aceitas, VERSAO_LEITOR, C.VERSAO_REGRAS, VERSAO_CONSENSO)).fetchall()
    return [r[0] for r in linhas if r[0] not in sem_classificacao]


def descartar(dados: str | Path, simular: bool = False) -> dict:
    pasta = Path(dados)
    banco, acervo = B.Banco(pasta / "observatorio.sqlite3"), Acervo(pasta / "acervo")
    resumo = {"apagados": 0, "ja_ausentes": 0, "recusados_sha_divergente": 0,
              "bytes_liberados": 0, "simulado": simular}
    try:
        aptos = candidatos(banco)
        for sha in aptos:
            caminho = acervo.caminho(sha)
            if not caminho.is_file():
                resumo["ja_ausentes"] += 1
                if not simular:
                    banco.registrar_descarte(sha, MOTIVO)
                continue
            if not acervo.conferir(sha):
                resumo["recusados_sha_divergente"] += 1      # não apaga: a reconciliação vai obter de novo
                continue
            tamanho = caminho.stat().st_size
            if not simular:
                banco.registrar_descarte(sha, MOTIVO)        # registra antes: uma queda no meio não gera re-download
                caminho.unlink()
            resumo["apagados"] += 1
            resumo["bytes_liberados"] += tamanho
        presentes = sum(1 for _ in acervo.raiz.rglob("*.pdf"))
        resumo["pdfs_que_continuam_no_pc"] = presentes - (resumo["apagados"] if simular else 0)
        resumo["total_descartados"] = len(banco.descartados())
    finally:
        banco.fechar()
    return resumo
