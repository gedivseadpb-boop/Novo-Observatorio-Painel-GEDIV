"""Cabeçalho da gerência lido por OCR com erro (Resenha 018/2025 de licenças, DOE de 09/01/2026, pp. 24–25) e
continuação de resenha na coluna seguinte (Resenha 065/2026, DOE de 06/02/2026, p. 7). Dados FICTÍCIOS; só a forma
(cabeçalho, quebra de página, subtítulos, linha repetida, fecho) é a real.

Regras (bastão da Dot, 20/12/2026):
- o nome da gerência é julgado pelo cabeçalho inteiro: "CONC. DE DIREITOS" + palavra a até 2 letras de VANTAGENS, com a
  DEREH no mesmo cabeçalho, é a GEDIV lida com erro de OCR (o ato segue a regra normal e leva o aviso);
- com "CONC" no nome mas sem isso, a gerência fica INCERTA: vai para revisão, nunca é excluída em silêncio;
- outra gerência com nome legível continua excluída como outra gerência.
"""
import unittest

from observatorio.gerencias.gediv import exclusoes as EX
from observatorio.gerencias.gediv import outras_licencas as OL
from observatorio.gerencias.gediv.classificador import classificar

CAB_LICENCAS = ("GOVERNO DO GOVERNO DO ESTADO DA PARAÍBA Nº da Resenha: 018/2025\n"
                "08/01/2026\n"
                "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO.\n"
                "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS GERÊNCIA EXECUTIVA CONC. DE DIREITOS {nome}\n"
                "Diretor Executivo de Recursos Humanos por delegação de competência que lhe foi outorgada pela Portaria nº 237, "
                "Gs, datada de 18.07.88, de acordo com Laudo da Perícia Médica Oficial, DEFERIU seguintes pedidos:\n"
                "Órgão/Secretaria Nome Matricula Funcional Regime Previdência Dias Início Término\n"
                "TIPO DE LICENÇA => DOENÇA NÃO RELACIONADA AO TRABALHO\n"
                "SEE - REGIONAL 01 - JPA PESSOA FICTICIA UM 9100001 RPPS 90 29/12/2025 28/03/2026\n")
PAGINA_25 = ("Diário Oficial João Pessoa - Sexta-feira, 09 de Janeiro de 2026 25\n"
             "SEE - REGIONAL 01 - JPA PESSOA FICTICIA DOIS 9100002 RPPS 60 07/01/2026 07/03/2026\n"
             "TIPO DE LICENÇA => LICENÇA PATERNIDADE\n"
             "SECRETARIA DE ESTADO DO DESENVOLVIMENTO HUMANO PESSOA FICTICIA TRES 9100003 RGPS 20 28/12/2025 16/01/2026\n"
             "SECRETARIA DE ESTADO DO DESENVOLVIMENTO HUMANO PESSOA FICTICIA TRES 9100004 RGPS 20 28/12/2025 16/01/2026\n"
             "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
             + "".join(f"SECRETARIA DE ESTADO DA SAUDE - SES PESSOA FICTICIA M{n} 92000{n:02d} RGPS 180 20/12/2025 17/06/2026\n"
                       for n in range(1, 9))
             + "SECRETARIA DE ESTADO DA SAUDE - SES PESSOA FICTICIA REPETIDA 9299999 RGPS 180 20/12/2025 17/06/2026\n"
             + "SECRETARIA DE ESTADO DA SAUDE - SES PESSOA FICTICIA REPETIDA 9299999 RGPS 180 20/12/2025 17/06/2026\n"
             "DIRETOR EXECUTIVO DE RECURSOS HUMANOS\n"
             "Secretaria de Estado\nda Educação\nPortaria nº 011\n"
             "SECRETARIA DE ESTADO DA EDUCACAO PESSOA FICTICIA FORA 9399999 RPPS 30 01/01/2026 30/01/2026\n")


