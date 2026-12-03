"""Duplicidade pela MATRÍCULA (critério dela, 03/12/2026), em base SINTÉTICA."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import duplicidade, previa_sintetica


def _copiar(con, tabela, linha, **mudar):
    d = dict(linha)
    d.update(mudar)
    con.execute(f"INSERT INTO {tabela} ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))


class TestDuplicidade(unittest.TestCase):
    def _base(self, tmp):
        pasta = Path(tmp)
        previa_sintetica.criar_base_local_sintetica(pasta, publicar_snapshot=False)
        return pasta / "observatorio.sqlite3"

    def _deferida(self, con):
        con.row_factory = sqlite3.Row
        for d in con.execute("SELECT d.* FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 "
                             "AND d.resultado = 'DEFERIDO' AND a.eixo = 'PROGRESSAO' AND a.gerencia = 'GEDIV' "
                             "AND d.matricula IS NOT NULL AND d.matricula != ''"):
            det = json.loads(d["detalhe"] or "{}")
            if det.get("classe_posterior") or det.get("nivel_atual"):
                return d, con.execute("SELECT * FROM ato WHERE id = ?", (d["ato_id"],)).fetchone()
        raise AssertionError("base sintética sem progressão deferida com matrícula")

    def test_mesma_progressao_em_outro_ato_conta_so_a_mais_nova(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = self._base(tmp)
            with sqlite3.connect(banco) as con:
                d, a = self._deferida(con)
                _copiar(con, "ato", a, id=a["id"] + "-rep", numero="999", data_publicacao="2099-01-01")
                _copiar(con, "decisao", d, id=d["id"] + "-rep", ato_id=a["id"] + "-rep")
            r = duplicidade.analisar(banco)
        self.assertIn(d["id"], r["repetidas"])                 # a mais antiga sai
        self.assertNotIn(d["id"] + "-rep", r["repetidas"])     # a mais nova fica
        self.assertIn("resenha 999", r["repetidas"][d["id"]])

    def test_matriculas_diferentes_nao_juntam(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = self._base(tmp)
            with sqlite3.connect(banco) as con:
                d, a = self._deferida(con)
                _copiar(con, "ato", a, id=a["id"] + "-rep", numero="999", data_publicacao="2099-01-01")
                _copiar(con, "decisao", d, id=d["id"] + "-rep", ato_id=a["id"] + "-rep", matricula="9999999")
            r = duplicidade.analisar(banco)
        self.assertNotIn(d["id"], r["repetidas"])

    def test_mesmo_ato_duas_vezes_so_vai_a_conferir(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = self._base(tmp)
            with sqlite3.connect(banco) as con:
                d, _ = self._deferida(con)
                _copiar(con, "decisao", d, id=d["id"] + "-dup")
            r = duplicidade.analisar(banco)
        self.assertEqual(r["repetidas"], {})
        self.assertTrue(any("mesmo ato" in g["tipo"] and d["id"] in g["ids"] for g in r["grupos"]))


if __name__ == "__main__":
    unittest.main()
