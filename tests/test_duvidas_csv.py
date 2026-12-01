"""Planilha de dúvidas (SIM/NÃO). Dados FICTÍCIOS."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import duvidas_csv as D
from tests.test_csv_diario import BLOCO, ler


class TesteDuvidas(unittest.TestCase):
    def test_gera_linhas_com_resenha_data_link_e_colunas_de_resposta(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            sha = "a" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "OCR", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            banco.con.execute("UPDATE decisao SET matricula = NULL WHERE rowid = (SELECT MIN(rowid) FROM decisao)")
            banco.con.commit()
        finally:
            banco.fechar()
        r = D.gerar(pasta)
        self.assertEqual(r["situacao"], "GERADO")
        resumo = ler(pasta / "exportacao" / "duvidas-resumo-por-resenha.csv")
        self.assertEqual((len(resumo), resumo[0]["Qtd_Decisoes_Afetadas"]), (1, "1"))
        linhas = ler(pasta / "exportacao" / "duvidas-para-conferir.csv")
        self.assertEqual(len(linhas), 1)
        self.assertIn("matrícula ausente", linhas[0]["Motivos_da_Duvida"])
        self.assertTrue(linhas[0]["Resenha"].startswith("Resenha 301"))
        self.assertTrue(set(["Resenha", "Data_Publicacao", "Link_PDF_Oficial", "Concorda (SIM/NAO)", "Correcao_se_NAO"]) <= set(linhas[0]))
        for l in linhas:
            self.assertEqual((l["Concorda (SIM/NAO)"], l["Correcao_se_NAO"]), ("", ""))
            self.assertTrue(l["Resenha"] and l["Motivos_da_Duvida"])


if __name__ == "__main__":
    unittest.main()


class TesteVariacoesTec(unittest.TestCase):
    def test_sem_banco(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(D.variacoes_tec(t)["situacao"], "SEM_BANCO")


class TesteAmostra(unittest.TestCase):
    def test_amostra_so_de_confianca_alta_e_sem_banco(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(D.amostra_auditoria(t)["situacao"], "SEM_BANCO")

    def test_amostra_gera_linhas_alta(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            sha = "c" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1891", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
        finally:
            banco.fechar()
        r = D.amostra_auditoria(pasta, 5)
        self.assertEqual(r["situacao"], "GERADO")
        self.assertLessEqual(r["linhas"], 5)
        import zipfile
        from observatorio.operacao.revisao_planilha import ler_xlsx
        linhas = ler_xlsx(Path(r["arquivo"]), aba="Amostra")
        self.assertEqual(linhas[0][0], "ID_Decisao")
        self.assertEqual(linhas[0][:2], ["ID_Decisao", "Resenha"])
        self.assertEqual(linhas[0][19:23], ["Concorda (SIM/NAO)", "Correcao_se_NAO", "Conferido_no_PDF", "OBSERVAÇÃO"])
        c = linhas[0].index("Concorda (SIM/NAO)")
        for l in linhas[1:]:
            self.assertEqual(["".join(l[c:c + 4])], [""])                           # colunas de resposta vazias
        z = zipfile.ZipFile(r["arquivo"])
        self.assertIn("COUNTIF", z.read("xl/worksheets/sheet2.xml").decode("utf-8"))   # aba Resultado com fórmulas
        self.assertIn('fullCalcOnLoad', z.read("xl/workbook.xml").decode("utf-8"))
        self.assertEqual(r["semente"], 20261130)
