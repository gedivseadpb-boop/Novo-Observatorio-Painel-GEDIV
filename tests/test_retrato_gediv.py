"""Retrato do Observatório (03/12/2026): só lê a base, nada de nome/matrícula/processo, e as contas fecham."""
import hashlib
import shutil
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
BANCO = RAIZ / "dados-staging" / "observatorio-staging.sqlite3"


def _confirmadas_da_copia(banco):
    with sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True) as c:
        return {r[0] for r in c.execute("SELECT decisao_id FROM consenso WHERE situacao = 'CONFIRMADA'")}


@unittest.skipUnless(BANCO.is_file(), "sem a cópia de staging do banco")
class TestRetrato(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts import retrato_gediv as R
        cls.R = R
        cls.tmp = Path(tempfile.mkdtemp())
        cls.dados = cls.tmp / "dados"
        cls.dados.mkdir()
        shutil.copyfile(BANCO, cls.dados / "observatorio.sqlite3")
        cls.antes = hashlib.sha256((cls.dados / "observatorio.sqlite3").read_bytes()).hexdigest()
        # A cópia de staging tem os textos cortados; aqui as confirmações vêm direto do consenso gravado.
        with mock.patch("observatorio.operacao.concordancia.confirmadas", _confirmadas_da_copia):
            cls.saida = cls.tmp / "saida"
            cls.r = R.gerar(cls.dados, cls.saida, agora=datetime(2026, 12, 3, 12, 0), foto=False)
            cls.c = R.coletar(cls.dados)
            cls.s = R.resumir(cls.c)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_nao_altera_a_base_nem_grava_na_pasta_de_dados(self):
        depois = hashlib.sha256((self.dados / "observatorio.sqlite3").read_bytes()).hexdigest()
        self.assertEqual(depois, self.antes)
        self.assertEqual(sorted(p.name for p in self.dados.iterdir()), ["observatorio.sqlite3"])

    def test_contas_fecham(self):
        self.assertGreater(self.r["no_painel"], 0)
        self.assertEqual(self.r["no_painel"] + self.r["em_conferencia"], len(self.c["linhas"]))
        self.assertEqual(sum(self.s["no_ar"].values()), self.r["no_painel"])
        self.assertEqual(sum(self.s["por_motivo"].values()), self.r["em_conferencia"])
        self.assertEqual(sum(self.s["por_faixa"].values()), self.r["em_conferencia"])
        self.assertEqual(sum(m["no_ar"] for m in self.s["por_mes"].values()), self.r["no_painel"])
        self.assertEqual(sum(m["diarios"] for m in self.s["por_mes"].values()), self.r["diarios"])

    def test_planilha_tem_uma_linha_por_decisao_em_conferencia_e_nenhum_dado_pessoal(self):
        from observatorio.operacao import preliminar
        texto = Path(self.r["planilha"]).read_text(encoding="utf-8-sig")
        linhas = texto.strip().split("\n")
        self.assertEqual(len(linhas) - 1, self.r["em_conferencia"])
        self.assertTrue(linhas[0].startswith("Data do diário;Resenha;Eixo"))
        pagina = Path(self.r["imagem"]).read_text(encoding="utf-8")
        for padrao, motivo in preliminar.PROIBIDOS:
            self.assertIsNone(padrao.search(texto), motivo)
            self.assertIsNone(padrao.search(pagina), motivo)
        con = sqlite3.connect(self.dados / "observatorio.sqlite3")
        nomes = [r[0] for r in con.execute("SELECT servidor FROM decisao WHERE length(servidor) > 12 LIMIT 200")]
        for n in nomes:
            self.assertNotIn(n, texto)
            self.assertNotIn(n, pagina)

    def test_ordem_das_faixas(self):
        chaves = sorted(["sem conferência das leituras", "3 leituras discordaram", "só 1 leitura discordou",
                         "2 leituras discordaram"], key=lambda k: self.R._ordem_faixa((k, 0)))
        self.assertEqual(chaves[:3], ["só 1 leitura discordou", "2 leituras discordaram", "3 leituras discordaram"])


if __name__ == "__main__":
    unittest.main()
