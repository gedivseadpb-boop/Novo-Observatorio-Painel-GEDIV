"""Planilha CSV de DÚVIDAS para a responsável responder SIM ou NÃO (29/11/2026).

    python -m observatorio.operacao gerar-duvidas --dados C:\\GEDIV\\dados

Gera <dados>/exportacao/duvidas-para-conferir.csv (pasta PRIVADA, com nomes e matrículas; nunca vai ao Git ou ao site).
Cada linha é uma decisão (ou publicação em "Outros") em que o sistema ficou em dúvida, com resenha, data, página,
link do PDF oficial, o que o sistema entendeu e por que duvidou. As duas últimas colunas ficam em branco:
  Concorda (SIM/NAO)  e  Correcao_se_NAO.
Nada é alterado no banco: a planilha preenchida volta para o chat e só então as correções são aplicadas.
"""
from __future__ import annotations

import csv as _stdlib_csv
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..nucleo.banco import Banco
from ..painel import republicacao as REP
from ..painel.exportacao import _coluna, csv as _csv, xlsx as _xlsx
from ..revisao import servico as S
from . import csv_diario as X, revisao_planilha as RP

COLUNAS = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida", "Motivos_da_Duvida",
           "Eixo", "Modalidade", "Grupo", "Servico_Tempo", "Resultado", "Processo", "Servidor", "Matricula", "Cargo",
           "Nivel_ou_Classe_Lido", "O_que_o_sistema_entendeu", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
# Planilha diária em Excel (.xlsx) com listas suspensas ("opções em colapso") e coluna livre para Motivo.
COLUNAS_PLANILHA = [
    "ID_Decisao", "Impressao_Digital", "Resenha", "Data_Publicacao", "Data_Original_Republicacao",
    "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida", "Motivos_da_Duvida",
    "Eixo", "Modalidade", "Grupo", "Servico_Tempo", "Resultado", "Processo", "Servidor", "Matricula", "Cargo",
    "Nivel_ou_Classe_Lido", "O_que_o_sistema_entendeu",
    "Concorda", "Acao", "Consultei_PDF", "Campo_Corrigido", "Valor_Corrigido", "Correcao_se_NAO", "Motivo",
]
OPCOES_COLAPSO = {
    "Concorda": ["SIM", "NAO"],
    "Acao": ["Confirmar", "Corrigir", "Rejeitar"],
    "Consultei_PDF": ["SIM", "NAO"],
    "Campo_Corrigido": [
        "Processo", "Servidor", "Matricula", "Lotacao", "Cargo", "Resultado",
        "Classe_Anterior", "Classe_Posterior", "Nivel_Anterior", "Nivel_Atual",
    ],
}
_CAMPOS_CORRIGIVEIS = {
    "PROCESSO": "processo", "SERVIDOR": "servidor", "NOME": "servidor",
    "MATRICULA": "matricula", "LOTACAO": "lotacao", "CARGO": "cargo", "RESULTADO": "resultado",
    "CLASSE_ANTERIOR": "classe_anterior", "CLASSE_POSTERIOR": "classe_posterior",
    "NIVEL_ANTERIOR": "nivel_anterior", "NIVEL_ATUAL": "nivel_atual",
}
_RESULTADOS = {"DEFERIDO": "DEFERIDO", "INDEFERIDO": "INDEFERIDO",
               "NAO INFORMADO": "NAO_INFORMADO", "NAO_INFORMADO": "NAO_INFORMADO"}
_ACOES = {"CONFIRMAR": S.CONFERIR, "CORRIGIR": S.CONFERIR, "REJEITAR": S.REJEITAR}
# Alertas que sozinhos não são dúvida real (leitura por OCR é rotina).
SO_INFORMATIVOS = {"página lida por OCR"}


def _sem_acento(texto) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(c)).upper().strip()


def _data_original_republicacao(r: dict) -> str:
    """D-28: data original da republicação quando existir; 'N/A' quando for republicação sem data; '' nos demais casos."""
    if r.get("natureza") != REP.REPUBLICACAO and not REP._eh_republicacao_de_correcao(r):
        return ""
    return REP.data_original(r) or "N/A"


