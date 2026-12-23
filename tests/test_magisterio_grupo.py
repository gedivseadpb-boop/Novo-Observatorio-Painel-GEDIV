"""Magistério (bastão da Dot, 21/12/2026): o grupo vem da expressão impressa no ato, com a sigla do catálogo (MAG) e o
literal guardado; nunca é deduzido do cargo, do órgão ou da palavra "Plena", e não existe grupo GAGE."""
import unittest

from observatorio.gerencias.gediv import catalogo as C


class TesteGrupoMagisterio(unittest.TestCase):
    def test_sigla_pela_expressao_impressa(self):
        self.assertEqual(C.avaliar_grupo("PROGRESSAO FUNCIONAL PLENA DOS PROFISSIONAIS DO MAGISTERIO")[:2], ("MAG", "MAGISTERIO"))
        self.assertEqual(C.avaliar_grupo("NOS TERMOS DA LEI NO 7.419/03")[0], "MAG")

    def test_nao_deduz_pelo_cargo_orgao_ou_plena(self):
        cargos = ["PROFESSOR DE EDUCACAO BASICA III"]
        for preambulo in ("RESOLVE INDEFERIR OS PROCESSOS DE PROGRESSAO FUNCIONAL VERTICAL PLENA",
                          "SECRETARIA DE ESTADO DA EDUCACAO", "PROFESSOR DE EDUCACAO BASICA"):
            self.assertIsNone(C.avaliar_grupo(preambulo, cargos=cargos)[0], preambulo)

    def test_nao_existe_gage_no_catalogo(self):
        self.assertNotIn("GAGE", C.CODIGOS_GRUPOS)
        self.assertNotIn("GAGE", C.GRUPO_POR_CODIGO)


if __name__ == "__main__":
    unittest.main()
