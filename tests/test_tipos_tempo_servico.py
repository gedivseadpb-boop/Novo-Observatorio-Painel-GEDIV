"""Regra dela (03/12/2026): no painel, o Tipo do Tempo de Serviço é só um destes 8, sem o órgão junto
(o órgão fica na Lotação). Desistência de licença para atividade política não entra."""
import unittest

from observatorio.gerencias.gediv import catalogo as C

OS_8 = ["Anotação de Tempo de Serviço/Contribuição", "Desaverbação de Tempo de Serviço",
        "Licença para Tratar de Interesses Particulares", "Desistência de Licença de Interesse Particular",
        "Licença Especial", "Conversão de Licença Especial em Tempo de Serviço", "Conversão de Férias",
        "Abono de Permanência"]


class OitoTipos(unittest.TestCase):
    def test_painel_usa_so_os_8(self):
        self.assertEqual([s.nome for s in C.SUBCATEGORIAS], OS_8)

    def test_nome_do_tipo_nao_leva_orgao(self):
        for nome in OS_8:
            self.assertNotRegex(nome.upper(), r"FUNDAC|SEC\.|SECRETARIA|BENEF[IÍ]CIO")

    def test_atividade_politica_nao_entra(self):
        for txt in ("DESISTENCIA DA LICENCA PARA ATIVIDADE POLITICA",
                    "DESISTENCIA DE LICENCA PARA EXERCER ATIVIDADE POLITICA"):
            self.assertIsNone(C.identificar_subcategoria(txt))

    def test_abono_da_fundac_e_abono_de_permanencia(self):
        self.assertEqual(C.identificar_subcategoria("ABONO DE PERMANENCIA FUNDACAO DESENVOLVIMENTO CRIANCA"),
                         "ABONO_PERMANENCIA")


if __name__ == "__main__":
    unittest.main()
