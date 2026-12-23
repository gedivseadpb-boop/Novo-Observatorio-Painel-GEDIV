"""Triagem por linha: CERTO não libera nada sozinho; cada bloqueio leva à sua regra de liberação."""
import unittest

from scripts.rodada_teste import triagem as T


class TesteTriagem(unittest.TestCase):
    def test_regras_por_bloqueio(self):
        r = T.regra_de_liberacao("leituras (DIVERGENTE) | trava da resenha: discordam ocr=7/2026", False)
        self.assertIn("trava da resenha: só sai depois da foto", r)
        self.assertIn("leituras: sai quando todas concordarem", r)
        salto = T.regra_de_liberacao("listas oficiais: progressão horizontal sobe 1 nível por vez; a leitura achou I → III", False)
        self.assertIn("SIM da Ylena", salto)
        self.assertIn("já liberada pela regra", T.regra_de_liberacao("", True))

    def test_prova_documental_pede_o_numero_quando_ha_trava(self):
        p = T.prova_documental({"servidor"}, "trava da resenha: discordam ocr=7/2026")
        self.assertTrue(p.startswith("nº da resenha"))
        self.assertIn("nome do servidor", p)


if __name__ == "__main__":
    unittest.main()