def _detalhe(banco: Path) -> dict:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        return {r[0]: r[1:] for r in con.execute("SELECT id, cargo, detalhe FROM decisao WHERE vigente = 1")}


def _lotacoes(banco: Path) -> dict:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        return {r[0]: r[1] or "" for r in con.execute("SELECT id, lotacao FROM decisao WHERE vigente = 1")}


def _nivel(detalhe_json) -> str:
    try:
        d = json.loads(detalhe_json or "{}")
    except ValueError:
        return ""
    partes = [d.get("classe_anterior") or d.get("nivel_anterior"), d.get("classe_posterior") or d.get("nivel_atual")]
    return " → ".join(str(p) for p in partes if p)


def _entendeu(r: dict) -> str:
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {s.codigo: s.nome for s in C.SUBCATEGORIAS}
    partes = [C.EIXOS.get(r["eixo"], r["eixo"] or "sem eixo")]
    if r["eixo"] == C.PROGRESSAO:
        partes += [C.MODALIDADES.get(r["modalidade"], "modalidade não identificada"), grupos.get(r["grupo"], "grupo não informado")]
    elif r["subcategoria"]:
        partes.append(subs.get(r["subcategoria"], r["subcategoria"]))
    partes.append(C.RESULTADOS.get(r["resultado"], r["resultado"] or "resultado não informado"))
    return " · ".join(partes)


def linhas_de_duvida(dados) -> list[list]:
    banco = Path(dados) / "observatorio.sqlite3"
    brutas = X._linhas(banco)
    dup = X._duplicadas(brutas)
    extra = _detalhe(banco)
    saida = []
    for r in brutas:
        motivos = [m for m in X.alertas(r, dup)]
        if not [m for m in motivos if m not in SO_INFORMATIVOS]:
            continue
        cargo, det = extra.get(r["id"], ("", ""))
        tipo = ("Conflito com revisão" if "conflito aberto" in motivos else "Grupo/TEC. ADM" if "grupo pendente" in motivos
                else "Modalidade" if "modalidade pendente" in motivos else "Serviço de tempo" if "serviço de tempo pendente" in motivos
                else "Possível duplicidade" if "possível duplicidade" in motivos else "Dados do servidor/processo")
        pend = json.loads(r["pendencias"] or "[]")
        saida.append([r["id"], f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}", r["data_publicacao"], r["pagina"],
                      f"{r['url']}#page={r['pagina']}" if r["url"] else "", tipo,
                      "; ".join([*motivos, *[p for p in pend if p not in motivos]]),
                      C.EIXOS.get(r["eixo"], r["eixo"] or ""), C.MODALIDADES.get(r["modalidade"], ""),
                      {g.codigo: g.nome for g in C.GRUPOS}.get(r["grupo"], ""),
                      {s.codigo: s.nome for s in C.SUBCATEGORIAS}.get(r["subcategoria"], ""),
                      C.RESULTADOS.get(r["resultado"], r["resultado"]), r["processo"] or "", r["servidor"] or "",
                      r["matricula"] or "", cargo or "", _nivel(det), _entendeu(r), "", ""])
    from ..painel import indicadores as IND
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for tipo, pagina, data, titulo, vinculo, trecho, sha in con.execute(
                "SELECT o.tipo, o.pagina, o.data_publicacao, o.titulo, o.vinculo, o.trecho, o.sha256 FROM outra_publicacao o "
                "WHERE o.gerencia='GEDIV'"):
            if (tipo in IND.OUTRAS_OCULTAS_POR_ENQUANTO
                    and not IND._PAT_ABONO.search(f"{titulo or ''} {trecho or ''}")):
                continue
            url = con.execute("SELECT MIN(url) FROM publicacao WHERE sha256 = ?", (sha,)).fetchone()[0]
            saida.append(["", (titulo or "").split(" — ")[0], data, pagina, f"{url}#page={pagina}" if url else "",
                          "Seção Outros", C.OUTRAS.get(tipo, tipo), "", "", "", "",
                          "", "", "", "", "", "", titulo, "", ""])
    saida.sort(key=lambda l: (str(l[5]), str(l[2]), str(l[1])))
    return saida


