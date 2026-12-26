"""Releitor (25/12/2026): segunda leitura das decisões da GEDIV por dois leitores com IA, gratuitos e locais.

Entra só quando é necessário: na decisão que a conferência comum não confirmou sozinha e na que tem célula quebrada em duas linhas, porque
ali os leitores comuns podem cortar o mesmo pedaço e concordar no erro (437/2026, DOE de 02/09/2026). Os modelos (PaddleOCR-VL e, se ele não concordar,
Qwen3-VL; os dois Apache-2.0) rodam no llama.cpp (MIT) na própria máquina: nenhuma página sai dela. Eles recebem só a imagem da linha, sem
saber o que o leitor principal leu. O resultado vai para ``releitor-ia.json``, ao lado da base:

- CONCORDA: processo (ou documento), matrícula e nome saíram iguais;
- CONCORDA_SO_UM: o primeiro leitor discordou e o segundo confirmou;
- CONCORDA_OUTRO_DIARIO: só o nome não bateu, e a mesma matrícula já saiu com esse mesmo nome, confirmado, em outro Diário;
- DIVERGE: nenhum dos dois confirmou, ou há palavra a mais depois da lotação gravada. É aviso para conferir; pode ser erro da IA;
- NAO_LOCALIZADA: a linha não foi achada na figura, nem pela grade nem pela posição das palavras; SEM_LEITURA: a IA não respondeu.

Ele nunca grava valor na base, nunca libera e nunca segura decisão. Sem ``GEDIV_IA_LOCAL`` fica desligado;
``GEDIV_IA_LOCAL_2`` liga o segundo leitor.
"""
from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit
import urllib.request

from .lupa_celula import (PROCURA, RESOLUCAO, _letras, _limpo, colunas, ler_celula, linhas_da_grade, localizar, recortar)

VERSAO = "releitor-ia-4"
_CAMPOS = ("impresso", "matricula", "servidor")
_PEDIDOS = {"GEDIV_IA_LOCAL": "OCR:",
            "GEDIV_IA_LOCAL_2": "Transcreva exatamente o texto desta linha de tabela. Se um caractere estiver ilegível, escreva ?. Não invente."}
_NIVEL = re.compile(r"[IVX]{1,5}|[A-H]|\d{1,2}")
_NUMERO = re.compile(r"\d[\d./-]*")


def endereco(nome: str = "GEDIV_IA_LOCAL") -> str | None:
    valor = os.environ.get(nome, "").rstrip("/")
    if not valor:
        return None
    u = urlsplit(valor)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"{nome} só aceita um programa na própria máquina")
    return valor


def _nome_atravessado(nome: str, cargo: str, lido: str) -> bool:
    """O nome quebrado em duas linhas da tabela sai com o cargo no meio, porque a IA lê atravessado. Todas as palavras do nome têm de estar
    lá, iguais e em ordem; entre elas só passa palavra do cargo da própria linha ou o nível. Qualquer outra pode ser um sobrenome
    que faltou na base, e continua sendo divergência."""
    alvo, do_cargo = [x for x in map(_letras, nome.split()) if x], {x for x in map(_letras, cargo.split()) if x}
    if not alvo or not do_cargo:
        return False
    palavras = [x for x in map(_letras, (lido or "").split()) if x]
    for inicio, palavra in enumerate(palavras):
        if palavra != alvo[0]:
            continue
        falta = 1
        for p in palavras[inicio + 1:]:
            if falta == len(alvo):
                break
            if p == alvo[falta]:
                falta += 1
            elif p not in do_cargo and not _NIVEL.fullmatch(p):
                break
        if falta == len(alvo):
            return True
    return False


