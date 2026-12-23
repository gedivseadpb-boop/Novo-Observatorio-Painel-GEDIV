"""Outras licenças: as 8 maternidades ausentes da versão 63bcca0 (bastão da Dot de 21/12/2026). Dados FICTÍCIOS que
reproduzem a disposição impressa dos três blocos:
- 13/01 p.7 (027/2026) e 24/01 p.1 (054/2026): "Nº da Resenha" seguido de 3 linhas de cabeçalho do jornal/data antes do
  nome da gerência; a janela de 4 linhas não chegava ao nome da GEDIV e o bloco todo era descartado.
- 31/01 p.2 (065/2026): o quadro do expediente do jornal ("GOVERNO DO ESTADO / SECRETARIA DE ESTADO DA COMUNICAÇÃO
  INSTITUCIONAL / ... LGPD") impresso entre o cabeçalho do ato e a grade; a linha da Comunicação Institucional fechava o
  bloco como se fosse outra secretaria."""
import unittest

from observatorio.gerencias.gediv import outras_licencas as OL

CAB_LONGO = ("Nº da Resenha: 027/2026\n"
             "GOVERNO DO GOVERNO DO ESTADO DA PARAÍBA\n"
             "12/01/2026\n"
             "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO.\n"
             "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS / GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
             "O Diretor Executivo de Recursos Humanos ... DEFERIU os seguintes pedidos:\n"
             "Órgão/Secretaria Nome Matrícula Regime Dias Início Término\n"
             "Funcional Previdência\n")
GRADE = ("TIPO DE LICENÇA => DOENÇA NÃO RELACIONADA AO TRABALHO\n"
         "SEE - REGIONAL 01 - JPA PESSOA FICTICIA UM 9100001 RPPS 90 10/01/2026 09/04/2026\n"
         "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
         "- SES - HOSPITAL FICTICIO PESSOA FICTICIA DOIS 9100002 RGPS 180 21/12/2025 18/06/2026\n"
         "DE FICCAO\n"
         "SEE - REGIONAL 01 - JPA PESSOA FICTICIA TRES 9100003 RPPS 180 05/01/2026 03/07/2026\n")
QUADRO = ("GOVERNO DO ESTADO\n"
          "Governador Pessoa Ficticia\n"
          "SECRETARIA DE ESTADO DA COMUNICAÇÃO INSTITUCIONAL\n"
          "EMPRESA PARAIBANA DE COMUNICAÇÃO S.A.\n"
          "DIRETORA PRESIDENTE\n"
          "GOVERNO DO ESTADO\n"
          "Assinatura Digital Anual........R$ 1,00\n"
          "ou empresa solicitante, em observância aos princípios e bases legais da LGPD.\n")
CAB_065 = ("SEC.EST.EDUCACAO PESSOA FICTICIA ZERO 910000-1 ESTATUTARIO 30 28/01/2026 26/02/2026\n"
           "GOVERNO DO GOVERNO DO ESTADO DA PARAÍBA Nº da Resenha: 065/2026\n"
           "30/01/2026\n"
           "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO.\n"
           "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS / GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
           "O Diretor Executivo de Recursos Humanos ... DEFERIU os seguintes pedidos:\n")


