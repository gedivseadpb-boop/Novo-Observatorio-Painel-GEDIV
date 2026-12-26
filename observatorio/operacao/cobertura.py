"""Cobertura (25/12/2026): depois de ler o Diário, o robô confere sozinho se deixou para trás algo que está impresso.

Todo dia entra um Diário diferente, com erro diferente. Por isso a conferência não procura um erro conhecido; ela faz duas perguntas:

1. todo processo ou documento impresso dentro de uma resenha da GEDIV tem destino (decisão daquela resenha ou evento)? O que não tem vai para ``sem_destino``;
2. a página que o leitor principal leu mal, relida por outro motor (RapidOCR, Apache-2.0, na própria máquina), mostra processo que não está
   na base, ou progressão e tempo de serviço numa página sem ato da GEDIV? Se mostra, vai para ``paginas_a_conferir``.

O resultado fica em ``cobertura.json``, ao lado da base. É aviso: nunca grava, libera nem segura decisão. Sem o segundo motor, as páginas
fracas são contadas e ``segundo_leitor`` sai falso; elas nunca são dadas como conferidas.

C32: na rotina diária a base junta todos os dias e o PDF já lido é descartado. O que o segundo motor viu em cada página fraca fica em
``cobertura-memoria.json``: a página é relida uma vez só e comparada todo dia com a base do dia. Página fraca sem PDF que nunca foi relida é
contada em ``paginas_sem_pdf``.
"""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import unicodedata

VERSAO = "cobertura-2"
MEMORIA = "cobertura-memoria.json"
# "SAD-PSE-2099/90001", "SDS-OFI-2099-90001": sigla do órgão, sigla do documento, ano e cinco algarismos. Ano letivo e vigência não são processo.
_IMPRESSO = re.compile(r"[A-Z]{3}[ .-]{0,2}(?:PSE|OFI|PRC|MEM|DES|REQ|CIN)[ .-]{0,2}(20\d\d)[ /.-]{0,2}(\d{5})(?!\d)")
_ASSUNTO = re.compile(r"PROCESSOS?\s+DE\s+(?:PROGRESSAO\s+FUNC|ABONO\s+DE\s+PERMAN|(?:DES)?AVERBACAO|ANOTACAO\s+DE\s+TEMPO|(?:CONCESSAO\s+DE\s+)?LICENCA\s+ESPECIAL)")
_BOAS = ("OK", "VAZIA")
_motor = None


def _limpo(texto) -> str:
    return unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().upper()


def impressos(texto) -> set[str]:
    return {f"{ano}/{numero}" for ano, numero in _IMPRESSO.findall(_limpo(texto))}


def ler_figura(figura) -> str:
    """O texto da figura inteira pelo segundo motor."""
    global _motor
    import numpy as np
    if _motor is None:
        from rapidocr import RapidOCR
        _motor = RapidOCR(params={"Global.max_side_len": 4000, "Global.log_level": "critical", "EngineConfig.onnxruntime.intra_op_num_threads": 1})
    lido = _motor(np.array(figura.convert("RGB")), use_det=True, use_cls=True, use_rec=True)
    return "\n".join(lido.txts or [])


def leitor_da_pagina(dados):
    """Segundo motor para a página inteira, ou None se ele não estiver instalado."""
    try:
        import pypdfium2 as pdfium
        import rapidocr  # noqa: F401
    except ImportError:
        return None

    def ler(sha: str, numero: int) -> str:
        caminho = next((Path(dados) / "acervo").rglob(f"{sha}*"), None)
        if caminho is None:
            raise FileNotFoundError("Diário fora do acervo")
        with closing(pdfium.PdfDocument(str(caminho))) as documento:
            figura = documento[numero - 1].render(scale=170 / 72).to_pil()
        return ler_figura(figura)
    return ler