def _sobra_depois_do_nome(gravado: dict, lido: str) -> bool:
    """O nome da base com um sobrenome a menos também está contido no que a IA leu. Por isso, a palavra impressa logo depois dele tem de
    ser do cargo, da lotação, um nível ou um número; outra qualquer pode ser o sobrenome que faltou."""
    vizinhos = f"{gravado.get('cargo') or ''} {gravado.get('lotacao') or ''}"
    conhecidas = {x for x in map(_letras, re.split(r"[\s.]+", vizinhos)) if x}
    juntas = [_letras(gravado.get("cargo")), _letras(gravado.get("lotacao"))]
    if not conhecidas:
        return False
    alvo, palavras = [x for x in map(_letras, str(gravado.get("servidor") or "").split()) if x], [x for x in map(_letras, (lido or "").split()) if x]
    for i in range(len(palavras) - len(alvo)):
        if alvo and palavras[i:i + len(alvo)] == alvo:
            p = palavras[i + len(alvo)]
            return not (p in conhecidas or _NIVEL.fullmatch(p) or re.search(r"\d", p) or any(j.startswith(p) or p.startswith(j) for j in juntas if j))
    return False


def _lotacao_cortada(gravado: dict, lido: str) -> bool:
    """A IA leu a lotação gravada e mais uma palavra logo depois, que não é do nome, do cargo, do processo nem a própria lotação repetida."""
    alvo = _letras(gravado.get("lotacao"))
    if len(alvo) < 6:
        return False
    m = re.search(r"[^A-Z0-9]*".join(alvo) + r"[\s.,|]*([A-Z]{3,})\b(?!\s*-)", _limpo(lido))
    vizinhas = {x for x in map(_letras, f"{gravado.get('servidor') or ''} {gravado.get('cargo') or ''}".split()) if x}
    return bool(m) and m[1] not in vizinhas and not alvo.startswith(m[1]) and not _letras(gravado.get("impresso")).startswith(m[1])


def comparar(gravado: dict, lido: str) -> dict:
    """Compara a linha gravada com o texto livre que a IA leu."""
    numeros = {re.sub(r"\D", "", n) for n in _NUMERO.findall(lido or "")}
    letras = _letras(lido)
    faltam, vazios = [], []
    for campo in _CAMPOS:
        valor = str(gravado.get(campo) or "")
        if campo == "servidor":
            chave = _letras(valor)
            achou = (chave in letras or _nome_atravessado(valor, str(gravado.get("cargo") or ""), lido)) and not _sobra_depois_do_nome(gravado, lido)
        else:
            chave = re.sub(r"\D", "", valor)
            achou = chave in numeros
        if not chave:
            vazios.append(campo)
        elif not achou:
            faltam.append(campo)
    if _lotacao_cortada(gravado, lido):
        faltam.append("lotacao")
    if not (lido or "").strip() or len(vazios) == len(_CAMPOS):
        return {"situacao": "SEM_LEITURA", "campos": [], "sem_valor": vazios}
    return {"situacao": "DIVERGE" if faltam else "CONCORDA", "campos": faltam, "sem_valor": vazios}


def ler_na_ia(url: str, figura, pergunta: str = "OCR:") -> str:
    memoria = io.BytesIO()
    figura.convert("RGB").save(memoria, "PNG")
    imagem = "data:image/png;base64," + base64.b64encode(memoria.getvalue()).decode()
    pedido = {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": imagem}}, {"type": "text", "text": pergunta}]}],
              "temperature": 0, "max_tokens": 160}
    abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    r = urllib.request.Request(url + "/v1/chat/completions", json.dumps(pedido).encode(), {"Content-Type": "application/json"})
    with abrir(r, timeout=300) as resposta:
        return json.load(resposta)["choices"][0]["message"]["content"] or ""


def ler_linha(gravado: dict, figura, leitores: list) -> dict:
    """O segundo leitor só é chamado se o primeiro não concordar. Os textos lidos ficam guardados."""
    lidos, resultados = [], []
    for ler in leitores:
        lidos.append(ler(figura))
        resultados.append(comparar(gravado, lidos[-1]))
        if resultados[-1]["situacao"] == "CONCORDA":
            ordem = len(lidos)
            return {**resultados[-1], "situacao": "CONCORDA" if ordem == 1 else "CONCORDA_SO_UM", "por": ordem, "lidos": lidos}
    com_leitura = [r for r in resultados if r["situacao"] == "DIVERGE"]
    return {**(com_leitura or resultados)[0], "lidos": lidos}


