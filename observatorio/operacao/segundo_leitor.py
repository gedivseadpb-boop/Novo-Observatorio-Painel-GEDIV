"""Segundo leitor de imagem (03/12/2026): o motor de OCR do PaddleOCR, na versão leve RapidOCR (ONNX).

Por quê: nas páginas escaneadas (e nas linhas em que a camada de texto do PDF veio vazia ou com lixo) só o
Tesseract lê a imagem. Os dois leitores de imagem de hoje (``ocr`` e ``ocr_psm6``) são o MESMO motor com duas
segmentações, então não são duas conferências de verdade. O PaddleOCR é outro motor, treinado de outro jeito: quando
ele e o Tesseract leem o mesmo processo, a mesma matrícula e o mesmo nome na página, a leitura está confirmada por
duas máquinas independentes.

Pacote: ``rapidocr_onnxruntime`` (github.com/RapidAI/RapidOCR, Apache-2.0), instalado do PyPI oficial. Os modelos vêm
dentro do pacote: nada é baixado na hora de ler, nada sai do computador.

Lê (1) as decisões que a lupa ainda segura por "leitores não concordam" e (2) TODAS as decisões que a lupa
confirmaria em página lida por OCR, porque ali o leitor principal e o ``ocr`` são o mesmo motor (Tesseract) e podem
errar o mesmo dígito (caso real do gabarito: processo 2026/06810 lido como 2026/05810 por todos). O segundo motor
confere a MESMA LINHA: processo e matrícula na mesma faixa horizontal da página, e o nome nessa linha ou na de baixo
(nome que quebra). Se ele não confirmar, a decisão fica retida. O banco principal é aberto SOMENTE PARA LEITURA. O voto vai para um arquivo à parte (``dados/conferencia/segundo-leitor.sqlite3``) que guarda só quais
campos foram achados (sim/não), nunca o texto lido nem os valores.

    python -m observatorio.operacao segundo-leitor --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import json
import sqlite3
import time
from collections import Counter
from contextlib import closing
from pathlib import Path

from ..nucleo.acervo import Acervo
from . import concordancia as K

NOME = "paddle"
VERSAO = "rapidocr-1"
ARQUIVO = Path("conferencia") / "segundo-leitor.sqlite3"

_motor = None


def disponivel() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


def _ler_imagem(imagem) -> list[tuple[float, float, float, str]]:
    """Blocos de texto da página: (x esquerdo, y do centro, altura, texto)."""
    global _motor
    if _motor is None:
        from rapidocr_onnxruntime import RapidOCR
        _motor = RapidOCR()
    import numpy as np
    resultado, _ = _motor(np.array(imagem.convert("RGB")))
    blocos = []
    for caixa, texto, *_ in resultado or []:
        ys = [p[1] for p in caixa]
        blocos.append((min(p[0] for p in caixa), (min(ys) + max(ys)) / 2, max(ys) - min(ys), texto))
    return blocos


def ler_pagina(caminho: Path, numero: int) -> list[tuple[float, float, float, str]]:
    return _ler_imagem(K._imagem(caminho, numero))


def _juntar(blocos) -> str:
    return " ".join(b[3] for b in sorted(blocos, key=lambda b: (round(b[1] / max(b[2], 1)), b[0])))


def votos_achados(decisao: dict, blocos) -> dict[str, bool]:
    """{campo: achou?} só para os campos que a decisão tem. ``blocos`` vem de ``ler_pagina`` (ou é um texto, nos
    testes). Com blocos, vale só a MESMA LINHA: em volta de cada bloco onde está o processo (ou a matrícula, se a
    decisão não tem processo), a matrícula tem de estar na mesma faixa e o nome nela ou na linha de baixo/de cima."""
    campos = [c for c in K.CAMPOS if (decisao.get(c) or "").strip()]
    if isinstance(blocos, str):
        return {c: K.achar(c, decisao[c], blocos) for c in campos}
    if not campos:
        return {}
    ancora = "processo" if "processo" in campos else campos[0]
    melhor = {c: False for c in campos}
    for b in blocos:
        if not K.achar(ancora, decisao[ancora], b[3]):
            continue
        h = max(b[2], 1)
        linha = [o for o in blocos if abs(o[1] - b[1]) <= 0.6 * h]
        vizinha = [o for o in blocos if abs(o[1] - b[1]) <= 1.7 * h]
        achou = {c: K.achar(c, decisao[c], _juntar(vizinha if c == "servidor" else linha)) for c in campos}
        if sum(achou.values()) > sum(melhor.values()):
            melhor = achou
        if all(achou.values()):
            break
    return melhor


def _abrir_votos(pasta: Path) -> sqlite3.Connection:
    destino = pasta / ARQUIVO
    destino.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(destino)
    con.execute("CREATE TABLE IF NOT EXISTS voto (decisao_id TEXT PRIMARY KEY, sha256 TEXT, pagina INTEGER, "
                "versao TEXT, achou TEXT, em TEXT)")
    return con


def votos(dados: str | Path) -> dict[str, dict[str, bool]]:
    """{decisao_id: {campo: achou?}} do segundo leitor; vazio se ele nunca rodou."""
    arquivo = Path(dados) / ARQUIVO
    if not arquivo.exists():
        return {}
    with closing(sqlite3.connect(f"file:{arquivo.as_posix()}?mode=ro", uri=True)) as con:
        return {i: json.loads(a) for i, a in con.execute("SELECT decisao_id, achou FROM voto WHERE versao = ?",
                                                         (VERSAO,))}


def conferir(dados: str | Path, limite: int | None = None, leitor=ler_pagina, aviso=print) -> dict:
    """Lê com o segundo motor as páginas das decisões que a lupa ainda segura por falta de concordância.
    Rodar de novo não refaz o que já foi lido."""
    from . import lupa_confirmacao as LC
    pasta = Path(dados)
    banco = pasta / "observatorio.sqlite3"
    lidas = LC.ler_todas(banco, usar_segundo_leitor=False)
    feitos = set(votos(pasta))
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        todas = [dict(r) for r in con.execute(
            "SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, g.metodo FROM decisao d "
            "LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina WHERE d.vigente = 1 "
            "ORDER BY d.sha256, d.pagina")]
    alvo = set()
    for d in todas:
        v = lidas.get(d["id"])
        if not v:
            continue
        # vota no nome como a lupa o leu (sem o cargo colado), que é o que vai ao painel
        d["servidor"] = v["linha"].campos.get("servidor") or d["servidor"]
        d["proposta_nome"] = v["proposta_nome"]
        if (v["situacao"] == LC.RETIDA_LEITORES or v["proposta_nome"]
                or (v["situacao"] == LC.CONFIRMADA and "OCR" in (d["metodo"] or "").upper())):
            alvo.add(d["id"])
    linhas = [d for d in todas if d["id"] in alvo and d["id"] not in feitos]
    if limite:
        linhas = linhas[:limite]
    acervo = Acervo(pasta / "acervo")
    paginas = sorted({(d["sha256"], int(d["pagina"])) for d in linhas})
    conta: Counter = Counter()
    textos: dict[tuple[str, int], list | None] = {}
    inicio = time.time()
    for n, chave in enumerate(paginas, 1):
        caminho = acervo.caminho(chave[0])
        textos[chave] = None
        if not caminho.is_file():
            conta["paginas_sem_pdf"] += 1
        else:
            try:
                textos[chave] = leitor(caminho, chave[1])
                conta["paginas_lidas"] += 1
            except Exception as e:                   # página corrompida, falta de memória: não vota
                conta[f"erro_{type(e).__name__}"] += 1
        if aviso and (n % 10 == 0 or n == len(paginas)):
            aviso(f"  segundo leitor: {n} de {len(paginas)} páginas ({int(time.time() - inicio)} s)", flush=True)
    with closing(_abrir_votos(pasta)) as out, out:
        for d in linhas:
            texto = textos.get((d["sha256"], int(d["pagina"])))
            if texto is None:
                continue
            achou = votos_achados(d, texto)
            if d.get("proposta_nome"):
                achou["servidor_separado"] = votos_achados(dict(d, servidor=d["proposta_nome"]), texto).get("servidor", False)
            conta["decisoes_conferidas"] += 1
            conta["decisoes_com_tudo_achado"] += all(achou.get(c, True) for c in K.CAMPOS)
            out.execute("INSERT INTO voto VALUES (?,?,?,?,?,datetime('now')) ON CONFLICT (decisao_id) DO UPDATE SET "
                        "sha256 = excluded.sha256, pagina = excluded.pagina, versao = excluded.versao, "
                        "achou = excluded.achou, em = excluded.em",
                        (d["id"], d["sha256"], d["pagina"], VERSAO, json.dumps(achou)))
    conta["decisoes_alvo"] = len(alvo)
    conta["ja_lidas_antes"] = len(alvo & feitos)
    return dict(conta)
