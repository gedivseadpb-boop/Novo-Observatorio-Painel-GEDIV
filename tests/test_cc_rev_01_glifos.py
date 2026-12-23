"""CC-06 (23/12/2026): letras desenhadas (fonte Type 3 sem mapa de texto), com PDFs montados aqui e textos FICTÍCIOS.
A regra é a mesma do leitor: só vale letra com certeza; na dúvida, a fonte fica sem mapa e o OCR assume."""
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import pdfplumber
    import pypdfium2  # noqa: F401
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject
except ImportError:
    pdfplumber = None

from observatorio.leitura import glifos_forma as F
from observatorio.leitura import glifos_tounicode as T
from observatorio.leitura import vinculo_type3 as V

MATRIZ = [0.001, 0, 0, 0.001, 0, 0]


def quadradinhos(bits, bb):
    """Redesenha uma referência da casa (grade 24x32 dentro da caixa) como desenho de letra de um PDF."""
    x0, y0, x1, y1 = bb
    w, h = (x1 - x0 + 0.005) / 24, (y1 - y0 + 0.005) / 32
    partes = [f"{(x0 + i * w) * 1000:.2f} {(y1 - (j + 1) * h) * 1000:.2f} {w * 1000:.2f} {h * 1000:.2f} re"
              for j in range(32) for i in range(24) if bits >> (767 - (j * 24 + i)) & 1]
    return ("600 0 d0\n" + " ".join(partes) + " f").encode()


def desenho_simples(letra):
    """Desenho próprio de cada letra, só para ter impressão digital diferente."""
    n = ord(letra)
    return b"600 0 d0\n" if letra == " " else f"600 0 d0\n0 0 500 600 re {n % 97} {n // 97} 5 5 re f".encode()


