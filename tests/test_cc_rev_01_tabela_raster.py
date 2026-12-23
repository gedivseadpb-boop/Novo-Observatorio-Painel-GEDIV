"""CC-06 (23/12/2026): tabela desenhada em imagem, com PDF montado aqui e dados FICTÍCIOS. Célula sem maioria sai "?"."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import pdfplumber
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
except ImportError:
    pdfplumber = None

from observatorio.leitura import ocr
from observatorio.leitura import tabela_raster as R
from observatorio.leitura.leitor import ocr_disponivel

LINHAS = [["PROCESSO", "MATRICULA", "NOME", "NIV. ANT.", "ATUAL"],
          ["AAA-PRC-2099/00001", "900001-1", "FULANO TESTE", "I", "II"],
          ["AAA-PRC-2099/00002", "900002-2", "BELTRANO TESTE", "II", "III"],
          ["AAA-PRC-2099/00003", "900003-3", "SICRANO TESTE", "", "II"]]
COLUNAS = (40, 160, 230, 390, 460, 520)
TOPO, ALTURA = 100, 20


def pdf_com_imagem(caminho, linhas=LINHAS, resolucao=600):
    """A tabela é desenhada, fotografada e colada na página: o PDF final só tem a imagem."""
    vetor = caminho.with_suffix(".vetor.pdf")
    c = canvas.Canvas(str(vetor), pagesize=A4)
    alto = A4[1]
    for i in range(len(linhas) + 1):
        c.line(COLUNAS[0], alto - TOPO - i * ALTURA, COLUNAS[-1], alto - TOPO - i * ALTURA)
    for x in COLUNAS:
        c.line(x, alto - TOPO, x, alto - TOPO - len(linhas) * ALTURA)
    c.setFont("Helvetica", 9)
    for i, linha in enumerate(linhas):
        y = alto - TOPO - i * ALTURA - 13
        for x, fim, t in zip(COLUNAS, COLUNAS[1:], linha):
            c.drawString(x + 5, y, t) if fim < 400 else c.drawCentredString((x + fim) / 2, y, t)      # nível no centro
    c.save()
    with pdfplumber.open(vetor) as doc:
        foto = doc.pages[0].to_image(resolution=resolucao).original.convert("L")
    c = canvas.Canvas(str(caminho), pagesize=A4)
    c.drawImage(ImageReader(foto), 0, 0, *A4)
    c.save()


@unittest.skipUnless(pdfplumber, "requer pdfplumber, Pillow e reportlab")
class ComTabela(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        pdf_com_imagem(Path(cls.tmp.name) / "t.pdf")
        cls.doc = pdfplumber.open(Path(cls.tmp.name) / "t.pdf")
        cls.pagina = cls.doc.pages[0]
        cls.imagem = cls.pagina.to_image(resolution=150).original

    @classmethod
    def tearDownClass(cls):
        cls.doc.close(); cls.tmp.cleanup()

    def setUp(self):
        ocr.iniciar_arquivo()


class Grade(ComTabela):
    def test_linhas_e_colunas_da_imagem(self):
        self.assertEqual([], self.pagina.chars)
        (g,) = R.grades(self.imagem, 150)
        self.assertEqual((4, 5), (len(g["linhas"]), len(g["colunas"])))
        for medido, real in zip([a for a, _ in g["colunas"]], COLUNAS):
            self.assertAlmostEqual(real, medido * 72 / 150, delta=1.5)

    def test_o_que_nao_e_tabela(self):
        for nome, riscos in {"vazia": [], "moldura": [(100, 100, 900, 400)]}.items():
            with self.subTest(nome):
                img = Image.new("L", (1200, 800), 255)
                for r in riscos:
                    ImageDraw.Draw(img).rectangle(r, outline=0, width=2)
                self.assertEqual([], R.grades(img, 150))


@unittest.skipUnless(ocr_disponivel()[0], "requer o programa Tesseract com o idioma português")
class LeituraReal(ComTabela):
    def test_nenhuma_linha_some_e_nenhum_valor_e_trocado(self):
        """A 300 pontos por polegada (a do robô), o Tesseract lê "III" como "II" nas duas passadas (CC-21)."""
        imagem = self.pagina.to_image(resolution=300).original
        ((palavras, confiancas, caixa, duvidas),) = R.ler_tabelas(self.pagina, imagem, 300)
        self.assertEqual((4, 4), (len(palavras), len(confiancas)))
        for palavra, linha in zip(palavras, LINHAS):
            lidos, certos = palavra.texto.split(), " ".join(t for t in linha if t).split()
            self.assertEqual(len(certos), len(lidos))
            for lido, certo in zip(lidos, certos):
                self.assertIn(lido, (certo, R.DUVIDA))
        self.assertEqual(duvidas, sum(p.texto.split().count(R.DUVIDA) for p in palavras))
        self.assertLess(duvidas, 4)
        self.assertAlmostEqual(COLUNAS[0], caixa[0], delta=1.5)


class Votacao(ComTabela):
    """As três leituras são ditadas aqui; a decisão é a do código."""

    def ler(self, *leituras):
        def com_vazios(d):
            return ({(i, j): t for i, l in enumerate(LINHAS) for j, t in enumerate(l) if t} | d), [90.0]
        fila = [com_vazios(d) if isinstance(d, dict) else d for d in leituras]
        with mock.patch.object(R, "_ler_regiao", side_effect=fila):
            ((palavras, _, _, duvidas),) = R.ler_tabelas(self.pagina, self.imagem, 150)
        return [p.texto for p in palavras], duvidas

    def test_duas_leituras_iguais_bastam(self):
        textos, duvidas = self.ler({}, {})
        self.assertEqual(([" ".join(t for t in l if t) for l in LINHAS], 0), (textos, duvidas))

    def test_a_terceira_desempata_e_sem_maioria_vira_duvida(self):
        self.assertIn("FULANO TESTE", self.ler({}, {(1, 2): "FULANO TESTF"}, {})[0][1])
        textos, duvidas = self.ler({}, {(1, 2): "FULANO TESTF"}, {(1, 2): "FULAMO TESTE"})
        self.assertEqual(("AAA-PRC-2099/00001 900001-1 ? I II", 1), (textos[1], duvidas))

    def test_tinta_que_ninguem_leu_vira_duvida(self):
        textos, duvidas = self.ler({(1, 2): ""}, {(1, 2): ""}, {(1, 2): ""})
        self.assertEqual((1, "?"), (duvidas, textos[1].split()[2]))

    def test_hifen_da_matricula_nao_vira_duvida_mas_digito_diferente_vira(self):
        self.assertEqual(0, self.ler({}, {(1, 1): "9000011"}, {(1, 1): "900001 1"})[1])
        self.assertEqual(1, self.ler({}, {(1, 1): "9000071"}, {(1, 1): "900001 1"})[1])

    def test_nivel_em_duvida_e_lido_pelas_hastes(self):
        textos, duvidas = self.ler({(2, 4): "H"}, {(2, 4): "HI"}, {(2, 4): "N"})
        self.assertEqual((0, "III"), (duvidas, textos[2].split()[-1]))
        textos, duvidas = self.ler({(2, 4): "1I"}, {(2, 4): "HI"}, {(2, 4): "N"})      # houve algarismo: não arrisca
        self.assertEqual((1, "?"), (duvidas, textos[2].split()[-1]))

    def test_nivel_aceito_que_contradiz_as_hastes_vira_duvida(self):
        """CC-21: duas leituras iguais e erradas ("II" onde o desenho tem três hastes) passavam como certas."""
        textos, duvidas = self.ler({(2, 4): "II"}, {(2, 4): "II"})
        self.assertEqual((1, "?"), (duvidas, textos[2].split()[-1]))

    def test_duas_tabelas_seguidas_nao_trocam_valores(self):
        """CC-09: as funções criadas dentro da repetição usam a tabela da vez, não a seguinte."""
        def leitura(imagem, escala, grade, *a, **k):
            return {(i, j): "H" if i and j == 4 else t for i, l in enumerate(LINHAS) for j, t in enumerate(l) if t}, [90.0]
        outra = [LINHAS[0], [*LINHAS[1][:4], "III"], [*LINHAS[2][:4], "I"], [*LINHAS[3][:4], "III"]]
        with tempfile.TemporaryDirectory() as t:
            for i, linhas in enumerate((LINHAS, outra)):
                pdf_com_imagem(Path(t) / f"{i}.pdf", linhas, 300)
            c = canvas.Canvas(str(Path(t) / "duas.pdf"), pagesize=A4)
            for i in (0, 1):
                with pdfplumber.open(Path(t) / f"{i}.pdf") as doc:
                    foto = doc.pages[0].crop((0, TOPO - 5, A4[0], TOPO + 90)).to_image(resolution=300).original
                c.drawImage(ImageReader(foto), 0, 600 - 300 * i, A4[0], 95)
            c.save()
            with pdfplumber.open(Path(t) / "duas.pdf") as doc, mock.patch.object(R, "_ler_regiao", side_effect=leitura):
                pagina = doc.pages[0]
                tabelas = R.ler_tabelas(pagina, pagina.to_image(resolution=150).original, 150)
        self.assertEqual([["II", "III", "II"], ["III", "I", "III"]], [[p.texto.split()[-1] for p in t[0][1:]] for t in tabelas])

    def test_limite_de_ocr_nunca_passa_calado(self):
        with mock.patch.object(R, "_ler_regiao", side_effect=ocr.OcrEsgotado("x")):
            ((palavras, _, _, duvidas),) = R.ler_tabelas(self.pagina, self.imagem, 150)
        self.assertEqual(([], 1), (palavras, duvidas))
        self.assertEqual(1, self.ler({}, {(1, 2): "FULANO TESTF"}, ocr.OcrEsgotado("x"))[1])


if __name__ == "__main__":
    unittest.main()
