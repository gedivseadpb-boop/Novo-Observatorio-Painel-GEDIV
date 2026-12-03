"""Conferência do painel contra o GABARITO COMPLETO da responsável (03/12/2026, pedido dela: "por que está usando esta
planilha de conferência incompleta?").

Junta TODAS as conferências respondidas (Sim/Não) que existirem no computador da GEDIV, não só a amostra de 30 linhas:
  - <dados>/treino/gabarito-*.xlsx (aba "Gabarito"; o principal é gabarito-conferencias.xlsx, a fonte única do
    gabarito segundo o Documento consolidado);
  - <dados>/revisao/*.xlsx (abas "corrigida" e "Amostra");
  - planilhas de conferência baixadas na pasta Downloads e na pasta do projeto no Google Drive para computador
    (só arquivos .xlsx cujo nome fala de conferência, revisão, dúvidas, amostra ou gabarito). A planilha
    duvidas-para-conferir que ela preenche no Drive entra por aqui: coluna "Concorda (SIM/NAO)", em qualquer aba;
  - as linhas 2 a 17 da planilha de dúvidas que ela declarou conferidas em 03/12 (lista fixa, só ids).

Regra de erro 0: se QUALQUER arquivo disser "Não" para uma linha, a linha conta como "Não" (fica fora do painel), mesmo
que outro arquivo diga "Sim". O resultado é gravado em <dados>/treino/gabarito-completo.xlsx (PRIVADO: tem nomes; fora
do Git), que a conferência das leituras também lê para tirar as linhas "Não" do painel.

Depois compara linha a linha (precisao.medir) o que está na base com o gabarito e conta quantas linhas erradas iriam ao
painel. Esse número tem de ser 0 para publicar. Só contagens saem daqui; nenhum nome.
"""
from __future__ import annotations

import re
import zipfile
from datetime import datetime
from pathlib import Path

from ..painel.exportacao import xlsx
from . import gabarito as G
from .revisao_planilha import ler_xlsx

ARQUIVO = "gabarito-completo.xlsx"
PRINCIPAL = "gabarito-conferencias.xlsx"
_NOME_DE_CONFERENCIA = re.compile(r"conferenc|revis|duvida|dúvida|amostra|gabarito", re.IGNORECASE)
_CABECALHO_MEDIR = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Concorda (SIM/NAO)", "Correcao_se_NAO",
                    "Campo errado", "Servidor", "Cargo", "Matricula", "Processo", "Nivel_ou_Classe_Lido"]


def _do_consolidado(caminho: Path) -> list[dict]:
    """Linhas da aba "Gabarito" de um gabarito já consolidado (treino/gabarito-*.xlsx)."""
    try:
        linhas = ler_xlsx(caminho, aba="Gabarito")
    except (zipfile.BadZipFile, KeyError, OSError):
        return []
    if not linhas:
        return []
    cab = [h.strip() for h in linhas[0]]
    if "ID_Decisao" not in cab or "Resposta" not in cab:
        return []
    mtime = caminho.stat().st_mtime
    saida = []
    for l in linhas[1:]:
        reg = {c: (l[i].strip() if i < len(l) else "") for i, c in enumerate(cab)}
        reg["Resposta"] = G._resposta(reg.get("Resposta", ""))
        if not reg["Resposta"] or not reg.get("ID_Decisao"):
            continue
        reg.setdefault("Fonte", "")
        reg["Fonte"] = reg["Fonte"] or f"{caminho.name} | Gabarito"
        reg["_mtime"] = mtime
        reg["_arquivo"] = caminho.name
        saida.append(reg)
    return saida


def _do_arquivo(caminho: Path) -> list[dict]:
    try:
        linhas = G._linhas_do_arquivo(caminho)
    except Exception:
        return []
    for l in linhas:
        l["_arquivo"] = caminho.name
    return linhas