class TesteGerenciaPeloCabecalhoInteiro(unittest.TestCase):
    def _exclusao(self, nome):
        r = classificar([(24, CAB_LICENCAS.format(nome=nome))], "arquivo-de-teste")
        self.assertEqual(r.atos, [])
        return {f.numero: f for f in r.fora_escopo}["18/2025"]

    def test_vantagens_quebrado_pelo_ocr_e_gediv_licenca_saude(self):
        f = self._exclusao("INTAGENS")                       # como o OCR leu o DOE de 09/01/2026, p. 24
        self.assertEqual(f.motivo, EX.LICENCA_SAUDE)       # não é "outra gerência": é licença da GEDIV
        self.assertIn("OCR", f.expressao)                  # e o aviso de leitura com erro fica registrado

    def test_nome_legivel_continua_igual(self):
        f = self._exclusao("E VANTAGENS")
        self.assertEqual(f.motivo, EX.LICENCA_SAUDE)
        self.assertNotIn("OCR", f.expressao)

    def test_nome_com_conc_mas_ilegivel_vai_para_revisao(self):
        f = self._exclusao("XQZWKJ")
        self.assertEqual(f.motivo, EX.GERENCIA_INCERTA)

    def test_outra_gerencia_legivel_continua_excluida(self):
        texto = CAB_LICENCAS.format(nome="").replace("GERÊNCIA EXECUTIVA CONC. DE DIREITOS ",
                                                     "GERÊNCIA EXECUTIVA DE DIREITOS HUMANOS")
        f = {f.numero: f for f in classificar([(24, texto)], "arquivo-de-teste").fora_escopo}["18/2025"]
        self.assertEqual(f.motivo, EX.OUTRA_GERENCIA)


class TesteOutrasLicencasNaContinuacao(unittest.TestCase):
    def test_continuacao_na_pagina_seguinte_ate_a_secretaria_da_educacao(self):
        itens = OL.extrair([(24, CAB_LICENCAS.format(nome="INTAGENS")), (25, PAGINA_25)], "sha", "2026-01-09")
        self.assertEqual(len(itens), 12)                                   # 12 linhas físicas: 2 paternidade + 10 maternidade
        self.assertEqual([i.subtipo for i in itens].count("PATERNIDADE"), 2)
        self.assertEqual([i.subtipo for i in itens].count("MATERNIDADE"), 10)
        self.assertEqual({i.pagina for i in itens}, {25})
        self.assertEqual({i.resenha for i in itens}, {"018/2025"})         # o número como saiu no Diário
        self.assertNotIn("9399999", {i.matricula for i in itens})          # termina antes da Secretaria da Educação
        self.assertNotIn("9100001", {i.matricula for i in itens})          # doença não se mistura
        self.assertEqual(len({i.id for i in itens}), 12)                   # a linha repetida é guardada duas vezes...
        unicos = {(i.subtipo, i.matricula, i.inicio, i.termino) for i in itens}
        self.assertEqual(len(unicos), 11)                                  # ...e a contagem única a reconhece


class TesteContinuacaoNaColunaSeguinte(unittest.TestCase):
    def test_linha_no_alto_da_coluna_pertence_a_resenha_anterior(self):
        # DOE de 06/02/2026, p. 7: o cabeçalho da 065 fecha a coluna esquerda; a linha da grade abre a coluna direita,
        # logo antes do PUBLIQUE-SE e da 062 (prorrogação de posse).
        texto = ("SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 065/2026 - DEREH/GS/SEAD\n"
                 "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA : 05-02-2026\n"
                 "GERÊNCIA EXECUTIVA DE CONC. DE DIREITOS E VANTAGENS\n"
                 "O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, usando a atribuição que lhe confere o anexo V, da Lei nº 13.099, "
                 "de 14 de março de 2024, combinado com a Lei nº 11.359/2019 que DEFERIU os Processos de PROGRESSÃO "
                 "FUNCIONAL VERTICAL do Grupo GAJ\n"
                 "Processo Matricula Nome Cargo Classe P/Classe\n"
                 "SAD-PSE-2025/90065 965065-2 PESSOA FICTICIA GAJ POLICIAL PENAL B C\n"
                 "PUBLIQUE-SE\n"
                 "RESENHA Nº 062/2026/DEREH/GS/SEAD EXPEDIENTE DO DIA: 05/02/2026.\n"
                 "O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, conforme despacho da Gerência Operacional de Posse desta "
                 "Secretaria, DEFERIU os Processos de PRORROGAÇÃO DE POSSE abaixo relacionados:\n"
                 "SAD-PSE-2026/90062 PESSOA FICTICIA POSSE 09.03.2026 006/GOPOS/2026\n")
        r = classificar([(7, texto)], "arquivo-de-teste")
        atos = {a.id: a.numero for a in r.atos}
        donos = {d.processo: atos[d.ato_id] for d in r.decisoes}
        self.assertEqual(donos.get("SAD-PSE-2025/90065"), "65/2026")
        self.assertNotIn("SAD-PSE-2026/90062", donos)


