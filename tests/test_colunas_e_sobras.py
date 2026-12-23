"""Erros do leitor encontrados ao comparar fotos do Diário com a base (22/12/2026). Nomes, matrículas (começam com 9)
e processos (ano 2099) fictícios; formato igual ao publicado."""
import unittest

from observatorio.gerencias.gediv import catalogo, classificador as K

CAB = "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO\nDIRETORIA EXECUTIVA DE RECURSOS HUMANOS RESENHA Nº : {n}/2026\nGERÊNCIA EXECUTIVA DE CONCESSÃO DE DIREITOS E VANTAGENS EXPEDIENTE DO DIA : 05-01-2026\n"
C = {
'abono':CAB.format(n='01')+"DEFERIU os Processos de ABONO DE PERMANÊNCIA abaixo relacionados:\nNº Processo Lotacao Matricula Nome Parecer\nSAD-PSE-2099/90005 SEC.EST.DESENVOLVIMENTO HUMANO 9010001 JOANA TESTE DO NASCIMENTO 015/2026\nS A D - P S E - 2 0 9 9 / 9 0 0 0 3 S E C . D E E S T A D O D A CULTURA 9 0 1 0 0 0 2 P E D R IN HO SA L E S T E S T E 0 0 3 /2 0 2 6\nS A D - P S E - 2 0 9 9 / 9 0 0 0 2 S E C . E S T . E D U C A C A O 9 0 1 0 0 0 3 M A R IA D O T E S T E 0 1 /2 0 2 6\nSAD-PSE-2099/90006 SEC.EST. ADMINISTRACAO 9010004 MATEUS TESTE RIBEIRO 017/2026\nPUBLIQUE-SE",
'desav_origem':CAB.format(n='0025')+"resolve DEFERIR os Processos de DESAVERBAÇÃO de Tempo de Serviço dos servidores abaixo:\nLotacao Processo Matricula Nome Origem do tempo Data Inicio Data Final Total Dias\nSEC.EST.SAUDE SAD-PSE-2099/90011 9010005 PEDRO TESTE NETO Tempo Publico Estadual 01/01/2000 30/07/2008 3.133\nPUBLIQUE-SE",
'desav_parecer':CAB.format(n='032')+"resolve INDEFERIR os Processos de DESAVERBAÇÃO de Tempo de Serviço dos servidores abaixo:\nLotação Processo Matricula Nome Parecer DataInicio Data Final Total Dias\nOrigem do tempo => Empresa Privada\nSEC.EST.SEGUR E DEFESA SOCIAL SAD-PSE-2099/90004 9010006 ELISA TESTE DA SILVA PBPREV/OF051-26 23/11/1972 04/08/1978 518\nPUBLIQUE-SE",
'anot':CAB.format(n='036')+"DEFERIR os seguintes PROCESSOS DE ANOTAÇÃO DE TEMPO DE SERVIÇO / CONTRIBUIÇÃO:\nLotacao Nº Processo Matricula Nome Privada | Federal | Estadual Municipal\nSEC.EST.ADM. PENITENCIARIA SAD-PSE-2099/90010 9010007 GILSON TESTE DA SILVA 5.217 o\nSEC.EST.ADM. PENITENCIARIA SAD-PSE-2099/90001 9010008 MARIO TESTE PEREIRA o 1.264\nSEC.EST.FAZENDA SAD-PSE-2099/90009 9010009 SILVIA TESTE OLIVEIRA 730 0 0 0\nPublicado no D.O.E. Edição do dia :",
'nivel':CAB.format(n='567')+"DEFERIU os Processos de PROGRESSÃO FUNCIONAL HORIZONTAL dos Profissionais do Grupo SAUDE abaixo relacionados:\nNº Processo Matricula Nome Cargo Niv. Ant. Atual\nSAD-PSE-2099/90015 901001-0 JANE TESTE DE LIMA FISIOTERAPEUTA NEE RNT\nSAD-PSE-2099/90016 901001-1 LUCIA TESTE TRINDADE MEDICO O G W\nSAD-PSE-2099/90017 901001-2 SILVIO TESTE GONCALVES MEDICO NERRDHHD\nSAD-PSE-2099/90013 901001-3 YURI TESTE SILVA FISIOTERAPEUTA P\nSAD-PSE-2099/90014 901001-4 ANA TESTE SILVA PROFESSOR DE EDUCACAO BAS III III IV\nPUBLIQUE-SE",
'conv':CAB.format(n='260')+"resolve INDEFERIR os Processos de DESAVERBAÇÃO de Conversão de Licença especial do(s) servidor(es) abaixo:\nLotacao Processo Matricula Nome Origem do tempo Data Inicio Data Final Total Dias\nSEC.EST.EDUCACAO SAD-PSE-2099/90012 9010017 FRANCISCO TESTE DE MENEZES Conversao de Licenca 01/04/1986 01/04/1996 360\nPUBLIQUE-SE"}

