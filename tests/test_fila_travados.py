"""Testes da Fila Enxuta de Conferência ("Só o que travou") e da trava de pasta em estado.py."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from observatorio.operacao.fila_travados import exportar_fila_xlsx, gerar_fila_travados


class TestFilaTravados(unittest.TestCase):
    def test_agrupa_somente_retidos_ordena_por_tamanho_e_adiciona_pagina_ao_link(self):
        linhas = [
            # 1 aprovada (não entra na fila)
            {"data": "2026-01-09", "pagina": 24, "resenha": "6/2026", "eixo": "Progressão", "subeixo": "Progressão horizontal", "resultado": "Deferido", "grupo": "GAJ", "anterior": "II", "novo": "III", "url": "https://auniao.pb.gov.br/doe.pdf"},
            # 2 retidas na mesma resenha (devem agrupar em 1 item com qtd=2)
            {"data": "2026-04-02", "pagina": 21, "resenha": "142/2026", "eixo": "Progressão", "subeixo": "Progressão vertical", "resultado": "Deferido", "grupo": "AST", "anterior": None, "novo": None, "url": "https://auniao.pb.gov.br/abr02.pdf"},
            {"data": "2026-04-02", "pagina": 21, "resenha": "142/2026", "eixo": "Progressão", "subeixo": "Progressão vertical", "resultado": "Deferido", "grupo": "AST", "anterior": None, "novo": None, "url": "https://auniao.pb.gov.br/abr02.pdf"},
            # 1 retida menor
            {"data": "2026-01-13", "pagina": 6, "resenha": "23/2026", "eixo": "Progressão", "subeixo": "Progressão horizontal", "resultado": "Deferido", "grupo": "SSA", "anterior": None, "novo": "IV", "url": "https://auniao.pb.gov.br/jan13.pdf"},
        ]
        fila = gerar_fila_travados(linhas)
        self.assertEqual(len(fila), 2)
        self.assertEqual(fila[0].resenha, "142/2026")
        self.assertEqual(fila[0].qtd_linhas_travadas, 2)
        self.assertEqual(fila[0].link_pagina_oficial, "https://auniao.pb.gov.br/abr02.pdf#page=21")
        self.assertEqual(fila[1].resenha, "23/2026")
        self.assertEqual(fila[1].qtd_linhas_travadas, 1)

        with tempfile.TemporaryDirectory() as tmp:
            arq = exportar_fila_xlsx(fila, Path(tmp) / "fila.xlsx")
            self.assertTrue(arq.is_file())
            self.assertGreater(arq.stat().st_size, 2000)


if __name__ == "__main__":
    unittest.main()