COLUNAS_RESUMO = ["Resenha", "Data_Publicacao", "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida", "Motivos_da_Duvida",
                  "Qtd_Decisoes_Afetadas", "Exemplo_Processo", "Exemplo_Servidor", "O_que_o_sistema_entendeu",
                  "Concorda (SIM/NAO)", "Correcao_se_NAO", "OBSERVAÇÃO"]


def resumir(linhas: list[list]) -> list[list]:
    """Uma linha por (resenha, tipo de dúvida): a resposta vale para TODAS as decisões afetadas daquele grupo."""
    i = {c: n for n, c in enumerate(COLUNAS)}
    grupos: dict[tuple, list[list]] = {}
    for l in linhas:
        grupos.setdefault((l[i["Resenha"]], l[i["Data_Publicacao"]], l[i["Tipo_Duvida"]]), []).append(l)
    saida = []
    for (resenha, data, tipo), itens in grupos.items():
        a = itens[0]
        motivos = sorted({m.strip() for l in itens for m in str(l[i["Motivos_da_Duvida"]]).split(";") if m.strip()})
        saida.append([resenha, data, a[i["Pagina_PDF"]], a[i["Link_PDF_Oficial"]], tipo, "; ".join(motivos), len(itens),
                      a[i["Processo"]], a[i["Servidor"]], a[i["O_que_o_sistema_entendeu"]], "", "", ""])
    saida.sort(key=lambda l: (-l[6], str(l[4]), str(l[1])))
    return saida


def _gravar_bytes(destino: Path, nome: str, conteudo: bytes) -> Path:
    arq = destino / nome
    tmp = destino / (nome + ".tmp")
    tmp.write_bytes(conteudo)
    try:
        tmp.replace(arq)
    except PermissionError:                         # arquivo aberto no Excel
        sufixo = Path(nome).suffix
        arq = destino / (nome[:-len(sufixo)] + "-novo" + sufixo)
        tmp.replace(arq)
    return arq


def _gravar(destino: Path, nome: str, tabela: list[list]) -> Path:
    return _gravar_bytes(destino, nome, _csv(tabela))


def linhas_planilha_do_dia(dados) -> list[list]:
    """Linhas da planilha diária em Excel (.xlsx), com Impressao_Digital, Data_Original_Republicacao (D-28),
    colunas de lista suspensa e coluna livre Motivo."""
    banco = Path(dados) / "observatorio.sqlite3"
    brutas = X._linhas(banco)
    dup = X._duplicadas(brutas)
    extra = _detalhe(banco)
    saida = []
    for r in brutas:
        motivos = [m for m in X.alertas(r, dup)]
        if not [m for m in motivos if m not in SO_INFORMATIVOS]:
            continue
        cargo, det = extra.get(r["id"], ("", ""))
        tipo = ("Conflito com revisão" if "conflito aberto" in motivos else "Grupo/TEC. ADM" if "grupo pendente" in motivos
                else "Modalidade" if "modalidade pendente" in motivos else "Serviço de tempo" if "serviço de tempo pendente" in motivos
                else "Possível duplicidade" if "possível duplicidade" in motivos else "Dados do servidor/processo")
        pend = json.loads(r["pendencias"] or "[]")
        saida.append([
            r["id"], RP.impressao(r), f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}",
            r["data_publicacao"], _data_original_republicacao(r), r["pagina"],
            f"{r['url']}#page={r['pagina']}" if r["url"] else "", tipo,
            "; ".join([*motivos, *[p for p in pend if p not in motivos]]),
            C.EIXOS.get(r["eixo"], r["eixo"] or ""), C.MODALIDADES.get(r["modalidade"], ""),
            {g.codigo: g.nome for g in C.GRUPOS}.get(r["grupo"], ""),
            {s.codigo: s.nome for s in C.SUBCATEGORIAS}.get(r["subcategoria"], ""),
            C.RESULTADOS.get(r["resultado"], r["resultado"]), r["processo"] or "", r["servidor"] or "",
            r["matricula"] or "", cargo or "", _nivel(det), _entendeu(r),
            "", "", "", "", "", "", "",
        ])
    from ..painel import indicadores as IND
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for tipo, pagina, data, titulo, vinculo, trecho, sha in con.execute(
                "SELECT o.tipo, o.pagina, o.data_publicacao, o.titulo, o.vinculo, o.trecho, o.sha256 FROM outra_publicacao o "
                "WHERE o.gerencia='GEDIV'"):
            if (tipo in IND.OUTRAS_OCULTAS_POR_ENQUANTO
                    and not IND._PAT_ABONO.search(f"{titulo or ''} {trecho or ''}")):
                continue
            url = con.execute("SELECT MIN(url) FROM publicacao WHERE sha256 = ?", (sha,)).fetchone()[0]
            data_orig = ""
            if tipo == "REPUBLICADO_POR_INCORRECAO":
                m = re.search(r"publicação original em (\d{2})/(\d{2})/(\d{4})", titulo or "")
                data_orig = f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else "N/A"
            saida.append([
                "", "", (titulo or "").split(" — ")[0], data, data_orig, pagina,
                f"{url}#page={pagina}" if url else "", "Seção Outros", C.OUTRAS.get(tipo, tipo),
                "", "", "", "", "", "", "", "", "", "", titulo,
                "", "", "", "", "", "", "",
            ])
    saida.sort(key=lambda l: (str(l[7]), str(l[3]), str(l[2])))
    return saida


