"""Planilha CSV de DÚVIDAS para a responsável responder SIM ou NÃO (29/11/2026).

    python -m observatorio.operacao gerar-duvidas --dados C:\\GEDIV\\dados

Gera <dados>/exportacao/duvidas-para-conferir.csv (pasta PRIVADA, com nomes e matrículas; nunca vai ao Git ou ao site).
Cada linha é uma decisão (ou publicação em "Outros") em que o sistema ficou em dúvida, com resenha, data, página,
link do PDF oficial, o que o sistema entendeu e por que duvidou. As duas últimas colunas ficam em branco:
  Concorda (SIM/NAO)  e  Correcao_se_NAO.
Nada é alterado no banco: a planilha preenchida volta para o chat e só então as correções são aplicadas.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..painel.exportacao import csv as _csv
from . import csv_diario as X

COLUNAS = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida", "Motivos_da_Duvida",
           "Eixo", "Modalidade", "Grupo", "Servico_Tempo", "Resultado", "Processo", "Servidor", "Matricula", "Cargo",
           "Nivel_ou_Classe_Lido", "O_que_o_sistema_entendeu", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
# Alertas que sozinhos não são dúvida real (leitura por OCR é rotina).
SO_INFORMATIVOS = {"página lida por OCR"}


def _detalhe(banco: Path) -> dict:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        return {r[0]: r[1:] for r in con.execute("SELECT id, cargo, detalhe FROM decisao WHERE vigente = 1")}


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


def _gravar(destino: Path, nome: str, tabela: list[list]) -> Path:
    arq = destino / nome
    tmp = destino / (nome + ".tmp")
    tmp.write_bytes(_csv(tabela))
    try:
        tmp.replace(arq)
    except PermissionError:                         # arquivo aberto no Excel
        arq = destino / nome.replace(".csv", "-novo.csv")
        tmp.replace(arq)
    return arq


def gerar(dados) -> dict:
    pasta = Path(dados)
    if not (pasta / "observatorio.sqlite3").is_file():
        return {"situacao": "SEM_BANCO"}
    linhas = linhas_de_duvida(pasta)
    destino = pasta / "exportacao"
    destino.mkdir(parents=True, exist_ok=True)
    resumo = resumir(linhas)
    arq_resumo = _gravar(destino, "duvidas-resumo-por-resenha.csv", [COLUNAS_RESUMO] + resumo)
    arq = _gravar(destino, "duvidas-para-conferir.csv", [COLUNAS] + linhas)
    por_tipo: dict[str, int] = {}
    for l in linhas:
        por_tipo[l[5]] = por_tipo.get(l[5], 0) + 1
    motivos: dict[str, int] = {}
    for l in linhas:
        for m in str(l[6]).split(";"):
            if m.strip():
                motivos[m.strip()[:90]] = motivos.get(m.strip()[:90], 0) + 1
    return {"situacao": "GERADO", "responder_este": str(arq_resumo), "linhas_para_responder": len(resumo),
            "detalhe_completo": str(arq), "decisoes_em_duvida": len(linhas), "por_tipo": por_tipo,
            "motivos_mais_comuns": dict(sorted(motivos.items(), key=lambda kv: -kv[1])[:12])}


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
