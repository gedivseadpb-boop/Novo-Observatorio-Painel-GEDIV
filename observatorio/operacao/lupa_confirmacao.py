"""Confirmação automática com a lupa (03/12/2026): estrutura da resenha + voto de duas famílias de leitores.

Por que mudar a regra de hoje (regra 1.1, unanimidade): hoje UM leitor que erra sozinho (quase sempre o
``ocr_psm6``, 1.282 decisões na base de teste) segura a decisão, mesmo com todos os outros de acordo. Ao mesmo tempo,
a unanimidade não percebe erros que todos os leitores repetem (cargo colado no nome, campos trocados), porque cada
leitor só procura o valor "em qualquer ponto da página".

Regra nova, para cada decisão:
1. a lupa (``observatorio.leitura.lupa``) relê a linha da tabela coluna por coluna e confere formato, mesma linha,
   matemática e hierarquia (SEAD > DEREH > GEDIV); se qualquer conferência falha, a decisão fica retida;
2. processo, matrícula e nome têm de ser achados por pelo menos UM leitor da camada de texto (pypdf, pdfium,
   pdftotext) E por pelo menos UM leitor da imagem (ocr, ocr_psm6): duas famílias independentes concordando;
3. as regras do classificador continuam valendo (mesmo processo com outra matrícula, nome diferente para a mesma
   matrícula, pendência do classificador): qualquer uma delas retém;
4. a trava do número da resenha (D-45) continua valendo depois de tudo.

Só leitura: nada é gravado no banco. O relatório tem só contagens (sem nome, matrícula ou processo).
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from ..leitura import lupa as L
from . import concordancia as K

FAMILIA_TEXTO = {"pypdf", "pdfium", "pdftotext"}
TESSERACT = {"ocr", "ocr_psm6"}
SEGUNDO_MOTOR = "paddle"                     # segundo motor de OCR (segundo_leitor.py)
FAMILIA_IMAGEM = TESSERACT | {SEGUNDO_MOTOR}
CAMPOS = ("processo", "matricula", "servidor")
REGRAS_QUE_RETEM = ("mesmo processo com outra matrícula", "nome diferente em outra publicação da mesma matrícula",
                    "pendência do classificador")

CONFIRMADA = "confirmada"
RETIDA_LUPA = "retida pela lupa"
RETIDA_REGRA = "retida por regra do classificador"
RETIDA_LEITORES = "leitores não concordam"
SEM_VOTO = "ainda sem conferência das leituras"


def situacao(linha, falhas_estrutura: list[str], leitores: list[str] | None, divergencias: dict | None,
             texto_invalido: set[str] = frozenset()) -> str:
    """Cada campo (processo, matrícula, nome) precisa de duas confirmações independentes:

    - camada de texto funcionando na linha: um leitor da camada de texto E um leitor da imagem a favor;
    - camada de texto ausente, declarada inválida na página (``texto_invalido``) ou sem achar NENHUM dos três campos
      da linha: DOIS leitores da imagem a favor (Tesseract nas duas segmentações, ou Tesseract + o segundo motor);
    - camada de texto presente mas sem achar NENHUM dos três campos da linha (texto do PDF com lixo só naquela
      linha): os DOIS MOTORES diferentes a favor (Tesseract + o segundo motor), não basta o Tesseract duas vezes.

    Um leitor da camada de texto que acha um campo e não acha outro da mesma linha é divergência real: retém.
    Se o segundo motor leu a página e NÃO achou algum campo na mesma linha, retém (ele é o único que confere a linha
    e o único motor diferente do Tesseract, que em página de OCR é o mesmo motor do leitor principal)."""
    if falhas_estrutura:
        return RETIDA_LUPA
    if leitores is None:
        return SEM_VOTO
    div = divergencias or {}
    regras = [x for k, v in div.items() if k not in CAMPOS for x in (v or [])]
    if any(r in REGRAS_QUE_RETEM for r in regras):
        return RETIDA_REGRA
    lidos = set(leitores)
    if SEGUNDO_MOTOR in lidos and any(SEGUNDO_MOTOR in (div.get(c) or []) for c in CAMPOS):
        return RETIDA_LEITORES
    texto_valido = (lidos & FAMILIA_TEXTO) - set(texto_invalido)
    presentes = [c for c in CAMPOS if div.get(c) != ["ausente"]]
    linha_sem_texto = bool(texto_valido) and not any(texto_valido - set(div.get(c) or []) for c in presentes)
    for campo in CAMPOS:
        a_favor = lidos - set(div.get(campo) or [])
        if linha_sem_texto:
            if not (SEGUNDO_MOTOR in a_favor and a_favor & TESSERACT):
                return RETIDA_LEITORES
        elif texto_valido:
            if not (a_favor & texto_valido and a_favor & FAMILIA_IMAGEM):
                return RETIDA_LEITORES
        elif len(a_favor & FAMILIA_IMAGEM) < 2:
            return RETIDA_LEITORES
    return CONFIRMADA


def _ler(con, extra: dict) -> dict:
    """Uma passada por todas as decisões vigentes: {id: dict(layout, linha, falhas, situacao, proposta_nome)}."""
    from . import segundo_leitor as S
    tem_consenso = bool(con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone())
    invalidos, pagina_de = K._leitores_invalidos_por_pagina(con) if tem_consenso else ({}, {})
    juncao = ("LEFT JOIN consenso k ON k.decisao_id = d.id" if tem_consenso else "")
    campos_k = (", k.leitores, k.divergencias" if tem_consenso else ", NULL AS leitores, NULL AS divergencias")
    linhas = [dict(r) for r in con.execute(
        "SELECT d.id, d.ato_id, d.trecho, d.servidor, d.processo, d.matricula, a.eixo, a.modalidade, a.subcategoria, "
        f"a.data_publicacao, a.texto AS ato_texto{campos_k} FROM decisao d JOIN ato a ON a.id = d.ato_id {juncao} "
        "WHERE d.vigente = 1")]
    vocabulario = Counter()
    for r in linhas:
        vocabulario.update(set(L.norm(r["servidor"]).split()))
    # ofício coletivo (ex.: SDS-OFI-2026/02280, Polícia Civil): um processo para várias pessoas da MESMA resenha
    atos_do_processo = defaultdict(set)
    for r in linhas:
        atos_do_processo[L.norm(r["processo"]).replace(" ", "")].add(r["ato_id"])
    out = {}
    for r in linhas:
        layout = L.layout_de(r["eixo"], r["modalidade"], r["subcategoria"], r["trecho"])
        linha = L.reler(layout, r["trecho"], r["data_publicacao"])
        falhas = linha.falhas + L.conferir_hierarquia(r["ato_texto"], r["eixo"], r["subcategoria"])
        try:
            leitores = json.loads(r["leitores"]) if r["leitores"] else None
            div = json.loads(r["divergencias"] or "{}")
        except ValueError:
            leitores, div = None, {}
        proc = L.norm(r["processo"]).replace(" ", "")
        if "-OFI-" in proc and len(atos_do_processo[proc]) == 1 and div.get("regras"):
            div["regras"] = [x for x in div["regras"] if x != "mesmo processo com outra matrícula"]
        votos = extra.get(r["id"], {})
        if leitores is not None and votos:
            leitores = [*leitores, S.NOME]
            for campo in CAMPOS:
                if campo in votos and not votos[campo]:
                    div.setdefault(campo, []).append(S.NOME)
        ruins = invalidos.get(pagina_de.get(r["id"]), set())
        st = situacao(linha, falhas, leitores, div, ruins)
        proposta = L.nome_colado(linha.campos.get("servidor") or r["servidor"], vocabulario)
        if proposta and st == CONFIRMADA:
            # nome possivelmente colado: só o segundo motor (que lê a imagem) decide se é "IGOR WESLLEY" ou "JOSEMARY"
            if votos.get("servidor_separado"):
                linha.campos["servidor"] = proposta
                linha.consertos.append("nome colado separado (confirmado pelo segundo motor)")
            elif not votos.get("servidor"):
                st = RETIDA_LEITORES
        out[r["id"]] = {"layout": layout, "linha": linha, "falhas": falhas, "situacao": st, "proposta_nome": proposta}
    return out


def ler_todas(banco_caminho: str | Path, usar_segundo_leitor: bool = True) -> dict:
    from . import segundo_leitor as S
    extra = S.votos(Path(banco_caminho).parent) if usar_segundo_leitor else {}
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return _ler(con, extra)


def avaliar(banco_caminho: str | Path, usar_segundo_leitor: bool = True) -> dict:
    """{decisao_id: (layout, situação, [motivos])} para todas as decisões vigentes. Com o segundo leitor, o voto dele
    (arquivo à parte, ``segundo_leitor``) entra como mais um leitor da imagem."""
    return {i: (v["layout"], v["situacao"], v["falhas"]) for i, v in ler_todas(banco_caminho, usar_segundo_leitor).items()}


def confirmadas(banco_caminho: str | Path) -> set[str]:
    """Ids que passam na lupa + duas famílias + regras, já descontada a trava do nº da resenha (D-45)."""
    ids = {i for i, (_, s, _) in avaliar(banco_caminho).items() if s == CONFIRMADA}
    uri = f"file:{Path(banco_caminho).as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        return ids - K._barradas_pela_resenha(con, ids)


def relatorio(banco_caminho: str | Path) -> str:
    """Comparação regra de hoje x regra com a lupa, por modelo de resenha. Só contagens."""
    from . import segundo_leitor as S
    av = avaliar(banco_caminho)
    hoje = K.confirmadas(banco_caminho) or set()
    novas = confirmadas(banco_caminho)
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        hoje_sem_trava = K._avaliar(con)[0] if con.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone() else set()
    novas_sem_trava = {i for i, (_, s, _) in av.items() if s == CONFIRMADA}
    por_layout: dict[str, Counter] = defaultdict(Counter)
    motivos: Counter = Counter()
    for i, (layout, s, falhas) in av.items():
        por_layout[layout][s] += 1
        por_layout[layout]["hoje"] += i in hoje
        por_layout[layout]["nova"] += i in novas
        for f in falhas:
            motivos[(layout, f)] += 1
    linhas = ["LUPA DA LEITURA — comparação das regras de confirmação (só contagens, sem dados pessoais)", "",
              f"Decisões vigentes: {len(av)}",
              f"Vão ao painel pela regra de hoje: {len(hoje & set(av))}",
              f"Vão ao painel com a lupa: {len(novas)}",
              f"Antes da trava do nº da resenha (D-45): hoje {len(hoje_sem_trava & set(av))} · com a lupa {len(novas_sem_trava)}",
              f"Passam hoje mas a lupa barra (erro que hoje passaria): {len((hoje_sem_trava & set(av)) - novas_sem_trava)}",
              f"Decisões com voto do segundo motor de OCR: {len(set(S.votos(Path(banco_caminho).parent)) & set(av))}", "",
              "Por modelo de resenha: total | hoje | com a lupa | retidas pela lupa | leitores não concordam"]
    for layout in sorted(por_layout):
        c = por_layout[layout]
        total = sum(v for k, v in c.items() if k not in ("hoje", "nova"))
        linhas.append(f"  {layout}: {total} | {c['hoje']} | {c['nova']} | {c[RETIDA_LUPA]} | {c[RETIDA_LEITORES]}")
    linhas += ["", "Motivos mais comuns da lupa:"]
    linhas += [f"  {v} · {l} · {m}" for (l, m), v in motivos.most_common(20)]
    return "\n".join(linhas)


def gravar(dados: str | Path) -> tuple[Path, str]:
    pasta = Path(dados)
    texto = relatorio(pasta / "observatorio.sqlite3")
    destino = pasta / "diagnostico" / "lupa-leitura.txt"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(texto, encoding="utf-8")
    return destino, texto