def _validacoes_planilha(qtd_linhas: int) -> list[tuple[str, list[str]]]:
    fim = max(qtd_linhas + 1, 2)
    regras = []
    for nome_col, opcoes in OPCOES_COLAPSO.items():
        idx = COLUNAS_PLANILHA.index(nome_col)
        col = _coluna(idx)
        regras.append((f"{col}2:{col}{fim}", opcoes))
    return regras


def gerar_planilha_do_dia(dados, data_ref: date | None = None) -> Path:
    pasta = Path(dados)
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    linhas = linhas_planilha_do_dia(pasta)
    hoje = (data_ref or date.today()).isoformat()
    instrucoes = [
        ["Planilha diária de dúvidas — GEDIV", f"Gerada em {hoje}"],
        ["Como preencher", "Use as listas suspensas (opções em colapso) nas colunas Concorda, Acao, Consultei_PDF e Campo_Corrigido."],
        ["Motivo", "Escreva o motivo ou justificativa na coluna Motivo (obrigatório ter pelo menos 5 caracteres para auditoria)."],
        ["Confirmar", "Escolha Concorda = SIM, Acao = Confirmar, Consultei_PDF = SIM e escreva o Motivo."],
        ["Corrigir", "Escolha Concorda = NAO, Acao = Corrigir, Consultei_PDF = SIM, escolha o Campo_Corrigido, preencha Valor_Corrigido (ou vários campos em Correcao_se_NAO no formato Campo=Valor; Campo2=Valor2) e escreva o Motivo."],
        ["Rejeitar", "Escolha Concorda = NAO, Acao = Rejeitar (ou escreva EXCLUIR LINHA em Correcao_se_NAO) e escreva o Motivo."],
        ["Republicações (D-28)", "Data_Original_Republicacao mostra a data original quando existe no carimbo/acervo, ou N/A quando não há data."],
        ["Segurança", "Não apague ID_Decisao nem Impressao_Digital. Este arquivo é privado e nunca vai para o Git ou para o site."],
    ]
    conteudo = _xlsx(
        {"Duvidas_do_Dia": [COLUNAS_PLANILHA] + linhas, "Instrucoes": instrucoes},
        validacoes={"Duvidas_do_Dia": _validacoes_planilha(len(linhas))},
    )
    return _gravar_bytes(destino, f"duvidas-do-dia-{hoje}.xlsx", conteudo)


