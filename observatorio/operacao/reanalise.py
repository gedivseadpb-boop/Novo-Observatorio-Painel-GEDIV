"""Reanálise automática do que não teve consenso na leitura múltipla (decisão de 02/12/2026: sem revisão manual).

Para cada decisão que não ficou CONFIRMADA em ``concordancia``, sem passo humano e só no computador da responsável:

1. **Novas leituras**: a página é lida de novo por todos os leitores independentes e por OCR em resolução maior
   (400 dpi, duas segmentações). Cada campo precisa ser achado pela MAIORIA das leituras com texto.
2. **Planilha interna** (``Base_BI``, opcional): se o processo está lá, matrícula e nº da resenha têm de bater.
   Divergência com a planilha nunca é confirmada.
3. **Leitura por IA** (opcional, ``--comando`` ou ``GEDIV_IA_COMANDO``): o texto da página vai a um assistente de IA
   que já roda no computador (ex.: Claude Code em modo não interativo, ``claude -p``), ``votos`` vezes,
   independentemente. Todas as respostas têm de devolver os mesmos valores que o robô extraiu.

Só vira ``CONFIRMADA_REANALISE`` (e entra no painel) quando as três condições aplicáveis concordam. O resto vira
``CASO_DIFICIL`` e vai para ``casos-dificeis/casos-dificeis-PRIVADO.csv`` (fica só no computador), com data, resenha,
página, link oficial, o campo em dúvida e o trecho marcado com « ». Sem comando de IA configurado, o que não confirmar
com as releituras e a planilha fica ``AGUARDA_IA`` (e o PDF não é apagado), para ser reanalisado quando houver.

A IA nunca corrige dado sozinha: se ela achar outro valor, a decisão fica fora do painel como caso difícil.

    python -m observatorio.operacao reanalisar --dados C:\\GEDIV\\dados [--planilha Base_BI.xlsx] [--comando "claude -p"]
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path

from ..nucleo import banco as B
from ..nucleo.acervo import Acervo
from ..painel.exportacao import csv as _csv
from . import avisos
from . import concordancia as K

PASTA_CASOS = "casos-dificeis"
ARQUIVO_CASOS = "casos-dificeis-PRIVADO.csv"
_LIMITE_TEXTO = 15000
_ROTULOS = {"processo": "processo", "matricula": "matrícula", "servidor": "nome"}

PERGUNTA = """Você é um conferente do Diário Oficial do Estado da Paraíba. Abaixo está o texto de UMA página, lido por \
programas diferentes (podem ter erros de leitura; compare as versões). Encontre a decisão do servidor indicado e \
copie os dados EXATAMENTE como impressos na página. Se um dado não existir na página, deixe "".
Responda SOMENTE com um JSON numa linha: {{"processo": "", "matricula": "", "servidor": "", "resultado": ""}}
(resultado: DEFERIDO ou INDEFERIDO).

Servidor procurado (pode estar com erro): nome "{nome}", processo "{processo}", matrícula "{matricula}".

