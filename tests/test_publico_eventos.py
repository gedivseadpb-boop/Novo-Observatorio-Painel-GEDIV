"""ERR-01/ERR-02 (22/12/2026): os atos de alteração VALIDADOS vão ao site e a decisão tornada sem efeito sai dos totais.
Regra da responsável (DEC-20): "sem efeito" sai do total de deferidos e aparece só no cartão próprio, com a data.
Dados 100% FICTÍCIOS (base sintética canônica)."""
from __future__ import annotations

import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.operacao import concordancia, previa_sintetica
from observatorio.operacao import publico as PUB
from observatorio.operacao.preliminar import Recusado


class TestEventosNoSite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._t = tempfile.TemporaryDirectory()
        cls.pasta = Path(cls._t.name)
        previa_sintetica.criar_base_local_sintetica(cls.pasta, publicar_snapshot=False)
        with sqlite3.connect(cls.pasta / "observatorio.sqlite3") as con:
            cls.ids = {r[0] for r in con.execute("SELECT id FROM decisao")}
            cls.canceladas = {r[0] for r in con.execute(
                "SELECT ed.decisao_id FROM evento_decisao ed JOIN evento e ON e.id = ed.evento_id "
                "WHERE e.tipo = 'TORNADO_SEM_EFEITO' AND e.estado = 'VALIDADO'")}

    @classmethod
    def tearDownClass(cls):
        cls._t.cleanup()

    def pacote(self, confirmadas=None):
        with mock.patch.object(concordancia, "confirmadas", lambda *a, **k: self.ids if confirmadas is None else confirmadas):
            PUB.exportar(self.pasta, None, None, self.pasta / "publico.json")
        return json.loads((self.pasta / "publico.json").read_text(encoding="utf-8"))

    def conferir(self, p):
        self.assertEqual(len(self.canceladas), 2)
        por_tipo = {}
        for e in p["events"]:
            por_tipo.setdefault(e["type"], []).append(e)
        self.assertEqual({k: len(v) for k, v in por_tipo.items()},
                         {"Republicação": 1, "Retificação": 1, "Tornado sem efeito": 1})
        se = por_tipo["Tornado sem efeito"][0]
        self.assertEqual(set(se["decisoesVinculadas"]), self.canceladas)
        self.assertEqual(se["date"], "2026-10-21")                      # data do cancelamento, não a da decisão
        self.assertEqual((se["ref"], se["page"]), ("Portaria nº 210/2026", 1))
        self.assertEqual({r["id"] for r in p["rows"] if r["semEfeito"]}, self.canceladas)
        atos = {r["act"] for r in p["rows"]}
        self.assertTrue(all(e["act"] in atos for e in p["events"]))

    def test_decisoes_conferidas(self):
        self.conferir(self.pacote())

    def test_decisoes_so_confirmadas_pelas_leituras(self):
        """Situação real do site: a decisão foi confirmada pelos leitores, mas ainda não homologada pela gerência."""
        with sqlite3.connect(self.pasta / "observatorio.sqlite3") as con:
            antes = con.execute("SELECT id, validacao FROM decisao").fetchall()
            con.execute("UPDATE decisao SET validacao = 'PENDENTE' WHERE validacao = 'CONFERIDO'")
        try:
            self.conferir(self.pacote())
        finally:
            with sqlite3.connect(self.pasta / "observatorio.sqlite3") as con:
                con.executemany("UPDATE decisao SET validacao = ? WHERE id = ?", [(v, i) for i, v in antes])

    def _retificada(self, validacao, campos=None, estado="VALIDADO"):
        """Pacote com a retificação DEFERIDO -> INDEFERIDO da base sintética, na situação pedida."""
        bd = self.pasta / "observatorio.sqlite3"
        with sqlite3.connect(bd) as con:
            ev, did = con.execute("SELECT e.id, ed.decisao_id FROM evento e JOIN evento_decisao ed ON ed.evento_id = e.id "
                                  "WHERE e.tipo = 'RETIFICACAO' AND e.estado = 'VALIDADO'").fetchone()
            antes, lido = con.execute("SELECT validacao, resultado FROM decisao WHERE id = ?", (did,)).fetchone()
            self.assertEqual(lido, "DEFERIDO")                          # o lido no Diário nunca é apagado
            con.execute("UPDATE decisao SET validacao = ? WHERE id = ?", (validacao, did))
            con.execute("UPDATE evento SET estado = ? WHERE id = ?", (estado, ev))
            con.execute("UPDATE evento_decisao SET campos_corrigidos = ? WHERE evento_id = ?",
                        (json.dumps(campos) if campos else None, ev))
        try:
            return next(r for r in self.pacote()["rows"] if r["id"] == did)
        finally:
            with sqlite3.connect(bd) as con:
                con.execute("UPDATE decisao SET validacao = ? WHERE id = ?", (antes, did))
                con.execute("UPDATE evento SET estado = 'VALIDADO' WHERE id = ?", (ev,))
                con.execute("UPDATE evento_decisao SET campos_corrigidos = NULL WHERE evento_id = ?", (ev,))
                self.assertEqual(con.execute("SELECT resultado FROM decisao WHERE id = ?", (did,)).fetchone()[0], lido)

    def test_retificacao_vale_com_ou_sem_homologacao(self):
        """ERR-15: a retificação validada muda o resultado também na decisão só confirmada pelos leitores."""
        for validacao in ("CONFERIDO", "PENDENTE"):
            with self.subTest(validacao=validacao):
                self.assertEqual(self._retificada(validacao)["merit"], "indeferido")

    def test_campos_corrigidos_iguais_nas_duas_situacoes(self):
        campos = {"servidor": "NOME CORRIGIDO TESTE", "processo": "SAD-PSE-2099/77777"}
        a, b = self._retificada("CONFERIDO", campos), self._retificada("PENDENTE", campos)
        self.assertEqual((b["server"], b["process"]), ("NOME CORRIGIDO TESTE", "SAD-PSE-2099/77777"))
        a.pop("validation"), b.pop("validation")
        self.assertEqual(a, b)

    def test_retificacao_nao_validada_nao_muda_o_resultado(self):
        self.assertEqual(self._retificada("PENDENTE", estado="SUGERIDO")["merit"], "deferido")

    def test_evento_nao_validado_nao_altera_nada(self):
        with sqlite3.connect(self.pasta / "observatorio.sqlite3") as con:
            con.execute("UPDATE evento SET estado = 'SUGERIDO' WHERE tipo = 'TORNADO_SEM_EFEITO' AND estado = 'VALIDADO'")
        try:
            p = self.pacote()
        finally:
            with sqlite3.connect(self.pasta / "observatorio.sqlite3") as con:
                con.execute("UPDATE evento SET estado = 'VALIDADO' WHERE tipo = 'TORNADO_SEM_EFEITO' AND estado = 'SUGERIDO'")
        self.assertNotIn("Tornado sem efeito", {e["type"] for e in p["events"]})
        self.assertFalse(any(r["semEfeito"] for r in p["rows"]))

    def test_decisao_cancelada_sem_consenso_continua_fora(self):
        p = self.pacote(self.ids - self.canceladas)
        self.assertFalse(self.canceladas & {r["id"] for r in p["rows"]})
        for e in p["events"]:
            self.assertFalse(self.canceladas & set(e["decisoesVinculadas"]))

    def test_validacao_recusa_evento_malformado(self):
        p = self.pacote()
        for mudar in (lambda e: e.update(texto="trecho do ato"), lambda e: e.update(decisoesVinculadas=["nao-existe"]),
                      lambda e: e.update(act="outro-ato"), lambda e: e.update(type="Qualquer"),
                      lambda e: e.update(validation="pendente"), lambda e: e.update(date="21/10/2026"),
                      lambda e: e.update(ref="Portaria de FULANO DE TAL"), lambda e: e.update(url="https://exemplo.invalid/a.pdf"),
                      lambda e: e.update(page="1")):
            q = copy.deepcopy(p)
            mudar(next(e for e in q["events"] if e["type"] == "Tornado sem efeito"))
            with self.assertRaises(Recusado):
                PUB.validar(q)
        q = copy.deepcopy(p)
        next(r for r in q["rows"] if r["semEfeito"])["semEfeito"] = False     # marca e evento têm que concordar
        with self.assertRaises(Recusado):
            PUB.validar(q)


if __name__ == "__main__":
    unittest.main()