def coluna_do_nome(gravado: dict, celulas: list[str]) -> int | None:
    """A célula mais parecida com o nome gravado; serve só para saber onde olhar."""
    from difflib import SequenceMatcher
    nome = _letras(gravado.get("servidor"))
    notas = [SequenceMatcher(None, nome, _letras(t), autojunk=False).ratio() if nome else 0 for t in celulas]
    melhor = max(notas, default=0)
    return notas.index(melhor) if melhor >= 0.6 else None


def reler_nome(gravado: dict, resultado: dict, figura, leitores: list) -> dict:
    """Só o nome divergiu na linha inteira: a célula do nome é lida sozinha. Confirma apenas o nome inteiro, letra por letra."""
    if resultado.get("campos") != ["servidor"]:
        return resultado
    lidos = list(resultado["lidos"])
    for ordem, ler in enumerate(leitores, 1):
        lidos.append(ler(figura))
        nome = " ".join(p for p in lidos[-1].split() if not re.search(r"\d", p))      # a matrícula pode dividir a célula com o nome
        if _letras(nome) == _letras(gravado["servidor"]):
            return {**resultado, "situacao": "CONCORDA_SO_UM", "campos": [], "por": ordem, "lidos": lidos, "achada": "celula do nome"}
    return {**resultado, "lidos": lidos}


def _palavras(figura) -> list[tuple]:
    """Palavras da página com a posição, pelo Tesseract: (texto, x0, y0, x1, y1)."""
    from ..leitura import ocr
    ocr.iniciar_arquivo()                       # o limite de OCR é por página: a releitura completa passa por centenas delas
    r = ocr.dados(figura, config="--psm 11")
    return [(t, x, y, x + w, y + h) for t, x, y, w, h in zip(r["text"], r["left"], r["top"], r["width"], r["height"]) if (t or "").strip()]


def faixas_pelas_palavras(gravado: dict, palavras: list[tuple], largura: int) -> list[tuple]:
    """Tabela sem borda reconhecida: (x0, y0, x1, y1) da linha onde estão impressos o processo e a matrícula, na coluna certa do Diário.
    Vale a linha com mais valores iguais; sem nenhum não há palpite. Empate só vale quando o processo e a matrícula estão nas duas linhas:
    é a mesma tabela impressa mais de uma vez na página (303/2026, DOE de 04/06/2026), e voltam todas as cópias."""
    impresso, matricula = _letras(gravado.get("impresso")), re.sub(r"\D", "", str(gravado.get("matricula") or ""))
    meio, linhas = largura // 2, []
    for texto, x0, y0, x1, y1 in palavras:
        qual = "p" if impresso and _letras(texto) == impresso else "m" if matricula and re.sub(r"\D", "", texto) == matricula else ""
        if not qual:
            continue
        lado, centro = x0 >= meio, (y0 + y1) / 2
        for linha in linhas:
            if linha["lado"] == lado and linha["y0"] <= centro <= linha["y1"]:
                linha["quais"].add(qual)
                break
        else:
            linhas.append({"lado": lado, "y0": y0, "y1": y1, "quais": {qual}})
    melhor = max((len(x["quais"]) for x in linhas), default=0)
    achadas = [x for x in linhas if len(x["quais"]) == melhor]
    if len(achadas) > 1 and melhor < 2:
        return []
    faixas = []
    for a in achadas:
        folga = int((a["y1"] - a["y0"]) * 0.4)
        faixas.append((meio if a["lado"] else 0, max(0, a["y0"] - folga), largura if a["lado"] else meio, a["y1"] + folga))
    return faixas


def faixa_pelas_palavras(gravado: dict, palavras: list[tuple], largura: int) -> tuple | None:
    """A faixa da linha, quando ela é uma só."""
    faixas = faixas_pelas_palavras(gravado, palavras, largura)
    return faixas[0] if len(faixas) == 1 else None