def gerar(dados, data_ref: date | None = None) -> dict:
    pasta = Path(dados)
    if not (pasta / "observatorio.sqlite3").is_file():
        return {"situacao": "SEM_BANCO"}
    linhas = linhas_de_duvida(pasta)
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    resumo = resumir(linhas)
    arq_resumo = _gravar(destino, "duvidas-resumo-por-resenha.csv", [COLUNAS_RESUMO] + resumo)
    arq = _gravar(destino, "duvidas-para-conferir.csv", [COLUNAS] + linhas)
    arq_xlsx = gerar_planilha_do_dia(pasta, data_ref=data_ref)
    por_tipo: dict[str, int] = {}
    for l in linhas:
        por_tipo[l[5]] = por_tipo.get(l[5], 0) + 1
    motivos: dict[str, int] = {}
    for l in linhas:
        for m in str(l[6]).split(";"):
            if m.strip():
                motivos[m.strip()[:90]] = motivos.get(m.strip()[:90], 0) + 1
    return {"situacao": "GERADO", "responder_este": str(arq_resumo), "linhas_para_responder": len(resumo),
            "detalhe_completo": str(arq), "planilha_do_dia": str(arq_xlsx), "decisoes_em_duvida": len(linhas),
            "por_tipo": por_tipo, "motivos_mais_comuns": dict(sorted(motivos.items(), key=lambda kv: -kv[1])[:12])}


def _ler_registros_duvidas(caminho: Path) -> list[dict]:
    if caminho.suffix.lower() == ".xlsx":
        return RP._registros(caminho)
    texto = caminho.read_text(encoding="utf-8-sig")
    primeira = next((l for l in texto.splitlines() if l.strip()), "")
    delim = ";" if primeira.count(";") >= primeira.count(",") else ","
    return [{(k or "").strip(): (v or "").strip() for k, v in row.items()}
            for row in _stdlib_csv.DictReader(texto.splitlines(), delimiter=delim)]


def _parse_correcoes(r: dict) -> dict | None:
    correcoes: dict[str, str] = {}
    campo_raw = _sem_acento(r.get("Campo_Corrigido")).replace(" ", "_")
    valor_raw = (r.get("Valor_Corrigido") or "").strip()
    if campo_raw or valor_raw:
        campo = _CAMPOS_CORRIGIVEIS.get(campo_raw)
        if not campo or not valor_raw:
            raise S.Recusada("para Corrigir informe Campo_Corrigido válido e Valor_Corrigido")
        correcoes[campo] = valor_raw
    extra = (r.get("Correcao_se_NAO") or "").strip()
    if extra and "=" in extra:
        for parte in extra.split(";"):
            parte = parte.strip()
            if not parte or "=" not in parte:
                continue
            k, v = parte.split("=", 1)
            campo = _CAMPOS_CORRIGIVEIS.get(_sem_acento(k).replace(" ", "_"))
            if not campo or not v.strip():
                raise S.Recusada(f"campo de correção inválido em Correcao_se_NAO: {k.strip()}")
            correcoes[campo] = v.strip()
    if "resultado" in correcoes:
        val = _RESULTADOS.get(_sem_acento(correcoes["resultado"]))
        if not val:
            raise S.Recusada("Resultado deve ser Deferido, Indeferido ou Não informado")
        correcoes["resultado"] = val
    return correcoes or None


