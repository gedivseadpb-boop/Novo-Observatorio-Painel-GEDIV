"""Testes do decodificador vetorial de glifos Type 3 (/CharProcs SHA-256 -> /ToUnicode em memória)."""
from __future__ import annotations

from pathlib import Path
import re
import unittest

from observatorio.leitura.glifos_tounicode import (
    carregar_mapa_glifos,
    construir_cmap_tounicode,
    decodificar_paginas_em_memoria,
)


class TestGlifosToUnicode(unittest.TestCase):
    def test_mapa_carregado_com_ancoras_verificadas(self):
        mapa = carregar_mapa_glifos()
        self.assertGreaterEqual(len(mapa), 500)

    def test_construir_cmap_valido(self):
        cmap = construir_cmap_tounicode({65: "S", 66: "A", 80: "I", 90: "V"}).decode("ascii")
        self.assertIn("beginbfchar", cmap)
        self.assertIn("<41> <0053>", cmap)
        self.assertIn("<5A> <0056>", cmap)

    def test_decodificacao_em_memoria_13_01_paginas_6_e_7(self):
        pdf13 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-01-13.pdf")
        if not pdf13.is_file():
            self.skipTest("PDF real de 13/01/2026 não presente no ambiente")
        res = decodificar_paginas_em_memoria(pdf13, [6, 7])
        self.assertEqual(res[6].fontes_type3_injetadas, 2)
        self.assertEqual(res[7].fontes_type3_injetadas, 3)
        # Na p. 6, Resenha 023/2026 deve decodificar III -> IV nas 8 linhas
        pares_iii_iv = re.findall(r"\bIII\s+IV\b", res[6].texto)
        self.assertGreaterEqual(len(pares_iii_iv), 8)
        # Resenhas anteriormente ilegíveis (029/2026, 024/2026, 025/2026) passam a aparecer no texto nativo
        self.assertIn("029/2026", res[6].texto)
        self.assertIn("024/2026", res[7].texto)
        self.assertIn("025/2026", res[7].texto)

    def test_decodificacao_em_memoria_02_04_pagina_21_resenha_142(self):
        pdf02 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-04-02.pdf")
        if not pdf02.is_file():
            self.skipTest("PDF real de 02/04/2026 não presente no ambiente")
        res = decodificar_paginas_em_memoria(pdf02, [21])
        self.assertEqual(res[21].fontes_type3_injetadas, 1)
        self.assertIn("142/2026", res[21].texto)
        af_pairs = re.findall(r"\b([A-F])\s+([A-F])\b", res[21].texto)
        self.assertGreaterEqual(len(af_pairs), 15)


if __name__ == "__main__":
    unittest.main()
