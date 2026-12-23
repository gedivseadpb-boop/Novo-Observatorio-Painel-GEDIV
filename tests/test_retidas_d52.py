"""D-52 (03/12/2026): ataque às decisões retidas sem afrouxar a trava."""
import inspect
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import concordancia as C

PAGINA = ("RESENHA Nº : 232/2026 - DEREH/GS/SEAD\nSAD-PSE-2026/00011 100001-1 FULANO\n"
          "RESENHA Nº : 175/2026 - DEREH/GS/SEAD\nSAD-PSE-2026/00022 100002-2 BELTRANO\n"
          "RESENHA Nº : 204/2026 - DEREH/GS/SEAD\nSAD-PSE-2026/00033 100003-3 CICRANO\n"
          "RESENHA Nº : 214/2026 - DEREH/GS/SEAD\nSAD-PSE-2026/00044 100004-4 OUTRO\n")


class TesteResenhaVista(unittest.TestCase):
    def test_ultima_resenha_antes_do_processo(self):
        self.assertEqual(C.resenha_vista(PAGINA, "SAD-PSE-2026/00044"), "214/2026")
        self.assertEqual(C.resenha_vista(PAGINA, "SAD-PSE-2026/00022"), "175/2026")

    def test_continuacao_e_nao_achado(self):
        self.assertEqual(C.resenha_vista("SAD-PSE-2026/00001 X\nRESENHA Nº 5/2026", "SAD-PSE-2026/00001"), "INICIO")
        self.assertEqual(C.resenha_vista(PAGINA, "SAD-PSE-2026/99999"), "")


class TesteDuasFontes(unittest.TestCase):
    def vistas(self, **k):
        base = {"leitor_principal": "214/2026", "ocr": "214/2026", "pypdf": "214/2026", "pdfium": "214/2026"}
        base.update(k)
        return base

    def test_todas_concordam(self):
        self.assertTrue(C.resenha_por_duas_fontes(self.vistas(), "214/2026", 3, 3))

    def test_imagem_discorda_barra(self):
        self.assertFalse(C.resenha_por_duas_fontes(self.vistas(ocr="204/2026"), "214/2026", 3, 3))

    def test_camada_de_texto_discorda_barra(self):
        self.assertFalse(C.resenha_por_duas_fontes(self.vistas(pdfium="204/2026"), "214/2026", 3, 3))

    def test_sem_camada_de_texto_continua_barrada(self):
        self.assertFalse(C.resenha_por_duas_fontes({"leitor_principal": "214/2026", "ocr": "214/2026"}, "214/2026", 3, 3))

    def test_imagem_que_nao_achou_o_processo_barra(self):
        self.assertFalse(C.resenha_por_duas_fontes(self.vistas(ocr=""), "214/2026", 3, 3))

    def test_pdftotext_e_psm4_nao_contam(self):
        self.assertTrue(C.resenha_por_duas_fontes(self.vistas(pdftotext="175/2026", ocr_psm4="232/2026"), "214/2026", 3, 3))

    def test_continuacao_so_em_pagina_seguinte(self):
        v = {n: "INICIO" for n in ("leitor_principal", "ocr", "pypdf", "pdfium")}
        self.assertTrue(C.resenha_por_duas_fontes(v, "239/2026", 46, 47))
        self.assertFalse(C.resenha_por_duas_fontes(v, "239/2026", 47, 47))


class TesteRejeitadas(unittest.TestCase):
    def test_sem_planilhas_so_a_lista_fixa_do_gabarito_e_rejeitada(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(C.rejeitadas_na_conferencia(Path(d)), set(C.REJEITADAS_NO_GABARITO))


class TesteSegundaLeituraOcr(unittest.TestCase):
    def test_psm4_no_lugar_do_psm6(self):
        fonte = inspect.getsource(C.ler_independente)
        self.assertIn('"--psm 4"', fonte)
        self.assertNotIn('"--psm 6"', fonte)

    def test_coluna_criada_em_banco_antigo(self):
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE consenso (decisao_id TEXT PRIMARY KEY)")
        self.assertFalse(C.garantir_coluna_resenhas(con, so_ler=True))
        self.assertTrue(C.garantir_coluna_resenhas(con))
        self.assertTrue(C.garantir_coluna_resenhas(con, so_ler=True))


if __name__ == "__main__":
    unittest.main()