def aplicar(dados, arquivo: str | Path, autor: str | None = None, confirma_pdf: bool = False) -> dict:
    """Aplica respostas da planilha diária (.xlsx) ou CSV de dúvidas com trava de versão e auditoria."""
    pasta = Path(dados)
    caminho = Path(arquivo)
    if not caminho.is_file():
        return {"situacao": "SEM_PLANILHA", "aplicadas": 0, "recusadas": 0}
    autor = (autor or RP._autor(dados) or "").strip()
    if not autor:
        return {"situacao": "REVISORA_NAO_CONFIGURADA", "aplicadas": 0, "recusadas": 0}
    try:
        todos = _ler_registros_duvidas(caminho)
    except Exception as e:
        return {"situacao": "PLANILHA_ILEGIVEL", "erro": type(e).__name__, "aplicadas": 0, "recusadas": 0}
    registros = [r for r in todos if (r.get("Acao") or r.get("Concorda") or r.get("Concorda (SIM/NAO)") or "").strip()]
    if not registros:
        return {"situacao": "NADA_PREENCHIDO", "aplicadas": 0, "recusadas": 0}
    banco = Banco(pasta / "observatorio.sqlite3")
    relatorio = [["ID_Decisao", "Acao", "Resultado", "Motivo"]]
    aplicadas = recusadas = 0
    try:
        for r in registros:
            did = (r.get("ID_Decisao") or "").strip()
            acao_raw = _sem_acento(r.get("Acao"))
            concorda = _sem_acento(r.get("Concorda") or r.get("Concorda (SIM/NAO)"))
            corr_txt = _sem_acento(r.get("Correcao_se_NAO"))
            if not acao_raw:
                if concorda in ("SIM", "S"):
                    acao_raw = "CONFIRMAR"
                elif concorda in ("NAO", "N"):
                    acao_raw = "REJEITAR" if ("EXCLUIR" in corr_txt or "REJEITAR" in corr_txt) else "CORRIGIR"
            try:
                if not did:
                    raise S.Recusada("linha sem ID_Decisao (ex.: seção Outros) exige tratamento específico")
                if acao_raw not in _ACOES:
                    raise S.Recusada("informe Acao (Confirmar, Corrigir ou Rejeitar) ou Concorda (SIM/NAO)")
                atual = banco.con.execute(
                    "SELECT id, processo, servidor, matricula, resultado, validacao FROM decisao WHERE id = ?",
                    (did,)).fetchone()
                if atual is None:
                    raise S.Recusada("ID_Decisao não encontrado")
                imp = (r.get("Impressao_Digital") or "").strip()
                if imp and RP.impressao(dict(atual)) != imp:
                    raise S.Recusada("a decisão mudou depois que a planilha foi gerada; revise na planilha nova")
                justificativa = (r.get("Motivo") or r.get("Justificativa") or "").strip() or "conferido pela planilha de dúvidas"
                tem_col_pdf = "Consultei_PDF" in r
                confirma = (_sem_acento(r.get("Consultei_PDF")) in ("SIM", "S", "X")) if tem_col_pdf else bool(confirma_pdf)
                correcoes = None
                if acao_raw == "CORRIGIR":
                    correcoes = _parse_correcoes(r)
                    if not correcoes:
                        raise S.Recusada("para Corrigir informe Campo_Corrigido + Valor_Corrigido ou Campo=Valor em Correcao_se_NAO")
                if _ACOES[acao_raw] == S.CONFERIR and not confirma:
                    raise S.Recusada("selecione SIM em Consultei_PDF (ou confirme a consulta ao PDF oficial)")
                S.revisar_decisoes(banco, [did], _ACOES[acao_raw], autor, justificativa,
                                   confirma_fonte=confirma, confirma_vinculo=confirma, correcoes=correcoes)
                aplicadas += 1
                relatorio.append([did, acao_raw, "APLICADA", justificativa])
            except S.Recusada as e:
                recusadas += 1
                relatorio.append([did, acao_raw or concorda, "RECUSADA", str(e)])
    finally:
        banco.fechar()
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    momento = datetime.now().strftime("%Y%m%d-%H%M%S")
    arq_rel = destino / f"duvidas-relatorio-{momento}.csv"
    arq_rel.write_bytes(_csv(relatorio))
    return {"situacao": "APLICADO", "aplicadas": aplicadas, "recusadas": recusadas, "relatorio": str(arq_rel)}


_SO_TEC = __import__("re").compile(r"^\s*TEC\w*\.?\s*$", __import__("re").I)