def copias_na_grade(gravado: dict, linhas: list[list[str]]) -> list[int]:
    """Linhas da tabela em que estão impressos o processo e a matrícula da decisão. Mais de uma é a mesma tabela impressa outra vez."""
    impresso, matricula = _letras(gravado.get("impresso")), re.sub(r"\D", "", str(gravado.get("matricula") or ""))
    if not impresso or not matricula:
        return []
    return [n for n, celulas in enumerate(linhas)
            if impresso in {_letras(t) for t in celulas} and matricula in {re.sub(r"\D", "", t or "") for t in celulas}]


def ler_copias(gravado: dict, figuras: list, leitores: list, achada: str = "palavras") -> dict:
    """Impressa mais de uma vez, a linha só é confirmada se todas as cópias forem iguais à base; o que a IA leu fica guardado.
    A posição das palavras é menos segura que a grade: serve para confirmar, nunca para acusar diferença."""
    lidas = [ler_linha(gravado, f, leitores) for f in figuras]
    textos = [t for r in lidas for t in r["lidos"]]
    varias = {"copias": len(lidas)} if len(lidas) > 1 else {}
    ruins = [r for r in lidas if not r["situacao"].startswith("CONCORDA")]
    if ruins and achada == "grade":
        return {**ruins[0], "lidos": textos, "achada": achada, **varias}
    if ruins or not lidas:
        return {"situacao": "NAO_LOCALIZADA", "campos": [], "lidos": textos}
    return {**max(lidas, key=lambda r: r["por"]), "lidos": textos, "achada": achada, **varias}


def reler_pagina(caminho, numero: int, decisoes: list[dict], leitores: list) -> dict[str, dict]:
    from ..leitura.tabela_raster import grades
    from . import olhar_linha as O
    desenhar = O._pagina(caminho, numero)
    linhas = [(colunas(g), f) for g in grades(desenhar(RESOLUCAO), RESOLUCAO, 2) for f in linhas_da_grade(g)]
    primeira = [[ler_celula(recortar(desenhar, c, f, PROCURA)) for c in cs] for cs, f in linhas]
    onde, saida = localizar(decisoes, primeira), {}
    palavras = None
    for d in decisoes:
        n = onde.get(d["id"])
        if n is None:
            copias = [linhas[k] for k in copias_na_grade(d, primeira)]
            if copias:
                figuras = [recortar(desenhar, (min(c[0] for c in cs), max(c[1] for c in cs)), faixa, RESOLUCAO) for cs, faixa in copias]
                saida[d["id"]] = ler_copias(d, figuras, leitores, "grade")
                continue
            if palavras is None:
                palavras = _palavras(desenhar(RESOLUCAO))
            pagina = desenhar(RESOLUCAO)
            saida[d["id"]] = ler_copias(d, [pagina.crop(c) for c in faixas_pelas_palavras(d, palavras, pagina.size[0])], leitores)
            continue
        cs, faixa = linhas[n]
        figura = recortar(desenhar, (min(c[0] for c in cs), max(c[1] for c in cs)), faixa, RESOLUCAO)
        r, coluna = ler_linha(d, figura, leitores), coluna_do_nome(d, primeira[n])
        if coluna is not None and r["situacao"] == "DIVERGE":
            r = reler_nome(d, r, recortar(desenhar, cs[coluna], faixa, RESOLUCAO), leitores)
        saida[d["id"]] = r
    return saida


