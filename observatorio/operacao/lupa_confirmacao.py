"""Confirmação automática com a lupa (03/12/2026): estrutura da resenha + voto de duas famílias de leitores.

Por que mudar a regra de hoje (regra 1.1, unanimidade): hoje UM leitor que erra sozinho (quase sempre o
``ocr_psm6``, 1.282 decisões na base de teste) segura a decisão, mesmo com todos os outros de acordo. Ao mesmo tempo,
a unanimidade não percebe erros que todos os leitores repetem (cargo colado no nome, campos trocados), porque cada
leitor só procura o valor "em qualquer ponto da página".

Regra nova, para cada decisão:
1. a lupa (``observatorio.leitura.lupa``) relê a linha da tabela coluna por coluna e confere formato, mesma linha,
   matemática, hierarquia (SEAD > DEREH > GEDIV) e lei; se qualquer conferência falha, a decisão fica retida;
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
FAMILIA_IMAGEM = {"ocr", "ocr_psm6"}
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
    """``texto_invalido``: leitores da camada de texto declarados inválidos NAQUELA página pela regra da leitura
    inválida (concordancia). Se todos os da família de texto caíram, valem só os dois leitores da imagem, e os DOIS
    têm de concordar."""
    if falhas_estrutura:
        return RETIDA_LUPA
    if leitores is None:
        return SEM_VOTO
    div = divergencias or {}
    regras = [x for k, v in div.items() if k not in CAMPOS for x in (v or [])]
    if any(r in REGRAS_QUE_RETEM for r in regras):
        return RETIDA_REGRA
    lidos = set(leitores)
    texto_valido = (lidos & FAMILIA_TEXTO) - set(texto_invalido)
    for campo in CAMPOS:
        a_favor = lidos - set(div.get(campo) or [])
        if texto_valido:
            if not (a_favor & texto_valido and a_favor & FAMILIA_IMAGEM):
                return RETIDA_LEITORES
        elif not FAMILIA_IMAGEM <= a_favor:
            return RETIDA_LEITORES
    return CONFIRMADA


def avaliar(banco_caminho: str | Path) -> dict:
    """{decisao_id: (layout, situação, [motivos])} para todas as decisões vigentes."""
    out = {}
    uri = f"file:{Path(banco_caminho).as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        con.row_factory = sqlite3.Row
        tem_consenso = bool(con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone())
        invalidos, pagina_de = K._leitores_invalidos_por_pagina(con) if tem_consenso else ({}, {})
        juncao = ("LEFT JOIN consenso k ON k.decisao_id = d.id" if tem_consenso else "")
        campos_k = (", k.leitores, k.divergencias" if tem_consenso else ", NULL AS leitores, NULL AS divergencias")
        for r in con.execute(
                "SELECT d.id, d.trecho, a.eixo, a.modalidade, a.subcategoria, a.data_publicacao, a.texto AS ato_texto"
                f"{campos_k} FROM decisao d JOIN ato a ON a.id = d.ato_id {juncao} WHERE d.vigente = 1"):
            layout = L.layout_de(r["eixo"], r["modalidade"], r["subcategoria"], r["trecho"])
            linha = L.reler(layout, r["trecho"], r["data_publicacao"])
            falhas = (linha.falhas + L.conferir_hierarquia(r["ato_texto"], r["eixo"], r["subcategoria"])
                      + L.conferir_lei(r["ato_texto"], r["eixo"], r["data_publicacao"]))
            try:
                leitores = json.loads(r["leitores"]) if r["leitores"] else None
                div = json.loads(r["divergencias"] or "{}")
            except ValueError:
                leitores, div = None, {}
            ruins = invalidos.get(pagina_de.get(r["id"]), set())
            out[r["id"]] = (layout, situacao(linha, falhas, leitores, div, ruins), falhas)
    return out


def confirmadas(banco_caminho: str | Path) -> set[str]:
    """Ids que passam na lupa + duas famílias + regras, já descontada a trava do nº da resenha (D-45)."""
    ids = {i for i, (_, s, _) in avaliar(banco_caminho).items() if s == CONFIRMADA}
    uri = f"file:{Path(banco_caminho).as_posix()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as con:
        return ids - K._barradas_pela_resenha(con, ids)


def relatorio(banco_caminho: str | Path) -> str:
    """Comparação regra de hoje x regra com a lupa, por modelo de resenha. Só contagens."""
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
              f"Passam hoje mas a lupa barra (erro que hoje passaria): {len((hoje_sem_trava & set(av)) - novas_sem_trava)}", "",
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