def variacoes_tec(dados) -> dict:
    """Variações de 'TEC. ADM' (cargo e expressão do grupo) e planilha SÓ com os cargos que saíram apenas 'TEC...'."""
    import re
    from collections import Counter
    pasta = Path(dados)
    banco = pasta / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO"}
    extra = _detalhe(banco)
    brutas = X._linhas(banco)
    cargos, expr = Counter(), Counter()
    linhas = []
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        gexp = {r[0]: r[1] for r in con.execute("SELECT a.id, a.grupo_expressao FROM ato a WHERE a.gerencia='GEDIV'")}
        atoid = {r[0]: r[1] for r in con.execute("SELECT id, ato_id FROM decisao WHERE vigente = 1")}
    for r in brutas:
        cargo, det = extra.get(r["id"], ("", ""))
        cargo = (cargo or "").strip()
        e = gexp.get(atoid.get(r["id"]), "") or ""
        if not (re.search(r"\bTEC", cargo, re.I) or re.search(r"TEC\.?\s*-?\s*ADM", e, re.I)):
            continue
        cargos[cargo or "(sem cargo lido)"] += 1
        expr[e or "(sem expressão)"] += 1
        if _SO_TEC.match(cargo):
            linhas.append([r["id"], f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}", r["data_publicacao"], r["pagina"],
                           f"{r['url']}#page={r['pagina']}" if r["url"] else "", "Cargo lido só como TEC",
                           "cargo truncado pela leitura do PDF; o sistema o aceita como Técnico Administrativo (AST)",
                           C.EIXOS.get(r["eixo"], r["eixo"] or ""), C.MODALIDADES.get(r["modalidade"], ""),
                           {g.codigo: g.nome for g in C.GRUPOS}.get(r["grupo"], "Não informado"), "",
                           C.RESULTADOS.get(r["resultado"], r["resultado"]), r["processo"] or "", r["servidor"] or "",
                           r["matricula"] or "", cargo, _nivel(det), _entendeu(r), "", ""])
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "cargo-so-TEC.csv"
    try:
        arq.write_bytes(_csv([COLUNAS] + linhas))
    except PermissionError:
        arq = destino / "cargo-so-TEC-novo.csv"
        arq.write_bytes(_csv([COLUNAS] + linhas))
    return {"situacao": "GERADO", "arquivo": str(arq), "linhas_so_tec": len(linhas),
            "variacoes_de_cargo": dict(cargos.most_common()), "variacoes_de_expressao_do_grupo": dict(expr.most_common())}


# Mesmas colunas, na mesma ordem, da aba "corrigida" da planilha de dúvidas: quem confere (pessoa ou extensão) sabe o que
# procurar (resenha, cargo, lotação, nível/classe) e a amostra é medida pelos mesmos comandos (medir-precisao, gabarito).
AMOSTRA_COLUNAS = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida", "Motivos_da_Duvida",
                   "Eixo", "Modalidade", "Grupo", "Servico_Tempo", "Resultado", "Processo", "Servidor", "Lotacao", "Matricula",
                   "Cargo", "Nivel_ou_Classe_Lido", "O_que_o_sistema_entendeu", "Concorda (SIM/NAO)", "Correcao_se_NAO",
                   "Conferido_no_PDF", "OBSERVAÇÃO", "Numero_apos_nome"]
SEMENTE_AMOSTRA = 20261130


def _link(url, pagina) -> object:
    from ..painel.exportacao import Formula
    if not url:
        return ""
    alvo = f"{url}#page={pagina}".replace('"', "")
    return Formula(f'HYPERLINK("{alvo}","DOE p.{pagina}")')


