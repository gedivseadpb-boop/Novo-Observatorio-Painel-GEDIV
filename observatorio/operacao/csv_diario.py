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

# Abono e outros atos em que a tabela traz lotação e cargo em colunas próprias: quando a leitura junta uma coluna a
# mais, o nome da lotação vai parar no campo do nome (relato da responsável, 02/12/2026).
_LOTACAO_NO_NOME = re.compile(r"\b(?:SECRETARIA|SEC|GERENCIA|DIRETORIA|COORDENADORIA|SUPERINTENDENCIA|DEPARTAMENTO|"
                              r"REGIONAL|ESCOLA|EEEF|EEEFM|EEF|EEFM|ECIT|ECI|CRE|GRE|HOSPITAL|MATERNIDADE|UNIDADE|CENTRO|"
                              r"NUCLEO|FUNDACAO|INSTITUTO|AGENCIA|COMPANHIA|CONTROLADORIA|PROCURADORIA|DEFENSORIA|"
                              r"BATALHAO|DELEGACIA|COMANDO|GOVERNO|ESTADUAL|ESTADO|SAUDE|EDUCACAO|SEGURANCA|ADMINISTRACAO)\b")


def _sem_acento(texto: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().upper()


_PROCESSO_OK = re.compile(r"^[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d{3,9}$|^\d{2,3}\.\d{3}-\d$")
_MATRICULA_OK = re.compile(r"^\d{2,3}\.?\d{3}-?[\dX]$|^\d{5,8}$")


def digito_matricula_ok(matricula: str | None) -> bool | None:
    """Dígito verificador da matrícula estadual (PB): pesos 2, 3, 4... da direita para a esquerda, soma mod 11,
    DV = (11 - resto) mod 10. Conferido em 30/30 matrículas da amostra de 01/12/2026 (6 e 7 dígitos).
    Devolve None quando não dá para conferir (vazia ou fora do formato numérico)."""
    d = re.sub(r"[.\s-]", "", (matricula or "").upper())
    if not re.fullmatch(r"\d{5,8}[\dX]", d):
        return None
    base, dv = d[:-1], d[-1]
    resto = sum(int(c) * peso for c, peso in zip(reversed(base), range(2, 20))) % 11
    esperado = (11 - resto) % 10
    return dv == str(esperado) or (dv == "X" and resto == 1)


# Algarismo romano ilegível no fim do cargo ("PROFESSOR DE EDUCACAO BAS LL" em vez de "III"): OCR trocou I por L/1/|.
_ROMANO_ILEGIVEL = re.compile(r"\b(?=[IL1|]*[L1|])[IL1|]{2,4}$")
# Palavras de nome com 12 letras ou mais quase sempre são dois nomes colados pela leitura ("TANIAEULALIO").
_NOMES_LONGOS_VALIDOS = {"VASCONCELLOS", "BITTENCOURTT", "MAXIMILIANA", "MAXIMILIANO"}


def _nome_colado(nome: str) -> bool:
    return any(len(p) >= 12 and p.isalpha() and p not in _NOMES_LONGOS_VALIDOS for p in _sem_acento(nome).split())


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
# "sem processo reconhecido" é pendência do ATO que já aparece, na própria linha sem processo, como "processo ausente";
# nas outras linhas do mesmo ato ela é só informativa (024 de 13/01/2026: prendia 4 linhas completas por causa de 1).
_PENDENCIA_INFORMATIVA = ("DEREH", "OCR", "conferir página e colunas", "republic", "pode haver atos não extraídos",
                          "sem processo reconhecido", "impresso fora do padrão", "data do expediente não lida no cabeçalho")


def pendencia_informativa(pendencia: str) -> bool:
    return any(k.lower() in pendencia.lower() for k in _PENDENCIA_INFORMATIVA)


def confianca(r: dict, duplicadas: set[str]) -> str:
    """ALTA: nenhuma regra de consistência disparou (e as pendências do classificador são só informativas).
    BAIXA: algo precisa de olho humano. Não é garantia de acerto: o acerto por nível é medido contra a conferência."""
    motivos = [m for m in alertas(r, duplicadas) if m not in _INFORMATIVOS]
    resolvido = bool(C.grupo_efetivo(r["grupo"], r.get("grupo_expressao")))        # D-53: grupo dado pela regra da GEDIV
    pend = [p for p in json.loads(r["pendencias"] or "[]") if not pendencia_informativa(p)
            and not (resolvido and C.pendencia_de_grupo(p))]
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
    elif digito_matricula_ok(mat) is False:
        m.append("matrícula com dígito verificador inválido")
    if not (r["servidor"] or "").strip():
        m.append("nome ausente")
    elif any(ch.isdigit() for ch in r["servidor"]):
        m.append("nome com dígitos (possível erro de OCR)")
    elif _LOTACAO_NO_NOME.search(_sem_acento(r["servidor"]).upper()):
        m.append("nome contém lotação (possível coluna a mais)")
    elif _CARGO_NO_NOME.search(_sem_acento(r["servidor"])):
        m.append("nome contém cargo (possível junção de colunas)")
    elif _nome_colado(r["servidor"]):
        m.append("nome com palavras coladas")
    if r["eixo"] == C.PROGRESSAO and not (r.get("cargo") or "").strip():
        m.append("cargo ausente")
    elif _ROMANO_ILEGIVEL.search(_sem_acento(r.get("cargo") or "").strip()):
        m.append("cargo com algarismo romano ilegível")
    if r["resultado"] not in ("DEFERIDO", "INDEFERIDO"):
        m.append("resultado não informado")
    if r["eixo"] == C.PROGRESSAO and not r["modalidade"]:
        m.append("modalidade pendente")
    if r["eixo"] == C.PROGRESSAO and not C.grupo_efetivo(r["grupo"], r.get("grupo_expressao")):
        m.append("grupo pendente")
    if (r["eixo"] == C.PROGRESSAO and r["resultado"] == "DEFERIDO"
            and C.grupo_efetivo(r["grupo"], r.get("grupo_expressao")) == "ESP"):
        # 03/12/2026, regra da responsável: o Grupo Especial (servidores que entraram pela Constituição)
        # não tem PCCR; o pedido pode existir e ser indeferido. Deferido em ESP é suspeito.
        m.append("grupo ESP sem PCCR com progressão deferida")
    if r["eixo"] == C.TEMPO and not r["subcategoria"]:
        m.append("serviço de tempo pendente")
    if r["metodo"] and "OCR" in r["metodo"]:
        m.append("página lida por OCR")
    if r["id"] in duplicadas:
        m.append(_DUPLICIDADE)
    if r["conflito"]:
        m.append("conflito aberto")
    if json.loads(r["pendencias"] or "[]"):
        m.append("pendência do classificador")
    m += _alertas_de_nivel(r)
    m += _CRUZAMENTOS.get(r["id"], [])
    return m


# Cruzamentos internos da base inteira (preenchidos por preparar_cruzamentos antes de exportar).
_CRUZAMENTOS: dict[str, list[str]] = {}
_DUPLICIDADE = "possível duplicidade"
_NOME_DIFERENTE, _ESPACO_DIFERENTE = ("nome diferente em outra publicação da mesma matrícula",
                                      "nome escrito com espaços diferentes em outra publicação da mesma matrícula")
_OUTRA_MATRICULA, _OUTRA_DATA = "mesmo processo com outra matrícula", "mesmo número de resenha em outra data"
# Alertas que nascem da comparação com OUTRA publicação. Um Diário novo pode acendê-los em linha que já estava liberada.
DE_OUTRA_PUBLICACAO = (_DUPLICIDADE, _NOME_DIFERENTE, _ESPACO_DIFERENTE, _OUTRA_MATRICULA, _OUTRA_DATA)


def _sem_espaco(texto: str | None) -> str:
    return re.sub(r"[^A-Z]", "", _sem_acento(texto or ""))


def cruzamentos(linhas: list[dict]) -> dict[str, list[str]]:
    """Conferências que olham a base inteira, sem ninguém abrir o PDF (02/12/2026):
    - mesma matrícula com nomes diferentes em outras publicações (nome mal lido ou matrícula trocada);
    - mesma matrícula com nome igual mas espaçado diferente (nome colado pela leitura);
    - mesmo número de processo com matrículas diferentes (dígito do processo mal lido);
    - mesmo número de resenha publicado em datas diferentes, fora de republicação (número mal lido)."""
    motivos: dict[str, list[str]] = {}

    def marca(ids, motivo):
        for i in ids:
            if motivo not in motivos.setdefault(i, []):
                motivos[i].append(motivo)

    por_mat: dict[str, list[dict]] = {}
    por_proc: dict[str, set[str]] = {}
    ids_proc: dict[str, list[str]] = {}
    por_resenha: dict[tuple, set[str]] = {}
    ids_resenha: dict[tuple, list[str]] = {}
    for r in linhas:
        mat = re.sub(r"\D", "", r.get("matricula") or "")
        if mat:
            por_mat.setdefault(mat, []).append(r)
        proc = (r.get("processo") or "").replace(" ", "").upper()
        if proc and mat:
            por_proc.setdefault(proc, set()).add(mat)
            ids_proc.setdefault(proc, []).append(r["id"])
        if r.get("natureza") == C.ORIGINAL and re.search(r"\d", str(r.get("numero") or "")) and r.get("data_publicacao"):
            chave = (r.get("tipo"), str(r["numero"]), r.get("sufixo") or "", str(r["data_publicacao"])[:4])
            por_resenha.setdefault(chave, set()).add(str(r["data_publicacao"]))
            ids_resenha.setdefault(chave, []).append(r["id"])
    for grupo in por_mat.values():
        nomes = {(r.get("servidor") or "").strip() for r in grupo if (r.get("servidor") or "").strip()}
        if len(nomes) < 2:
            continue
        juntos = {_sem_espaco(n) for n in nomes}
        marca([r["id"] for r in grupo], _ESPACO_DIFERENTE if len(juntos) == 1 else _NOME_DIFERENTE)
    for proc, mats in por_proc.items():
        if len(mats) > 1:
            marca(ids_proc[proc], _OUTRA_MATRICULA)
    for chave, datas in por_resenha.items():
        if len(datas) > 1:
            marca(ids_resenha[chave], _OUTRA_DATA)
    return motivos


def preparar_cruzamentos(linhas: list[dict]) -> None:
    _CRUZAMENTOS.clear()
    _CRUZAMENTOS.update(cruzamentos(linhas))


def _linhas(banco: Path) -> list[dict]:
    return republicacao.consolidar(_linhas_brutas(banco), republicacao.CAMPOS_PLANILHA)


def _linhas_brutas(banco: Path) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(
            "SELECT d.id, d.pagina, d.processo, d.servidor, d.matricula, d.resultado, d.validacao, d.sha256, d.trecho, d.cargo, d.detalhe, "
            "a.numero, a.sufixo, a.tipo, a.data_publicacao, a.eixo, a.modalidade, a.condicao, a.grupo, a.grupo_expressao, a.subcategoria, "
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
    """Mesmo processo, mesma matrícula e mesmo resultado em mais de uma decisão ORIGINAL vigente do mesmo eixo. O pedido negado que depois
    é aceito são duas decisões (339 e 564/2026, DOE de 11/07 e 05/11/2026), e não a mesma publicada de novo. Linha sem processo é comparada
    pelo Nº do Documento, só entre publicações diferentes: a mesma pessoa duas vezes na mesma tabela é caso para conferir, sem prender.
    Todo cálculo de alertas passa por aqui com a base inteira; por isso os cruzamentos internos são preparados aqui também."""
    preparar_cruzamentos(linhas)
    vistos: dict[tuple, list[dict]] = {}
    for r in linhas:
        numero = r["processo"] or (json.loads(r.get("detalhe") or "{}") or {}).get("numero_documento_impresso")
        if r["natureza"] == C.ORIGINAL and numero and r["matricula"]:
            vistos.setdefault((numero, r["matricula"], r["eixo"], r["resultado"]), []).append(r)
    return {r["id"] for rs in vistos.values()
            if len(rs) > 1 and (rs[0]["processo"] or len({(r["numero"], r["sufixo"], r["data_publicacao"]) for r in rs}) > 1) for r in rs}


def _valores(r: dict, publica: bool, duplicadas: set[str] = frozenset()) -> list:
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {s.codigo: s.nome for s in C.SUBCATEGORIAS}
    pend = json.loads(r["pendencias"] or "[]")
    linha = {
        "ID_Decisao": r["id"], "ID_Resenha": f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}",
        "Data_Publicacao": r["data_publicacao"], "Edicao_DOE": r["numero_edicao"] or "", "Pagina_PDF": r["pagina"],
        "Link_PDF_Oficial": (f"{r['url']}#page={r['pagina']}" if r["url"] else ""),
        "Eixo": C.EIXOS.get(r["eixo"], r["eixo"] or ""), "Modalidade_Progressao": C.MODALIDADES.get(r["modalidade"], ""),
        "Grupo_Ocupacional": grupos.get(C.grupo_efetivo(r["grupo"], r.get("grupo_expressao")), "Não informado" if r["eixo"] == C.PROGRESSAO else ""),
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
