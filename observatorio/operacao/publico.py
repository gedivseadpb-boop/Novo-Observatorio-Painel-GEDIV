"""Publicação COM DADOS para o site público (D-37): nome, processo e cargo como saíram no Diário Oficial; só parte da
matrícula aparece. Só entram decisões confirmadas por todas as leituras (trava da D-42).

    python -m observatorio.operacao exportar-publico --dados C:\\GEDIV\\dados --inicio 2026-01-01 --saida C:\\GEDIV\\painel\\publico.json

Este arquivo NÃO publica nada. O site só passa a usá-lo quando ele é colocado em ``publicacao/publico.json`` no
repositório, e isso só acontece depois de mostrar à responsável exatamente o que vai ao ar e do "pode publicar" dela
(D-36/D-37). A verificação fechada abaixo recusa o arquivo inteiro se aparecer matrícula completa, CPF, caminho local,
rota de PDF ou qualquer campo fora da lista.

Máscara da matrícula: a mesma que a interface aprovada (29/10) já mostra, só os 2 últimos dígitos ("*****67"). O dado
publicado já sai mascarado; a interface só exibe. Se a responsável escolher outro padrão, muda só ``mascarar``.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import concordancia
from .preliminar import CAMPOS as CAMPOS_PRELIMINAR, EIXOS_NO_AR, EVENTO_CAMPOS, Recusado, detalhe_seguro, fora_do_painel

VERSAO = "publico-2026.12.02"
ESTADO = "PUBLICO"
VISIVEIS = 2                                       # dígitos finais da matrícula que aparecem
CAMPOS = CAMPOS_PRELIMINAR + ("server", "registration", "cargo", "document", "processState")
VAZIOS = ("lotacao", "evidence", "revisor", "revisadoEm", "justificativa", "preliminaryReview", "levelNote",
          "dateExpediente", "resultadoOriginal", "origemTempo")
# Atos de alteração que vão ao site (ERR-01): só os VALIDADOS, sem texto nem nome; apenas tipo, data e vínculo.
SEM_EFEITO = "Tornado sem efeito"
TIPOS_EVENTO = {"REPUBLICACAO": "Republicação", "RETIFICACAO": "Retificação", "CORRECAO": "Correção",
                "TORNADO_SEM_EFEITO": SEM_EFEITO}
# Na tela completa o ato também leva o seu título ("Portaria nº 210/2026"), a página e o endereço do Diário.
EVENTO_PUBLICO = EVENTO_CAMPOS + ("ref", "page", "url")
_REF_ATO = re.compile(r"(?:Resenha|Portaria|Ato|Despacho)(?: n[ºo°.]*)? ?[\d./-]{1,20}(?: ?[A-Z/-]{2,20})?")
_URL_DOE = re.compile(r"https://(?:www\.)?auniao\.pb\.gov\.br/[^\s\"'<>#]{1,220}")
EXTRAS_PERMITIDOS = {"detalhe", "retificacoesAplicadas", "conflitoAberto"}
_MASCARA = re.compile(r"^(?:\*{5}\d{%d})?$" % VISIVEIS)
PROIBIDOS = (
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "CPF"),
    (re.compile(r"\b\d{3}\.?\d{3}-\d\b|\b\d{5,6}-\d\b"), "matrícula completa"),
    (re.compile(r"[A-Za-z]:[\\/]+(?:Users|GEDIV)[\\/]+", re.I), "caminho local"),
    (re.compile(r"/api/pdf/"), "rota de PDF privado"),
    (re.compile(r"\.(?:sqlite3?|gedivbak)\b"), "banco ou backup"),
)
# Número pessoal colado por erro de leitura: CPF com ou sem pontos, telefone com DDD ou de 8/9 dígitos, matrícula inteira
# e agência/conta. O número do processo (depois de "/" ou "-AAAA") tem no máximo 6 algarismos e não cai aqui.
_NUMERO_PESSOAL = re.compile(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)|\(?\b\d{2}\)?\s*9?\d{4}-?\d{4}\b|\b9?\d{4}-\d{4}\b(?!/)|\b\d{8,}\b|"
                             r"\b\d{3}\.\d{3}-\d\b|\b(?:AG(?:ENCIA)?|CONTA|C/C|CPF|FONE|TEL(?:EFONE)?)\b\W*\d", re.I)
_PROCESSO_IMPRESSO = re.compile(r"\b[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]?\d{1,6}\b")
# Processo: com a sigla do órgão, ou o formato antigo número/ano. Só algarismos soltos podem ser CPF, telefone ou matrícula.
_PROCESSO = re.compile(r"^(?:[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d{1,9}|\d{1,6}/(?:19|20)\d{2})?$")
_NIVEL = re.compile(r"^(?:VI{0,3}|I{1,3}|IV|IX|X|[A-F])?$")


def mascarar(matricula: str | None) -> str:
    """'123.456-7' -> '*****67'. Sem dígitos suficientes, nada é publicado."""
    digitos = re.sub(r"\D", "", str(matricula or ""))
    return "*****" + digitos[-VISIVEIS:] if len(digitos) > VISIVEIS else ""


def validar(pacote: dict) -> dict:
    """Verificação fechada do pacote público com dados."""
    if pacote.get("estado") != ESTADO:
        raise Recusado(f"estado deve ser {ESTADO}")
    ini, fim = date.fromisoformat(pacote["periodo"]["inicio"]), date.fromisoformat(pacote["periodo"]["fim"])
    ids = set()
    meses = set(pacote["meses_aprovados"]) if "meses_aprovados" in pacote else None
    for r in pacote["rows"]:
        extras = set(r) - set(CAMPOS) - set(VAZIOS) - EXTRAS_PERMITIDOS
        if extras:
            raise Recusado(f"campos não permitidos: {sorted(extras)}")
        if meses is not None and r["date"][:7] not in meses:
            raise Recusado(f"decisão de mês não aprovado: {r['date'][:7]}")
        for campo in ("server", "cargo", "orgao", "resenha", "groupExpression", "groupLabel", "process", "document"):
            if _NUMERO_PESSOAL.search(_PROCESSO_IMPRESSO.sub(" ", str(r.get(campo) or ""))):
                raise Recusado(f"possível CPF, telefone, conta ou matrícula completa em {campo}")
        if any(r.get(c) for c in VAZIOS):
            raise Recusado("campo que não vai ao site está preenchido (lotação, trecho, revisão)")
        if not _MASCARA.match(r.get("registration") or ""):
            raise Recusado("matrícula fora da máscara publicada")
        if re.search(r"\d", r.get("server") or "") or re.search(r"\d{5}", r.get("cargo") or ""):
            raise Recusado("nome ou cargo com números (possível matrícula colada)")
        if not _PROCESSO.match(r.get("process") or ""):
            raise Recusado("processo em formato inesperado")
        partes = str(r.get("levelTransition") or "").split(" → ")     # a transição pode vir sozinha (vertical sem de/para separados)
        if len(partes) > 2 or any(not _NIVEL.match(str(v or "")) for v in (r.get("levelFrom"), r.get("levelTo"), *partes)):
            raise Recusado("nível ou classe fora de I a X e A a F")
        if (r.get("document") and not _PROCESSO_IMPRESSO.fullmatch(r["document"])) \
                or r.get("processState") not in (None, "", "LIDO", "NAO_PUBLICADO", "PENDENTE_DE_LEITURA"):
            raise Recusado("documento ou estado do processo em formato inesperado")
        if r.get("detalhe") and r["detalhe"] != detalhe_seguro(r["detalhe"]):
            raise Recusado("detalhe com campo ou valor fora da lista permitida (nível/classe)")
        if not ini <= date.fromisoformat(r["date"][:10]) <= fim:
            raise Recusado(f"decisão fora do período: {r['date']}")
        if r.get("natureza") != "original" or r.get("validation") == "rejeitado":
            raise Recusado("só decisões originais e não rejeitadas entram no site")
        if fora_do_painel(r):
            raise Recusado(f"fora do painel (D-46/D-50): {r.get('axis')} {r.get('modality') or ''}".rstrip())
        if r["id"] in ids:
            raise Recusado("decisão repetida no pacote")
        ids.add(r["id"])
    atos, canceladas, vistos = {r["act"] for r in pacote["rows"]}, set(), set()
    for ev in pacote.get("events") or []:
        if set(ev) - set(EVENTO_PUBLICO):
            raise Recusado(f"campos de evento não permitidos: {sorted(set(ev) - set(EVENTO_PUBLICO))}")
        pagina = ev.get("page")
        if (ev.get("ref") and not _REF_ATO.fullmatch(ev["ref"])) or (ev.get("url") and not _URL_DOE.fullmatch(ev["url"])) \
                or not (pagina is None or (isinstance(pagina, int) and not isinstance(pagina, bool) and 0 < pagina < 2000)):
            raise Recusado("título, página ou endereço do ato de alteração fora do formato")
        if ev.get("type") not in TIPOS_EVENTO.values() or ev.get("validation") != "conferido":
            raise Recusado("só atos de alteração validados e de tipo conhecido entram no site")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ev.get("date") or ""):
            raise Recusado("ato de alteração sem data válida")
        if ev.get("act") not in atos or ev["id"] in vistos:
            raise Recusado("ato de alteração repetido ou sem a publicação original no pacote")
        vistos.add(ev["id"])
        ligadas = set(ev.get("decisoesVinculadas") or [])
        if ligadas - ids or (ligadas and ev["type"] != SEM_EFEITO):
            raise Recusado("ato de alteração ligado a decisão fora do pacote")
        canceladas |= ligadas
    if canceladas != {r["id"] for r in pacote["rows"] if r.get("semEfeito")}:
        raise Recusado("marca de sem efeito diferente do ato que cancelou a decisão")
    # O processo pode ir ao site (D-37); a busca de matrícula completa e CPF roda sobre todo o resto.
    texto = json.dumps({**pacote, "rows": [{k: v for k, v in r.items() if k != "process"} for r in pacote["rows"]]},
                       ensure_ascii=False)
    for padrao, motivo in PROIBIDOS:
        if padrao.search(texto):
            raise Recusado(f"dado proibido encontrado ({motivo})")
    return {"registros": len(pacote["rows"]), "periodo": pacote["periodo"]}


def uma_vez(linhas: list[dict]) -> list[dict]:
    """D-19 entre as duas consultas (conferidas e em conferência): se a republicação ficou numa e o original na outra,
    a mesma decisão viria duas vezes. Fica só a republicação consolidada (conteúdo corrigido, data do original)."""
    from ..painel.republicacao import _chave_decisao, _norm
    por: dict[tuple, list[dict]] = {}
    for l in linhas:
        k = (_norm(l.get("tipo")), _norm(l.get("resenha")), _norm(l.get("sufixo")), _chave_decisao(l))
        if k[1] and k[3] not in ("", "M"):
            por.setdefault(k, []).append(l)
    fora: set[int] = set()
    for ls in por.values():
        reps = [l for l in ls if l.get("republicada")]
        if len(ls) > 1 and reps:
            fora |= {id(l) for l in ls if l is not reps[0]}
    return [l for l in linhas if id(l) not in fora]


def montar(linhas: list[dict], confirmadas: set[str], inicio: date | None, fim: date | None,
           datas_originais: dict[str, str] | None = None, eventos: list[dict] | None = None,
           meses: set[str] | None = None) -> dict:
    from ..painel import adaptador
    datas = sorted({(l.get("data") or "")[:10] for l in linhas if (l.get("data") or "")[:10]})
    inicio = inicio or (date.fromisoformat(datas[0]) if datas else date.today())
    fim = fim or (date.fromisoformat(datas[-1]) if datas else date.today())
    rows, retidas, completas = [], 0, set()
    for l in linhas:
        r = adaptador.backend_para_frontend_linha(l)
        d = (r.get("date") or "")[:10]
        original = (datas_originais or {}).get(r.get("id"))
        if original and d and original < d:          # republicada: vale a data da 1ª publicação (conferida por ela)
            d = original
        if not d or not inicio <= date.fromisoformat(d) <= fim or (meses is not None and d[:7] not in meses):
            continue
        if r.get("natureza") != "original" or r.get("validation") == "rejeitado":
            continue
        if fora_do_painel(r):                   # D-46/D-50: só os 2 eixos, progressão com modalidade identificada
            continue
        if r.get("id") not in confirmadas:
            retidas += 1                        # sem consenso das leituras: não vai ao site
            continue
        digitos = re.sub(r"\D", "", str(r.get("registration") or ""))
        if len(digitos) >= 5:
            completas.add(digitos)
        limpa = {c: r.get(c) for c in CAMPOS}
        limpa.update({c: "" for c in VAZIOS})
        limpa.update(date=d, registration=mascarar(r.get("registration")), process=(r.get("process") or "").strip(),
                     detalhe=detalhe_seguro(r.get("detalhe")), retificacoesAplicadas=[], conflitoAberto=False)
        rows.append(limpa)
    events = _ligar_eventos(rows, eventos or [])
    # Última barreira: nenhuma matrícula completa lida pode aparecer em lugar nenhum do pacote (nem colada em outro campo).
    texto = re.sub(r"\D", " ", json.dumps(rows, ensure_ascii=False))
    numeros = set(texto.split())
    vazadas = completas & numeros
    if vazadas:
        raise Recusado(f"{len(vazadas)} matrícula(s) completa(s) apareceriam no site; nada foi gravado")
    return {"estado": ESTADO, "versao": VERSAO, "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "aviso": "Dados do Diário Oficial do Estado da Paraíba, lidos automaticamente e confirmados por leituras "
                     "independentes. Só parte da matrícula é exibida.",
            "autorizacao": "D-37 (responsável pelo projeto, 01/12/2026)", "retidas_sem_consenso": retidas,
            "rows": rows, "events": events, **({"meses_aprovados": sorted(meses)} if meses is not None else {})}


def eventos_validados(banco, linhas: list[dict]) -> list[dict]:
    """Atos de alteração VALIDADOS (republicação, retificação, correção, sem efeito) e o que cada um atinge.

    O "sem efeito" vale para a decisão, não para a resenha inteira: usa o vínculo gravado (`evento_decisao`) e, sem ele,
    só a resolução inequívoca de `processo.resolver_decisoes_por_referencias`. Sem saber quais decisões foram
    canceladas, o ato não entra (nada é presumido). Vale também para decisão confirmada pelas leituras e ainda não
    homologada, que é a situação normal do site."""
    from ..gerencias.gediv import processo
    from ..painel import indicadores
    logico = {a["id"]: (a["chave_logica"] or a["id"]) for a in banco.con.execute("SELECT id, chave_logica FROM ato")}
    vigentes = indicadores.arquivos_vigentes(banco)
    ligacoes: dict[str, list[str]] = {}
    for v in banco.eventos_decisoes():
        ligacoes.setdefault(v["evento_id"], []).append(v["decisao_id"])
    por_ato: dict[str, list[dict]] = {}
    for l in linhas:
        por_ato.setdefault(logico.get(l["ato_id"], l["ato_id"]), []).append(l)
    saida = []
    for e in banco.con.execute("SELECT * FROM evento WHERE gerencia = 'GEDIV' AND estado = 'VALIDADO' "
                               "ORDER BY data_publicacao, pagina, id"):
        if e["tipo"] not in TIPOS_EVENTO or e["sha256"] not in vigentes or not e["ato_original_id"]:
            continue
        doato = por_ato.get(logico.get(e["ato_original_id"], e["ato_original_id"]), [])
        atingidas = []
        if e["tipo"] == "TORNADO_SEM_EFEITO":
            atingidas = ligacoes.get(e["id"], [])
            if not atingidas:
                resolvidas, ambiguo = processo.resolver_decisoes_por_referencias(e, doato)
                atingidas = [] if ambiguo else list(resolvidas)
            if not atingidas:
                continue
        saida.append({"id": e["id"], "tipo": e["tipo"], "data": (e["data_publicacao"] or "")[:10],
                      "atos": {l["ato_id"] for l in doato}, "decisoes": set(atingidas),
                      "ref": e["modificador"] or "", "pagina": e["pagina"], "url": banco.url_oficial(e["sha256"]) or ""})
    return saida


def retificar_pendentes(banco, linhas: list[dict]) -> list[dict]:
    """ERR-15: a base só aplica a retificação validada na decisão homologada. O site também mostra a que foi confirmada
    pelas leituras e ainda não homologada; nela vale a mesma correção, pela mesma função. O lido no Diário não muda."""
    from ..painel import indicadores
    vigentes = indicadores.arquivos_vigentes(banco)
    validos = {e["id"]: e for e in banco.con.execute(
        "SELECT * FROM evento WHERE gerencia = 'GEDIV' AND estado = 'VALIDADO' AND tipo IN ('RETIFICACAO', 'CORRECAO') "
        "AND ato_original_id IS NOT NULL") if e["sha256"] in vigentes}
    por_decisao: dict[str, list[dict]] = {}
    for v in sorted((v for v in banco.eventos_decisoes() if v["evento_id"] in validos),
                    key=lambda v: (validos[v["evento_id"]]["data_publicacao"] or "", validos[v["evento_id"]]["pagina"] or 0, v["id"])):
        e = validos[v["evento_id"]]
        por_decisao.setdefault(v["decisao_id"], []).append({
            "evento_id": e["id"], "tipo": e["tipo"], "data_publicacao": e["data_publicacao"],
            "resultado_novo": v["resultado_novo"],
            "campos_corrigidos": json.loads(v["campos_corrigidos"]) if v["campos_corrigidos"] else {}})
    saida = []
    for l in linhas:
        if l.get("validacao") == "PENDENTE" and l.get("id") in por_decisao:
            l = {**l, "detalhe": dict(l.get("detalhe") or {}), "retificacoes_aplicadas": []}
            l.setdefault("resultado_original", l.get("resultado"))
            indicadores.aplicar_retificacoes(l, por_decisao[l["id"]])
        saida.append(l)
    return saida


def _ligar_eventos(rows: list[dict], eventos: list[dict]) -> list[dict]:
    """Liga os atos validados às linhas que vão ao site e acerta as marcas `semEfeito` (por decisão) e `refeito`."""
    canceladas = {d for e in eventos if e["tipo"] == "TORNADO_SEM_EFEITO" for d in e["decisoes"]}
    refeitos = {a for e in eventos if e["tipo"] != "TORNADO_SEM_EFEITO" for a in e["atos"]}
    for r in rows:
        r["semEfeito"] = r["id"] in canceladas
        r["refeito"] = r["act"] in refeitos
    saida = []
    for e in eventos:
        ligadas = [r["id"] for r in rows if r["id"] in e["decisoes"]]
        ato = next((r["act"] for r in rows if (r["id"] in ligadas if e["decisoes"] else r["act"] in e["atos"])), None)
        if ato is None or not e["data"]:
            continue                            # a publicação original não está no site
        saida.append({"id": e["id"], "act": ato, "suggestedAct": "", "date": e["data"], "type": TIPOS_EVENTO[e["tipo"]],
                      "validation": "conferido", "decisoesVinculadas": ligadas,
                      "ref": e.get("ref") if _REF_ATO.fullmatch(e.get("ref") or "") else "",
                      "page": e["pagina"] if isinstance(e.get("pagina"), int) and 0 < e["pagina"] < 2000 else None,
                      "url": e["url"].split("#")[0] if _URL_DOE.fullmatch((e.get("url") or "").split("#")[0]) else ""})
    return saida


MESES_APROVADOS = Path(__file__).resolve().parents[2] / "publicacao" / "meses-aprovados.json"


def meses_aprovados(arquivo: Path | None = None) -> set[str]:
    """Meses (AAAA-MM) que a responsável aprovou para o painel oficial. Sem lista, ou lista malfeita, nada é enviado."""
    arq = Path(arquivo or MESES_APROVADOS)
    if not arq.is_file():
        return set()
    meses = json.loads(arq.read_text(encoding="utf-8")).get("meses")
    if not isinstance(meses, list) or any(not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", str(m)) for m in meses):
        raise Recusado("lista de meses aprovados fora do formato AAAA-MM; nada foi enviado")
    return set(meses)


def _limites(meses: set[str]) -> tuple[date, date]:
    ano, mes = map(int, max(meses).split("-"))
    ultimo = date(ano + mes // 12, mes % 12 + 1, 1) - timedelta(days=1)
    return date.fromisoformat(min(meses) + "-01"), min(ultimo, max(date.today(), date.fromisoformat(min(meses) + "-01")))


def exportar(dados, inicio: date | None, fim: date | None, saida, meses: set[str] | None = None) -> dict:
    if meses is not None:
        if not meses:
            raise Recusado("nenhum mês aprovado pela responsável; nada foi gerado")
        inicio, fim = _limites(meses)
    from ..nucleo.banco import Banco
    from ..painel import indicadores
    pasta = Path(dados)
    confirmadas = concordancia.confirmadas(pasta / "observatorio.sqlite3", meses=meses)
    if confirmadas is None:
        raise Recusado("a conferência das leituras ainda não rodou; rode conferir-leituras antes")
    # 03/12/2026 (responsável): "publique o site com 0. Na medida que ler e reler e der o ok pra tudo, o número
    # atualiza". Conferência rodou e nada confirmou ainda: o pacote sai vazio (estado honesto), nunca com dúvida.
    banco = Banco(pasta / "observatorio.sqlite3")
    try:
        linhas, vistos = [], set()
        for escopo in ("conferido", "pendente"):            # conferidas pela GEDIV e ainda em conferência
            for l in indicadores.painel(banco, {"escopo": escopo}, indicadores.GERENCIA_PERFIL)["linhas"]:
                if l.get("id") not in vistos:
                    vistos.add(l.get("id"))
                    linhas.append(l)
        # As canceladas já saem dos totais da base; aqui voltam só para o cartão "Sem efeito".
        for l in indicadores.painel(banco, {"escopo": "conferido", "cartao": "sem_efeito"}, indicadores.GERENCIA_PERFIL)["linhas"]:
            if l.get("id") not in vistos:
                vistos.add(l.get("id"))
                linhas.append(l)
        eventos = eventos_validados(banco, linhas)
        linhas = retificar_pendentes(banco, linhas)
    finally:
        banco.fechar()
    pacote = montar(uma_vez(linhas), confirmadas, inicio, fim, concordancia.datas_da_primeira_publicacao(pasta),
                    eventos, meses)
    resumo = validar(pacote)
    destino = Path(saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_text(json.dumps(pacote, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    temporario.replace(destino)
    resumo.update(arquivo=str(destino), retidas_sem_consenso=pacote["retidas_sem_consenso"],
                  deferidos=sum(r.get("merit") == "deferido" and not r["semEfeito"] for r in pacote["rows"]),
                  indeferidos=sum(r.get("merit") == "indeferido" and not r["semEfeito"] for r in pacote["rows"]),
                  sem_efeito=sum(bool(r["semEfeito"]) for r in pacote["rows"]))
    return resumo