class TesteCabecalhoDoBlocoDeLicencas(unittest.TestCase):
    def test_nome_da_gerencia_depois_de_tres_linhas_de_cabecalho(self):
        itens = OL.extrair([(7, CAB_LONGO + GRADE + "PUBLIQUE-SE\n")], "sha", "2026-01-13")
        self.assertEqual([(i.resenha, i.subtipo, i.matricula) for i in itens],
                         [("027/2026", "MATERNIDADE", "9100002"), ("027/2026", "MATERNIDADE", "9100003")])
        self.assertTrue(all(i.situacao == "LIDA" for i in itens))

    def test_quadro_do_expediente_entre_cabecalho_e_grade_nao_fecha_o_bloco(self):
        texto = CAB_065 + QUADRO + "Órgão/Secretaria Nome Matrícula Regime Dias Início Término\n" + GRADE
        itens = OL.extrair([(2, texto)], "sha", "2026-01-31")
        self.assertEqual([(i.resenha, i.matricula, i.regime, i.dias) for i in itens],
                         [("065/2026", "9100002", "RGPS", "180"), ("065/2026", "9100003", "RPPS", "180")])

    def test_cabecalho_de_outra_gerencia_continua_fora(self):
        outra = CAB_LONGO.replace("GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS", "GERÊNCIA EXECUTIVA DE OUTRA COISA")
        self.assertEqual(OL.extrair([(7, outra + GRADE)], "sha", "2026-01-13"), [])

    def test_janela_nao_atravessa_a_grade_ate_outro_ato(self):
        # Cabeçalho sem nome de gerência, com a grade logo abaixo; o nome da GEDIV só aparece no ATO SEGUINTE. A janela
        # para no começo da grade e não empresta a gerência do ato vizinho.
        sem_gerencia = ("Nº da Resenha: 070/2026\nSECRETARIA DE ESTADO DA ADMINISTRAÇÃO.\n"
                        "Órgão/Secretaria Nome Matrícula Regime Dias Início Término\n"
                        "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
                        "GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
                        "SEE PESSOA FICTICIA QUATRO 9100004 RPPS 180 05/01/2026 03/07/2026\n")
        self.assertEqual(OL.extrair([(1, sem_gerencia)], "sha", "2026-01-13"), [])

    def test_quadro_incompleto_nao_e_retirado(self):
        # Sem o fim da LGPD o quadro não é reconhecido: a linha da Comunicação Institucional continua fechando o bloco.
        quadro_sem_fim = QUADRO.replace("bases legais da LGPD", "bases legais")
        texto = CAB_065 + quadro_sem_fim + GRADE
        self.assertEqual(OL.extrair([(2, texto)], "sha", "2026-01-31"), [])


class TesteColunaDeRegimeComoImpressa(unittest.TestCase):
    """045 de 22/01 imprime a coluna "Regime" (ESTATUTARIO); 051 de 23/01 imprime "Regime / Previdência" (RPPS), para a
    mesma licença. O literal fica como impresso, e o rótulo da coluna diz o que ele é; nada é convertido."""

    def test_rotulo_da_coluna_acompanha_o_literal(self):
        simples = ("Nº da Resenha : 045/2026\nSECRETARIA DE ESTADO DA ADMINISTRAÇÃO 15/01/2026\n"
                   "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS / GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
                   "Secretaria Nome Matricula Regime Dias Inicio Termino\n"
                   "Tipo de Licença => Licença Maternidade\n"
                   "SEC.EST.EDUCACAO PESSOA FICTICIA CINCO 910005-7 ESTATUTARIO 180 02/01/2026 30/06/2026\n")
        previdencia = CAB_LONGO.replace("027/2026", "051/2026") + GRADE
        um_so = previdencia.replace("Regime Dias Início Término\nFuncional Previdência\n",
                                    "Funcional Regime Previdência Dias Início Término\n")
        (a,) = OL.extrair([(2, simples)], "sha", "2026-01-22")
        b = OL.extrair([(2, previdencia)], "sha", "2026-01-23")
        c = OL.extrair([(1, um_so)], "sha", "2026-01-24")
        self.assertEqual((a.regime, a.coluna_regime), ("ESTATUTARIO", "REGIME"))
        self.assertEqual({(i.regime, i.coluna_regime) for i in b}, {("RGPS", "REGIME PREVIDENCIA"), ("RPPS", "REGIME PREVIDENCIA")})
        self.assertEqual({i.coluna_regime for i in c}, {"REGIME PREVIDENCIA"})

    def test_sem_titulo_de_coluna_nao_presume(self):
        sem = CAB_LONGO.replace("Órgão/Secretaria Nome Matrícula Regime Dias Início Término\nFuncional Previdência\n", "")
        self.assertEqual({i.coluna_regime for i in OL.extrair([(7, sem + GRADE)], "sha", "2026-01-13")}, {None})


if __name__ == "__main__":
    unittest.main()
