"""Diagnóstico das retidas: a grafia mais próxima que cada leitor viu, e a descrição sem nomes nem números.
Dados FICTÍCIOS."""
import unittest

from scripts.rodada_teste import diagnostico_retidas as DR


class TesteDiagnosticoRetidas(unittest.TestCase):
    def test_codigo_com_um_digito_trocado(self):
        g, d = DR.mais_proximo("matricula", "190.001-5", "PESSOA FICTICIA 190.007-5 PROFESSOR")
        self.assertEqual((g, d), ("1900075", 1))
        self.assertEqual(DR.descrever_sem_dados("matricula", (g, d)), "1 caractere(s) diferente(s)")

    def test_nome_com_letra_trocada(self):
        g, d = DR.mais_proximo("servidor", "PESSOA FICTICIA UM", "SEE PESSOA FICT1CIA UM 9000001")
        self.assertEqual(d, 1)
        self.assertEqual(DR.descrever_sem_dados("servidor", (g, d)), "nome com 1 letra(s) diferente(s)")

    def test_descricao_publica_nao_leva_o_valor(self):
        texto = DR.descrever_sem_dados("processo", ("SADPSE202599999", 3))
        self.assertNotIn("99999", texto)
        self.assertEqual(DR.descrever_sem_dados("processo", None), "nada parecido na leitura")


if __name__ == "__main__":
    unittest.main()
