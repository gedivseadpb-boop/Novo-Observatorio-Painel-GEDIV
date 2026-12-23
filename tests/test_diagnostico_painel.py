"""Diagnóstico integral (02/12/2026): só lê o banco e grava relatório sem nome, matrícula, processo ou caminho."""
from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import concordancia
from observatorio.operacao import diagnostico_painel as D
from observatorio.operacao.preliminar import Recusado
from observatorio.painel import indicadores
from tests.test_csv_diario import BLOCO


class TesteDiagnostico(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.arq = self.pasta / "observatorio.sqlite3"
        banco = Banco(self.arq)
        try:
            sha = "e" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            for i, (dia, estado, s) in enumerate((("2026-11-10", "BAIXADA", sha), ("2026-11-11", "FALHA_DOWNLOAD", None))):
                banco.con.execute(
                    "INSERT INTO publicacao (fonte, url, data_publicacao, tipo, ordem, estado, sha256, descoberta_em, "
                    "atualizada_em) VALUES ('doe', ?, ?, 'normal', 0, ?, ?, 'agora', 'agora')", (f"u{i}", dia, estado, s))
            banco.con.commit()
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            ids = [l["id"] for l in indicadores.painel(banco, {"escopo": "pendente"}, indicadores.GERENCIA_PERFIL)["linhas"]]
            banco.con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em) "
                              "VALUES (?, ?, 'DIVERGENTE', '[]', ?, ?, 'agora')",
                              (ids[1], sha, json.dumps({"servidor": ["ocr"]}), concordancia.VERSAO))
            banco.con.commit()
        finally:
            banco.fechar()
        self.ids = ids
        self.antes = self.arq.read_bytes()

    def rodar(self):
        with mock.patch.object(concordancia, "confirmadas", return_value={self.ids[0]}):
            return D.gravar(self.pasta, fim=date(2026, 11, 30))

    def test_relatorio_conta_e_nao_altera_o_banco(self):
        arquivo, texto = self.rodar()
        self.assertTrue(arquivo.is_file())
        self.assertEqual(self.arq.read_bytes(), self.antes)                 # só leitura
        self.assertIn("1. COBERTURA", texto)
        self.assertIn("2026-11", texto)
        self.assertIn("confirmadas pelas leituras = vão para o site", texto)
        self.assertIn("leituras divergem (divergente): servidor", texto)
        self.assertIn("2026-11: 2 a 9, 11 a 30", texto)                     # 10/11 lido; 11/11 falhou o download
        self.assertIn("2026-01: 1 a 30", texto)
        self.assertIn("7. POR QUE AS LEITURAS NÃO CONFIRMARAM", texto)
        self.assertIn("servidor · ocr", texto)
        self.assertIn("por dia da semana: seg", texto)

    def test_rotinas(self):
        (self.pasta / "rotina").mkdir()
        (self.pasta / "rotina" / "20261202-090400.json").write_text(json.dumps({"dados": "C:/GEDIV/dados", "codigo_de_saida": 3,
            "etapas": [{"etapa": "leitura", "codigo": 3, "situacao": "CONCLUIDO_COM_PENDENCIAS"},
                       {"etapa": "painel_na_nuvem", "codigo": None, "situacao": "NAO_ENVIADO"}]}), encoding="utf-8")
        _, texto = self.rodar()
        self.assertIn("02/12/2026 09:04: concluída com pendências · site: NAO_ENVIADO", texto)
        self.assertIn("- leitura: CONCLUIDO_COM_PENDENCIAS", texto)
        self.assertNotIn("C:/GEDIV", texto)

    def test_faixas(self):
        self.assertEqual(D._por_mes(["2026-11-06", "2026-11-09", "2026-11-10", "2026-11-12"]), {"2026-11": "6 a 10, 12"})

    def test_funil_e_cobertura(self):
        with mock.patch.object(concordancia, "confirmadas", return_value={self.ids[0]}):
            rel = D.diagnosticar(self.pasta, fim=date(2026, 11, 30))
        f = rel["funil"]
        self.assertEqual(f["confirmadas pelas leituras = vão para o site"], 1)
        self.assertEqual(rel["decisoes_no_site"], 1)
        self.assertEqual(rel["tela_local_mostra_a_mais"]["nao_confirmadas"], 1)
        nov = rel["cobertura"]["por_mes"]["2026-11"]
        self.assertEqual((nov["listadas_no_doe"], nov["baixadas"], nov["lidas"], nov["falha_no_download"]), (2, 1, 1, 1))
        self.assertEqual(rel["cobertura"]["por_mes"]["2026-01"]["dias_uteis_com_edicao_lida"], 0)
        self.assertEqual(rel["mesma_pessoa_eixo_resenha_repetida"]["casos"], 0)
        ret = rel["retencao"]
        self.assertEqual(ret["quem_nao_achou"], {"servidor · ocr": 1})
        self.assertEqual(ret["retidas_por_mes"], {"2026-11": 1})
        self.assertIn("DIVERGENTE", ret["situacao_das_leituras"])
        self.assertEqual(ret["pdfs_das_retidas_no_computador"], "0 de 1")

    def test_sem_dado_pessoal(self):
        _, texto = self.rodar()
        for proibido in ("9000305", "9000313", "SAD-PSE", str(self.pasta)):
            self.assertNotIn(proibido, texto)
        with self.assertRaises(Recusado):
            D._barrar("matrícula 9000305")

    def test_banco_ausente(self):
        with self.assertRaises(Recusado):
            D.diagnosticar(self.pasta / "nada")


if __name__ == "__main__":
    unittest.main()
