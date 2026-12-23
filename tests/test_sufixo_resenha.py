"""Sufixo da série da resenha entre parênteses (09/01/2026, Resenha 014/2026 /(DEREH/GS, assinada pelo Secretário):
antes ficava vazio e colidia com a 014/2026 de 08/01 (série da Diretoria Executiva), acendendo o alerta
'mesmo número de resenha em outra data'. Casos já cobertos continuam iguais. Dados fictícios."""
import unittest

from observatorio.gerencias.gediv import classificador as C


def sufixo(linha: str):
    achado = C._resenha_no_cabecalho(linha)
    return (f"{int(achado.group(1))}/{achado.group(2)}", C._sufixo_do_cabecalho(achado.group(3))) if achado else None


class TesteSufixoResenha(unittest.TestCase):
    def test_sufixo_entre_parenteses_e_lido(self):
        self.assertEqual(sufixo("SECRETARIA DE ESTADO DA ADMINISTRACAO RESENHA N : 014/2026 /(DEREH/GS"),
                         ("14/2026", "/DEREH/GS"))
        self.assertEqual(sufixo("RESENHA N 014/2026 /( DEREH / GS )"), ("14/2026", "/DEREH/GS"))

    def test_casos_que_ja_funcionavam_nao_mudam(self):
        self.assertEqual(sufixo("RESENHA N : 014/2026"), ("14/2026", None))
        self.assertEqual(sufixo("RESENHA N 334/2026/DEREH"), ("334/2026", "/DEREH"))
        self.assertEqual(sufixo("RESENHA N 010/2026/GOCESP"), ("10/2026", "/GOCESP"))
        self.assertEqual(sufixo("RESENHA N 120/2026 - GS"), ("120/2026", "-GS"))

    def test_series_diferentes_nao_colidem_no_alerta(self):
        from observatorio.operacao import csv_diario
        linhas = [{"id": "a", "natureza": "ORIGINAL", "tipo": "RESENHA", "numero": "14/2026", "sufixo": None,
                   "data_publicacao": "2026-01-08", "matricula": "", "processo": ""},
                  {"id": "b", "natureza": "ORIGINAL", "tipo": "RESENHA", "numero": "14/2026", "sufixo": "/DEREH/GS",
                   "data_publicacao": "2026-01-09", "matricula": "", "processo": ""}]
        self.assertEqual(csv_diario.cruzamentos(linhas), {})
        linhas[1]["sufixo"] = None                       # mesma série em duas datas: o alerta continua valendo
        self.assertIn("mesmo número de resenha em outra data", csv_diario.cruzamentos(linhas)["a"])


if __name__ == "__main__":
    unittest.main()
