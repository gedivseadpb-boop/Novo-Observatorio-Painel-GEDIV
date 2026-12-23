"""Célula de duas linhas em tabela-imagem: a ordem das palavras é a de leitura (22/12/2026). Nome fictício."""
import unittest

from observatorio.leitura.tabela_raster import _na_ordem_de_leitura as ordem


class CelulaDeDuasLinhas(unittest.TestCase):
    def test_segunda_linha_vem_depois(self):
        self.assertEqual("FULANO TESTE LEITE", ordem([(20, 40, 10, "LEITE"), (25, 25, 10, "FULANO"), (90, 25.4, 10, "TESTE")]))

    def test_uma_linha_com_alturas_diferentes_nao_se_divide(self):
        self.assertEqual("ANA - DE LIMA", ordem([(60, 26, 8, "DE"), (10, 24, 10, "ANA"), (40, 25, 2, "-"), (90, 23, 11, "LIMA")]))

    def test_tres_linhas(self):
        self.assertEqual("A B C D", ordem([(5, 60, 10, "D"), (5, 40, 10, "C"), (50, 20, 10, "B"), (5, 21, 10, "A")]))


if __name__ == "__main__":
    unittest.main()
