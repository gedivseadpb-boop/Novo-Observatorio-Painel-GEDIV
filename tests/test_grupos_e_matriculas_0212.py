"""Regras da GEDIV de 02/12/2026 (D-43): 17 grupos do PCCR, ESP sem PCCR, Interpa com PCCR, SSA (nunca SAU) e
matrícula ≠ pessoa (uma pessoa pode ter mais de uma matrícula). Só dados fictícios."""
import unittest

from observatorio.gerencias.gediv import catalogo as C
from observatorio.painel import adaptador, indicadores


class TesteDezesseteGrupos(unittest.TestCase):
    def test_dezessete_grupos_com_pccr_e_esp_fora(self):
        self.assertEqual(len(C.CODIGOS_PCCR), 17)
        self.assertEqual(set(C.CODIGOS_PCCR), {"ATI", "ANS", "ACI", "CEHAP", "DPS", "FAP", "INT", "MAG", "OSPB", "GPC",
                                               "GAJ", "PPGG", "SEI", "SSA", "SAT", "SFT", "AST"})
        self.assertEqual(C.GRUPOS_SEM_PCCR, ("ESP",))
        self.assertFalse(C.GRUPO_POR_CODIGO["ESP"].pccr)
        self.assertTrue(C.GRUPO_POR_CODIGO["INT"].pccr)

    def test_nomes_informados_pela_gediv(self):
        nomes = {c: C.GRUPO_POR_CODIGO[c].nome for c in ("GAJ", "INT", "SSA", "ATI", "CEHAP")}
        self.assertEqual(nomes, {"GAJ": "Polícia Penal", "INT": "Interpa", "SSA": "Serviços de Saúde",
                                 "ATI": "Atividades Auxiliares", "CEHAP": "Companhia Estadual de Habitação"})

    def test_reconhecimento_dos_grupos_novos(self):
        casos = {"DO GRUPO OCUPACIONAL ATIVIDADES AUXILIARES ATI-1300": "ATI",
                 "SERVIDORES DA COMPANHIA ESTADUAL DE HABITACAO": "CEHAP",
                 "SERVIDORES DO INTERPA": "INT",
                 "GRUPO OCUPACIONAL DE APOIO JUDICIARIO GAJ-1700": "GAJ",
                 "DO GRUPO ESPECIAL": "ESP"}
        for texto, esperado in casos.items():
            self.assertEqual(C.avaliar_grupo(C.normalizar(texto))[0], esperado, texto)
        # "ATI" ou "INT" soltos no texto não viram grupo
        self.assertIsNone(C.avaliar_grupo(C.normalizar("SECRETARIA DE ESTADO DA ATI E INT"))[0])

    def test_saude_e_ssa_nunca_sau(self):
        self.assertNotIn("SAU", C.GRUPO_POR_CODIGO)
        self.assertEqual(adaptador.mapear_grupo_para_backend("SAUDE")[0], "SSA")
        grupo, _, pendente = adaptador.mapear_grupo_para_backend("SAU")
        self.assertIsNone(grupo)
        self.assertTrue(pendente)

    def test_dicionario_marca_quem_tem_pccr(self):
        grupos = {g["codigo"]: g["pccr"] for g in C.como_dicionario()["grupos"]}
        self.assertFalse(grupos["ESP"])
        self.assertEqual(sum(grupos.values()), 17)


def _linha(i, matricula, nome, resultado="DEFERIDO"):
    return {"id": f"d{i}", "ato_id": f"a{i}", "resultado": resultado, "processo": f"SAD-PSE-2099/9{i:04d}",
            "lotacao": None, "sufixo": None, "tipo": "RESENHA", "matricula": matricula, "servidor": nome,
            "eixo": C.PROGRESSAO, "modalidade": "HORIZONTAL", "subcategoria": None}


class TesteMatriculaNaoEPessoa(unittest.TestCase):
    def test_duas_matriculas_da_mesma_pessoa_contam_separado_e_nao_viram_copia(self):
        linhas = [_linha(1, "900.001-1", "PESSOA FICTICIA ALFA"),
                  _linha(2, "900.002-2", "PESSOA FICTICIA ALFA"),   # mesma pessoa, outra matrícula
                  _linha(3, "900.003-3", "PESSOA FICTICIA BETA")]
        u = indicadores._calcular_unidades(linhas, {})
        self.assertEqual(u["decisoes"]["total"], 3)              # nenhuma decisão some como "cópia"
        self.assertEqual(u["servidores"]["matriculas"], 3)
        self.assertEqual(u["servidores"]["total"], 3)
        self.assertEqual(u["servidores"]["pessoas_pelo_nome"], 2)
        self.assertEqual(u["servidores"]["nomes_com_mais_de_uma_matricula"], 1)

    def test_protecao_de_privacidade_conta_pessoas_pelo_menor_numero(self):
        mesma = [_linha(i, f"900.00{i}-{i}", "PESSOA FICTICIA UNICA") for i in range(1, 6)]
        self.assertEqual(indicadores._pessoas_distintas(mesma), 1)
        # cinco matrículas de UMA pessoa não liberam número público
        self.assertIsNone(indicadores._proteger_inteiro(5, indicadores._pessoas_distintas(mesma)))
        varias = [_linha(i, f"900.00{i}-{i}", f"PESSOA FICTICIA {'ABCDE'[i - 1]}") for i in range(1, 6)]
        self.assertEqual(indicadores._pessoas_distintas(varias), 5)


if __name__ == "__main__":
    unittest.main()