def fontes(dados: Path, extras: list[Path] | None = None) -> list[Path]:
    """Arquivos que podem ter conferências respondidas, sem repetir."""
    dados = Path(dados)
    achados: list[Path] = []
    treino = dados / "treino"
    if treino.is_dir():
        achados += sorted(p for p in treino.glob("gabarito-*.xlsx") if p.name != ARQUIVO)
    revisao = dados / "revisao"
    if revisao.is_dir():
        achados += sorted(revisao.glob("*.xlsx"))
    for pasta in extras if extras is not None else [Path.home() / "Downloads"]:
        if pasta and Path(pasta).is_dir():
            achados += sorted(p for p in Path(pasta).rglob("*.xlsx")
                              if _NOME_DE_CONFERENCIA.search(p.name) and not p.name.startswith("~$"))
    vistos, saida = set(), []
    for p in achados:
        chave = str(p.resolve()).lower()
        if chave not in vistos:
            vistos.add(chave)
            saida.append(p)
    return saida


def consolidar(dados, extras: list[Path] | None = None) -> dict:
    """Junta todas as fontes num gabarito só. Basta um "Não" em qualquer arquivo para a linha ser "Não"."""
    dados = Path(dados)
    arquivos = fontes(dados, extras)
    todas: list[dict] = []
    usados: list[str] = []
    for a in arquivos:
        linhas = _do_consolidado(a) if a.parent.name == "treino" and a.name.startswith("gabarito-") else _do_arquivo(a)
        if linhas:
            usados.append(a.name)
            todas += linhas
    from .concordancia import CONFERIDAS_PELA_RESPONSAVEL
    ids_em_arquivo = {l["ID_Decisao"] for l in todas}
    todas += [{"ID_Decisao": i, "Resposta": "SIM", "Fonte": "duvidas-para-conferir, linhas 2 a 17 (03/12/2026)",
               "_mtime": 0, "_arquivo": ""} for i in sorted(CONFERIDAS_PELA_RESPONSAVEL - ids_em_arquivo)]
    por_id: dict[str, list[dict]] = {}
    for l in sorted(todas, key=lambda x: x.get("_mtime", 0)):
        por_id.setdefault(l["ID_Decisao"], []).append(l)
    finais, conflitos = [], 0
    for versoes in por_id.values():
        nao = [v for v in versoes if v["Resposta"] == "NAO"]
        finais.append(nao[-1] if nao else versoes[-1])
        conflitos += bool(nao) and len(nao) < len(versoes)
    destino = dados / "treino"
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / ARQUIVO
    tabela = [G.COLUNAS] + [[l.get(c, "") for c in G.COLUNAS] for l in finais]
    resumo = [["Gabarito completo (todas as conferências respondidas)", ""],
              ["Gerado em", datetime.now().strftime("%Y-%m-%d %H:%M")], ["Arquivos com respostas", len(usados)]] + \
        [["  " + n, ""] for n in usados] + \
        [["Linhas conferidas (sem repetir)", len(finais)], ["Sim", sum(l["Resposta"] == "SIM" for l in finais)],
         ["Não", sum(l["Resposta"] == "NAO" for l in finais)], ["Sim num arquivo e Não em outro (vale o Não)", conflitos]]
    try:
        arq.write_bytes(xlsx({"Resumo": resumo, "Gabarito": tabela}))
    except PermissionError:                           # aberto no Excel: grava ao lado, a conferência lê os dois
        arq = destino / f"gabarito-completo-{datetime.now():%H%M%S}.xlsx"
        arq.write_bytes(xlsx({"Resumo": resumo, "Gabarito": tabela}))
    return {"arquivo": arq, "arquivos_lidos": len(arquivos), "arquivos_com_respostas": usados, "linhas": finais,
            "conflitos": conflitos, "principal_encontrado": (dados / "treino" / PRINCIPAL).is_file()}


def _planilha_para_medir(linhas: list[dict], destino: Path) -> Path:
    corpo = []
    for l in linhas:
        corpo.append([l.get("ID_Decisao", ""), l.get("Resenha", ""), l.get("Data_Publicacao", ""), l.get("Pagina_PDF", ""),
                      l["Resposta"], l.get("Correcao", "") if l["Resposta"] == "NAO" else "", l.get("Campo_Errado", ""),
                      l.get("Servidor_Gabarito", ""), l.get("Cargo_Gabarito", ""), l.get("Matricula_Gabarito", ""),
                      l.get("Processo_Gabarito", ""), l.get("Nivel_Classe_Gabarito", "")])
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(xlsx({"corrigida": [_CABECALHO_MEDIR] + corpo}))
    return destino


