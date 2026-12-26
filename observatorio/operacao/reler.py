"""Relê edições de um período com o leitor atual (mesmo que já estejam como lidas).

    python -m observatorio.operacao reler-edicoes --inicio 2026-04-01 --fim 2026-05-10 --dados C:\\GEDIV\\dados
    python -m observatorio.operacao executar --dados C:\\GEDIV\\dados        (depois: reclassifica o que foi relido)

Serve quando o leitor melhora (ex.: classe em fonte sem mapa de caracteres, 30/11/2026) e as edições antigas precisam
ser lidas de novo. A nova leitura só substitui a antiga se não perder conteúdo (mesma regra de sempre); nada é apagado
do acervo. Só mexe nas edições do período.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path


_RUIM = lambda q: q not in ("OK", "VAZIA")


def mesclar_paginas(antigas, novas) -> tuple[list[dict], list[int]]:
    """Página por página: usa a nova, exceto onde ela PIORA (qualidade boa -> ruim, ou texto que sumiu): ali mantém a antiga.
    Assim uma página que melhorou não é descartada por causa de outra que piorou na mesma edição."""
    velhas = {int(p["numero"]): dict(p) for p in antigas or []}
    saida, mantidas = [], []
    for p in novas:
        v = velhas.get(int(p["numero"]))
        piorou = v is not None and ((not _RUIM(v["qualidade"]) and _RUIM(p["qualidade"]))
                                    or ((v["texto"] or "").strip() and not (p["texto"] or "").strip()))
        if piorou:
            saida.append({k: v.get(k) for k in ("numero", "metodo", "colunas", "texto", "qualidade", "confianca", "palavras")})
            mantidas.append(int(p["numero"]))
        else:
            saida.append(p)
    return saida, mantidas


def reler(dados, inicio: date, fim: date) -> dict:
    from ..leitura import leitor as L
    from ..nucleo.acervo import Acervo
    from ..nucleo.banco import Banco
    pasta = Path(dados)
    banco_arq = pasta / "observatorio.sqlite3"
    if not banco_arq.is_file():
        return {"situacao": "SEM_BANCO"}
    with closing(sqlite3.connect(f"file:{banco_arq.as_posix()}?mode=ro", uri=True)) as con:
        shas = [r[0] for r in con.execute(
            "SELECT DISTINCT sha256 FROM publicacao WHERE sha256 IS NOT NULL AND data_publicacao BETWEEN ? AND ? "
            "ORDER BY data_publicacao", (inicio.isoformat(), fim.isoformat()))]
    banco, acervo = Banco(banco_arq), Acervo(pasta / "acervo")
    resultado = {"situacao": "RELIDO", "periodo": [inicio.isoformat(), fim.isoformat()], "edicoes": len(shas), "comparacao": {}, "erros": 0}
    try:
        for sha in shas:
            try:
                if not acervo.conferir(sha):
                    raise ValueError("arquivo ausente ou adulterado no acervo")
                lido = L.ler_arquivo(acervo.caminho(sha))
            except Exception as e:                       # uma edição ruim não para as outras
                resultado["erros"] += 1
                banco.registrar_leitura(sha, "ERRO", L.VERSAO, [], None, None, f"{type(e).__name__}: {e}"[:300])
                continue
            lido["paginas"], mantidas = mesclar_paginas(banco.paginas(sha), lido["paginas"])
            if mantidas:
                resultado["paginas_antigas_mantidas"] = resultado.get("paginas_antigas_mantidas", 0) + len(mantidas)
            inconsistencias = L.conferir_com_a_origem(lido, banco.origens(sha)) + L.avisos_do_arquivo(lido["paginas"])
            pendencia = inconsistencias or any(p["qualidade"] not in ("OK", "VAZIA") for p in lido["paginas"])
            comparacao = banco.registrar_leitura(sha, "LIDA_COM_PENDENCIAS" if pendencia else "LIDA", L.VERSAO, lido["paginas"],
                                                 lido["numero_edicao"], lido["data_edicao"], None, inconsistencias)
            resultado["comparacao"][comparacao] = resultado["comparacao"].get(comparacao, 0) + 1
    finally:
        banco.fechar()
    resultado["proximo_passo"] = "rode: python -m observatorio.operacao executar --dados <pasta> (reclassifica o que foi relido)"
    return resultado
