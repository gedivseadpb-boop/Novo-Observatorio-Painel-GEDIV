"""CC-03 e CC-15 (23/12/2026): o Parecer do Abono confirmado na grade do PDF não se perde quando a base é reclassificada
depois do descarte do PDF, e a republicação é comparada pelo mesmo campo. Dados FICTÍCIOS."""
import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import republicacao_pares as RP
from observatorio.leitura import releitura_celula as R
from tests.test_republicacao_pares import ORIG, montar


class ParecerDoAbono(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.pasta = Path(t.name)
        with closing(sqlite3.connect(self.pasta / "observatorio.sqlite3")) as con:
            con.executescript(
                "CREATE TABLE ato(id,modalidade,gerencia,eixo,natureza);"
                "CREATE TABLE decisao(id,ato_id,sha256,pagina,processo,matricula,servidor,detalhe);"
                "INSERT INTO ato VALUES('A',NULL,'GEDIV','TEMPO','ORIGINAL');"
                "INSERT INTO decisao VALUES('d1','A','s1',1,'SAD-PSE-2099/90001','900001-1','FULANA FICTICIA','{}');")

    def _det(self, novo=None):
        with closing(sqlite3.connect(self.pasta / "observatorio.sqlite3")) as con:
            if novo is not None:
                con.execute("UPDATE decisao SET detalhe = ?", (json.dumps(novo),)); con.commit()
            return json.loads(con.execute("SELECT detalhe FROM decisao").fetchone()[0])

    def _reclassificar_sem_pdf(self, antes, depois):
        self._det(antes)
        R.guardar_memoria(self.pasta)
        self._det(depois)
        R.aplicar_memoria(self.pasta)
        return self._det()

    def test_parecer_volta_campo_por_campo_e_nao_fica_dobrado(self):
        antes = {"parecer": "015/2099", "observacoes": ["x"]}
        self.assertEqual(antes, self._reclassificar_sem_pdf(antes, {"ato_abono": "015/2099", "observacoes": ["x"]}))

    def test_valor_diferente_na_nova_leitura_nao_e_trocado(self):
        self.assertEqual({"ato_abono": "016/2099"},
                         self._reclassificar_sem_pdf({"parecer": "015/2099"}, {"ato_abono": "016/2099"}))

    def test_sem_o_valor_na_nova_leitura_nada_e_inventado(self):
        self.assertEqual({}, self._reclassificar_sem_pdf({"parecer": "015/2099"}, {}))

    def test_segunda_reclassificacao_tambem_devolve(self):
        self._reclassificar_sem_pdf({"parecer": "015/2099"}, {"ato_abono": "015/2099"})
        R.guardar_memoria(self.pasta)
        self._det({"ato_abono": "015/2099"})
        R.aplicar_memoria(self.pasta)
        self.assertEqual({"parecer": "015/2099"}, self._det())


class RepublicacaoComparaOParecer(unittest.TestCase):
    def _montar(self, original, republicada):
        tmp, b = montar(ORIG); self.addCleanup(tmp.cleanup)
        with closing(sqlite3.connect(b)) as con:
            con.execute("UPDATE decisao SET detalhe=? WHERE id='o7-1'", (json.dumps(original),))
            con.execute("UPDATE decisao SET detalhe=? WHERE id='r22-1'", (json.dumps(republicada),))
            con.commit()
        return b

    def _marca(self, b):
        with closing(sqlite3.connect(b)) as con:
            return json.loads(con.execute("SELECT detalhe FROM decisao WHERE id='o7-1'").fetchone()[0]).get("republicacao_diverge")

    def test_parecer_corrigido_segura_a_original_mesmo_com_o_outro_nome_de_campo(self):
        b = self._montar({"ato_abono": "015/2099"}, {"parecer": "016/2099"})
        self.assertEqual(1, RP.vincular(b)["conteudo_diferente"])
        self.assertEqual(["parecer"], self._marca(b))

    def test_mesmo_parecer_com_nomes_de_campo_diferentes_nao_segura(self):
        b = self._montar({"ato_abono": "015/2099"}, {"parecer": "015/2099"})
        self.assertEqual(0, RP.vincular(b)["conteudo_diferente"])
        self.assertIsNone(self._marca(b))

    def test_a_rotina_compara_depois_de_devolver_o_que_foi_relido(self):
        """O nível da original só existe na memória (PDF descartado); a republicação corrige esse nível."""
        ordem = []
        nomes = ("aplicar_memoria", "reler", "reler_tracos", "guardar_memoria")
        with tempfile.TemporaryDirectory() as t:
            with mock.patch.object(RP, "vincular", side_effect=lambda *a: ordem.append("vincular") or {}):
                for n in nomes:
                    p = mock.patch.object(R, n, side_effect=lambda *a, _n=n: ordem.append(_n) or {})
                    p.start(); self.addCleanup(p.stop)
                r = R.etapa_da_rotina(Path(t))
        self.assertGreater(ordem.index("vincular"), ordem.index("reler_tracos"))
        self.assertEqual({"republicacao", "devolvidas_da_memoria", "celulas", "tracos", "na_memoria"}, set(r))

    def test_o_comando_avulso_tambem_compara_por_ultimo(self):
        """Os roteiros da rodada de teste chamam republicacao_pares ANTES deste comando; sem isto a prova sairia diferente."""
        ordem = []
        with mock.patch.object(R, "reler", side_effect=lambda *a: ordem.append("reler") or {}), \
                mock.patch.object(R, "reler_tracos", side_effect=lambda *a: ordem.append("tracos") or {}), \
                mock.patch.object(RP, "vincular", side_effect=lambda *a: ordem.append("vincular") or {}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(0, R.principal(["--dados", "d", "--acervo", "a"]))
        self.assertEqual(["reler", "tracos", "vincular"], ordem)


if __name__ == "__main__":
    unittest.main()
