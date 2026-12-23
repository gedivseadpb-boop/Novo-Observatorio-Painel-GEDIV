"""CC-07 e CC-08 (23/12/2026): o que falhava calado agora aparece no registro. O resultado não muda. Dados FICTÍCIOS."""
import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nucleo.banco import Banco
from observatorio.operacao import avisos
from observatorio.operacao import concordancia as K
from observatorio.operacao import fluxo
from observatorio.operacao import gabarito_completo
from observatorio.painel.exportacao import xlsx


def ouvir(funcao, *a, **k):
    with contextlib.redirect_stderr(io.StringIO()) as registro:
        r = funcao(*a, **k)
    return r, registro.getvalue()


class ComPasta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        avisos._dados.clear()


class IdsConferidos(ComPasta):
    def test_a_lista_no_arquivo_de_dados_e_a_mesma_de_antes(self):
        datas = K.DATA_DA_PRIMEIRA_PUBLICACAO_CONFERIDA
        self.assertEqual((16, set(datas)), (len(datas), set(K.CONFERIDAS_PELA_RESPONSAVEL)))
        self.assertEqual(9, sum(d == "2026-04-07" for d in datas.values()))
        self.assertEqual(7, sum(d == "2026-04-08" for d in datas.values()))
        fonte = Path(K.__file__).read_text(encoding="utf-8")
        self.assertFalse([i for i in datas if i in fonte], "identificador ainda escrito no código")

    def test_avisa_so_quando_a_base_cobre_o_periodo_e_o_id_sumiu(self):
        con = sqlite3.connect(":memory:"); self.addCleanup(con.close)
        con.executescript("CREATE TABLE decisao(id TEXT); CREATE TABLE ato(data_publicacao TEXT);")
        con.execute("INSERT INTO ato VALUES ('2026-01-10')")
        self.assertEqual([], K.conferidas_sumidas(con))                    # base só de janeiro: não é falha
        con.execute("INSERT INTO ato VALUES ('2026-07-10')")
        ids = sorted(K.CONFERIDAS_PELA_RESPONSAVEL)
        con.executemany("INSERT INTO decisao VALUES (?)", [(i,) for i in ids[1:]])
        self.assertEqual(ids[:1], K.conferidas_sumidas(con))

    def test_o_aviso_aparece_ao_montar_o_painel(self):
        base = self.pasta / "observatorio.sqlite3"
        Banco(base).fechar()
        with contextlib.closing(sqlite3.connect(base)) as con:
            con.execute("PRAGMA foreign_keys = OFF")
            K.garantir_coluna_resenhas(con)
            con.execute("INSERT INTO consenso(decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em) VALUES ('x','s','DIVERGENTE','[]','{}','v','2026')")
            con.commit()
        with mock.patch.object(K, "conferidas_sumidas", return_value=["id1", "id2"]):
            _, registro = ouvir(K.confirmadas, base)
        self.assertIn("2 decisão(ões) conferida(s) pela responsável não existe(m) mais na base", registro)


class PlanilhaIlegivel(ComPasta):
    def setUp(self):
        super().setUp()
        for sub in ("revisao", "treino"):
            (self.pasta / sub).mkdir()
        (self.pasta / "revisao" / "conferencia.xlsx").write_bytes(b"PK estragado")
        (self.pasta / "revisao" / "boa.xlsx").write_bytes(xlsx({"duvidas-para-conferir": [
            ["ID_Decisao", "Concorda (SIM/NAO)"], ["d1", "NAO"]]}))

    def test_planilha_de_conferencia_que_nao_abre_aparece_uma_vez(self):
        with mock.patch("observatorio.operacao.gabarito._linhas_do_arquivo", side_effect=OSError("disco")):
            _, registro = ouvir(lambda: [K.rejeitadas_na_conferencia(self.pasta) for _ in range(3)])
        self.assertEqual(1, registro.count("conferencia.xlsx"))
        self.assertIn("não foi lida (OSError)", registro)

    def test_arquivo_estragado_de_verdade_avisa_e_as_boas_continuam_valendo(self):
        rejeitadas, registro = ouvir(K.rejeitadas_na_conferencia, self.pasta)
        self.assertIn("d1", rejeitadas)
        self.assertIn("conferencia.xlsx não foi lida", registro)
        self.assertNotIn("boa.xlsx", registro)

    def test_gabarito_consolidado_e_data_da_primeira_publicacao(self):
        (self.pasta / "treino" / "gabarito-x.xlsx").write_bytes(b"PK estragado")
        self.assertIn("gabarito-x.xlsx", ouvir(K.rejeitadas_na_conferencia, self.pasta)[1])
        avisos._dados.clear()
        self.assertIn("conferencia.xlsx", ouvir(K.datas_da_primeira_publicacao, self.pasta)[1])
        avisos._dados.clear()
        self.assertIn("conferencia.xlsx", ouvir(gabarito_completo.consolidar, self.pasta, [])[1])


class Fluxo(ComPasta):
    def test_separacao_de_resenhas_que_falha_aparece_e_nao_derruba(self):
        with mock.patch.object(Banco, "separar_todas_as_resenhas_homonimas", side_effect=sqlite3.OperationalError("x")):
            r, registro = ouvir(fluxo.executar, self.pasta)
        self.assertIn("resultado", r)
        self.assertIn("resenhas de mesmo número não foram separadas (OperationalError)", registro)


if __name__ == "__main__":
    unittest.main()