def amostra_auditoria(dados, quantidade: int = 30, semente: int = SEMENTE_AMOSTRA) -> dict:
    """Amostra SORTEADA (semente fixa e registrada) de decisões de confiança ALTA, espalhada pelos meses, em planilha .xlsx
    em <dados>/revisao/ (fora do Git), com aba "Resultado" (acertos, taxa de erro e regra de decisão).
    Serve para validar, com dados novos, se as linhas ALTA podem passar por amostragem (D-13/D-15)."""
    import random
    from datetime import date
    from ..painel.exportacao import Formula, xlsx
    pasta = Path(dados)
    banco = pasta / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO"}
    brutas = X._linhas(banco)
    dup = X._duplicadas(brutas)
    altas = [r for r in brutas if X.confianca(r, dup) == "ALTA"]
    por_mes: dict[str, list] = {}
    for r in altas:
        por_mes.setdefault((r["data_publicacao"] or "")[:7], []).append(r)
    sorteio = random.Random(semente)
    meses = sorted(por_mes)
    escolhidas = [sorteio.choice(por_mes[m]) for m in meses]                  # um por mês primeiro
    restantes = [r for r in altas if r not in escolhidas]
    sorteio.shuffle(restantes)
    escolhidas = (escolhidas + restantes)[:quantidade]
    escolhidas.sort(key=lambda r: (str(r["data_publicacao"]), str(r["numero"])))
    extra = _detalhe(banco)
    lotacoes = _lotacoes(banco)
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {x.codigo: x.nome for x in C.SUBCATEGORIAS}
    linhas = [AMOSTRA_COLUNAS]
    for r in escolhidas:
        cargo, det = extra.get(r["id"], ("", ""))
        linhas.append([r["id"], f"{r['tipo'].title()} nº {r['numero']}", r["data_publicacao"], r["pagina"],
                       _link(r.get("url"), r["pagina"]), "Auditoria (confiança ALTA)", "amostra sorteada",
                       C.EIXOS.get(r["eixo"], r["eixo"] or ""), C.MODALIDADES.get(r["modalidade"], ""),
                       grupos.get(r["grupo"], ""), subs.get(r["subcategoria"], ""),
                       C.RESULTADOS.get(r["resultado"], r["resultado"] or ""), r["processo"] or "", r["servidor"] or "",
                       lotacoes.get(r["id"], ""), r["matricula"] or "", cargo or "", _nivel(det), _entendeu(r), "", "", "", "", ""])
    n = len(linhas) - 1
    from ..painel.exportacao import _coluna
    col = _coluna(AMOSTRA_COLUNAS.index("Concorda (SIM/NAO)"))                  # letra da coluna de resposta
    faixa = f"Amostra!{col}2:{col}{n + 1}"
    resultado = [
        ["Resultado da amostra de conferência (confiança ALTA)", ""],
        ["Data de geração", date.today().isoformat()],
        ["Semente do sorteio (fixa; refaz a mesma amostra)", semente],
        ["Linhas ALTA na base", len(altas)],
        ["Linhas na amostra", n],
        ["Conferidas (Sim + Não)", Formula(f'COUNTIF({faixa},"SIM")+COUNTIF({faixa},"NAO")')],
        ["Sim (confere)", Formula(f'COUNTIF({faixa},"SIM")')],
        ["Não (erro)", Formula(f'COUNTIF({faixa},"NAO")')],
        ["Taxa de erro", Formula('IF(B6=0,"",B8/B6)')],
        ["Limite de erro aceito (a responsável define; ex.: 0,05 = 5%)", ""],
        ["Decisão", Formula('IF(B6<B5,"Conferir todas as linhas da amostra primeiro",IF(B10="","Defina o limite de erro na célula B10",'
                            'IF(B9<=B10,"ACEITO: linhas ALTA passam por amostragem; só as BAIXA vão à conferência",'
                            '"DEVOLVER: taxa acima do limite; linhas ALTA voltam à conferência individual")))')],
        ["Regra", "D-13/D-15: confiança ALTA = nenhuma regra de consistência disparou. O limite de erro que devolve o lote à "
                  "conferência é definido pela responsável. Uma amostra de 30 linhas é pequena: serve de sinal, não de prova."],
    ]
    destino = pasta / "revisao"
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / f"amostra-conferencia-{date.today().isoformat()}.xlsx"
    conteudo = xlsx({"Amostra": linhas, "Resultado": resultado}, {"Amostra": [(f"{col}2:{col}{n + 1}", ["SIM", "NAO"])]})
    try:
        arq.write_bytes(conteudo)
    except PermissionError:                                                    # arquivo aberto no Excel
        arq = arq.with_name(arq.stem + "-novo.xlsx")
        arq.write_bytes(conteudo)
    return {"situacao": "GERADO", "arquivo": str(arq), "linhas": n, "meses": len(meses), "semente": semente,
            "linhas_alta_na_base": len(altas)}
