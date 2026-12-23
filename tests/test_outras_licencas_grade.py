"""Outras licenças com a grade DESENHADA COMO IMAGEM (DOE de 09/01/2026, p. 25, Resenha 018/2025): o OCR da página
partiu linhas; a grade dá a linha física e as 7 colunas, e cada célula é lida por OCR local. Dados FICTÍCIOS.

Prova (bastão da Dot, 20/12/2026): vínculo por linha, sem colar datas da vizinha, sem inventar matrícula, regime como
impresso, valor já lido nunca trocado, linha repetida no papel guardada nas duas posições e ligada ao mesmo registro."""
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import pytesseract
    pytesseract.get_tesseract_version()
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    FONTE = next(p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf") if Path(p).exists())
    OK = True
except Exception:
    OK = False

from observatorio.gerencias.gediv import outras_licencas as OL

LARGURAS = (78, 92, 46, 36, 22, 42, 42)      # Órgão, Nome, Matrícula, Regime, Dias, Início, Término (pt)
GRADE = [("TIPO DE LICENÇA => LICENÇA PATERNIDADE", None),
         (None, ("SEC.EST.SAUDE", "PESSOA FICTICIA UM", "9100001", "RGPS", "20", "28/12/2025", "16/01/2026")),
         ("TIPO DE LICENÇA => MATERNIDADE (180 DIAS)", None),
         (None, ("SEC.EST.SAUDE", "PESSOA FICTICIA DOIS", "9200002", "RPPS", "180", "15/12/2025", "12/06/2026")),
         (None, ("SEC.EST.SAUDE", "PESSOA FICTICIA TRES", "9200003", "RGPS", "180", "20/12/2025", "17/06/2026")),
         (None, ("SEC.EST.SAUDE", "PESSOA FICTICIA TRES", "9200003", "RGPS", "180", "20/12/2025", "17/06/2026"))]

# Como o OCR da página entregou o texto: linha 1 inteira; linha 2 sem início; linhas 3 e 4 só "dias + datas".
TEXTO = ("GOVERNO DO ESTADO DA PARAÍBA Nº da Resenha: 018/2025\n08/01/2026\n"
         "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
         "TIPO DE LICENÇA => LICENÇA PATERNIDADE\n"
         "SEC.EST.SAUDE PESSOA FICTICIA UM 9100001 RGPS 20 28/12/2025 16/01/2026\n"
         "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
         "SEC.EST.SAUDE PESSOA FICTICIA DOIS 9200002 RPPS 180 12/06/2026\n"
         "180 20/12/2025 17/06/2026\n"
         "[180 [20/12/2025 17/06/2026\n"
         "PUBLIQUE-SE\n")


def _pdf(caminho: Path):
    k = 300 / 72
    x = [5]
    for w in LARGURAS:
        x.append(x[-1] + w)
    alt = 16
    W, H = int((x[-1] + 10) * k), int((len(GRADE) * alt + 20) * k)
    im = Image.new("L", (W, H), 255); dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONTE, int(6.5 * k))
    y = 5
    for sub, cel in GRADE:
        dr.line([(x[0] * k, y * k), (x[-1] * k, y * k)], fill=0, width=3)
        if sub:
            dr.text(((x[0] + 3) * k, (y + 4) * k), sub, font=f, fill=0)
            dr.line([(x[0] * k, y * k), (x[0] * k, (y + alt) * k)], fill=0, width=3)
            dr.line([(x[-1] * k, y * k), (x[-1] * k, (y + alt) * k)], fill=0, width=3)
        else:
            for xx in x:
                dr.line([(xx * k, y * k), (xx * k, (y + alt) * k)], fill=0, width=3)
            for i, v in enumerate(cel):
                dr.text(((x[i] + 2) * k, (y + 4) * k), v, font=f, fill=0)
        y += alt
    dr.line([(x[0] * k, y * k), (x[-1] * k, y * k)], fill=0, width=3)
    png = caminho.with_suffix(".png"); im.save(png)
    c = canvas.Canvas(str(caminho), pagesize=A4)
    c.drawImage(str(png), 30, 820 - H / k, width=W / k, height=H / k)
    c.save(); png.unlink()


@unittest.skipUnless(OK, "Tesseract, Pillow com fonte TrueType ou reportlab ausentes")
class TesteOutrasLicencasPelaGrade(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pdf = self.tmp / "doe.pdf"
        _pdf(self.pdf)
        self.itens = OL.extrair([(1, TEXTO)], "sha", "2026-01-09")
        self.resumo = OL.completar_pela_grade(self.itens, self.pdf)
        OL.marcar_registros(self.itens)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_linhas_partidas_completadas_pela_celula(self):
        self.assertEqual([i.subtipo for i in self.itens], ["PATERNIDADE", "MATERNIDADE", "MATERNIDADE", "MATERNIDADE"])
        dois, tres_a, tres_b = self.itens[1:]
        self.assertEqual((dois.matricula, dois.regime, dois.dias, dois.inicio, dois.termino),
                         ("9200002", "RPPS", "180", "15/12/2025", "12/06/2026"))       # início veio da célula, não da vizinha
        for t in (tres_a, tres_b):
            self.assertEqual((t.matricula, t.regime, t.dias, t.inicio, t.termino, t.situacao),
                             ("9200003", "RGPS", "180", "20/12/2025", "17/06/2026", "LIDA"))

    def test_linha_ja_lida_nao_muda(self):
        um = self.itens[0]
        self.assertEqual((um.matricula, um.regime, um.dias, um.inicio, um.termino), ("9100001", "RGPS", "20", "28/12/2025", "16/01/2026"))
        self.assertFalse(any("célula" in p for p in um.pendencias))

    def test_repetida_no_papel_duas_posicoes_um_registro(self):
        dois, tres_a, tres_b = self.itens[1:]
        self.assertEqual(len(self.itens), 4)                        # as duas posições físicas continuam
        self.assertIsNotNone(tres_a.registro)
        self.assertEqual(tres_a.registro, tres_b.registro)          # mesmo registro
        self.assertNotEqual(dois.registro, tres_a.registro)

    def test_sem_alinhamento_nada_e_completado(self):
        itens = OL.extrair([(1, TEXTO.replace("[180 [20/12/2025 17/06/2026\n", ""))], "sha", "2026-01-09")   # 3 no texto, 4 na grade
        r = OL.completar_pela_grade(itens, self.pdf)
        self.assertEqual(r["paginas_sem_alinhamento"], 1)
        self.assertIsNone(itens[2].matricula)
        self.assertTrue(any("não alinhou" in p for p in itens[2].pendencias))


if __name__ == "__main__":
    unittest.main()
