"""Ferramentas de leitura (C32, 26/12/2026): antes de ler, o robô testa as próprias ferramentas.

Na nuvem tudo é instalado do zero a cada vez. O segundo leitor não estava na lista de instalação: o robô leria sem ele, em silêncio, e o PDF
seria descartado no fim. Por isso, antes da leitura:

1. cada leitor lê de verdade uma linha de teste, desenhada na hora, sem dado de ninguém;
2. os arquivos de apoio do leitor precisam existir e abrir;
3. as versões instaladas são comparadas com as que leram o ano inteiro (``versoes-testadas.txt``).

Faltar ferramenta ou arquivo é falha: a rotina não lê naquele dia, avisa, e a edição fica na fila. Versão diferente só avisa, e também a falta
do ``pdftotext``, que é um voto a mais na conferência.
"""
from __future__ import annotations

import io
import json
import re
import shutil
from contextlib import closing
from importlib import metadata
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
LINHA_DE_TESTE = "LICENCA ESPECIAL 900.001-1 CLASSE B"
TESSERACT_TESTADO = "5.3.4"
APOIO = tuple(RAIZ / p for p in (
    "observatorio/gerencias/gediv/homologacoes.json", "observatorio/gerencias/gediv/mapa_ids.json", "observatorio/leitura/formas_glifos_gediv.json",
    "observatorio/leitura/glifos_conferencia.json", "observatorio/leitura/mapa_glifos_gediv.json",
    "observatorio/operacao/conferidas_pela_responsavel.json", "publicacao/excecoes-republicacao.json", "publicacao/meses-aprovados.json"))


def versoes_testadas() -> dict[str, str]:
    linhas = (RAIZ / "versoes-testadas.txt").read_text(encoding="utf-8").splitlines()
    return dict(l.split(";")[0].strip().lower().split("==") for l in linhas if "==" in l and not l.startswith("#"))


def _instalada(nome: str) -> str | None:
    try:
        return metadata.version(nome)
    except metadata.PackageNotFoundError:
        return None


def _tesseract(imagem) -> str:
    """O caminho inteiro: a linha vira PDF, as três bibliotecas de PDF abrem, e o Tesseract lê a página desenhada."""
    import pdfplumber
    import pypdfium2
    from pypdf import PdfReader

    from ..leitura import leitor
    from . import concordancia
    pronto, detalhe = leitor.ocr_disponivel()
    if not pronto:
        raise RuntimeError(detalhe)
    pdf = io.BytesIO()
    imagem.save(pdf, "PDF", resolution=300)
    with pdfplumber.open(pdf) as documento:
        if len(PdfReader(pdf).pages) != 1 or len(documento.pages[0].images) != 1:
            raise RuntimeError("o PDF de teste não abriu inteiro")
    with closing(pypdfium2.PdfDocument(pdf.getvalue())) as documento:
        return concordancia.ocr_pagina(documento[0].render(scale=300 / 72).to_pil(), "--psm 7")


def _leitores() -> dict:
    """Cada leitor como a leitura o chama. O motor só é aberto dentro do teste: o que falta vira motivo, não queda."""
    def celula(imagem):
        from . import lupa_celula
        return lupa_celula.ler_celula(imagem)

    def foto(imagem):
        from ..leitura import foto as F
        return F._ler_celulas("novo")([imagem])[0]

    def pagina(imagem):
        from . import cobertura
        return cobertura.ler_figura(imagem)
    return {"Tesseract com português": _tesseract, "segundo leitor (célula)": celula, "segundo leitor (foto)": foto, "segundo leitor (página inteira)": pagina}


def _linha_desenhada():
    from PIL import Image, ImageDraw, ImageFont
    imagem = Image.new("RGB", (900, 80), "white")
    ImageDraw.Draw(imagem).text((20, 15), LINHA_DE_TESTE, fill="black", font=ImageFont.load_default(40))
    return imagem


def conferir(leitores=None, apoio=APOIO, versoes=None, instalada=_instalada, programa=shutil.which) -> dict:
    leitores = _leitores() if leitores is None else leitores
    letras = lambda t: re.sub(r"[^A-Z0-9]", "", str(t or "").upper())
    faltam, avisos = [], []
    for nome, ler in leitores.items():
        try:
            if letras(LINHA_DE_TESTE) not in letras(ler(_linha_desenhada())):
                faltam.append(f"{nome}: não leu a linha de teste")
        except Exception as erro:  # noqa: BLE001  é justamente isto que se quer saber
            faltam.append(f"{nome}: {type(erro).__name__}: {erro}"[:200])
    for arquivo in apoio:
        try:
            json.loads(arquivo.read_text(encoding="utf-8"))
        except FileNotFoundError:
            faltam.append(f"arquivo de apoio {arquivo.name}: não existe")
        except (OSError, ValueError):
            faltam.append(f"arquivo de apoio {arquivo.name}: não abre")
    for nome, testada in (versoes_testadas() if versoes is None else versoes).items():
        atual = re.sub(r"\.post\d+$", "", instalada(nome) or "") or None          # ".post1" é o mesmo código, só reempacotado
        if atual != testada:
            avisos.append(f"{nome} {atual}: a versão testada é a {testada}" if atual else f"{nome} não está instalado: a versão testada é a {testada}")
    if not programa("pdftotext"):
        avisos.append("pdftotext não está instalado (pacote poppler-utils): a conferência fica com um leitor a menos")
    if versoes is None and not faltam:
        import pytesseract
        atual = str(pytesseract.get_tesseract_version())
        if atual != TESSERACT_TESTADO:
            avisos.append(f"Tesseract {atual}: a versão testada é a {TESSERACT_TESTADO}")
    return {"leitores": list(leitores), "faltam": faltam, "avisos": avisos}
