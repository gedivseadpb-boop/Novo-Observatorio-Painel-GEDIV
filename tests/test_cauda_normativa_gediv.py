"""09/01/2026, p. 24: a menção a 2015 é da RESOLUÇÃO Nº 01/2026, não da resenha 021/2025.

Textos sintéticos, no formato da página (nenhum dado real). Sem o corte no ato normativo datado, a resenha
"engolia" a resolução e saía como republicação de 2015, com o carimbo da resolução nas pendências.
"""
import unittest

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv.classificador import classificar

RESENHA = """SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 021/2025
DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA: 08-01-2026
GERÊNCIA EXECUTIVA DE CONCESSÃO DE DIREITOS E VANTAGENS
O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, no uso das atribuições, DEFERIU os Processos dos Profissionais do
Grupo Ocupacional de Polícia Civil de PROGRESSÃO FUNCIONAL HORIZONTAL abaixo relacionados:
Nº do Documento Matrícula Nome Cargo Niv. Ant. Atual
SAD-PSE-2026/00053 955981-8 PESSOA DE TESTE UM Delegado de Polícia NÍVEL 2 NÍVEL 3
Secretário de Estado da Administração"""

RESOLUCAO = """RESOLUÇÃO Nº 01, DE 07 DE JANEIRO DE 2026.
Altera a Resolução nº 01/SEAD, de 29 de junho de 2015, que define a metodologia da Avaliação Especial de
Desempenho do servidor público civil em Estágio Probatório e dá outras providências.
O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, no uso das atribuições que lhe confere o art. 3º da Lei nº 8.186,
combinado com o artigo 35 do Decreto n.º 35.784 de 26 de março de 2015, republicado no D.O.E.
de 29 de junho de 2015,
RESOLVE:
Art. 1º Fica alterado o item Disciplina dos anexos I e II."""


class TesteMencaoDe2015(unittest.TestCase):
    def test_resolucao_datada_encerra_a_resenha_e_leva_a_mencao_de_2015(self):
        r = classificar([(24, RESENHA + "\n" + RESOLUCAO)], "x")
        self.assertEqual(len(r.atos), 1)
        ato = r.atos[0]
        self.assertEqual((ato.numero, ato.natureza), ("21/2025", C.ORIGINAL))
        self.assertFalse([p for p in ato.pendencias if "2015" in p], ato.pendencias)
        self.assertTrue(any("ato normativo datado" in p for p in ato.pendencias), ato.pendencias)
        self.assertEqual([d.processo for d in r.decisoes], [None])
        self.assertTrue(r.decisoes[0].detalhe["numero_documento_impresso"])

    def test_controle_negativo_republicacao_com_carimbo_proprio_mantem_2015(self):
        texto = RESENHA.replace(
            "Secretário de Estado da Administração",
            "PUBLIQUE-SE\nPublicado no D.O.E. edição do dia: 29/06/2015\nREPUBLICAR POR INCORREÇÃO",
        )
        r = classificar([(24, texto)], "x")
        self.assertEqual(r.atos[0].natureza, C.REPUBLICACAO)
        self.assertTrue(any("2015-06-29" in p for p in r.atos[0].pendencias), r.atos[0].pendencias)
        self.assertFalse([f for f in r.fora_escopo if f.tipo == "RESOLUCAO"])

    def test_resolucao_de_outro_ato_apos_publique_se_nao_vira_evento(self):
        original = RESENHA.replace("Secretário de Estado da Administração", "PUBLIQUE-SE")
        vizinha = "RESOLUÇÃO Nº 01, DE 07 DE JANEIRO DE 2026.\nPublicado no D.O.E. edição do dia: 29/06/2015\nREPUBLICAR POR INCORREÇÃO"
        r = classificar([(24, original + "\n" + vizinha)], "x")
        self.assertEqual(r.atos[0].natureza, C.ORIGINAL)
        self.assertFalse(r.eventos)
        self.assertEqual(len(r.decisoes), 1)

    def test_citacao_interna_nao_encerra_o_ato_antes_da_grade(self):
        texto = RESENHA.replace(
            "Nº do Documento",
            "DE ACORDO COM A\nRESOLUÇÃO Nº 01, DE 07 DE JANEIRO DE 2026.\nNº do Documento",
        )
        r = classificar([(24, texto)], "x")
        self.assertEqual(len(r.decisoes), 1)
        self.assertEqual(r.atos[0].natureza, C.ORIGINAL)


if __name__ == "__main__":
    unittest.main()
