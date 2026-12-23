"""F-11: equivalências condicionais de grupo ('TEC. ADM' -> AST, 'STF' -> SFT) só valem com homologação formal.

Sem homologação, o ato fica sem grupo e com pendência para revisão humana, preservando a expressão publicada.
Com homologação, a equivalência ainda exige evidência POSITIVA de cargo compatível (cargos ausentes não bastam).
"""
import json
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv.classificador import classificar

CARGOS_AST = ["TECNICO ADMINISTRATIVO"]


class TesteSemHomologacao(unittest.TestCase):
    """Estas verificações simulam o estado SEM homologação (`homologacoes_temporarias()` vazio): o registro real passou a
    homologar 'TEC. ADM' = AST em 29/11/2026 (D-19), mas a regra de falha fechada precisa continuar testada."""

    def test_registro_versionado_homologa_tec_adm_e_stf_em_29_11_2026(self):
        homologadas = C._ler_homologacoes()
        self.assertEqual(set(homologadas), {"TEC. ADM", "STF"})
        self.assertEqual((homologadas["TEC. ADM"]["grupo"], homologadas["STF"]["grupo"]), ("AST", "SFT"))
        for h in homologadas.values():
            self.assertIn("29/11/2026", h["ato_de_homologacao"])
        self.assertEqual(C.VERSAO_REGRAS, C.VERSAO_REGRAS_BASE + "+AST+SFT")

    def test_resenha_174_de_15_04_2026_vira_ast_com_o_registro_real(self):
        texto = ("RESENHA Nº : 174/2026 - DEREH/GS/SEAD EXPEDIENTE DO DIA : 13-04-2026 O SECRETARIO DE ESTADO DA ADMINISTRACAO "
                 "DEFERIU os Processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo TEC. ADM. Processo Matricula Nome Cargo Classe\n"
                 "SAD-PSE-2026/90001 900001-1 PESSOA FICTICIA TECNICO ADMINISTRATIVO A E\nPUBLIQUE-SE")
        ato = classificar([(1, texto)], "arquivo-de-teste").atos[0]
        self.assertEqual((ato.grupo, ato.grupo_expressao), ("AST", "TEC. ADM"))

    def test_tec_adm_e_ast_pela_regra_da_responsavel_mesmo_sem_registro(self):
        # D-53 (03/12/2026): "TEC ADM. TECNICO ADMINISTRATIVO, TECNICO ADM = AST", sem depender do registro.
        with C.homologacoes_temporarias():
            codigo, expressao, pendencia = C.avaliar_grupo(C.normalizar("DO GRUPO TEC. ADM."), cargos=CARGOS_AST)
        self.assertEqual((codigo, expressao, pendencia), ("AST", "TEC. ADM", None))

    def test_sigla_ast_literal_continua_valendo(self):
        self.assertEqual(C.avaliar_grupo(C.normalizar("GRUPO TEC. ADM E AST"))[0], "AST")
        self.assertIsNone(C.avaliar_grupo(C.normalizar("GRUPO TEC. ADM E MAG"))[0])

    def test_citacao_da_lei_14386_ao_lado_de_tec_adm_nao_basta(self):
        # Preâmbulo das resenhas 524 e 527 de 03/10/2026 (conjunto-ouro): lei citada, grupo 'TEC. ADM.', sem sigla AST.
        preambulo = C.normalizar("COMBINADO COM A LEI Nº 14.386/2026 QUE DEFERIU OS PROCESSOS DE PROGRESSAO FUNCIONAL "
                                 "VERTICAL DO GRUPO TEC. ADM.")
        with C.homologacoes_temporarias():
            self.assertEqual(C.avaliar_grupo(preambulo, cargos=CARGOS_AST)[:2], ("AST", "TEC. ADM"))   # D-53
        with C.homologacoes_temporarias("TEC. ADM"):
            self.assertEqual(C.avaliar_grupo(preambulo, cargos=CARGOS_AST)[:2], ("AST", "TEC. ADM"))

    def test_stf_e_sft_pela_regra_da_responsavel_mesmo_sem_registro(self):
        with C.homologacoes_temporarias():   # D-53: "STF = SFT"
            codigo, expressao, pendencia = C.avaliar_grupo(
                C.normalizar("DO GRUPO STF AUDITOR FISCAL TRIBUTARIO ESTADUAL"), cargos=["AUDITOR FISCAL TRIBUTARIO"])
        self.assertEqual((codigo, expressao, pendencia), ("SFT", "STF", None))

    def test_stf_homologado_vira_sft_so_com_enquadramento_fiscal_e_cargo_compativel(self):
        preambulo = C.normalizar("DO GRUPO STF AUDITOR FISCAL TRIBUTARIO ESTADUAL")
        self.assertEqual(C.avaliar_grupo(preambulo, cargos=["AUDITOR FISCAL TRIBUTARIO"])[:2], ("SFT", "STF"))   # registro real
        self.assertEqual(C.avaliar_grupo(C.normalizar("DO GRUPO STF"), cargos=["TECNICO ADMINISTRATIVO"])[0], "SFT")   # D-53

    def test_ato_real_fica_sem_grupo_e_com_pendencia(self):
        texto = ("RESENHA Nº 524/2026 - DEREH/GS/SEAD O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os Processos de "
                 "PROGRESSAO FUNCIONAL VERTICAL do Grupo TEC. ADM. Processo Matricula Nome Cargo Classe\n"
                 "SAD-PSE-2026/90001 900001-1 PESSOA FICTICIA TECNICO ADMINISTRATIVO A B\nPUBLIQUE-SE")
        with C.homologacoes_temporarias():
            resultado = classificar([(1, texto)], "arquivo-de-teste")
        self.assertEqual(len(resultado.atos), 1)
        ato = resultado.atos[0]
        self.assertEqual((ato.grupo, ato.grupo_expressao), ("AST", "TEC. ADM"))   # D-53