def nome_confirmado_em_outro_diario(con, ident: str) -> bool:
    """A mesma matrícula, em outro Diário, com o mesmo nome e confirmada pela conferência comum, que não usa IA. Se em algum lugar ela foi
    confirmada com outro nome, não há prova."""
    sha, matricula, servidor = con.execute("SELECT sha256, matricula, servidor FROM decisao WHERE id=?", (ident,)).fetchone() or ("", "", "")
    numero = re.sub(r"\D", "", matricula or "")
    if not numero or not _letras(servidor):
        return False
    nomes = {_letras(n) for m, n in con.execute("SELECT d.matricula, d.servidor FROM decisao d JOIN consenso k ON k.decisao_id=d.id "
                                                "WHERE k.situacao='CONFIRMADA' AND d.sha256<>? AND d.matricula IS NOT NULL", (sha,))
             if re.sub(r"\D", "", m) == numero}
    return nomes == {_letras(servidor)}


def resolver_pelo_historico(con, feito: dict) -> dict:
    return {i: {**v, "situacao": "CONCORDA_OUTRO_DIARIO", "campos": []}
            if v["situacao"] == "DIVERGE" and v["campos"] == ["servidor"] and nome_confirmado_em_outro_diario(con, i) else v
            for i, v in feito.items()}


def que_precisam(con, todas: bool = False) -> list[tuple]:
    """As decisões que a conferência comum não confirmou sozinha e as de célula quebrada; com `todas`, a edição inteira (prova do ano)."""
    return con.execute("SELECT d.id, d.sha256, d.pagina, coalesce(nullif(d.processo,''), json_extract(d.detalhe,'$.numero_documento_impresso')), "
                       "d.matricula, d.servidor, d.cargo, d.lotacao FROM decisao d JOIN ato a ON a.id=d.ato_id "
                       "LEFT JOIN consenso k ON k.decisao_id=d.id WHERE d.vigente=1 AND a.gerencia='GEDIV' AND (? OR coalesce(k.situacao,'')<>'CONFIRMADA' "
                       "OR json_extract(d.detalhe,'$.linha_quebrada') IS NOT NULL) ORDER BY d.sha256, d.pagina", (todas,)).fetchall()


def reler(dados, leitores: list | None = None, todas: bool = False) -> dict:
    """Relê as decisões que precisam (ver ``que_precisam``). Só lê a base; continua de onde parou."""
    from collections import Counter
    pasta = Path(dados)
    if leitores is None:
        ligados = [(endereco(nome), pergunta) for nome, pergunta in _PEDIDOS.items() if endereco(nome)]
        if not ligados:
            return {"situacao": "DESLIGADO"}
        leitores = [lambda figura, u=u, p=p: ler_na_ia(u, figura, p) for u, p in ligados]
    arquivo = pasta / "releitor-ia.json"
    feito = json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.is_file() else {}
    con = sqlite3.connect(f"file:{pasta / 'observatorio.sqlite3'}?mode=ro", uri=True)
    try:
        linhas = que_precisam(con, todas)
    finally:
        con.close()
    paginas: dict[tuple, list] = {}
    for ident, sha, pagina, impresso, matricula, servidor, cargo, lotacao in linhas:
        paginas.setdefault((sha, pagina), []).append(
            {"id": str(ident), "impresso": impresso, "matricula": matricula, "servidor": servidor, "cargo": cargo, "lotacao": lotacao})
    for (sha, pagina), decisoes in paginas.items():
        if all(d["id"] in feito for d in decisoes):
            continue
        achados = next((pasta / "acervo").rglob(f"{sha}*"), None)
        if achados is None:
            continue
        feito.update(reler_pagina(achados, pagina, decisoes, leitores))
        arquivo.write_text(json.dumps(feito, ensure_ascii=False), encoding="utf-8")
    con = sqlite3.connect(f"file:{pasta / 'observatorio.sqlite3'}?mode=ro", uri=True)
    try:
        feito = resolver_pelo_historico(con, feito)
    finally:
        con.close()
    if arquivo.is_file():
        arquivo.write_text(json.dumps(feito, ensure_ascii=False), encoding="utf-8")
    return {"versao": VERSAO, "necessarias": len(linhas), "relidas": len(feito), "situacao": dict(Counter(v["situacao"] for v in feito.values())),
            "campos": dict(Counter(c for v in feito.values() for c in v["campos"]))}
