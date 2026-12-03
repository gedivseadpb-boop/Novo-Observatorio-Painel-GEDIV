"""Diagnóstico integral do painel (02/12/2026), para a responsável rodar no próprio computador e anexar na conversa.

Só LÊ o banco (nada é alterado, nada é enviado) e grava um relatório de texto SEM nenhum nome, matrícula, processo ou
caminho de pasta: só contagens, datas e números de resenha. Responde:

1. Cobertura: quantos dias de jan/2026 até hoje têm edição do DOE lida, quais dias faltam e quais deram erro.
2. Funil: de tudo que o robô leu, quanto é da GEDIV, dos 2 eixos, original, não rejeitado, confirmado pelas leituras
   e, no fim, quanto vai para a tela do site. O que fica de fora aparece com o motivo.
3. Campos: nas decisões que vão ao site, quantas estão sem nome, matrícula, processo, cargo, grupo, modalidade,
   resultado ou nível (o que está "faltando").
4. Repetições: a mesma pessoa, no mesmo eixo e na mesma resenha, mais de uma vez (o que está "sobrando").
5. Diferença para a tela local (servidor do PC), que mostra também rejeitadas, outras gerências e não confirmadas.

    python -m observatorio.operacao diagnostico-painel --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from . import concordancia
from .preliminar import EIXOS_NO_AR, Recusado

INICIO = date(2026, 1, 1)
NOMES_EIXO = {"progressao": "Progressão Funcional", "tempo": "Tempo de Serviço"}
CAMPOS_FALTANDO = (("server", "nome do servidor"), ("registration", "matrícula"), ("process", "processo"),
                   ("cargo", "cargo"), ("group", "grupo"), ("modality", "modalidade"), ("merit", "resultado"))
_PESSOAL = (
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "CPF"),
    (re.compile(r"\b\d{3}\.?\d{3}-\d\b|\b\d{5,7}-?\d\b"), "matrícula"),
    (re.compile(r"\b[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d+"), "processo"),
    (re.compile(r"[A-Za-z]:[\\/]+(?:Users|GEDIV)[\\/]+", re.I), "caminho local"),
)


def _dias_uteis(inicio: date, fim: date) -> list[date]:
    d, saida = inicio, []
    while d <= fim:
        if d.weekday() < 5:
            saida.append(d)
        d += timedelta(days=1)
    return saida


def cobertura(banco: Path, inicio: date, fim: date) -> dict:
    """Por mês: edições que o robô encontrou no site do DOE (listadas, contando suplementos), baixadas, lidas
    (com e sem pendência), com erro; e dias úteis sem nenhuma edição lida (feriados também aparecem aqui)."""
    a, b = inicio.isoformat(), fim.isoformat() + "~"
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        meses = {}
        for mes, listadas, baixadas, falhas, invalidas, pendentes, extras in con.execute(
                "SELECT substr(data_publicacao,1,7), COUNT(*), SUM(estado='BAIXADA'), SUM(estado='FALHA_DOWNLOAD'), "
                "SUM(estado='INVALIDA'), SUM(estado='DESCOBERTA'), SUM(tipo <> 'normal' OR ordem > 0) FROM publicacao "
                "WHERE data_publicacao BETWEEN ? AND ? GROUP BY 1", (a, b)):
            meses[mes] = {"listadas_no_doe": listadas, "suplementos_ou_extras": extras or 0, "baixadas": baixadas or 0,
                          "falha_no_download": (falhas or 0) + (invalidas or 0), "ainda_nao_baixadas": pendentes or 0,
                          "lidas": 0, "lidas_com_pendencia": 0, "leitura_com_erro": 0, "baixadas_sem_leitura": 0}
        for mes, situacao, n in con.execute(
                "SELECT substr(p.data_publicacao,1,7), COALESCE(l.situacao,'SEM_LEITURA'), COUNT(DISTINCT p.sha256) "
                "FROM publicacao p LEFT JOIN leitura l ON l.sha256 = p.sha256 WHERE p.estado = 'BAIXADA' "
                "AND p.data_publicacao BETWEEN ? AND ? GROUP BY 1, 2", (a, b)):
            chave = {"LIDA": "lidas", "LIDA_COM_PENDENCIAS": "lidas_com_pendencia", "ERRO": "leitura_com_erro"}.get(
                situacao, "baixadas_sem_leitura")
            meses.setdefault(mes, {})[chave] = meses[mes].get(chave, 0) + n
        lidas = {r[0] for r in con.execute(
            "SELECT DISTINCT substr(p.data_publicacao,1,10) FROM publicacao p JOIN leitura l ON l.sha256 = p.sha256 "
            "WHERE l.situacao <> 'ERRO' AND p.data_publicacao BETWEEN ? AND ?", (a, b))}
        varridos = {f"{ano:04d}-{mes:02d}": (em or "")[:10] for ano, mes, em in con.execute(
            "SELECT ano, mes, MAX(realizada_em) FROM varredura WHERE erro IS NULL GROUP BY ano, mes")}
    uteis = _dias_uteis(inicio, fim)
    for d in uteis:
        m = meses.setdefault(d.strftime("%Y-%m"), {})
        m["dias_uteis"] = m.get("dias_uteis", 0) + 1
        m["dias_uteis_com_edicao_lida"] = m.get("dias_uteis_com_edicao_lida", 0) + (d.isoformat() in lidas)
    for mes, m in meses.items():
        m["lista_do_doe_conferida_em"] = varridos.get(mes, "nunca")
    return {"dias_uteis": len(uteis), "dias_com_edicao_lida": sum(d.isoformat() in lidas for d in uteis),
            "dias_uteis_sem_edicao_lida": [d.isoformat() for d in uteis if d.isoformat() not in lidas],
            "por_mes": dict(sorted(meses.items()))}


def _motivos_retencao(banco: Path, ids: set[str]) -> Counter:
    motivos = Counter()
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            motivos["conferência das leituras ainda não rodou"] = len(ids)
            return motivos
        vistos = set()
        for decisao_id, situacao, ia, bruto in con.execute(
                "SELECT decisao_id, situacao, ia_situacao, divergencias FROM consenso WHERE versao = ?", (concordancia.VERSAO,)):
            if decisao_id not in ids:
                continue
            vistos.add(decisao_id)
            if ia == "CASO_DIFICIL":
                motivos["caso difícil (reanálise não confirmou)"] += 1
            elif ia == "AGUARDA_IA":
                motivos["aguarda reanálise por IA"] += 1
            elif situacao in ("CONFIRMADA",) or ia == "CONFIRMADA_REANALISE":
                motivos["leituras confirmaram, mas o nº da resenha não foi comprovado na página (trava D-45)"] += 1
            else:
                try:
                    campos = sorted(json.loads(bruto or "{}"))
                except ValueError:
                    campos = []
                motivos[f"leituras divergem ({situacao.lower()}): " + (", ".join(campos) or "sem detalhe")] += 1
        if ids - vistos:
            motivos["ainda não passou pela conferência das leituras"] += len(ids - vistos)
    return motivos


NOMES_CODIGO = {0: "ok", 1: "falha", 2: "uso incorreto", 3: "concluída com pendências", 4: "não executada"}


def rotinas(pasta: Path, quantas: int = 14) -> list[dict]:
    """Últimas execuções da rotina automática (09h04 e 14h04): quando, código e quais etapas não deram ok."""
    saida = []
    for arq in sorted((pasta / "rotina").glob("*.json"))[-quantas:]:
        try:
            quando = datetime.strptime(arq.stem, "%Y%m%d-%H%M%S").strftime("%d/%m/%Y %H:%M")
        except ValueError:
            quando = "data ilegível"
        try:
            r = json.loads(arq.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saida.append({"quando": quando, "codigo": "arquivo ilegível", "etapas": []})
            continue
        etapas = [f"{e.get('etapa')}: {e.get('situacao')}" for e in r.get("etapas", [])
                  if e.get("codigo") not in (None, 0) or e.get("situacao") in ("NAO_ENVIADO", "NAO_CONFIGURADO")]
        enviado = next((e.get("situacao") for e in r.get("etapas", []) if "nuvem" in str(e.get("etapa"))), "sem registro")
        saida.append({"quando": quando, "codigo": NOMES_CODIGO.get(r.get("codigo_de_saida"), r.get("codigo_de_saida")),
                      "site": enviado, "etapas": etapas})
    return saida


def retencao_detalhe(pasta: Path, retidas: set[str], data_por_id: dict[str, str]) -> dict:
    """Por que as leituras não confirmaram: QUAL leitor não achou QUAL campo (só nomes de campos e de leitores),
    com quantas leituras cada decisão foi votada, mês da publicação e o que existe no computador para reler."""
    from ..nucleo.acervo import Acervo
    arq = pasta / "observatorio.sqlite3"
    quem, combinacao, n_leitores, situacoes, por_mes = Counter(), Counter(), Counter(), Counter(), Counter()
    shas = set()
    with closing(sqlite3.connect(f"file:{arq.as_posix()}?mode=ro", uri=True)) as con:
        for decisao_id, sha, situacao, ia, leitores, bruto in con.execute(
                "SELECT decisao_id, sha256, situacao, ia_situacao, leitores, divergencias FROM consenso WHERE versao = ?",
                (concordancia.VERSAO,)):
            situacoes[f"{situacao}" + (f" / reanálise: {ia}" if ia else "")] += 1
            if decisao_id not in retidas:
                continue
            shas.add(sha)
            por_mes[(data_por_id.get(decisao_id) or "????-??")[:7]] += 1
            try:
                div, nomes = json.loads(bruto or "{}"), json.loads(leitores or "[]")
            except ValueError:
                continue
            n_leitores[len(nomes)] += 1
            falharam = set()
            for campo, lista in div.items():
                if campo in concordancia.CAMPOS:
                    quem.update(f"{campo} · {n}" for n in lista)
                    falharam.update(lista)
            if falharam:
                combinacao[" + ".join(sorted(falharam)) + f" (de {len(nomes)} leituras: {' + '.join(sorted(nomes))})"] += 1
    acervo = Acervo(pasta / "acervo")
    try:
        ocr = concordancia.ocr_disponivel()
    except Exception:
        ocr = False
    return {"situacao_das_leituras": dict(situacoes.most_common()), "quem_nao_achou": dict(quem.most_common(25)),
            "leitores_que_falharam_juntos": dict(combinacao.most_common(15)),
            "quantas_leituras_votaram": {str(k): v for k, v in sorted(n_leitores.items())},
            "retidas_por_mes": dict(sorted(por_mes.items())),
            "pdfs_das_retidas_no_computador": f"{sum(acervo.caminho(h).is_file() for h in shas)} de {len(shas)}",
            "ocr_instalado": ocr, "pdftotext_instalado": bool(__import__("shutil").which("pdftotext"))}


def diagnosticar(dados: str | Path, fim: date | None = None) -> dict:
    from ..nucleo.banco import Banco
    from ..painel import adaptador, indicadores
    from . import publico as PUB
    pasta = Path(dados)
    arq = pasta / "observatorio.sqlite3"
    if not arq.is_file():
        raise Recusado("banco não encontrado na pasta de dados")
    fim = fim or date.today()
    banco = Banco.somente_leitura(arq)
    try:
        linhas, vistos = [], set()
        for escopo in ("conferido", "pendente"):
            for l in indicadores.painel(banco, {"escopo": escopo}, indicadores.GERENCIA_PERFIL)["linhas"]:
                if l.get("id") not in vistos:
                    vistos.add(l.get("id"))
                    linhas.append(l)
        rejeitadas = banco.con.execute(
            "SELECT COUNT(*) FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV' AND d.validacao = 'REJEITADO'"
        ).fetchone()[0]
        outras = banco.con.execute("SELECT COUNT(*) FROM outra_publicacao").fetchone()[0] \
            if banco.con.execute("SELECT 1 FROM sqlite_master WHERE name = 'outra_publicacao'").fetchone() else 0
    finally:
        banco.fechar()
    confirmadas = concordancia.confirmadas(arq) or set()

    rows = [adaptador.backend_para_frontend_linha(l) for l in linhas]
    no_periodo = [r for r in rows if (r.get("date") or "")[:10] and INICIO.isoformat() <= r["date"][:10] <= fim.isoformat()]
    funil = {"decisoes_da_gediv_no_periodo (tela local)": len(no_periodo)}
    eixo_fora = Counter(r.get("axis") or "sem eixo" for r in no_periodo if r.get("axis") not in EIXOS_NO_AR)
    etapa = [r for r in no_periodo if r.get("axis") in EIXOS_NO_AR]
    funil["dos 2 eixos"] = len(etapa)
    nao_original = Counter(r.get("natureza") for r in etapa if r.get("natureza") != "original")
    etapa = [r for r in etapa if r.get("natureza") == "original"]
    funil["originais (sem retificação/republicação)"] = len(etapa)
    rejeit = sum(r.get("validation") == "rejeitado" for r in etapa)
    etapa = [r for r in etapa if r.get("validation") != "rejeitado"]
    funil["não rejeitadas"] = len(etapa)
    retidas = {r["id"] for r in etapa if r["id"] not in confirmadas}
    etapa = [r for r in etapa if r["id"] in confirmadas]
    funil["confirmadas pelas leituras = vão para o site"] = len(etapa)
    invalida = concordancia.leitura_invalida(arq)
    leitura_invalida = {"soltas_na_base": len(invalida["soltas"]),
                        "soltas_no_funil": sum(r["id"] in invalida["soltas"] for r in etapa),
                        "paginas_por_leitor": invalida["paginas_por_leitor"]}

    site = PUB.montar(linhas, confirmadas, INICIO, fim)["rows"]          # exatamente o que o site recebe
    prog = [r for r in site if r.get("axis") == "progressao"]
    faltando = {rot: sum(not str(r.get(c) or "").strip() for r in (prog if c in ("group", "modality") else site))
                for c, rot in CAMPOS_FALTANDO}
    faltando = {(f"{k} (só Progressão)" if k in ("grupo", "modalidade") else k): v for k, v in faltando.items()}
    vert = [r for r in prog if (r.get("modality") or "").lower().startswith("vert") and r.get("merit") == "deferido"]
    faltando["nível A–F (verticais deferidas)"] = sum(not (r.get("levelTo") or "") for r in vert)
    hor = [r for r in prog if (r.get("modality") or "").lower().startswith("hor") and r.get("merit") == "deferido"]
    faltando["nível I–X (horizontais deferidas)"] = sum(
        not ((r.get("detalhe") or {}).get("nivel_atual") or r.get("levelTo") or "") for r in hor)
    tempo_sem_cargo = sum(not str(r.get("cargo") or "").strip() for r in site if r.get("axis") == "tempo")
    faltando[f"cargo (desses, {tempo_sem_cargo} são de Tempo de Serviço)"] = faltando.pop("cargo")

    # Repetição: mesma pessoa (matrícula completa, só contada aqui, nunca escrita), mesmo eixo, mesma resenha.
    por_id = {r["id"]: r for r in rows}
    chaves = Counter()
    for r in site:
        bruto = por_id.get(r["id"], {})
        mat = re.sub(r"\D", "", str(bruto.get("registration") or ""))
        if mat:
            chaves[(mat, r.get("axis"), r.get("resenha"))] += 1
    repetidas = sorted({k[2] for k, n in chaves.items() if n > 1})
    processos = Counter((r.get("process") or "").strip() for r in site if (r.get("process") or "").strip())

    por_mes = defaultdict(Counter)
    for r in site:
        por_mes[r["date"][:7]][(r.get("axis"), r.get("merit"))] += 1
    return {
        "gerado_em": datetime.now().isoformat(timespec="minutes"), "periodo": [INICIO.isoformat(), fim.isoformat()],
        "cobertura": cobertura(arq, INICIO, fim), "funil": funil, "rotinas": rotinas(pasta),
        "fora_dos_2_eixos_por_eixo": dict(eixo_fora), "nao_originais": dict(nao_original), "rejeitadas_nos_2_eixos": rejeit,
        "retidas_por_motivo": dict(_motivos_retencao(arq, retidas).most_common()),
        "retencao": dict(retencao_detalhe(pasta, retidas, {r["id"]: (r.get("date") or "") for r in no_periodo}),
                         leitura_invalida_da_pagina=leitura_invalida),
        "campos_vazios_no_site": faltando, "decisoes_no_site": len(site),
        "mesma_pessoa_eixo_resenha_repetida": {"casos": sum(n - 1 for n in chaves.values() if n > 1), "resenhas": repetidas[:30]},
        "processos_em_mais_de_uma_decisao": sum(1 for n in processos.values() if n > 1),
        "site_por_mes": {m: sum(c.values()) for m, c in por_mes.items()},
        "por_mes": {m: {f"{NOMES_EIXO.get(e, e)} · {res or 'sem resultado'}": n for (e, res), n in sorted(c.items(), key=str)}
                    for m, c in sorted(por_mes.items())},
        "tela_local_mostra_a_mais": {"rejeitadas_gediv": rejeitadas, "outras_publicacoes": outras,
                                    "fora_dos_2_eixos": sum(eixo_fora.values()), "nao_confirmadas": len(retidas)},
    }


def texto(rel: dict) -> str:
    c, linhas = rel["cobertura"], []
    add = linhas.append
    add(f"DIAGNÓSTICO DO PAINEL GEDIV · gerado em {rel['gerado_em']} · período {rel['periodo'][0]} a {rel['periodo'][1]}")
    add("")
    add(f"1. COBERTURA: {c['dias_com_edicao_lida']} de {c['dias_uteis']} dias úteis com edição do DOE lida.")
    add("   mês      | listadas no DOE | baixadas | lidas | lidas c/ pendência | erro leitura | falha download | "
        "dias úteis c/ edição | decisões no site | lista do DOE conferida em")
    por_mes_site = rel.get("site_por_mes", {})
    for m, v in c["por_mes"].items():
        add(f"   {m}  | {v.get('listadas_no_doe', 0):>4} ({v.get('suplementos_ou_extras', 0)} supl.) | "
            f"{v.get('baixadas', 0):>4} | {v.get('lidas', 0):>4} | {v.get('lidas_com_pendencia', 0):>4} | "
            f"{v.get('leitura_com_erro', 0):>3} | {v.get('falha_no_download', 0) + v.get('ainda_nao_baixadas', 0):>3} | "
            f"{v.get('dias_uteis_com_edicao_lida', 0)}/{v.get('dias_uteis', 0)} | {por_mes_site.get(m, 0):>4} | "
            f"{v.get('lista_do_doe_conferida_em', 'nunca')}")
    falt = c["dias_uteis_sem_edicao_lida"]
    _c = Counter(date.fromisoformat(d).weekday() for d in falt)
    semana = {("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[k]: _c[k] for k in sorted(_c)}
    add(f"   Dias úteis sem edição lida ({len(falt)}; feriados também entram aqui):" + ("" if falt else " nenhum")
        + (" por dia da semana: " + ", ".join(f"{k} {v}" for k, v in semana.items()) if falt else ""))
    for mes, dias in _por_mes(falt).items():
        add(f"     {mes}: {dias}")
    add("")
    add("2. FUNIL (do que foi lido até o que vai ao site)")
    for k, v in rel["funil"].items():
        add(f"   {v:>6}  {k}")
    add(f"   Fora dos 2 eixos (ficam para a próxima etapa): {rel['fora_dos_2_eixos_por_eixo'] or 'nenhuma'}")
    add(f"   Não originais: {rel['nao_originais'] or 'nenhuma'} · Rejeitadas nos 2 eixos: {rel['rejeitadas_nos_2_eixos']}")
    add("   Retidas por falta de confirmação, por motivo:")
    for k, v in rel["retidas_por_motivo"].items():
        add(f"     {v:>5}  {k}")
    add("")
    add(f"3. CAMPOS VAZIOS nas {rel['decisoes_no_site']} decisões que vão ao site")
    for k, v in rel["campos_vazios_no_site"].items():
        add(f"   {v:>6}  sem {k}")
    add("")
    rep = rel["mesma_pessoa_eixo_resenha_repetida"]
    add(f"4. REPETIÇÕES: {rep['casos']} caso(s) da mesma pessoa no mesmo eixo e na mesma resenha"
        + (f" (resenhas: {', '.join(rep['resenhas'])})" if rep["resenhas"] else ""))
    add(f"   Processos que aparecem em mais de uma decisão: {rel['processos_em_mais_de_uma_decisao']}")
    add("")
    add("5. POR MÊS (vai ao site)")
    for m, v in rel["por_mes"].items():
        add(f"   {m}: " + "; ".join(f"{k} {n}" for k, n in v.items()))
    add("")
    t = rel["tela_local_mostra_a_mais"]
    add("6. A TELA LOCAL (PowerShell) MOSTRA A MAIS: "
        f"{t['rejeitadas_gediv']} rejeitadas, {t['outras_publicacoes']} outras publicações, "
        f"{t['fora_dos_2_eixos']} fora dos 2 eixos, {t['nao_confirmadas']} não confirmadas.")
    d = rel.get("retencao") or {}
    if d:
        add("")
        add("7. POR QUE AS LEITURAS NÃO CONFIRMARAM (só nomes de campos e de leitores)")
        add(f"   OCR instalado: {'sim' if d['ocr_instalado'] else 'NÃO'} · pdftotext instalado: "
            f"{'sim' if d['pdftotext_instalado'] else 'NÃO'} · PDFs das retidas no computador: {d['pdfs_das_retidas_no_computador']}")
        add("   Situação das leituras (todas as decisões): " + "; ".join(f"{k} {v}" for k, v in d["situacao_das_leituras"].items()))
        add("   Quantas leituras votaram (retidas): " + "; ".join(f"{k} leituras: {v}" for k, v in d["quantas_leituras_votaram"].items()))
        add("   Retidas por mês: " + "; ".join(f"{k} {v}" for k, v in d["retidas_por_mes"].items()))
        add("   Campo · leitor que não achou:")
        for k, v in d["quem_nao_achou"].items():
            add(f"     {v:>5}  {k}")
        add("   Leitores que falharam juntos:")
        for k, v in d["leitores_que_falharam_juntos"].items():
            add(f"     {v:>5}  {k}")
        li = d.get("leitura_invalida_da_pagina")
        if li:
            pags = li["paginas_por_leitor"]
            add(f"   Leitura inválida da página (só pypdf/pdfium/pdftotext, OCR nunca é descartado): "
                f"{li['soltas_no_funil']} decisões vão ao site só por esta regra ({li['soltas_na_base']} soltas na base); "
                f"leitor inválido: "
                + ("; ".join(f"{k} em {v} página(s)" for k, v in pags.items()) or "nenhum"))
    add("")
    add("8. ROTINA AUTOMÁTICA (últimas execuções)")
    for r in rel.get("rotinas", []) or [{"quando": "nenhuma execução registrada", "codigo": "", "site": "", "etapas": []}]:
        add(f"   {r['quando']}: {r['codigo']}" + (f" · site: {r['site']}" if r.get("site") else "")
            + ("".join(f"\n      - {e}" for e in r["etapas"])))
    return _barrar("\n".join(linhas) + "\n")


def _por_mes(dias: list[str]) -> dict[str, str]:
    """["2026-11-10","2026-11-11","2026-11-12","2026-11-17"] -> {"2026-11": "10 a 12, 17"} (dias úteis seguidos viram faixa)."""
    grupos: dict[str, list[list[date]]] = defaultdict(list)
    for d in map(date.fromisoformat, dias):
        faixas = grupos[d.strftime("%Y-%m")]
        if faixas and _dias_uteis(faixas[-1][-1] + timedelta(days=1), d)[:1] == [d]:
            faixas[-1].append(d)
        else:
            faixas.append([d])
    return {m: ", ".join(f"{f[0].day}" if len(f) == 1 else f"{f[0].day} a {f[-1].day}" for f in fs)
            for m, fs in grupos.items()}


def _barrar(saida: str) -> str:
    for padrao, motivo in _PESSOAL:
        if padrao.search(saida):
            raise Recusado(f"o relatório teria dado pessoal ({motivo}); nada foi gravado")
    return saida


def gravar(dados: str | Path, fim: date | None = None) -> tuple[Path, str]:
    rel = diagnosticar(dados, fim)
    conteudo = texto(rel)
    destino = Path(dados) / "diagnostico" / f"diagnostico-painel-{datetime.now():%Y%m%d-%H%M}.txt"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(conteudo, encoding="utf-8")
    return destino, conteudo
