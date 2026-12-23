"""Gabarito ÚNICO para treinar e medir o leitor: junta todas as planilhas de conferência respondidas pela responsável
(ou pela extensão do Chrome) num arquivo só, sem duplicatas e com os conflitos apontados.

    python -m observatorio.operacao consolidar-gabarito --entrada C:\\Users\\ylena\\Downloads --dados C:\\GEDIV\\dados

Lê, de cada .xlsx da pasta (padrão: <dados>/revisao), as abas "corrigida" e "Amostra". Só entram linhas com resposta
Sim/Não. Se a mesma decisão aparece em mais de um arquivo, vale a resposta do arquivo mais recente; se as respostas
divergem (Sim x Não), a linha também vai para a aba "Conflitos". Saída: <dados>/treino/gabarito-conferencias.xlsx
(PRIVADO: tem nomes e matrículas; fora do Git). Só lê as planilhas; não altera nada.
"""
from __future__ import annotations

import re
import zipfile
from datetime import datetime
from pathlib import Path

from ..painel.exportacao import xlsx
from . import avisos
from . import precisao as P
from .revisao_planilha import ler_xlsx

ABAS = ("corrigida", "Amostra", "duvidas-para-conferir")   # 03/12: ela preenche a 1ª aba da planilha de dúvidas no Drive
_RESPOSTA = ("Concorda (SIM/NAO)", "Confere? (Sim/Não)")
COLUNAS = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Resposta", "Campo_Errado", "Correcao", "Observacao",
           "Servidor_Gabarito", "Cargo_Gabarito", "Matricula_Gabarito", "Processo_Gabarito", "Nivel_Classe_Gabarito",
           "Resultado", "Fonte", "Data_do_Arquivo"]


def _nomes_das_abas(caminho: Path) -> set[str]:
    with zipfile.ZipFile(caminho) as z:
        xml = z.read("xl/workbook.xml").decode("utf-8", "ignore")
    return set(re.findall(r'<sheet [^>]*name="([^"]+)"', xml))


def _resposta(valor: str) -> str:
    v = (valor or "").strip().upper().replace("Ã", "A")
    return {"SIM": "SIM", "NAO": "NAO"}.get(v, "")


def _linhas_do_arquivo(caminho: Path) -> list[dict]:
    saida = []
    data_arquivo = datetime.fromtimestamp(caminho.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    try:
        existentes = _nomes_das_abas(caminho)
    except (zipfile.BadZipFile, KeyError) as erro:
        avisos.planilha_nao_lida(caminho, erro)
        return []
    for aba in ABAS:
        if aba not in existentes:
            continue
        linhas = ler_xlsx(caminho, aba=aba)
        if not linhas:
            continue
        cab = [h.strip() for h in linhas[0]]
        ix = {c: i for i, c in enumerate(cab) if c}
        col_resp = next((c for c in _RESPOSTA if c in ix), None)
        if not col_resp or "ID_Decisao" not in ix:
            continue

        def g(l, *nomes):
            for n in nomes:
                if n in ix and ix[n] < len(l):
                    return l[ix[n]].strip()
            return ""
        for l in linhas[1:]:
            resp = _resposta(g(l, col_resp))
            if not resp or not g(l, "ID_Decisao"):
                continue
            texto_corr = g(l, "Correcao_se_NAO") or (g(l, "Observação", "OBSERVAÇÃO") if "Correcao_se_NAO" not in ix else "")
            corr = P.corrigidos(texto_corr) if resp == "NAO" else {}
            saida.append({
                "ID_Decisao": g(l, "ID_Decisao"), "Resenha": g(l, "Resenha", "Resenha_Ano"),
                "Data_Publicacao": g(l, "Data_Publicacao"), "Pagina_PDF": g(l, "Pagina_PDF"), "Resposta": resp,
                "Campo_Errado": g(l, "Campo errado"), "Correcao": texto_corr,
                "Observacao": g(l, "OBSERVAÇÃO", "Observação"),
                "Servidor_Gabarito": corr.get("Servidor", g(l, "Servidor")), "Cargo_Gabarito": corr.get("Cargo", g(l, "Cargo")),
                "Matricula_Gabarito": corr.get("Matricula", g(l, "Matricula")),
                "Processo_Gabarito": corr.get("Processo", g(l, "Processo", "Numero_Processo")),
                "Nivel_Classe_Gabarito": corr.get("Nivel/Classe", g(l, "Nivel_ou_Classe_Lido")),
                "Resultado": g(l, "Resultado"), "Fonte": f"{caminho.name} | {aba}", "Data_do_Arquivo": data_arquivo,
                "_mtime": caminho.stat().st_mtime})
    return saida


def consolidar(dados, entrada=None) -> dict:
    pasta = Path(dados)
    origem = Path(entrada) if entrada else pasta / "revisao"
    arquivos = sorted(origem.glob("*.xlsx"), key=lambda p: p.stat().st_mtime) if origem.is_dir() else []
    todas = [l for a in arquivos for l in _linhas_do_arquivo(a)]
    por_id: dict[str, list[dict]] = {}
    for l in todas:                                  # arquivos já em ordem do mais antigo para o mais novo
        por_id.setdefault(l["ID_Decisao"], []).append(l)
    finais, conflitos = [], []
    for id_, versoes in por_id.items():
        ultima = versoes[-1]
        finais.append(ultima)
        if len({v["Resposta"] for v in versoes}) > 1:
            conflitos += versoes
    tabela = lambda ls: [COLUNAS] + [[l[c] for c in COLUNAS] for l in ls]
    nao = [l for l in finais if l["Resposta"] == "NAO"]
    por_campo: dict[str, int] = {}
    for l in nao:
        for k in P.corrigidos(l["Correcao"]) or {(l["Campo_Errado"] or "Outro"): 1}:
            por_campo[k] = por_campo.get(k, 0) + 1
    resumo = [["Gabarito consolidado de conferências", ""], ["Gerado em", datetime.now().strftime("%Y-%m-%d %H:%M")],
              ["Arquivos lidos", len(arquivos)], ["Respostas lidas (com repetição)", len(todas)],
              ["Decisões distintas no gabarito", len(finais)], ["Sim", sum(l["Resposta"] == "SIM" for l in finais)],
              ["Não", len(nao)], ["Decisões com respostas conflitantes", len({l["ID_Decisao"] for l in conflitos})],
              ["", ""], ["Erros por campo (entre os Não)", ""]] + [[k, v] for k, v in sorted(por_campo.items(), key=lambda kv: -kv[1])]
    destino = pasta / "treino"
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "gabarito-conferencias.xlsx"
    conteudo = xlsx({"Resumo": resumo, "Gabarito": tabela(finais), "Conflitos": tabela(conflitos)})
    try:
        arq.write_bytes(conteudo)
    except PermissionError:                          # arquivo aberto no Excel
        arq = destino / f"gabarito-conferencias-{datetime.now():%H%M%S}.xlsx"
        arq.write_bytes(conteudo)
    return {"situacao": "GERADO", "arquivo": str(arq), "arquivos_lidos": len(arquivos), "respostas_lidas": len(todas),
            "decisoes_distintas": len(finais), "sim": sum(l["Resposta"] == "SIM" for l in finais), "nao": len(nao),
            "conflitos": len({l["ID_Decisao"] for l in conflitos}), "erros_por_campo": por_campo}