C["inicial"]=CAB.format(n='029')+"DEFERIU os Processos de PROGRESSÃO FUNCIONAL VERTICAL dos Profissionais do Grupo MAGISTÉRIO abaixo relacionados:\nNº Processo Matricula Nome Cargo Clas. Ant. Atual\nSAD-PSE-2099/90007 901001-5 BIANCA TESTE LIMA P ROFESSOR DE EDUCACAO BAS I I I B C\nSAD-PSE-2099/90008 901001-6 ANACARLA TESTE BRAGA PROFESSOR DE EDUCACAO BAS III B C\nPUBLIQUE-SE"


def ler(caso):
    return {d.processo: d for d in K.classificar([(1, C[caso])], "teste").decisoes}


class ColunasESobras(unittest.TestCase):
    def test_linha_letra_a_letra_nao_some(self):
        d = ler("abono")
        self.assertEqual(4, len(d))
        self.assertEqual(("9010002", None), (d["SAD-PSE-2099/90003"].matricula, d["SAD-PSE-2099/90003"].servidor))
        self.assertEqual("9010003", d["SAD-PSE-2099/90002"].matricula)
        self.assertIn("letra a letra", d["SAD-PSE-2099/90002"].detalhe["pendencias"][0])

    def test_inicial_do_cargo_volta_para_o_cargo(self):
        d = ler("inicial")["SAD-PSE-2099/90007"]
        self.assertEqual(("BIANCA TESTE LIMA", "PROFESSOR DE EDUCACAO BAS III"), (d.servidor, d.cargo))
        self.assertEqual("C", d.detalhe["classe_posterior"])

    def test_nome_unico_fica_como_impresso(self):
        self.assertEqual("ANACARLA TESTE BRAGA", ler("inicial")["SAD-PSE-2099/90008"].servidor)

    def test_origem_datas_e_total_em_campos_proprios(self):
        d = ler("desav_origem")["SAD-PSE-2099/90011"]
        self.assertEqual(("PEDRO TESTE NETO", None), (d.servidor, d.cargo))
        self.assertEqual((3133, "01/01/2000", "30/07/2008", "TEMPO PUBLICO ESTADUAL"),
                         tuple(d.detalhe[k] for k in ("dias", "periodo_inicial", "periodo_final", "origem_tempo")))

    def test_numero_do_parecer_nao_vira_dias(self):
        d = ler("desav_parecer")["SAD-PSE-2099/90004"]
        self.assertEqual(("ELISA TESTE DA SILVA", 518, "PBPREV/OF051-26"), (d.servidor, d.detalhe["dias"], d.detalhe["parecer"]))

    def test_dias_incompletos_vao_para_conferencia_sem_adivinhar_coluna(self):
        d = ler("anot")
        self.assertEqual(("MARIO TESTE PEREIRA", None), (d["SAD-PSE-2099/90001"].servidor, d["SAD-PSE-2099/90001"].cargo))
        self.assertNotIn("dias_federal", d["SAD-PSE-2099/90001"].detalhe)
        self.assertIn("1.264", d["SAD-PSE-2099/90001"].detalhe["observacoes"][0])
        self.assertEqual(730, d["SAD-PSE-2099/90009"].detalhe["dias_privada"])

    def test_sobra_ilegivel_sai_do_cargo_e_nenhum_nivel_e_inventado(self):
        d = ler("nivel")
        self.assertEqual({"FISIOTERAPEUTA", "MEDICO", "PROFESSOR DE EDUCACAO BAS III"}, {x.cargo for x in d.values()})
        self.assertNotIn("nivel_atual", d["SAD-PSE-2099/90016"].detalhe)
        self.assertIn("O G W", d["SAD-PSE-2099/90016"].detalhe["pendencias"][0])
        self.assertEqual("IV", d["SAD-PSE-2099/90014"].detalhe["nivel_atual"])

    def test_conversao_de_licenca_nao_fica_no_nome(self):
        d = ler("conv")["SAD-PSE-2099/90012"]
        self.assertEqual(("FRANCISCO TESTE DE MENEZES", 360), (d.servidor, d.detalhe["dias"]))

    def test_cargo_colado_ou_de_duas_pessoas(self):
        self.assertEqual(("TECNICOEM DEFESAAGROPECUARIA", None), K._separar_sobra_do_cargo("TECNICOEM DEFESAAGROPECUARIA"))
        self.assertEqual(("ANALISTA DE SISTEMAS", None), K._separar_sobra_do_cargo("ANALISTA DE SISTEMAS"))
        self.assertEqual(None, K._separar_sobra_do_cargo("MEDICO 901001-8 FULANA TESTE ENFERMEIRO")[0])

    def test_ponto_solto_no_lugar_dos_dias_nao_derruba_a_leitura(self):
        cauda, detalhe = K._evolucao("ANA TESTE 0 . 365 0", catalogo.TEMPO, None, "TS-01")
        self.assertNotIn("dias_privada", detalhe)


if __name__ == "__main__":
    unittest.main()