def conferir(dados, ler=None) -> dict:
    pasta = Path(dados)
    with closing(sqlite3.connect(f"file:{pasta / 'observatorio.sqlite3'}?mode=ro", uri=True)) as con:
        atos = con.execute("SELECT id, sha256, numero, pagina, coalesce(pagina_final, pagina), substr(data_publicacao, 1, 10), texto "
                           "FROM ato WHERE gerencia='GEDIV'").fetchall()
        com_destino: dict[str, set] = {}
        for sha, *valores in [*con.execute("SELECT sha256, processo, detalhe FROM decisao"),
                              *con.execute("SELECT sha256, texto, processos_citados FROM evento")]:
            com_destino.setdefault(sha, set()).update(impressos(" ".join(str(v or "") for v in valores)))
        do_ato: dict[str, set] = {}
        for ato, *valores in con.execute("SELECT ato_id, processo, detalhe FROM decisao"):
            do_ato.setdefault(ato, set()).update(impressos(" ".join(str(v or "") for v in valores)))
        do_evento: dict[str, set] = {}
        for sha, *valores in con.execute("SELECT sha256, texto, processos_citados FROM evento"):
            do_evento.setdefault(sha, set()).update(impressos(" ".join(str(v or "") for v in valores)))
        fracas = con.execute(f"SELECT sha256, numero, texto, qualidade FROM pagina WHERE qualidade NOT IN ({','.join('?' * len(_BOAS))}) "
                             "ORDER BY sha256, numero", _BOAS).fetchall()
    sem_destino = [{"data": data, "resenha": numero, "pagina": pagina, "processo": p}
                   for ato, sha, numero, pagina, _, data, texto in atos
                   for p in sorted(impressos(texto) - do_ato.get(ato, set()) - do_evento.get(sha, set()))]
    com_ato = {(sha, n) for _, sha, _, a, b, _, _ in atos for n in range(a, b + 1)}
    a_conferir, com_erro, relidas, sem_pdf, avisos = [], [], 0, 0, []
    memoria, estragada = {}, False
    try:
        memoria = json.loads((pasta / MEMORIA).read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass
    except ValueError:                                  # fica como está, para ser recuperada da cópia de segurança
        estragada = True
        avisos.append(f"{MEMORIA} não abre: conferir a cópia de segurança")
    for sha, numero, texto, qualidade in fracas:
        visto = memoria.get(f"{sha}:{numero}")
        if visto is None and ler:
            try:
                outro = ler(sha, numero)
            except FileNotFoundError:
                sem_pdf += 1
                continue
            except Exception as erro:                   # um erro numa página não pode esconder as outras
                com_erro.append({"sha256": sha, "pagina": numero, "motivo": type(erro).__name__})
                continue
            visto = memoria[f"{sha}:{numero}"] = {"processos": sorted(impressos(outro)), "assunto": bool(_ASSUNTO.search(_limpo(outro)))}
        if visto is None:
            continue
        relidas += 1
        fala = visto["assunto"]
        da_gediv = (sha, numero) in com_ato
        novos = sorted(set(visto["processos"]) - impressos(texto) - com_destino.get(sha, set())) if da_gediv or fala else []
        assunto = fala and not da_gediv and not _ASSUNTO.search(_limpo(texto))
        if novos or assunto:
            a_conferir.append({"sha256": sha, "pagina": numero, "qualidade": qualidade, "processos": novos, "assunto": assunto})
    r = {"versao": VERSAO, "resenhas": len(atos), "sem_destino": sem_destino, "paginas_fracas": len(fracas), "segundo_leitor": ler is not None,
         "paginas_relidas": relidas, "paginas_sem_pdf": sem_pdf, "paginas_com_erro": com_erro, "paginas_a_conferir": a_conferir, "avisos": avisos}
    if memoria and not estragada:
        temp = (pasta / MEMORIA).with_suffix(".tmp")
        temp.write_text(json.dumps(memoria, ensure_ascii=False), encoding="utf-8")
        temp.replace(pasta / MEMORIA)                   # troca de uma vez: queda no meio não deixa arquivo cortado
    (pasta / "cobertura.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return r
