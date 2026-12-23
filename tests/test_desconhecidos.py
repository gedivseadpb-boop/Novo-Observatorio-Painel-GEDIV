"""Diagnóstico dos desconhecidos do painel (D-21). Dados FICTÍCIOS, só contagens."""
import json
import unittest

from observatorio.operacao import desconhecidos as D
from tests.test_republicacao import ORIGINAL, REPUBLICADO, banco_com


class TesteDesconhecidos(unittest.TestCase):
    # Republicação sozinha é evento e não cria decisão (881ddfd); o diagnóstico conta as decisões do original.
    def test_conta_sem_nivel_e_nao_expoe_dados_pessoais(self):
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11"), (REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        banco.fechar()
        r = D.gerar(tmp.name)
        self.assertEqual(r["situacao"], "GERADO")
        self.assertEqual(r["4_sem_nivel_a_f"]["decisoes_verticais"], 2)
        self.assertEqual(r["4_sem_nivel_a_f"]["sem_nivel"], 0)           # destino lido: nenhuma ficou "sem nível"
        texto = json.dumps(r, ensure_ascii=False)
        for proibido in ("FICTICIA", "9000", "SAD-PSE"):
            self.assertNotIn(proibido, texto)

    def test_tec_adm_e_ast_aparecem_no_diagnostico(self):
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11"), (REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        banco.fechar()
        r = D.gerar(tmp.name)["5_tec_adm_e_ast"]
        self.assertEqual(r["tec_adm_total"], 2)
        self.assertEqual(r["tec_adm_ja_unida_ao_ast"], 2)               # com a homologação de 29/11/2026
        self.assertEqual(r["tec_adm_ainda_separada"], 0)

    def test_secao_outros_so_com_contagens_e_titulos_genericos(self):
        tmp, banco = banco_com([(REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        banco.fechar()
        o = D.gerar(tmp.name)["6_outros_publicacoes"]
        self.assertIn("total", o)
        self.assertIsInstance(o["por_tipo"], dict)
        self.assertNotIn("FICTICIA", json.dumps(o, ensure_ascii=False))

    def test_sem_banco(self):
        self.assertEqual(D.gerar("/caminho/que/nao/existe")["situacao"], "SEM_BANCO")


if __name__ == "__main__":
    unittest.main()
