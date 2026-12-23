"""Controle da recuperação de vínculo textual. Dados fictícios."""
import json
import unittest
from unittest.mock import patch
from collections import Counter
from observatorio.operacao import concordancia as c
from observatorio.leitura import vinculo_type3 as v


class TesteVinculo(unittest.TestCase):
    def setUp(self):
        self.d = dict(numero_ato="41/2026", pagina=4, pagina_ato=4, processo="AAA-PRC-2026/00001",
                      matricula="1112223", servidor="NOME TESTE", subcategoria="TS-05",
                      natureza="ORIGINAL", resultado="DEFERIDO", metodo="TEXTO+OCR",
                      detalhe=json.dumps(dict(dias=30, periodo_inicial="01/02/2000", periodo_final="01/02/2005")))
        self.vistas = dict(leitor_principal="41/2026", ocr="41/2026", ocr_psm4="41/2026",
                           pypdf="", pdfium="", pdftotext="")
        self.linha = ("A", self.d["processo"], "1112223", "NOME TESTE", "30", "01/02/2000", "01/02/2005")
        self.prova = ("RESENHA Nº : 041/2026", self.linha)
        self.div = {k:list(c.LEITORES_TEXTO) for k in c.CAMPOS}
        self.cels = [(70,100,4,self.prova[0]),(1,90,4,"DEFERIU LICENÇA ESPECIAL"),
                     (21,80,4,"Nº Processo"),(1,60,4,"PUBLIQUE-SE")]
        self.cels += [(1+20*i,70,4,s) for i,s in enumerate(self.linha)]

    def recuperar(self):
        return c._recuperar_vistas(None,self.d,self.vistas,self.div,list(self.vistas),Counter())

    def test_d52_com_prova_e_votos_brutos_preservados(self):
        self.assertIsNotNone(v._bloco(self.cels))
        with patch.object(v,"extrair",return_value=self.prova):
            vistas = self.recuperar()
        self.assertTrue(c.resenha_por_duas_fontes(vistas,"41/2026",4,4))
        self.assertEqual(vistas["pdfium_original"], "")
        self.assertFalse(c.resenha_por_duas_fontes(self.vistas,"41/2026",4,4))

    def test_ato_vizinho(self):
        self.assertIs(c._vinculo_vetorial(self.d,self.vistas,("RESENHA 42/2026",self.linha)),self.vistas)

    def test_campo_trocado_ou_colado(self):
        for i in range(1,7):
            with self.subTest(i=i):
                linha=list(self.linha)
                linha[i]+="X"
                self.assertIs(c._vinculo_vetorial(self.d,self.vistas,(self.prova[0],linha)),self.vistas)

    def test_sem_ocr(self):
        del self.vistas["ocr"]
        with patch.object(v,"extrair") as extrair:
            self.assertIs(self.recuperar(),self.vistas)
            extrair.assert_not_called()

    def test_discordancia_preexistente(self):
        for k in self.vistas:
            vistas={**self.vistas,k:"42/2026"}
            self.assertIs(c._vinculo_vetorial(self.d,vistas,self.prova),vistas)

    def test_sem_fecho_ou_com_segundo_ato_ou_linha(self):
        for dados in (self.cels[:3]+self.cels[4:], self.cels+[self.cels[0]],self.cels+[self.cels[-1]]):
            self.assertIsNone(v._bloco(dados))

    def test_fonte_desconhecida(self):
        self.assertEqual(v._mapa({"/CharProcs":{}, "/Encoding":{"/Differences":[0,"/indefinido"]}}),{})

    def test_sem_prova_ou_pdf_invalido(self):
        with patch.object(v,"extrair",side_effect=ValueError):
            self.assertIs(self.recuperar(), self.vistas)
        with patch.object(v,"extrair",return_value=None):
            self.assertIs(self.recuperar(), self.vistas)

    def test_sem_atalho_para_outras_materias(self):
        for k,t in (("subcategoria","TS-06"),("natureza","REPUBLICACAO"),("resultado","INDEFERIDO"),("pagina",5)):
            with patch.dict(self.d,{k:t}),patch.object(v,"extrair") as extrair:
                self.assertIs(self.recuperar(),self.vistas)
                extrair.assert_not_called()