class TesteComHomologacao(unittest.TestCase):
    @C.homologacoes_temporarias("TEC. ADM")
    def test_tec_adm_sem_cargos_e_ast(self):   # D-53: o grupo do ato basta
        codigo, _, pendencia = C.avaliar_grupo(C.normalizar("DO GRUPO TEC. ADM."))
        self.assertEqual((codigo, pendencia), ("AST", None))

    @C.homologacoes_temporarias("TEC. ADM")
    def test_tec_adm_com_cargo_compativel_normaliza(self):
        self.assertEqual(C.avaliar_grupo(C.normalizar("DO GRUPO TEC. ADM."), cargos=CARGOS_AST)[:2], ("AST", "TEC. ADM"))

    @C.homologacoes_temporarias("TEC. ADM")
    def test_outro_grupo_no_mesmo_ato_continua_ambiguo(self):
        self.assertIsNone(C.avaliar_grupo(C.normalizar("DO GRUPO TEC. ADM. E MAG"), cargos=["PROFESSOR"])[0])

    def test_homologacao_temporaria_e_restaurada(self):
        with C.homologacoes_temporarias("TEC. ADM"):
            self.assertFalse(C.equivalencia_homologada("STF"))
        with C.homologacoes_temporarias():
            self.assertFalse(C.equivalencia_homologada("TEC. ADM"))
        self.assertTrue(C.equivalencia_homologada("STF"))              # registro real restaurado


class TesteRegistroDeHomologacoes(unittest.TestCase):
    def ler(self, conteudo):
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "homologacoes.json"
            caminho.write_text(conteudo if isinstance(conteudo, str) else json.dumps(conteudo), encoding="utf-8")
            return C._ler_homologacoes(caminho)

    def test_exige_ato_formal_e_grupo_previsto(self):
        registro = {"equivalencias_homologadas": [
            {"expressao": "TEC. ADM", "grupo": "AST", "ato_de_homologacao": ""},          # sem ato
            {"expressao": "STF", "grupo": "AST", "ato_de_homologacao": "Portaria 1/2027"},  # grupo errado
            {"expressao": "XYZ", "grupo": "AST", "ato_de_homologacao": "Portaria 1/2027"},  # expressão fora da lista
        ]}
        self.assertEqual(self.ler(registro), {})

    def test_homologacao_valida_entra_e_muda_a_versao(self):
        registro = {"equivalencias_homologadas": [
            {"expressao": "TEC. ADM", "grupo": "AST", "ato_de_homologacao": "Portaria GEDIV 1/2027"}]}
        lido = self.ler(registro)
        self.assertEqual(set(lido), {"TEC. ADM"})
        self.assertEqual(C._versao_regras(lido), C.VERSAO_REGRAS_BASE + "+AST")

    def test_arquivo_malformado_falha_fechado(self):
        self.assertEqual(self.ler("{nao e json"), {})
        self.assertEqual(self.ler([1, 2]), {})


