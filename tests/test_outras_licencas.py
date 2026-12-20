"""Outras licenças (18/12/2026): maternidade e paternidade em contagem própria, pelo subtítulo físico. Dados FICTÍCIOS."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import outras_licencas as OL

CAB = ("PESSOA FICTICIA GERENTE Nº da Resenha : 004/2026\n"
       "SECRETARIA DE ESTADO DA ADMINISTRAÇÃO 07/01/2026\n"
       "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS / GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
       "Secretaria Nome Matricula Regime Dias Inicio Termino\n")
TEXTO = (CAB +
         "Tipo de Licença => Licença Maternidade\n"
         "SECRETARIA DE ESTADO DA EDUCACAO PESSOA FICTICIA UM 9000001 RPPS 180 01/01/2026 29/06/2026\n"
         "SECRETARIA DE ESTADO DA SAUDE PESSOA FICTICIA DOIS 9000002 RGPS 120 02/01/2026 01/05/2026\n"
         "Tipo de Licença => Licença para Tratamento de Saúde\n"
         "SECRETARIA DE ESTADO DA EDUCACAO PESSOA FICTICIA TRES 9000003 RPPS 15 03/01/2026 17/01/2026\n"
         "Tipo de Licença => Licença Paternidade\n"
         "SECRETARIA DE ESTADO DA FAZENDA PESSOA FICTICIA QUATRO 9000004 RPPS 20 04/01/2026 23/01/2026\n"
         "Tipo de Licença => Prorrogação de Licença Saúde\n"
         "SECRETARIA DE ESTADO DA EDUCACAO PESSOA FICTICIA CINCO 9000005 RPPS 30 05/01/2026 03/02/2026\n"
         "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
         "SECRETARIA DE ESTADO DA SAUDE PESSOA FICTICIA SEIS 9000006\n"
         "TIPO DE LICENÇA => SAÚDE DE FAMILIAR (PAI)\n"
         "SECRETARIA DE ESTADO DA SAUDE PESSOA FICTICIA SETE 9000007 RPPS 10 06/01/2026 15/01/2026\n"
         "PUBLIQUE-SE\n")
OUTRA_GERENCIA = TEXTO.replace("GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS", "GERÊNCIA EXECUTIVA DE OUTRA COISA")


class TesteOutrasLicencas(unittest.TestCase):
    def test_so_maternidade_e_paternidade_pelo_subtitulo(self):
        itens = OL.extrair([(1, TEXTO)], "sha-ficticio", "2026-01-07")
        self.assertEqual([i.subtipo for i in itens], ["MATERNIDADE", "MATERNIDADE", "PATERNIDADE", "MATERNIDADE"])
        self.assertEqual({i.matricula for i in itens}, {"9000001", "9000002", "9000004", "9000006"})   # saúde fica de fora
        self.assertTrue(all(i.resenha == "004/2026" for i in itens))

    def test_campos_so_quando_impressos_e_rotulo_nao_vira_dias(self):
        itens = {i.matricula: i for i in OL.extrair([(1, TEXTO)], "sha-ficticio", "2026-01-07")}
        um = itens["9000001"]
        self.assertEqual((um.regime, um.dias, um.inicio, um.termino, um.situacao), ("RPPS", "180", "01/01/2026", "29/06/2026", "LIDA"))
        seis = itens["9000006"]                       # "MATERNIDADE (180 DIAS)" é só rótulo; a linha não traz os campos
        self.assertEqual((seis.dias, seis.inicio, seis.situacao), (None, None, "PENDENTE_DE_LEITURA"))
        self.assertTrue(seis.pendencias)
        self.assertTrue(all(i.data_publicacao == "2026-01-07" for i in itens.values()))  # data do Diário, não do início

    def test_regime_por_extenso_e_literal(self):
        texto = CAB + "Tipo de Licença => Licença Paternidade\nSEC.EST.SAUDE PESSOA FICTICIA OITO 900008-1 PRESTADOR 20 07/01/2026 26/01/2026\n"
        (i,) = OL.extrair([(1, texto)], "sha", "2026-01-08")
        self.assertEqual((i.regime, i.dias, i.situacao, i.matricula), ("PRESTADOR", "20", "LIDA", "900008-1"))

    def test_portaria_seguinte_fecha_o_bloco(self):
        # Caso-tipo: grade de maternidade seguida de portaria de outra secretaria com cabeçalho quebrado em 2 linhas;
        # a matrícula citada em texto corrido da portaria NÃO é linha de licença.
        texto = (CAB + "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n"
                 "SECRETARIA DE ESTADO DA SAUDE PESSOA FICTICIA NOVE 9000009 RGPS 180 02/01/2026 30/06/2026\n"
                 "Secretaria de Estado\nda Saúde\nPORTARIA Nº. 999/ GS Cidade, 15 de janeiro de 2026.\n"
                 "Art. 1º Designar PESSOA FICTICIA DEZ, matrícula n° 900.010-1, para acompanhar contratos\n")
        itens = OL.extrair([(1, texto)], "sha", "2026-01-23")
        self.assertEqual([i.matricula for i in itens], ["9000009"])
        self.assertEqual(itens[0].situacao, "LIDA")

    def test_fora_da_gediv_nao_conta(self):
        self.assertEqual(OL.extrair([(1, OUTRA_GERENCIA)], "sha", "2026-01-07"), [])

    def test_soma_por_subtipo_bate_e_reprocessar_nao_duplica(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / "observatorio.sqlite3"
            con = sqlite3.connect(banco)
            con.execute("CREATE TABLE publicacao (sha256 TEXT, data_publicacao TEXT)")
            con.execute("CREATE TABLE pagina (sha256 TEXT, numero INTEGER, texto TEXT)")
            con.execute("INSERT INTO publicacao VALUES ('s1', '2026-01-07')")
            con.execute("INSERT INTO pagina VALUES ('s1', 1, ?)", (TEXTO,))
            con.commit(); con.close()
            r1, r2 = OL.gravar(banco), OL.gravar(banco)
            self.assertEqual(r1, r2)
            self.assertEqual(r1["linhas"], sum(r1["por_subtipo"].values()))
            self.assertEqual(r1["por_subtipo"], {"MATERNIDADE": 3, "PATERNIDADE": 1})
            con = sqlite3.connect(banco)
            self.assertEqual(con.execute("SELECT COUNT(*), COUNT(DISTINCT id) FROM outra_licenca").fetchone(), (4, 4))
            con.close()


if __name__ == "__main__":
    unittest.main()
