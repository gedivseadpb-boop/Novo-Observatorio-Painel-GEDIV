"""Quadro do expediente do jornal no meio de uma grade (DOE de 07/01/2026, p. 2, Resenha 009/2026): a grade começa na
coluna esquerda, é cortada pelo quadro "GOVERNO DO ESTADO / SECRETARIA DE ESTADO DA COMUNICAÇÃO INSTITUCIONAL / EMPRESA
PARAIBANA DE COMUNICAÇÃO ... LGPD" e continua no alto da coluna direita, repetindo a última linha. O quadro é mobiliário
da página: não encerra o ato. A linha repetida na virada conta uma vez. Dados FICTÍCIOS; só a forma é a real."""
import unittest

from observatorio.gerencias.gediv.classificador import classificar

ATO = ("SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 009/2026 /DEREH/GS\n"
       "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA: 05-01-2026\n"
       "GERÊNCIA EXECUTIVA DE CONC. DE DIREITOS E VANTAGENS\n"
       "O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, usando a atribuição que lhe confere o anexo V, da Lei nº 13.099, de 14 de "
       "março de 2024, combinado com a Lei nº 11.359/2019 que DEFERIU os Processos de PROGRESSÃO FUNCIONAL HORIZONTAL do "
       "Grupo Ocupacional de Apoio Judiciário GAJ-1700:\n"
       "Nº Processo Matricula Nome Cargo Niv. Ant. Atual\n"
       "SAD-PSE-2025/90001 900001-1 PESSOA FICTICIA UM POLICIAL II V\n"
       "PENAL\n")
QUADRO = ("GOVERNO DO ESTADO\n"
          "Governador Pessoa Ficticia\n"
          "SECRETARIA DE ESTADO DA COMUNICAÇÃO INSTITUCIONAL\n"
          "EMPRESA PARAIBANA DE COMUNICAÇÃO S.A.\n"
          "BR 101 - Km 03 - Distrito Industrial - João Pessoa-PB - CEP 58082-010\n"
          "DIRETORA PRESIDENTE DIRETORA ADMINIST. FINANCEIRA E DE PESSOAS\n"
          "GERENTE EXECUTIVO DE EDITORAÇÃO\n"
          "GOVERNO DO ESTADO\n"
          "PUBLICAÇÕES: https://doepb.com.br/\n"
          "Assinatura Digital Anual..............R$ 346,50\n"
          "Número Atrasado.......................R$ 4,00\n"
          "A responsabilidade integral pelo correto tratamento dos dados pessoais constantes nos\n"
          "documentos encaminhados para publicação, recai exclusivamente sobre o órgão, entidade\n"
          "ou empresa solicitante, em observância aos princípios e bases legais da LGPD.\n")
CONTINUACAO = ("SAD-PSE-2025/90001 900001-1 PESSOA FICTICIA UM POLICIAL PENAL II V\n"
               "SAD-PSE-2025/90002 900002-2 PESSOA FICTICIA DOIS POLICIAL PENAL III IV\n"
               "SAD-PSE-2025/90003 900003-3 PESSOA FICTICIA TRES POLICIAL PENAL III IV\n"
               "Publicado no D.O.E. Edição do dia :\n"
               "Republicado por Incorreção\n"
               "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 012/2026 - DEREH/GS/SEAD\n"
               "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA : 05-01-2026\n"
               "O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO DEFERIU os Processos de PROGRESSÃO FUNCIONAL VERTICAL PLENA do Grupo GAJ\n"
               "Processo Matricula Nome Cargo Classe P/Classe\n"
               "SAD-PSE-2025/90012 900012-1 PESSOA FICTICIA DOZE POLICIAL PENAL A B\n"
               "PUBLIQUE-SE\n")


class TesteExpedienteDoJornal(unittest.TestCase):
    def setUp(self):
        self.r = classificar([(2, ATO + QUADRO + CONTINUACAO)], "arquivo-de-teste")
        self.ato = {a.numero: a for a in self.r.atos}

    def test_grade_continua_depois_do_quadro(self):
        procs = [d.processo for d in self.r.decisoes if d.ato_id == self.ato["9/2026"].id]
        self.assertEqual(sorted(set(procs)), ["SAD-PSE-2025/90001", "SAD-PSE-2025/90002", "SAD-PSE-2025/90003"])

    def test_linha_repetida_na_virada_conta_uma_vez(self):
        procs = [d.processo for d in self.r.decisoes if d.ato_id == self.ato["9/2026"].id]
        self.assertEqual(procs.count("SAD-PSE-2025/90001"), 1)

    def test_ato_seguinte_intacto(self):
        procs = [d.processo for d in self.r.decisoes if d.ato_id == self.ato["12/2026"].id]
        self.assertEqual(procs, ["SAD-PSE-2025/90012"])


if __name__ == "__main__":
    unittest.main()
