"""Exportação CSV diária a partir do banco canônico (decisão da responsável em 26/11/2026, D-12).

    python -m observatorio.operacao exportar-csv --dados C:\\GEDIV\\dados

Gera, em <dados>/exportacao/ (pasta PRIVADA, fora do Git):
  - observatorio-completo.csv: todas as decisões vigentes da GEDIV, com nome e matrícula completos.
    Uso INTERNO da gerência. Nunca vai para o Git nem para o site.
  - observatorio-publico.csv: SÓ decisões CONFERIDAS por revisão humana, publicação original, com o nome
    reduzido às iniciais e a matrícula mascarada (só os 3 primeiros dígitos, opção B da responsável).
    Fica pronto no computador; ir para o site exige a autorização dela (promoção auditada, D-08).

O CSV é um produto DERIVADO do banco: o SQLite continua sendo a base verdadeira. Layout inspirado na
planilha-modelo "Base de Dados - Observatório DOE (SEAD · GEDIV)", aba Publicacoes_DOE, com colunas
de rastreabilidade acrescentadas (ID da decisão, página, SHA-256 da edição e versão das regras).
Separador ";", UTF-8 com BOM (abre direto no Excel) e proteção contra injeção de fórmulas.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..painel import republicacao
from ..painel.exportacao import csv as _csv

COLUNAS = ["ID_Decisao", "ID_Resenha", "Data_Publicacao", "Edicao_DOE", "Pagina_PDF", "Link_PDF_Oficial", "Eixo",
           "Modalidade_Progressao", "Grupo_Ocupacional", "Servico_Tempo_Servico", "Numero_Processo", "Servidor",
           "Servidor_Iniciais", "Matricula", "Resultado", "Natureza", "Status_Validacao_GEDIV", "Observacoes",
           "SHA256_Edicao", "Versao_Regras", "Motivo_Alerta", "Confianca"]
# A versão pública não tem o nome completo nem os alertas internos.
COLUNAS_PUBLICAS = [c for c in COLUNAS if c not in ("Servidor", "Motivo_Alerta", "Confianca")]

STATUS = {"CONFERIDO": "Validado", "PENDENTE": "Em validação", "REJEITADO": "Excluído do catálogo"}
_PARTICULAS = {"DA", "DE", "DO", "DAS", "DOS", "E", "D"}


def iniciais(nome: str | None) -> str:
    """'MARIA DA SILVA SOUZA' -> 'M.S.S.' (sem partículas)."""
    partes = [p for p in re.split(r"[\s.]+", (nome or "").upper()) if p and p not in _PARTICULAS]
    return "".join(p[0] + "." for p in partes if p[0].isalpha())


def mascarar_matricula(matricula: str | None, visiveis: int = 3) -> str:
    """Mantém só os primeiros dígitos (opção B): '123.456-7' -> '123.***-*'; '1234567' -> '123****'."""
    if not matricula:
        return ""
    saida, vistos = [], 0
    for ch in str(matricula):
        if ch.isdigit():
            saida.append(ch if vistos < visiveis else "*")
            vistos += 1
        elif ch.isalpha():
            saida.append("*")
        else:
            saida.append(ch)
    return "".join(saida)


# Palavras de cargo que não aparecem em nome de pessoa: se estão no campo do nome, a leitura juntou nome e cargo
# (amostra de conferência de 01/12/2026: "ECONOMISTA" colado ao nome, cargo vazio).
_CARGO_NO_NOME = re.compile(r"\b(?:PROFESSOR[A]?|ECONOMISTA|ENGENHEIR[OA]|MEDIC[OA]|ENFERMEIR[OA]|POLICIAL|TECNIC[OA]|ASSISTENTE|"
                            r"AUDITOR[A]?|ANALISTA|AUXILIAR|ADVOGAD[OA]|PSICOLOG[OA]|FARMACEUTIC[OA]|ODONTOLOG[OA]|"
                            r"NUTRICIONISTA|FISIOTERAPEUTA|ASSESSOR[A]?|ADMINISTRATIV[OA]|ASSISTENTE)\b")


def _sem_acento(texto: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()


_PROCESSO_OK = re.compile(r"^[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d{3,9}$|^\d{2,3}\.\d{3}-\d$")
_MATRICULA_OK = re.compile(r"^\d{2,3}\.?\d{3}-?[\dX]$|^\d{5,8}$")


_CLASSES = "ABCDEF"
_ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")


def _alertas_de_nivel(r: dict) -> list[str]:
    """Progressão deferida precisa de nível/classe lido e coerente (classe só sobe; A–F ou I–X)."""
    if r["eixo"] != C.PROGRESSAO or r["resultado"] != "DEFERIDO":
        return []
    try:
        d = json.loads(r.get("detalhe") or "{}")
    except ValueError:
        d = {}
    de, para = d.get("classe_anterior") or d.get("nivel_anterior"), d.get("classe_posterior") or d.get("nivel_atual")
    if not para:
        return ["nível/classe não lido"]
    if de and not d.get("classe_anterior_nao_lida"):
        escala = _CLASSES if str(para) in _CLASSES else _ROMANOS
        if str(de) not in escala or str(para) not in escala or escala.index(str(de)) >= escala.index(str(para)):
            return ["nível/classe incoerente"]
    return []


# Alertas só informativos: não tiram a confiança de uma linha.
_INFORMATIVOS = ("página lida por OCR", "pendência do classificador")
_PENDENCIA_INFORMATIVA = ("DEREH", "OCR", "conferir página e colunas", "republic", "pode haver atos não extraídos")


def confianca(r: dict, duplicadas: set[str]) -> str:
    """ALTA: nenhuma regra de consistência disparou (e as pendências do classificador são só informativas).
    BAIXA: algo precisa de olho humano. Não é garantia de acerto: o acerto por nível é medido contra a conferência."""
    motivos = [m for m in alertas(r, duplicadas) if m not in _INFORMATIVOS]
    pend = [p for p in json.loads(r["pendencias"] or "[]") if not any(k.lower() in p.lower() for k in _PENDENCIA_INFORMATIVA)]
    return "BAIXA" if motivos or pend else "ALTA"


def alertas(r: dict, duplicadas: set[str]) -> list[str]:
    """Camada 1 (regras de consistência, sem aprendizado de máquina): motivos objetivos para conferir uma linha.
    Linha sem alerta não está automaticamente certa; só não disparou nenhuma regra."""
    m = []
    proc = (r["processo"] or "").replace(" ", "").upper()
    if not proc:
        m.append("processo ausente")
    elif not _PROCESSO_OK.match(proc):
        m.append("processo fora do padrão")
    mat = (r["matricula"] or "").replace(" ", "").upper()
    if not mat:
        m.append("matrícula ausente")
    elif not _MATRICULA_OK.match(mat):
        m.append("matrícula fora do padrão")
    if not (r["servidor"] or "").strip():
        m.append("nome ausente")
    elif any(ch.isdigit() for ch in r["servidor"]):
        m.append("nome com dígitos (possível erro de OCR)")
    elif _CARGO_NO_NOME.search(_sem_acento(r["servidor"])):
        m.append("nome contém cargo (possível junção de colunas)")
    if r["eixo"] == C.PROGRESSAO and not (r.get("cargo") or "").strip():
        m.append("cargo ausente")
    if r["resultado"] not in ("DEFERIDO", "INDEFERIDO"):
        m.append("resultado não informado")
    if r["eixo"] == C.PROGRESSAO and not r["modalidade"]:
        m.append("modalidade pendente")
    if r["eixo"] == C.PROGRESSAO and not r["grupo"]:
        m.append("grupo pendente")
    if r["eixo"] == C.TEMPO and not r["subcategoria"]:
        m.append("serviço de tempo pendente")
    if r["metodo"] and "OCR" in r["metodo"]:
        m.append("página lida por OCR")
    if r["id"] in duplicadas:
        m.append("possível duplicidade")
    if r["conflito"]:
        m.append("conflito aberto")
    if json.loads(r["pendencias"] or "[]"):
        m.append("pendência do classificador")
    m += _alertas_de_nivel(r)
    return m


def _linhas(banco: Path) -> list[dict]:
    return republicacao.consolidar(_linhas_brutas(banco), republicacao.CAMPOS_PLANILHA)


def _linhas_brutas(banco: Path) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(
            "SELECT d.id, d.pagina, d.processo, d.servidor, d.matricula, d.resultado, d.validacao, d.sha256, d.trecho, d.cargo, d.detalhe, "
            "a.numero, a.sufixo, a.tipo, a.data_publicacao, a.eixo, a.modalidade, a.condicao, a.grupo, a.subcategoria, "
            "a.natureza, a.pendencias, l.numero_edicao, c.versao_regras, "
            "(SELECT MIN(p.url) FROM publicacao p WHERE p.sha256 = d.sha256) AS url, "
            "(SELECT g.metodo FROM pagina g WHERE g.sha256 = d.sha256 AND g.numero = d.pagina) AS metodo, "
            "EXISTS (SELECT 1 FROM conflito x WHERE x.estado = 'ABERTO' AND ((x.alvo_tipo = 'decisao' AND x.alvo_id = d.id) "
            "OR (x.alvo_tipo = 'ato' AND x.alvo_id = a.id))) AS conflito "
            "FROM decisao d JOIN ato a ON a.id = d.ato_id JOIN leitura l ON l.sha256 = d.sha256 "
            "LEFT JOIN classificacao c ON c.sha256 = d.sha256 AND c.gerencia = a.gerencia "
            "WHERE a.gerencia = 'GEDIV' AND d.vigente = 1 "
            "ORDER BY a.data_publicacao, a.numero, d.pagina, d.rowid")]


def _duplicadas(linhas: list[dict]) -> set[str]:
    """Mesmo processo e mesma matrícula em mais de uma decisão ORIGINAL vigente do mesmo eixo."""
    vistos: dict[tuple, list[str]] = {}
    for r in linhas:
        if r["natureza"] == C.ORIGINAL and r["processo"] and r["matricula"]:
            vistos.setdefault((r["processo"], r["matricula"], r["eixo"]), []).append(r["id"])
    return {i for ids in vistos.values() if len(ids) > 1 for i in ids}


def _valores(r: dict, publica: bool, duplicadas: set[str] = frozenset()) -> list:
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {s.codigo: s.nome for s in C.SUBCATEGORIAS}
    pend = json.loads(r["pendencias"] or "[]")
    linha = {
        "ID_Decisao": r["id"], "ID_Resenha": f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}",
        "Data_Publicacao": r["data_publicacao"], "Edicao_DOE": r["numero_edicao"] or "", "Pagina_PDF": r["pagina"],
        "Link_PDF_Oficial": (f"{r['url']}#page={r['pagina']}" if r["url"] else ""),
        "Eixo": C.EIXOS.get(r["eixo"], r["eixo"] or ""), "Modalidade_Progressao": C.MODALIDADES.get(r["modalidade"], ""),
        "Grupo_Ocupacional": grupos.get(r["grupo"], "Não informado" if r["eixo"] == C.PROGRESSAO else ""),
        "Servico_Tempo_Servico": subs.get(r["subcategoria"], ""), "Numero_Processo": r["processo"] or "",
        "Servidor": r["servidor"] or "", "Servidor_Iniciais": iniciais(r["servidor"]),
        "Matricula": mascarar_matricula(r["matricula"]) if publica else (r["matricula"] or ""),
        "Resultado": C.RESULTADOS.get(r["resultado"], r["resultado"]), "Natureza": (r["natureza"] or "").title(),
        "Status_Validacao_GEDIV": STATUS.get(r["validacao"], r["validacao"]),
        # Pendências do classificador ajudam a gerência; na versão pública só entram registros conferidos.
        "Observacoes": "" if publica else "; ".join(pend),
        "SHA256_Edicao": r["sha256"], "Versao_Regras": r["versao_regras"] or "",
        "Motivo_Alerta": "" if publica else "; ".join(alertas(r, duplicadas)),
        "Confianca": "" if publica else confianca(r, duplicadas),
    }
    return [linha[c] for c in (COLUNAS_PUBLICAS if publica else COLUNAS)]


def exportar(dados: str | Path) -> dict:
    pasta = Path(dados)
    banco = pasta / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO", "completo": 0, "publico": 0}
    linhas = _linhas(banco)
    dup = _duplicadas(linhas)
    publicas = [r for r in linhas if r["validacao"] == "CONFERIDO" and r["natureza"] == C.ORIGINAL]
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    for nome, conteudo in (("observatorio-completo.csv", [COLUNAS] + [_valores(r, False, dup) for r in linhas]),
                           ("observatorio-publico.csv", [COLUNAS_PUBLICAS] + [_valores(r, True) for r in publicas])):
        temporario = destino / (nome + ".tmp")
        temporario.write_bytes(_csv(conteudo))
        temporario.replace(destino / nome)          # troca atômica: quem abre o arquivo nunca vê meio CSV
    com_alerta = sum(1 for r in linhas if alertas(r, dup))
    baixa = sum(1 for r in linhas if confianca(r, dup) == "BAIXA")
    motivos_baixa: dict[str, int] = {}
    for r in linhas:
        if confianca(r, dup) == "BAIXA":
            for m in [x for x in alertas(r, dup) if x not in _INFORMATIVOS] or ["pendência substantiva do classificador"]:
                motivos_baixa[m] = motivos_baixa.get(m, 0) + 1
    return {"situacao": "GERADO", "pasta": str(destino), "completo": len(linhas), "publico": len(publicas),
            "com_alerta": com_alerta, "sem_alerta": len(linhas) - com_alerta,
            "confianca": {"ALTA": len(linhas) - baixa, "BAIXA": baixa},
            "baixa_confianca_por_motivo": dict(sorted(motivos_baixa.items(), key=lambda kv: -kv[1]))}