def _gabarito_gravado(dados) -> list[dict]:
    treino = Path(dados) / "treino"
    por_id: dict[str, dict] = {}
    for a in sorted(treino.glob("gabarito-completo*.xlsx")) if treino.is_dir() else []:
        for l in _do_consolidado(a):
            atual = por_id.get(l["ID_Decisao"])
            if atual is None or atual["Resposta"] != "NAO":          # basta um "Não" para valer o "Não"
                por_id[l["ID_Decisao"]] = l
    return list(por_id.values())


def _medir_gravado(dados, modo):
    import tempfile
    from . import precisao
    linhas = _gabarito_gravado(dados)
    if not linhas:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        planilha = _planilha_para_medir(linhas, Path(tmp) / "gabarito-para-medir.xlsx")
        return precisao.medir(planilha, dados, so_divergentes=modo)


CABECALHO_FORA = ["Resenha", "Data", "Página", "Campo", "Na base agora", "Na sua conferência", "Por que ficou fora",
                  "Ia ao painel sem esta regra?", "ID_Decisao"]


def fora_do_painel(dados) -> list[list]:
    """Relatório PRIVADO (tem nomes; vai só para o Drive dela, nunca para o GitHub): cada linha conferida que não bate
    com a base e por isso fica fora do painel. A coluna "Ia ao painel sem esta regra?" mostra a(s) que travavam o envio."""
    from . import concordancia
    r = _medir_gravado(dados, "detalhes")
    if not isinstance(r, dict):
        return [CABECALHO_FORA]
    sem_regra = concordancia.confirmadas(Path(dados) / "observatorio.sqlite3", aplicar_gabarito=False) or set()
    linhas = []
    for d in r["divergencias"]:
        resenha, data, pagina, campo, atual, certo, situacao, i = (list(d) + [""] * 8)[:8]
        motivo = ("você marcou que não é servidor" if campo.startswith("Linha falsa")
                  else "a base mudou depois que você conferiu" if situacao.startswith("REGRESS")
                  else "a base ainda não tem o valor que você conferiu")
        linhas.append([resenha, data, pagina, campo, atual, certo, motivo, "SIM" if i in sem_regra else "não", i])
    for i, onde in r["sem_valor"].items():
        for o in onde:
            resenha, _, campo = o.partition(" · ")
            linhas.append([resenha, "", "", campo, "", "", "você marcou NÃO sem dizer o valor certo",
                           "SIM" if i in sem_regra else "não", i])
    linhas.sort(key=lambda l: (l[7] != "SIM", l[0], l[3]))
    return [CABECALHO_FORA] + linhas


def divergentes(dados) -> set[str]:
    """Ids de decisões vigentes que NÃO batem com o gabarito completo já gravado (<dados>/treino/gabarito-completo*.xlsx):
    "Sim" cujo valor na base mudou depois da conferência, "Não" cuja correção a base ainda não tem, "Não" sem o valor
    certo e linha falsa. Erro 0 (03/12/2026): essas linhas ficam FORA do painel em vez de travar o painel inteiro.
    Sem gabarito gravado, devolve vazio (a verificação do gabarito continua travando o envio)."""
    ids = _medir_gravado(dados, True)
    return ids if isinstance(ids, set) else set()


