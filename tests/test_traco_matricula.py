"""Traço da matrícula lido pela forma (057 de 11/02/2026, itens 37 e 41 da conferência da Dot). Números fictícios."""
import unittest

try:
    from PIL import Image, ImageDraw, ImageFont
    FONTE = ImageFont.load_default(size=48)
except (ImportError, TypeError):                          # pragma: no cover
    FONTE = None

from observatorio.leitura import releitura_celula as R


def figura(texto, regua=False):
    im = Image.new("L", (900, 110), 255)
    d = ImageDraw.Draw(im)
    d.text((10, 25), texto, font=FONTE, fill=0)
    im = im.crop((8, 0, int(d.textlength(texto, font=FONTE)) + 12, 110))
    if regua:
        ImageDraw.Draw(im).rectangle((0, 2, im.width, 7), fill=0)
        ImageDraw.Draw(im).rectangle((0, 100, im.width, 106), fill=0)
    return im


@unittest.skipUnless(FONTE, "Pillow indisponível")
class Traco(unittest.TestCase):
    def test_com_traco(self):
        for n in ("900319-1", "907786-4", "901003-7", "908148-6"):
            self.assertTrue(R._tem_traco(figura(n)), n)
            self.assertTrue(R._tem_traco(figura(n, regua=True)), n + " com régua")

    def test_sem_traco_nao_e_inventado(self):
        for n in ("9003191", "9077864", "9010037", "9544745", "9999944", "9012347"):
            self.assertFalse(R._tem_traco(figura(n)), n)
            self.assertFalse(R._tem_traco(figura(n, regua=True)), n + " com régua")

    def test_celula_vazia(self):
        self.assertFalse(R._tem_traco(Image.new("L", (100, 40), 255)))


if __name__ == "__main__":
    unittest.main()
