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
from datetime import date, datetime, timezone
from pathlib import Path

from . import concordancia
from .preliminar import CAMPOS as CAMPOS_PRELIMINAR, EIXOS_NO_AR, Recusado, detalhe_seguro, fora_do_painel

VERSAO = "publico-2026.12.02"
ESTADO = "PUBLICO"
VISIVEIS = 2                                       # dígitos finais da matrícula que aparecem
CAMPOS = CAMPOS_PRELIMINAR + ("server", "registration", "cargo")
VAZIOS = ("lotacao", "evidence", "revisor", "revisadoEm", "justificativa", "preliminaryReview", "levelNote",
          "dateExpediente", "resultadoOriginal", "origemTempo")
EXTRAS_PERMITIDOS = {"detalhe", "retificacoesAplicadas", "conflitoAberto"}
_MASCARA = re.compile(r"^(?:\*{5}\d{%d})?$" % VISIVEIS)
PROIBIDOS = (
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "CPF"),
    (re.compile(r"\b\d{3}\.?\d{3}-\d\b|\b\d{5,6}-\d\b"), "matrícula completa"),
    (re.compile(r"[A-Za-z]:[\\/]+(?:Users|GEDIV)[\\/]+", re.I), "caminho local"),
    (re.compile(r"/api/pdf/"), "rota de PDF privado"),
    (re.compile(r"\.(?:sqlite3?|gedivbak)\b"), "banco ou backup"),
)
_PROCESSO = re.compile(r"^(?:[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d+|[\d./-]{0,40})$")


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
    for r in pacote["rows"]:
        extras = set(r) - set(CAMPOS) - set(VAZIOS) - EXTRAS_PERMITIDOS
        if extras:
            raise Recusado(f"campos não permitidos: {sorted(extras)}")
        if any(r.get(c) for c in VAZIOS):
            raise Recusado("campo que não vai ao site está preenchido (lotação, trecho, revisão)")
        if not _MASCARA.match(r.get("registration") or ""):
            raise Recusado("matrícula fora da máscara publicada")
        if re.search(r"\d", r.get("server") or "") or re.search(r"\d{5}", r.get("cargo") or ""):
            raise Recusado("nome ou cargo com números (possível matrícula colada)")
        if not _PROCESSO.match(r.get("process") or ""):
            raise Recusado("processo em formato inesperado")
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
           datas_originais: dict[str, str] | None = None) -> dict:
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
        if not d or not inicio <= date.fromisoformat(d) <= fim:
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
            "rows": rows, "events": []}


def exportar(dados, inicio: date | None, fim: date | None, saida) -> dict:
    from ..nucleo.banco import Banco
    from ..painel import indicadores
    pasta = Path(dados)
    confirmadas = concordancia.confirmadas(pasta / "observatorio.sqlite3")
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
    finally:
        banco.fechar()
    pacote = montar(uma_vez(linhas), confirmadas, inicio, fim, concordancia.datas_da_primeira_publicacao(pasta))
    resumo = validar(pacote)
    destino = Path(saida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_text(json.dumps(pacote, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    temporario.replace(destino)
    resumo.update(arquivo=str(destino), retidas_sem_consenso=pacote["retidas_sem_consenso"],
                  deferidos=sum(r.get("merit") == "deferido" for r in pacote["rows"]),
                  indeferidos=sum(r.get("merit") == "indeferido" for r in pacote["rows"]))
    return resumo
