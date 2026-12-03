"""D-50: o painel mostra só os 2 eixos, e progressão só com Vertical ou Horizontal identificado."""
import unittest

from observatorio.operacao import preliminar as P


class TestePainelSoEixos(unittest.TestCase):
    def test_fora_do_painel(self):
        self.assertIsNone(P.fora_do_painel({"axis": "progressao", "modality": "Vertical"}))
        self.assertIsNone(P.fora_do_painel({"axis": "progressao", "modality": "Horizontal"}))
        self.assertIsNone(P.fora_do_painel({"axis": "tempo", "modality": "", "category": "ABONO_PERMANENCIA"}))
        self.assertEqual(P.fora_do_painel({"axis": "progressao", "modality": ""}), "modalidade")
        self.assertEqual(P.fora_do_painel({"axis": "outros"}), "eixo")


if __name__ == "__main__":
    unittest.main()
