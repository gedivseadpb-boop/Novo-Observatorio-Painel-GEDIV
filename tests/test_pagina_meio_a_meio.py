"""Página metade texto, metade tabela em imagem (DOE 11/02/2026, p. 10; achado em 22/12/2026). Sem dados reais."""
import unittest
from types import SimpleNamespace
from unittest import mock

from observatorio.leitura import leitor as L
from observatorio.leitura.pagina import Palavra


def pagina():
    nativas = [{"x0": 400 + 40 * (i % 6), "x1": 430 + 40 * (i % 6), "top": 60 + 12 * (i // 6), "bottom": 69 + 12 * (i // 6),
                "text": f"texto{i}"} for i in range(120)]
    return SimpleNamespace(width=700.0, height=800.0, chars=[], curves=[], rects=[], lines=[], edges=[],
                           images=[{"x0": 10, "x1": 340, "top": 60, "bottom": 780}], extract_words=lambda **k: list(nativas))


class PaginaMeioAMeio(unittest.TestCase):
    def ler(self, da_pagina, da_regiao):
        with mock.patch.object(L, "ocr_disponivel", return_value=(True, "")), \
                mock.patch.object(L, "_marcar_fontes_suspeitas", return_value=0), mock.patch.object(L, "_reguas", return_value=[]), \
                mock.patch.object(L, "_remontar_linhas_entrelacadas", side_effect=lambda p, b: b), \
                mock.patch.object(L, "_decodificar_classes", side_effect=lambda b: b), \
                mock.patch.object(L, "_ler_sobreposicoes", return_value=0), \
                mock.patch.object(L, "_ocr_completo", return_value=(da_pagina, 90.0, 0)) as inteira, \
                mock.patch.object(L, "_ler_regioes_sem_texto", return_value=(da_regiao, [90.0] * len(da_regiao), 0)) as regiao:
            r = L._ler_uma_pagina(10, pagina())
        return r, inteira.call_count, regiao.call_count

    def test_tabela_em_imagem_nao_e_descartada(self):
        tabela = [Palavra(20.0, 60.0, 70.0, "RESENHA"), Palavra(65.0, 110.0, 70.0, "076/2026")]
        r, _, regioes = self.ler([Palavra(1.0, 2.0, 3.0, "x")] * 130, tabela)      # não passa de 1,3x o nativo
        self.assertEqual(("TEXTO+OCR", 1), (r["metodo"], regioes))
        self.assertIn("RESENHA 076/2026", r["texto"])
        self.assertIn("texto119", r["texto"])                                       # o texto nativo continua inteiro

    def test_figura_sem_texto_nao_muda_nada(self):
        r, _, _ = self.ler([], [])
        self.assertEqual(("TEXTO", "OK", 120), (r["metodo"], r["qualidade"], r["palavras"]))

    def test_caminho_da_pagina_inteira_continua_igual(self):
        r, inteira, regioes = self.ler([Palavra(float(i % 50), i % 50 + 5.0, float(i), f"ocr{i}") for i in range(400)], [])
        self.assertEqual((1, 0), (inteira, regioes))
        self.assertIn("ocr399", r["texto"])


if __name__ == "__main__":
    unittest.main()