def pdf_type3(caminho, celulas, desenhos, paginas=1, com_mapa=False, sem_diferencas=False):
    """PDF com uma fonte Type 3. celulas: (x, y, tamanho, texto); desenhos: letra → comandos do desenho."""
    codigos = {c: 33 + i for i, c in enumerate(desenhos)}
    w = PdfWriter()

    def fluxo(dados):
        s = DecodedStreamObject(); s.set_data(dados)
        return w._add_object(s)
    for _ in range(paginas):
        pg = w.add_blank_page(width=400, height=300)
        fonte = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type3"),
            NameObject("/FontBBox"): ArrayObject([NumberObject(v) for v in (0, 0, 1000, 1000)]),
            NameObject("/FontMatrix"): ArrayObject([FloatObject(v) for v in MATRIZ]),
            NameObject("/FirstChar"): NumberObject(33), NameObject("/LastChar"): NumberObject(32 + len(desenhos)),
            NameObject("/Widths"): ArrayObject([NumberObject(600)] * len(desenhos)),
            NameObject("/CharProcs"): DictionaryObject({NameObject(f"/g{codigos[c]}"): fluxo(d) for c, d in desenhos.items()}),
            NameObject("/Encoding"): DictionaryObject({} if sem_diferencas else {
                NameObject("/Differences"): ArrayObject([NumberObject(33)] + [NameObject(f"/g{codigos[c]}") for c in desenhos])})})
        if com_mapa:
            fonte[NameObject("/ToUnicode")] = fluxo(T.construir_cmap_tounicode({codigos[c]: c for c in desenhos}))
        pg[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/T1"): w._add_object(fonte)})})
        texto = "".join(f"BT /T1 1 Tf {h} 0 0 {h} {x} {y} Tm <{bytes(codigos[c] for c in t).hex()}> Tj ET\n" for x, y, h, t in celulas)
        pg[NameObject("/Contents")] = fluxo(texto.encode())
    with open(caminho, "wb") as f:
        w.write(f)
    return caminho


def mapa_de(desenhos):
    return {hashlib.sha256(d).hexdigest(): c for c, d in desenhos.items()}


class ComPasta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.pdf = Path(t.name) / "a.pdf"


@unittest.skipUnless(pdfplumber, "requer pdfplumber, pypdf e pypdfium2")
class PelaForma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.refs = F._carregar()[0]
        cls.lidas = F.reconhecer([(quadradinhos(b, bb), MATRIZ) for b, _, bb, _ in cls.refs])

    def test_nenhuma_letra_da_casa_e_trocada_por_outra(self):
        trocas = [(r[3], lida) for r, lida in zip(self.refs, self.lidas) if lida not in (None, r[3])]
        self.assertEqual([], trocas)
        self.assertGreaterEqual(sum(l is not None for l in self.lidas), 0.95 * len(self.refs))

    def test_sem_tinta_e_espaco_e_desenho_estranho_e_duvida(self):
        self.assertEqual([" ", None], F.reconhecer([(b"600 0 d0\n", MATRIZ), (b"600 0 d0\n0 0 900 900 re f", MATRIZ)]))
        self.assertEqual([], F.reconhecer([]))

    def test_mesmo_desenho_com_dois_nomes_e_duvida(self):
        bits, n, bb, letra = self.refs[0]
        self.assertEqual(letra, F.classificar(bits, bb))
        with mock.patch.object(F, "_carregar", return_value=([(bits, n, bb, "I"), (bits, n, bb, "l")], 0.95, 0.02)):
            self.assertIsNone(F.classificar(bits, bb))

    def test_mesma_forma_em_outra_altura_nao_vale(self):
        bits, _, (x0, y0, x1, y1), _ = self.refs[0]
        self.assertIsNone(F.classificar(bits, (x0, y0 + 0.3, x1, y1 + 0.3)))


@unittest.skipUnless(pdfplumber, "requer pdfplumber, pypdf e pypdfium2")
class MapaDeTexto(ComPasta):
    TEXTO = [(20, 200, 10, "ATO 7/26")]

    def setUp(self):
        super().setUp()
        self.desenhos = {c: desenho_simples(c) for c in "ATO 7/26"}
        self.mapa = mapa_de(self.desenhos)

    def texto(self, buf):
        with pdfplumber.open(buf) as doc:
            return [re.sub(r"\s+", " ", p.extract_text() or "") for p in doc.pages]

    def test_todas_as_letras_conhecidas_devolvem_o_texto_e_o_arquivo_nao_muda(self):
        pdf_type3(self.pdf, self.TEXTO, self.desenhos, paginas=2)
        antes = self.pdf.read_bytes()
        buf, por_pagina = T.reparar_pdf_tounicode_em_memoria(self.pdf, self.mapa)
        self.assertEqual({1: 1, 2: 1}, por_pagina)
        self.assertEqual(["ATO 7/26"] * 2, self.texto(buf))
        self.assertEqual(antes, self.pdf.read_bytes())
        r = T.decodificar_paginas_em_memoria(self.pdf, [2], self.mapa)[2]
        self.assertEqual(("ATO 7/26", 1, []), (r.texto, r.fontes_type3_injetadas, r.glifos_desconhecidos))

    def test_uma_letra_desconhecida_deixa_a_fonte_inteira_para_o_ocr(self):
        pdf_type3(self.pdf, self.TEXTO, self.desenhos)
        sete = hashlib.sha256(self.desenhos["7"]).hexdigest()
        sem_sete = {k: v for k, v in self.mapa.items() if k != sete}
        self.assertEqual((None, {}), T.reparar_pdf_tounicode_em_memoria(self.pdf, sem_sete))
        self.assertEqual([sete[:16]], T.decodificar_paginas_em_memoria(self.pdf, [1], sem_sete)[1].glifos_desconhecidos)

    def test_letra_fora_do_mapa_e_lida_pela_forma(self):
        bits, _, bb, letra = next(r for r in F._carregar()[0] if r[3] == "7")
        pdf_type3(self.pdf, self.TEXTO, {**self.desenhos, letra: quadradinhos(bits, bb)})
        sem_sete = {k: v for k, v in self.mapa.items() if v != "7"}
        buf, _ = T.reparar_pdf_tounicode_em_memoria(self.pdf, sem_sete)
        self.assertEqual(["ATO 7/26"], self.texto(buf))
        with mock.patch.object(T, "USAR_FORMA", False):
            self.assertEqual((None, {}), T.reparar_pdf_tounicode_em_memoria(self.pdf, sem_sete))

    def test_fonte_que_ja_tem_mapa_ou_nao_diz_os_codigos_fica_como_esta(self):
        for opcao in ("com_mapa", "sem_diferencas"):
            with self.subTest(opcao):
                pdf_type3(self.pdf, self.TEXTO, self.desenhos, **{opcao: True})
                self.assertEqual((None, {}), T.reparar_pdf_tounicode_em_memoria(self.pdf, self.mapa))

    def test_ligadura_vira_duas_letras(self):
        self.assertIn(b"<21> <00660069>", T.construir_cmap_tounicode({33: "fi", 300: "x", 34: ""}))


LINHA = ("1", "AAA-PRC-2099/00001", "900001-1", "NOME TESTE", "30", "01/02/2000", "01/02/2005")
XS = (20, 40, 130, 180, 240, 270, 320)


@unittest.skipUnless(pdfplumber, "requer pdfplumber, pypdf e pypdfium2")
class VinculoDaResenha(ComPasta):
    """A segunda leitura que liga a linha à resenha, do PDF até a resposta."""

    def montar(self, linha=LINHA, titulo="RESENHA Nº : 041/2099", extra=(), **opcoes):
        celulas = [(100, 250, 5, titulo), (20, 230, 5, "DEFERIU LICENÇA ESPECIAL"), (40, 210, 5, "Nº Processo"),
                   *((x, 200, 5, t) for x, t in zip(XS, linha)), (60, 180, 5, "PUBLIQUE-SE"), *extra]
        desenhos = {c: desenho_simples(c) for c in sorted({c for *_, t in celulas for c in t})}
        pdf_type3(self.pdf, celulas, desenhos, **opcoes)
        self.mapa = mapa_de(desenhos)

    def extrair(self):
        with mock.patch.object(V, "carregar_mapa_glifos", lambda: dict(self.mapa)):
            return V.extrair(self.pdf, 1)

    def test_resenha_e_linha_saem_como_estao_no_pdf(self):
        self.montar()
        self.assertEqual(("RESENHA Nº : 041/2099", LINHA), self.extrair())

    def test_na_duvida_nao_responde(self):
        casos = {"outra resenha na coluna": dict(extra=[(100, 220, 5, "RESENHA Nº : 042/2099")]),
                 "duas linhas": dict(extra=[(20, 190, 5, "2")]), "linha incompleta": dict(linha=LINHA[:6]),
                 "título diferente": dict(titulo="RESENHA 041"), "fonte já com mapa": dict(com_mapa=True),
                 "texto depois do fecho": dict(extra=[(20, 100, 5, "OUTRO")])}
        for nome, opcoes in casos.items():
            with self.subTest(nome):
                self.montar(**opcoes)
                self.assertIsNone(self.extrair())

    def test_letra_desconhecida_ou_pagina_girada(self):
        self.montar()
        self.mapa.popitem()
        self.assertIsNone(self.extrair())
        self.montar()
        w = PdfWriter(); w.add_page(PdfReader(str(self.pdf)).pages[0]).rotate(90)
        with open(self.pdf, "wb") as f:
            w.write(f)
        self.assertIsNone(self.extrair())

    def test_mapa_em_conflito_nao_e_usado(self):
        adicionais = json.loads(Path(V.__file__).with_name("glifos_conferencia.json").read_text())
        self.montar()
        self.mapa[next(iter(adicionais))] = "X"
        self.assertIsNone(self.extrair())


if __name__ == "__main__":
    unittest.main()
