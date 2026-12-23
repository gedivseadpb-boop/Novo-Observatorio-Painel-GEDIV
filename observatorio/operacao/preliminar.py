"""Exportação PRELIMINAR para o site público (D-16): decisões ainda em conferência, de um período autorizado,
sem nenhum dado individual.

    python -m observatorio.operacao exportar-preliminar --inicio 2026-11-01 --fim 2026-11-25 --dados C:\\GEDIV\\dados --saida C:\\GEDIV\\repo\\publicacao\\preliminar.json

Cada decisão vira uma linha só com campos de classificação (data, resenha, página, link oficial, eixo, modalidade,
condição, grupo, serviço, resultado). Nome, matrícula, lotação, cargo, trecho, revisor e justificativa saem vazios;
o número do processo é trocado por um código sequencial ("P-0001"), só para contar processos distintos.
O arquivo passa por uma verificação fechada (lista de campos permitidos + padrões de CPF, matrícula e processo) e,
se passar, pode ir ao repositório: o site o publica com o aviso "PRELIMINAR · em conferência".
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

VERSAO = "preliminar-2026.11.28"
CAMPOS = ("id", "act", "resenha_id", "date", "resenha", "orgao", "actType", "natureza", "axis", "modality", "condition",
          "group", "groupCanonical", "groupExpression", "groupLabel", "groupPendingConfirmation", "category", "merit",
          "validation", "page", "url", "process", "levelFrom", "levelTo", "levelTransition", "levelStatus",
          "levelLabel", "levelReason", "refeito", "semEfeito", "sourceMention")
VAZIOS = ("server", "registration", "lotacao", "cargo", "evidence", "revisor", "revisadoEm", "justificativa",
          "preliminaryReview", "levelNote", "dateExpediente", "resultadoOriginal", "origemTempo")
# "detalhe" só leva a evolução de nível/classe (A–F, I–X, NÍVEL n), que não identifica ninguém.
DETALHE_PERMITIDO = {"classe_anterior", "classe_posterior", "nivel_anterior", "nivel_atual", "evolucao_lida",
                     "classe_anterior_nao_lida"}
_VALOR_DETALHE = re.compile(r"^(?:[A-F]|[IVX]{1,4}|NIVEL \d{1,2}|[A-F] [A-F]|[IVX]{1,4} [IVX]{1,4}|NIVEL \d{1,2} NIVEL \d{1,2})$")


def detalhe_seguro(det) -> dict:
    return {k: v for k, v in (det or {}).items()
            if k in DETALHE_PERMITIDO and (v is True or (isinstance(v, str) and _VALOR_DETALHE.match(v)))}


PROIBIDOS = (
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "CPF"),
    (re.compile(r"\b[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d+"), "número de processo"),
    (re.compile(r"\b\d{3}\.?\d{3}-\d\b|\b\d{5,6}-\d\b"), "matrícula"),
    (re.compile(r"[A-Za-z]:[\\/]+(?:Users|GEDIV)[\\/]+", re.I), "caminho local"),
    (re.compile(r"/api/pdf/"), "rota de PDF privado"),
)


class Recusado(ValueError):
    pass


EVENTO_CAMPOS = ("id", "act", "suggestedAct", "date", "type", "validation", "decisoesVinculadas")


# D-46 (02/12/2026, responsável): por enquanto só os 2 eixos vão ao ar. Nada é apagado do banco.
EIXOS_NO_AR = ("progressao", "tempo")
# D-50 (03/12/2026, responsável: "é só o dashboard desses eixos"): progressão sem Vertical/Horizontal identificado não
# aparece no painel até a leitura identificar a modalidade (volta sozinha). Nada é apagado do banco.
MODALIDADES_NO_AR = ("Vertical", "Horizontal")


def fora_do_painel(r: dict) -> str | None:
    """Motivo para a linha não ir ao painel, ou None se ela pertence aos 2 eixos com classificação completa."""
    if r.get("axis") not in EIXOS_NO_AR:
        return "eixo"
    if r.get("axis") == "progressao" and r.get("modality") not in MODALIDADES_NO_AR:
        return "modalidade"
    return None


def validar(pacote: dict) -> dict:
    """Verificação fechada: só campos permitidos, nada individual, só decisões em conferência do período."""
    if pacote.get("estado") != "PRELIMINAR":
        raise Recusado("estado deve ser PRELIMINAR")
    ini, fim = date.fromisoformat(pacote["periodo"]["inicio"]), date.fromisoformat(pacote["periodo"]["fim"])
    for r in pacote["rows"]:
        extras = set(r) - set(CAMPOS) - set(VAZIOS) - {"detalhe", "retificacoesAplicadas", "conflitoAberto", "pdfNoAcervo", "urlOficial"}
        if extras:
            raise Recusado(f"campos não permitidos: {sorted(extras)}")
        if any(r.get(c) for c in VAZIOS) or r.get("urlOficial") or r.get("pdfNoAcervo"):
            raise Recusado("linha com dado individual preenchido")
        if r.get("detalhe") and r["detalhe"] != detalhe_seguro(r["detalhe"]):
            raise Recusado("detalhe com campo ou valor fora da lista permitida (nível/classe)")
        if not re.fullmatch(r"P-\d{4,6}|", r.get("process") or ""):
            raise Recusado("processo deve estar pseudonimizado (P-0001)")
        if not ini <= date.fromisoformat(r["date"][:10]) <= fim:
            raise Recusado(f"decisão fora do período autorizado: {r['date']}")
        if r.get("validation") != "pendente" or r.get("natureza") != "original":
            raise Recusado("só decisões originais em conferência entram no preliminar")
        if fora_do_painel(r):
            raise Recusado("só os 2 eixos (Progressão Funcional e Tempo de Serviço/Contribuição) vão ao ar por enquanto")
    for ev in pacote.get("events") or []:
        extras_ev = set(ev) - set(EVENTO_CAMPOS)
        if extras_ev:
            raise Recusado(f"campos de evento não permitidos: {sorted(extras_ev)}")
        if ev.get("decisoesVinculadas"):
            raise Recusado("evento preliminar não deve expor decisões individuais")
    if "processos_planilha_total" in pacote:
        tot = pacote["processos_planilha_total"]
        if isinstance(tot, bool) or not isinstance(tot, int) or tot < 0:
            raise Recusado("processos_planilha_total deve ser inteiro não negativo")
    texto = json.dumps(pacote, ensure_ascii=False)
    for padrao, motivo in PROIBIDOS:
        if padrao.search(texto):
            raise Recusado(f"dado proibido encontrado ({motivo})")
    return {"registros": len(pacote["rows"]), "periodo": pacote["periodo"]}


def exportar(dados, inicio: date | None, fim: date | None, saida) -> dict:
    from ..nucleo.banco import Banco
    from ..painel import adaptador, indicadores
    from ..processos import planilha as proc_planilha
    pasta = Path(dados)
    banco = Banco(pasta / "observatorio.sqlite3")
    try:
        proj = indicadores.painel(banco, {"escopo": "pendente"}, indicadores.GERENCIA_PERFIL)
        linhas = proj["linhas"]
        eventos_brutos = proj.get("eventos") or []
    finally:
        banco.fechar()
    arq_proc = pasta / proc_planilha.ARQUIVO_BANCO
    total_planilha = proc_planilha.Processos(arq_proc).resumo()["total"] if arq_proc.is_file() else 0
    datas_validas = sorted({(l.get("data") or "")[:10] for l in linhas if (l.get("data") or "")[:10]})
    if inicio is None:
        inicio = date.fromisoformat(datas_validas[0]) if datas_validas else date.today()
    if fim is None:
        fim = date.fromisoformat(datas_validas[-1]) if datas_validas else date.today()
    rows, pseud = [], {}
    for l in linhas:
        r = adaptador.backend_para_frontend_linha(l)
        d = (r.get("date") or "")[:10]
        if not d or not inicio <= date.fromisoformat(d) <= fim:
            continue
        if r.get("natureza") != "original" or r.get("validation") != "pendente":
            continue
        if fora_do_painel(r):                  # D-46/D-50: só os 2 eixos, progressão com modalidade identificada
            continue
        proc = (r.get("process") or "").strip()
        codigo = pseud.setdefault(proc, f"P-{len(pseud) + 1:04d}") if proc else ""
        limpa = {c: r.get(c) for c in CAMPOS}
        limpa.update({c: "" for c in VAZIOS})
        limpa.update(process=codigo, date=d, detalhe=detalhe_seguro(r.get("detalhe")), retificacoesAplicadas=[], conflitoAberto=False)
        rows.append(limpa)
    _TIPO_EV = {
        "REPUBLICACAO": "Republicação",
        "RETIFICACAO": "Retificação",
        "CORRECAO": "Correção",
        "TORNADO_SEM_EFEITO": "Tornado sem efeito",
    }
    events = []
    for ev in eventos_brutos:
        ed = (ev.get("data_publicacao") or "")[:10]
        if not ed or not inicio <= date.fromisoformat(ed) <= fim:
            continue
        est = ev.get("estado") or "PENDENTE_VINCULACAO"
        if est == "REJEITADO":
            continue
        val_ev = "conferido" if est == "VINCULADO" else "pendente"
        events.append({
            "id": ev.get("id") or "",
            "act": ev.get("ato_original_id") or "",
            "suggestedAct": ev.get("ato_sugerido_id") or "",
            "date": ed,
            "type": _TIPO_EV.get(ev.get("tipo") or "", ev.get("tipo") or ""),
            "validation": val_ev,
            "decisoesVinculadas": [],
        })
    pacote = {"estado": "PRELIMINAR", "versao": VERSAO, "periodo": {"inicio": inicio.isoformat(), "fim": fim.isoformat()},
              "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "processos_planilha_total": int(total_planilha),
              "aviso": "Dados PRELIMINARES, em conferência pela GEDIV: extraídos automaticamente do Diário Oficial e "
                       "ainda não conferidos. Podem mudar. Nenhum dado individual é publicado.",
              "autorizacao": "D-16 (28/11/2026) e D-44 (02/12/2026), responsável pelo projeto", "rows": rows, "events": events}
    resumo = validar(pacote)
    destino = Path(saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(pacote, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    resumo.update(arquivo=str(destino), processos_distintos=len(pseud),
                  processos_planilha_total=int(total_planilha),
                  deferidos=sum(r["merit"] == "deferido" for r in rows),
                  indeferidos=sum(r["merit"] == "indeferido" for r in rows))
    return resumo
