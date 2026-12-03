"""Planilha PRIVADA com o que iria ao painel (dados FICTÍCIOS) e painel retido por ordem dela."""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import rodar  # noqa: E402
from observatorio.operacao.revisao_planilha import ler_xlsx  # noqa: E402


class TestPlanilhaDoPainel(unittest.TestCase):
    def test_uma_linha_por_decisao_e_totais(self):
        pacote = {"rows": [{"id": "1", "date": "2026-11-03", "axis": "Progressão", "groupLabel": "G1", "modality": "Vertical",
                            "merit": "deferido", "actType": "Portaria"},
                           {"id": "2", "date": "2026-12-01", "axis": "Progressão", "groupLabel": "G2", "modality": "Horizontal",
                            "merit": "deferido", "actType": "Portaria", "extra": ["a"]}]}
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "p.xlsx"
            arq.write_bytes(rodar.planilha_do_painel(pacote))
            dec = ler_xlsx(arq, aba="Decisoes")
            tot = ler_xlsx(arq, aba="Totais")
        self.assertEqual(len(dec), 3)
        self.assertEqual(dec[0][:2], ["id", "date"])
        self.assertIn("extra", dec[0])
        plano = [[str(c) for c in l] for l in tot]
        self.assertEqual(plano[0][1], "2")
        self.assertIn(["Progressão", "2"], plano)
        self.assertIn(["2026-11", "1"], plano)

    def test_publicacao_desligada_por_ordem_dela(self):
        self.assertEqual(rodar.PUBLICAR_PAINEL, "0")


if __name__ == "__main__":
    unittest.main()
