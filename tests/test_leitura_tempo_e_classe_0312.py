"""Regressão dos erros achados na conferência de 03/12/2026 (Tempo de Serviço e coluna Classe).

Todos os nomes, matrículas e números de processo abaixo são 100% FICTÍCIOS.
"""
from __future__ import annotations

import unittest

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv.classificador import _evolucao, classificar


class TesteTipoDeTempoDeServico(unittest.TestCase):
    def test_desaverbacao_de_conversao_de_licenca_especial_e_desaverbacao(self):
        # Resenha real: "DEFERIR os Processos de DESAVERBAÇÃO de Conversão de Licença especial".
        # A palavra "conversão" não pode jogar o ato para a pendência do TS-06.
        pre = C.normalizar("resolve DEFERIR os Processos de DESAVERBAÇÃO de Conversão de Licença especial do(s) servidor(es) abaixo")
        self.assertEqual(C.avaliar_subcategoria(pre), ("TS-02", None))

    def test_conversao_de_licenca_especial_sem_tempo_continua_pendente(self):
        pre = C.normalizar("DEFERIU os processos de CONVERSÃO DE LICENÇA ESPECIAL em pecúnia abaixo relacionados")
        sub, pend = C.avaliar_subcategoria(pre)
        self.assertIsNone(sub)
        self.assertIn("TS-06", pend)

    def test_desistencia_de_licenca_para_atividade_politica_e_ts04(self):
        # Decisão da GEDIV (03/12/2026): "é desistência de licença no tempo de serviço".
        pre = C.normalizar("despachou o Processo de DESISTÊNCIA DA LICENÇA PARA ATIVIDADE POLÍTICA, abaixo relacionado")
        self.assertEqual(C.avaliar_subcategoria(pre), ("TS-04", None))
        self.assertEqual(C.avaliar_subcategoria(C.compactar(pre), compacto=True), ("TS-04", None))

    def test_desistencia_de_licenca_especial_continua_pendente(self):
        sub, pend = C.avaliar_subcategoria(C.normalizar("DEFERIU os processos de DESISTÊNCIA DE LICENÇA ESPECIAL"))
        self.assertIsNone(sub)
        self.assertIn("TS-04 exige", pend)


def _horizontal_ast(num: str, cabecalho: str, linhas: list[str]) -> str:
    return (
        "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
        "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
        f"RESENHA Nº {num} - DEREH/GS/SEAD EXPEDIENTE DO DIA: 10-09-2026\n"
        "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os Processos de PROGRESSAO FUNCIONAL HORIZONTAL "
        "do Grupo TECNICO ADMINISTRATIVO - AST -:\n"
        f"{cabecalho}\n"
        + "\n".join(linhas)
        + "\nPUBLIQUE-SE"
    )


class TesteOrdemDoNivelHorizontal(unittest.TestCase):
    def test_cabecalho_atual_antes_de_anterior(self):
        # Resenha 506/2026: "Niv. Nº Processo Matricula Nome Cargo Atual Ant." e a linha traz "II I" (de I para II).
        texto = _horizontal_ast("990/2026", "Niv. Nº Processo Matricula Nome Cargo Atual Ant.", [
            "SAD-PSE-2099/99001 900901-1 PESSOA FICTICIA ALFA TECNICO ADMINISTRATIVO II I",
            "SAD-PSE-2099/99002 900902-2 PESSOA FICTICIA BETA TECNICO ADMINISTRATIVO III II",
        ])
        decs = classificar([(1, texto)], "arq-990").decisoes
        self.assertEqual(len(decs), 2)
        self.assertEqual([(d.detalhe["nivel_anterior"], d.detalhe["nivel_atual"]) for d in decs], [("I", "II"), ("II", "III")])
        self.assertEqual(decs[0].servidor, "PESSOA FICTICIA ALFA")
        self.assertEqual(decs[0].cargo, "TECNICO ADMINISTRATIVO")
        self.assertNotIn("sem avanço", " ".join(decs[0].detalhe["observacoes"]))

    def test_cabecalho_na_ordem_normal_nao_muda(self):
        texto = _horizontal_ast("991/2026", "Niv. Nº Processo Matricula Nome Cargo Ant. Atual", [
            "SAD-PSE-2099/99101 900911-1 PESSOA FICTICIA GAMA TECNICO ADMINISTRATIVO I II",
        ])
        d = classificar([(1, texto)], "arq-991").decisoes[0]
        self.assertEqual((d.detalhe["nivel_anterior"], d.detalhe["nivel_atual"]), ("I", "II"))
        self.assertNotIn("observacoes", d.detalhe)


class TesteCargoLidoComoClasse(unittest.TestCase):
    def test_fim_de_bas_nao_vira_classe(self):
        resto, detalhe = _evolucao("PESSOA FICTICIA ROFESSOR DE EDUCACAO AS", C.PROGRESSAO, C.VERTICAL, None)
        self.assertEqual(detalhe, {})
        self.assertTrue(resto.endswith("EDUCACAO AS"))

    def test_classes_coladas_de_verdade_continuam_lidas(self):
        _, detalhe = _evolucao("PESSOA FICTICIA TECNICO ADMINISTRATIVO AD", C.PROGRESSAO, C.VERTICAL, None)
        self.assertEqual((detalhe["classe_anterior"], detalhe["classe_posterior"]), ("A", "D"))