if __name__ == "__main__":
    unittest.main()


class TesteRegrasDaResponsavelD53(unittest.TestCase):
    """03/12/2026, por escrito: TEC ADM/TECNICO ADMINISTRATIVO/TECNICO ADM = AST; STF = SFT;
    Lei nº 12.455/2022 = GPC; EDUCAÇÃO = MAG. Valem também para o que já está guardado sem grupo."""

    def test_equivalencias_diretas(self):
        casos = {"TEC. ADM": "AST", "TEC ADM": "AST", "TECNICO ADMINISTRATIVO": "AST", "TÉCNICO ADM": "AST",
                 "TEC-ADM": "AST", "STF": "SFT", "LEI Nº 12.455/2022": "GPC", "12.455": "GPC", "EDUCAÇÃO": "MAG"}
        for exp, esperado in casos.items():
            with self.subTest(exp=exp):
                self.assertEqual(C.grupo_efetivo(None, exp), esperado)

    def test_dois_grupos_ou_supremo_nao_viram_grupo(self):
        self.assertIsNone(C.grupo_efetivo(None, "LEI NO 8.427/07 | ACI"))
        self.assertIsNone(C.grupo_efetivo(None, "SUPREMO TRIBUNAL FEDERAL"))
        self.assertIsNone(C.grupo_efetivo(None, None))

    def test_grupo_lido_vale_antes_da_equivalencia(self):
        self.assertEqual(C.grupo_efetivo("MAG", "TEC. ADM"), "MAG")

    def test_preambulo_da_lei_12455_e_da_educacao(self):
        self.assertEqual(C.identificar_grupo(C.normalizar("NOS TERMOS DA LEI Nº 12.455/2022"))[0], "GPC")
        self.assertEqual(C.identificar_grupo(C.normalizar("DO GRUPO EDUCAÇÃO"))[0], "MAG")

    def test_pendencia_antiga_de_grupo_e_reconhecida(self):
        for _, _, texto in C.EXPRESSOES_SEM_GRUPO:
            self.assertTrue(C.pendencia_de_grupo(texto))
        self.assertFalse(C.pendencia_de_grupo("matrícula fora do padrão"))


class TesteGrupoEspecialSemPccr(unittest.TestCase):
    """03/12/2026: o Grupo Especial (entrada pela Constituição) não tem PCCR; pode ter pedido indeferido.
    Deferido em ESP é suspeito e vai para conferência."""

    def _linha(self, resultado):
        return {"processo": "SAD-PSE-2026/90001", "matricula": "900001-1", "servidor": "PESSOA FICTICIA",
                "cargo": "AGENTE", "resultado": resultado, "eixo": C.PROGRESSAO, "modalidade": C.VERTICAL,
                "grupo": "ESP", "grupo_expressao": "GRUPO ESPECIAL", "subcategoria": None, "metodo": "",
                "id": "x", "conflito": None, "pendencias": "[]", "detalhe": "{}"}

    def test_deferido_em_esp_gera_alerta_e_indeferido_nao(self):
        from observatorio.operacao import csv_diario
        alerta = "grupo ESP sem PCCR com progressão deferida"
        self.assertIn(alerta, csv_diario.alertas(self._linha("DEFERIDO"), set()))
        self.assertNotIn(alerta, csv_diario.alertas(self._linha("INDEFERIDO"), set()))


class TesteGabaritoDaResponsavelSempreVale(unittest.TestCase):
    def test_linhas_com_nao_na_planilha_ficam_fora_mesmo_sem_a_planilha_na_pasta(self):
        import tempfile
        from pathlib import Path
        from observatorio.operacao import concordancia
        with tempfile.TemporaryDirectory() as d:
            fora = concordancia.rejeitadas_na_conferencia(Path(d))
        self.assertIn("b624b1cc55aaeeccdc5e", fora)   # nº da resenha divergente (204 x 214)
        self.assertEqual(len(concordancia.REJEITADAS_NO_GABARITO), 5)
        self.assertTrue(concordancia.REJEITADAS_NO_GABARITO <= fora)
