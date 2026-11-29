"""Diagnóstico dos desconhecidos do painel (D-21). Dados FICTÍCIOS, só contagens."""
import json
import unittest

from observatorio.operacao import desconhecidos as D
from tests.test_republicacao import REPUBLICADO, banco_com


class TesteDesconhecidos(unittest.TestCase):
    def test_conta_sem_nivel_e_nao_expoe_dados_pessoais(self):
        tmp, banco = banco_com([(REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        banco.fechar()
        r = D.gerar(tmp.name)
        self.assertEqual(r["situacao"], "GERADO")
        self.assertEqual(r["4_sem_nivel_a_f"]["decisoes_verticais"], 3)
        self.assertEqual(r["4_sem_nivel_a_f"]["sem_nivel"], 0)           # destino lido: nenhuma ficou "sem nível"
        texto = json.dumps(r, ensure_ascii=False)
        for proibido in ("FICTICIA", "9000", "SAD-PSE"):
            self.assertNotIn(proibido, texto)

    def test_sem_banco(self):
        self.assertEqual(D.gerar("/caminho/que/nao/existe")["situacao"], "SEM_BANCO")


if __name__ == "__main__":
    unittest.main()
