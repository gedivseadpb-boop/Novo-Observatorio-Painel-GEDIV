"""Cópia de teste com metade da matrícula escondida (ex.: 189***-*): servidores continuam contados."""
import unittest

from observatorio.painel import indicadores as I


class MatriculaMascarada(unittest.TestCase):
    def test_completa_continua_igual(self):
        self.assertEqual(I.chave_matricula("189.123-4", "Ana"), "1891234")

    def test_mascarada_conta_com_o_nome(self):
        a = I.chave_matricula("189***-*", "Ana Lima")
        b = I.chave_matricula("189***-*", "José Souza")
        self.assertTrue(a and b)
        self.assertNotEqual(a, b)                      # mesmo começo, pessoas diferentes
        self.assertEqual(a, I.chave_matricula("189****", "ANA  LIMA"))

    def test_vazia_ou_curta_nao_conta(self):
        for v in (None, "", "***", "1*", "12345678901***"):
            self.assertIsNone(I.chave_matricula(v, "Ana"))

    def test_unidades_com_mascara(self):
        linhas = [
            {"id": "1", "ato_id": "a", "resultado": "DEFERIDO", "processo": "P1", "matricula": "189***-*", "servidor": "Ana"},
            {"id": "2", "ato_id": "a", "resultado": "INDEFERIDO", "processo": "P2", "matricula": "189***-*", "servidor": "Bia"},
            {"id": "3", "ato_id": "a", "resultado": "DEFERIDO", "processo": "P3", "matricula": "189***-*", "servidor": "Ana"},
        ]
        u = I._calcular_unidades(linhas, {})
        self.assertEqual(u["servidores"]["total"], 2)
        self.assertEqual(u["servidores"]["linhas_sem_matricula_valida"], 0)


if __name__ == "__main__":
    unittest.main()