_FUNDAC = (
    "RESENHA Nº 929/2026\nJoão Pessoa, 23 de outubro de 2026\n"
    "O Presidente da Fundação Desenvolvimento da Criança e do Adolescente “Alice de Almeida”- FUNDAC no uso de suas "
    "atribuições, e tendo em vista o Parecer da SEAD, DESPACHOU o processo de ABONO DE PERMANÊNCIA abaixo relacionado:\n"
    "Nº NOME MATRÍCULA Nº PARECER/PROCESSO SITUAÇÃO\n"
)


class TesteListaFundacNomeAntesDoProcesso(unittest.TestCase):
    def _ler(self, linhas: str):
        r = classificar([(9, _FUNDAC + linhas)], "arq-fundac")
        self.assertEqual([(a.eixo, a.subcategoria) for a in r.atos], [(C.TEMPO, "ABONO_PERMANENCIA")])
        return [(d.processo, d.servidor, d.matricula, d.cargo, d.lotacao, d.resultado, d.detalhe.get("parecer")) for d in r.decisoes]

    def test_celulas_quebradas_em_varias_linhas(self):
        self.assertEqual(self._ler(
            "01 PESSOA FICTICIA ALFA 662.***-* PARECER Nº 34/2099/GEPAI/DEREH/\nSEAD\nFDC-PRC-2099/00751 DEFERIDO\n"
            "02 PESSOA FICTICIA BETA 662.***-* PARECER Nº 35/2099/GEPAI/DEREH/\nSEAD\nFDC-PRC-2099/00824 DEFERIDO\n"), [
            ("FDC-PRC-2099/00751", "PESSOA FICTICIA ALFA", "662.***-*", None, None, "DEFERIDO", "PARECER NO 34/2099/GEPAI/DEREH/SEAD"),
            ("FDC-PRC-2099/00824", "PESSOA FICTICIA BETA", "662.***-*", None, None, "DEFERIDO", "PARECER NO 35/2099/GEPAI/DEREH/SEAD"),
        ])

    def test_uma_pessoa_por_linha_e_resultado_de_cada_uma(self):
        lido = self._ler(
            "01 PESSOA FICTICIA ALFA 662.123-4 PARECER Nº 34/2099/GEPAI/DEREH/ SEAD FDC-PRC-2099/00751 DEFERIDO\n"
            "02 PESSOA FICTICIA BETA 662.124-2 PARECER Nº 35/2099/GEPAI/DEREH/ SEAD FDC-PRC-2099/00824 INDEFERIDO\n")
        self.assertEqual([(x[1], x[2], x[5]) for x in lido],
                         [("PESSOA FICTICIA ALFA", "662.123-4", "DEFERIDO"), ("PESSOA FICTICIA BETA", "662.124-2", "INDEFERIDO")])

    def test_duas_pessoas_na_mesma_linha(self):
        lido = self._ler(
            "01 PESSOA FICTICIA ALFA 662.123-4 PARECER Nº 34/2099/GEPAI/DEREH/ SEAD FDC-PRC-2099/00751 DEFERIDO "
            "02 PESSOA FICTICIA BETA 662.124-2 PARECER Nº 35/2099/GEPAI/DEREH/ SEAD FDC-PRC-2099/00824 DEFERIDO\n")
        self.assertEqual([x[1] for x in lido], ["PESSOA FICTICIA ALFA", "PESSOA FICTICIA BETA"])
        self.assertTrue(all(x[1] != "DEFERIDO" for x in lido))


class TesteCarimboDePublicacao(unittest.TestCase):
    def _ato(self, rodape: str):
        texto = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 952/2026 - DEREH/GS/SEAD EXPEDIENTE DO DIA: 01-07-2026\n"
            "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo AST:\n"
            "Processo Matricula Nome Cargo Classe P/Classe\n"
            "SAD-PSE-2099/95201 900952-1 PESSOA FICTICIA ALFA TECNICO ADMINISTRATIVO A D\n"
            f"{rodape}"
        )
        return classificar([(1, texto)], "arq-952").atos[0]

    def test_republicado_por_incorrecao_com_data_original(self):
        ato = self._ato("PUBLIQUE-SE\nPublicado no D.O.E. Edição do dia : 02/07/2026\nRepublicado por Incorreção")
        self.assertEqual(ato.natureza, C.REPUBLICACAO)
        self.assertIn("republicado por incorreção; publicação original em 2026-07-02", ato.pendencias)

    def test_carimbo_sem_a_palavra_republicado_fica_marcado_sem_presumir(self):
        ato = self._ato("Publicado no Diário Oficial do dia 02/07/2026")
        self.assertEqual(ato.natureza, C.ORIGINAL)
        self.assertTrue(any("carimbo de publicação anterior" in p and "2026-07-02" in p for p in ato.pendencias))

    def test_ato_sem_carimbo_nao_ganha_marca(self):
        ato = self._ato("PUBLIQUE-SE")
        self.assertFalse(any("carimbo" in p for p in ato.pendencias))


if __name__ == "__main__":
    unittest.main()