if __name__ == "__main__":
    unittest.main()


class TesteLinhaDaGradeLidaEmParte(unittest.TestCase):
    """DOE de 09/01/2026, p. 25 (grade em imagem): o OCR da página deixou um "|" antes da data numa linha e separou
    o começo de quatro linhas, sobrando só "dias + datas". São linhas físicas da grade: contam, sem valores presumidos."""

    PAGINA = ("TIPO DE LICENÇA => LICENÇA PATERNIDADE\n"
              "SECRETARIA DE ESTADO DO PESSOA FICTICIA TRES 9100003 RGPS 20 |28/12/2025 16/01/2026\n"
              "DESENVOLVIMENTO HUMANO\n"
              "RETARIA DE ESTADO DO PESSOA FICTICIA TRES RGPS 20 |28/12/2025 16/01/2026\n"
              "DESENVOLVIMENTO HUMANO\n"
              "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
              "SECRETARIA DE ESTADO DA SAUDE SES PESSOA FICTICIA M1 9200001 RGPS 180 17/06/2026\n"
              "180 17/06/2026\n"
              "[180 [20/12/2025 17/06/2026\n"
              "180 19/12/2025 16/06/2026\n"
              "180 04/01/2026 02/07/2026\n"
              "Secretaria de Estado\nda Educação\nPortaria nº 011 João Pessoa, 08 de janeiro de 2026.\n"
              "O SECRETÁRIO DE ESTADO DA EDUCAÇÃO, no uso de suas atribuições, 30 01/02/2026\n")

    def test_linhas_partidas_contam_como_pendentes(self):
        itens = OL.extrair([(24, CAB_LICENCAS.format(nome="INTAGENS")), (25, self.PAGINA)], "sha", "2026-01-09")
        self.assertEqual(([i.subtipo for i in itens].count("PATERNIDADE"), [i.subtipo for i in itens].count("MATERNIDADE")), (2, 5))
        pat = [i for i in itens if i.subtipo == "PATERNIDADE"]
        self.assertEqual([(i.regime, i.dias, i.inicio, i.termino) for i in pat], [("RGPS", "20", "28/12/2025", "16/01/2026")] * 2)
        partes = [i for i in itens if i.subtipo == "MATERNIDADE" and i.matricula is None]
        self.assertEqual(len(partes), 4)
        self.assertTrue(all(i.situacao == "PENDENTE_DE_LEITURA" and i.dias is None and i.inicio is None for i in partes))
        self.assertTrue(all(any("só em parte" in p for p in i.pendencias) for i in partes))


class TesteMateriaDaOutraGerencia(unittest.TestCase):
    """Exclusão por outra gerência registra a matéria provada no próprio ato (bastão da Dot: "fora pela matéria
    comprovada no ato, não por lista cega de siglas")."""

    def _gocesp(self, corpo):
        texto = ("RESENHA Nº 006/2026/GOCESP/DEREH/SEAD. EXPEDIENTE DO DIA: 07/01/2026.\n"
                 "O SECRETÁRIO DE ESTADO DA ADMINISTRAÇÃO, usando das atribuições que lhe confere o anexo V da Lei nº "
                 f"13.099, de 14 de março de 2024, {corpo} a servidora abaixo relacionada:\n"
                 "SAD-PSE-2026/90006 PESSOA FICTICIA 900006-1 SEE Secretaria de Estado da Administração\n")
        return {f.numero: f for f in classificar([(23, texto)], "arquivo-de-teste").fora_escopo}["6/2026"]

    def test_materia_registrada(self):
        f = self._gocesp("resolve REDISTRIBUIR")
        self.assertEqual(f.motivo, EX.OUTRA_GERENCIA)
        self.assertIn("matéria: redistribuição", f.expressao)

    def test_sem_materia_fica_explicito(self):
        f = self._gocesp("resolve DESIGNAR")
        self.assertEqual(f.motivo, EX.OUTRA_GERENCIA)
        self.assertIn("matéria não identificada", f.expressao)