{leituras}"""


def _ocr_alto(caminho: Path, numero: int, config: str) -> str:
    import pypdfium2 as pdfium
    documento = pdfium.PdfDocument(str(caminho))
    try:
        imagem = documento[numero - 1].render(scale=400 / 72).to_pil()
    finally:
        documento.close()
    return K.ocr_pagina(imagem, config)


def releituras(caminho: Path, numero: int, pagina_ocr: bool) -> dict[str, str]:
    usar_ocr = K.ocr_disponivel()
    textos, _ = K.ler_independente(caminho, numero, pagina_ocr, usar_ocr)
    if usar_ocr:
        for nome, config in (("ocr_400_psm4", "--psm 4"), ("ocr_400_psm6", "--psm 6")):
            try:
                t = _ocr_alto(caminho, numero, config)
            except Exception as erro:          # a reanálise segue com as outras leituras
                avisos.avisar(f"leitura {nome} da reanálise falhou ({type(erro).__name__})")
                continue
            if len(t.strip()) >= 30:
                textos[nome] = t
    return textos


def maioria(campo: str, valor: str, textos: dict[str, str]) -> bool:
    if not textos:
        return False
    return sum(K.achar(campo, valor, t) for t in textos.values()) * 2 > len(textos)


def _igual(campo: str, a: str, b: str) -> bool:
    if campo == "servidor":
        return K._palavras(a) == K._palavras(b)
    return K._codigo(a) == K._codigo(b)


def _json(texto: str) -> dict | None:
    for m in re.finditer(r"\{[^{}]*\}", texto or ""):
        try:
            v = json.loads(m.group(0))
        except ValueError:
            continue
        if isinstance(v, dict) and "servidor" in v:
            return v
    return None


def perguntar_ia(comando: str, decisao: dict, textos: dict[str, str]) -> dict | None:
    leituras = "\n\n".join(f"=== leitura {i}: {nome} ===\n{t[:_LIMITE_TEXTO]}"
                           for i, (nome, t) in enumerate(textos.items(), 1))
    pergunta = PERGUNTA.format(nome=decisao.get("servidor") or "", processo=decisao.get("processo") or "",
                               matricula=decisao.get("matricula") or "", leituras=leituras)
    try:
        r = subprocess.run(shlex.split(comando, posix=os.name != "nt"), input=pergunta.encode("utf-8"),
                           capture_output=True, timeout=float(os.environ.get("GEDIV_IA_TEMPO", "300")))
    except (OSError, subprocess.SubprocessError):
        return None
    return _json(r.stdout.decode("utf-8", "replace")) if r.returncode == 0 else None


def ia_concorda(respostas: list[dict | None], decisao: dict) -> bool:
    if not respostas or any(r is None for r in respostas):
        return False
    for campo in K.CAMPOS:
        valor = (decisao.get(campo) or "").strip()
        for r in respostas:
            lido = str(r.get(campo) or "").strip()
            if (valor or lido) and not _igual(campo, valor, lido):
                return False
    return True


def _planilha(arquivo: str | Path | None) -> dict[str, dict] | None:
    if not arquivo:
        return None
    from . import conferencia_planilha as P
    return {P.chave_processo(g["processo"]): g for g in P.ler_gabarito(arquivo)}


def planilha_concorda(gabarito: dict[str, dict] | None, d: dict) -> bool | None:
    """None: sem planilha ou processo fora dela. False: a planilha diz outra coisa."""
    if gabarito is None:
        return None
    from . import conferencia_planilha as P
    g = gabarito.get(P.chave_processo(d.get("processo") or ""))
    if not g:
        return None
    if g.get("matricula") and K._codigo(g["matricula"]) != K._codigo(d.get("matricula") or ""):
        return False
    if g.get("resenha") and P._resenha(g["resenha"]) and P._resenha(g["resenha"]) != P._resenha(d.get("numero") or ""):
        return False
    return True


def trecho_marcado(d: dict, campo: str) -> str:
    texto = re.sub(r"\s+", " ", d.get("trecho") or d.get("texto_principal") or "")
    valor = (d.get(campo) or "").strip()
    if valor:
        i = texto.upper().find(valor.upper())
        if i >= 0:
            return f"{texto[max(0, i - 80):i]}«{texto[i:i + len(valor)]}»{texto[i + len(valor):i + len(valor) + 80]}"
    return texto[:240]


def _pendentes(con) -> list[dict]:
    return [dict(r) for r in con.execute(
        "SELECT c.decisao_id AS id, c.situacao, c.divergencias, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, "
        "d.trecho, a.numero, a.data_publicacao, g.texto AS texto_principal, g.metodo, "
        "(SELECT MIN(p.url) FROM publicacao p WHERE p.sha256 = d.sha256) AS url "
        "FROM consenso c JOIN decisao d ON d.id = c.decisao_id JOIN ato a ON a.id = d.ato_id "
        "LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
        "WHERE c.versao = ? AND c.situacao <> 'CONFIRMADA' AND (c.ia_situacao IS NULL OR c.ia_situacao = 'AGUARDA_IA') "
        "ORDER BY a.data_publicacao, d.pagina", (K.VERSAO,))]


def reanalisar(dados: str | Path, planilha: str | Path | None = None, comando: str | None = None,
               votos: int = 2, limite: int | None = None) -> dict:
    pasta = Path(dados)
    comando = comando or os.environ.get("GEDIV_IA_COMANDO") or None
    planilha = planilha or os.environ.get("GEDIV_PLANILHA_BI") or None
    gabarito = _planilha(planilha)
    banco, acervo = B.Banco(pasta / "observatorio.sqlite3"), Acervo(pasta / "acervo")
    contagem: Counter = Counter()
    try:
        banco.con.row_factory = sqlite3.Row
        # O que as outras provas da conferência já liberam não está em dúvida, e a marca gravada aqui desligaria essas provas.
        provadas = K._avaliar(banco.con)[0]
        pendentes = [d for d in _pendentes(banco.con) if d["id"] not in provadas]
        pendentes = pendentes[:limite] if limite else pendentes
        for d in pendentes:
            caminho = acervo.caminho(d["sha256"])
            textos = releituras(caminho, int(d["pagina"]), "OCR" in (d["metodo"] or "")) if caminho.is_file() else {}
            if d["texto_principal"]:
                textos = {"leitor_principal": d["texto_principal"], **textos}
            presentes = [c for c in K.CAMPOS if (d.get(c) or "").strip()]
            leituras_ok = len(textos) >= K.MINIMO_LEITURAS and all(maioria(c, d[c], textos) for c in presentes)
            plan = planilha_concorda(gabarito, d)
            respostas = [perguntar_ia(comando, d, textos) for _ in range(max(1, votos))] if comando and textos else []
            ia = ia_concorda(respostas, d) if respostas else None
            if plan is not False and leituras_ok and (ia is True or (ia is None and plan is True and d["situacao"] not in ("INCOMPLETA", "ALERTA"))):
                novo = "CONFIRMADA_REANALISE"
            elif ia is None and plan is not False and caminho.is_file():
                novo = "AGUARDA_IA"
            else:
                novo = "CASO_DIFICIL"
            contagem[novo] += 1
            with banco.con:
                banco.con.execute("UPDATE consenso SET ia_situacao = ?, ia_votos = ?, ia_em = ? WHERE decisao_id = ?",
                                  (novo, len(respostas), B.agora(), d["id"]))
        casos = _gravar_casos(pasta, banco.con)
    finally:
        banco.fechar()
    return {"reanalisadas": sum(contagem.values()), "resultado": dict(contagem), "ia_configurada": bool(comando),
            "votos_por_decisao": votos if comando else 0, "planilha_usada": gabarito is not None,
            "casos_dificeis_no_arquivo": casos}


def _gravar_casos(pasta: Path, con) -> int:
    linhas = [["data", "resenha", "pagina", "link_oficial", "campo_em_duvida", "leitores_que_nao_acharam", "trecho_marcado"]]
    for d in con.execute(
            "SELECT c.divergencias, d.pagina, d.processo, d.matricula, d.servidor, d.trecho, a.numero, a.data_publicacao, "
            "(SELECT MIN(p.url) FROM publicacao p WHERE p.sha256 = d.sha256) AS url "
            "FROM consenso c JOIN decisao d ON d.id = c.decisao_id JOIN ato a ON a.id = d.ato_id "
            "WHERE c.versao = ? AND c.ia_situacao = 'CASO_DIFICIL' ORDER BY a.data_publicacao, d.pagina", (K.VERSAO,)):
        d = dict(d)
        div = json.loads(d["divergencias"] or "{}") or {"servidor": []}
        for campo, leitores in div.items():
            linhas.append([d["data_publicacao"] or "", d["numero"] or "", str(d["pagina"]), d["url"] or "",
                           _ROTULOS.get(campo, campo), ", ".join(leitores), trecho_marcado(d, campo)])
    destino = pasta / PASTA_CASOS / ARQUIVO_CASOS
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_bytes(_csv(linhas))
    temporario.replace(destino)
    return len(linhas) - 1