def verificar(dados, extras: list[Path] | None = None) -> dict:
    """Compara o painel com o gabarito completo. situacao OK só se houver gabarito e 0 linha errada for ao painel."""
    from . import concordancia, precisao
    dados = Path(dados)
    c = consolidar(dados, extras)
    linhas = c["linhas"]
    r = {"arquivos_com_respostas": c["arquivos_com_respostas"], "gabarito_principal_encontrado": c["principal_encontrado"],
         "linhas_conferidas": len(linhas), "sim": sum(l["Resposta"] == "SIM" for l in linhas),
         "nao": sum(l["Resposta"] == "NAO" for l in linhas), "sim_e_nao_em_arquivos_diferentes": c["conflitos"]}
    if not c["arquivos_com_respostas"]:               # a lista fixa das linhas 2 a 17 sozinha não é gabarito
        r["situacao"] = "SEM_GABARITO"
        r["falta"] = str(dados / "treino" / PRINCIPAL)
        return r
    planilha = _planilha_para_medir(linhas, dados / "exportacao" / "gabarito-completo-para-medir.xlsx")
    m = precisao.medir(planilha, dados)
    trava = m.get("trava_do_painel", {}) if isinstance(m, dict) else {}
    if "iriam_ao_painel" not in trava:
        r["situacao"] = "CONFERENCIA_DAS_LEITURAS_AINDA_NAO_RODOU"
        return r
    confirmadas = concordancia.confirmadas(dados / "observatorio.sqlite3") or set()
    ids_sim = {l["ID_Decisao"] for l in linhas if l["Resposta"] == "SIM"}
    ids_nao = {l["ID_Decisao"] for l in linhas if l["Resposta"] == "NAO"}
    r.update({
        "sem_correspondencia_na_base": m.get("sem_correspondencia_na_base", 0),
        "linhas_com_erro_na_base": trava["linhas_com_erro"],
        "erradas_barradas_fora_do_painel": trava["barradas_pela_trava"],
        "erradas_que_iriam_ao_painel": trava["iriam_ao_painel"],
        "onde": trava.get("iriam_ao_painel_onde", {}),
        "conferidas_sim_que_estao_no_painel": len(ids_sim & confirmadas),
        "conferidas_nao_que_estao_no_painel": len(ids_nao & confirmadas),
        "decisoes_no_painel": len(confirmadas)})
    erro = r["erradas_que_iriam_ao_painel"] + r["conferidas_nao_que_estao_no_painel"]
    r["situacao"] = "OK" if erro == 0 else "ERRO_IRIA_AO_PAINEL"
    try:
        planilha.unlink()
    except OSError:
        pass
    return r


def texto(r: dict) -> list[str]:
    """Linhas curtas para a janela e para a foto. Só números, nomes de arquivo e nº de resenha."""
    if r.get("situacao") == "SEM_GABARITO":
        return ["GABARITO COMPLETO: NÃO ENCONTRADO neste computador.",
                f"Falta o arquivo {r.get('falta')}.", "Sem ele, a publicação fica travada."]
    if r.get("situacao") == "CONFERENCIA_DAS_LEITURAS_AINDA_NAO_RODOU":
        return ["GABARITO COMPLETO: a conferência das leituras ainda não rodou. Publicação travada."]
    saida = [f"GABARITO COMPLETO: {r['linhas_conferidas']} linhas conferidas por você "
             f"({r['sim']} Sim, {r['nao']} Não), de {len(r['arquivos_com_respostas'])} arquivo(s).",
             f"   Conferidas como certas que estão no painel: {r['conferidas_sim_que_estao_no_painel']}",
             f"   Linhas com erro: {r['linhas_com_erro_na_base']}, todas fora do painel: "
             f"{'SIM' if r['erradas_que_iriam_ao_painel'] == 0 else 'NÃO'}",
             f"   Linhas erradas que iriam ao painel: {r['erradas_que_iriam_ao_painel']}",
             f"   Linhas com Não que estão no painel: {r['conferidas_nao_que_estao_no_painel']}",
             f"   Conferidas que não acho na base: {r['sem_correspondencia_na_base']}"]
    if not r.get("gabarito_principal_encontrado"):
        saida.append("   Atenção: o arquivo treino\\gabarito-conferencias.xlsx não está neste computador.")
    if r["situacao"] == "OK":
        saida.append("   RESULTADO: ERRO 0. Pode publicar.")
    else:
        saida.append("   RESULTADO: HÁ ERRO. A publicação fica travada.")
        saida += [f"     resenha {k}: {v}" for k, v in list(r.get("onde", {}).items())[:10]]
    return saida
