"""CC-06 e CC-20 (23/12/2026): Excel mestre a partir de uma base montada pelo próprio programa. Dados FICTÍCIOS."""
import contextlib
import csv
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

try:
    import openpyxl  # noqa: F401
except ImportError:
    openpyxl = None

from observatorio.nucleo.banco import Banco
from observatorio.operacao import mestre

SHA = "ab" * 32


def inserir(con, tabela, **campos):
    """Preenche sozinho o que a tabela exige e o teste não usa."""
    for _, nome, tipo, obrigatorio, padrao, _ in con.execute(f"PRAGMA table_info({tabela})").fetchall():
        if obrigatorio and padrao is None and nome not in campos and "INT" not in tipo.upper():
            campos[nome] = "x"
        elif obrigatorio and padrao is None and nome not in campos:
            campos[nome] = 0
    con.execute(f"INSERT INTO {tabela}({','.join(campos)}) VALUES ({','.join('?' * len(campos))})", tuple(campos.values()))


@unittest.skipUnless(openpyxl, "requer openpyxl")
class Mestre(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup)
        self.dados, self.saida = Path(t.name) / "dados", Path(t.name) / "saida"
        self.dados.mkdir()
        Banco(self.dados / "observatorio.sqlite3").fechar()
        self.con = sqlite3.connect(self.dados / "observatorio.sqlite3")
        self.addCleanup(self.con.close)
        self.con.execute("PRAGMA foreign_keys = OFF")
        inserir(self.con, "publicacao", sha256=SHA, data_publicacao="2099-01-05", url="https://exemplo/doe.pdf")
        inserir(self.con, "ato", id="a1", sha256=SHA, gerencia="GEDIV", numero="1/2099", data_publicacao="2099-01-05",
                natureza="ORIGINAL", eixo="PROGRESSAO", pagina=3, versao_regras="v")
        inserir(self.con, "ato", id="a2", sha256=SHA, gerencia="OUTRA", numero="2/2099", data_publicacao="2099-01-05",
                natureza="ORIGINAL", eixo="X", pagina=3, versao_regras="v")
        self.decisao("d1", detalhe={"nivel_anterior": "I", "nivel_atual": "II"}, matricula="0900001")
        self.decisao("d2", detalhe={"pendencias": ["NIVEL_ILEGIVEL"]}, vigente=0)
        self.decisao("d3", ato="a2")

    def decisao(self, id_, ato="a1", detalhe=None, **campos):
        inserir(self.con, "decisao", **{"id": id_, "ato_id": ato, "sha256": SHA, "pagina": 3, "processo": "AAA-PRC-2099/00001",
                                        "servidor": "FULANO TESTE", "resultado": "DEFERIDO", "vigente": 1,
                                        "detalhe": json.dumps(detalhe or {}), **campos})
        self.con.commit()

    def rodar(self):
        with contextlib.redirect_stdout(io.StringIO()) as tela:
            codigo = mestre.principal(["--dados", str(self.dados), "--saida", str(self.saida)])
        return codigo, json.loads(tela.getvalue())["paridade"]

    def aba(self, nome):
        with open(self.saida / f"{nome}.csv", encoding="utf-8", newline="") as f:
            return {l["id"]: l for l in csv.DictReader(f, delimiter=";")}

    def test_base_excel_e_csv_iguais(self):
        codigo, paridade = self.rodar()
        self.assertEqual(0, codigo)
        self.assertEqual({0}, {p["campos_divergentes"] for p in paridade.values()})
        d = self.aba("decisoes")
        self.assertEqual({"d1", "d2"}, set(d), "outra gerência não entra")
        self.assertEqual(("0900001", "I", "II", "LIDO", "SIM"), tuple(d["d1"][k] for k in (
            "matricula", "nivel_ou_classe_de", "nivel_ou_classe_para", "estado_de", "conta_como_decisao")))
        self.assertEqual("NAO", d["d2"]["conta_como_decisao"])
        self.assertEqual("https://exemplo/doe.pdf#page=3", d["d1"]["link_pagina_oficial"])
        self.assertEqual("NIVEL_ILEGIVEL", self.aba("retencoes")["d2"]["pendencias_do_leitor"])
        self.assertEqual("1", self.aba("indicadores")["conta_como_decisao"]["valor"])

    def test_diferenca_entre_base_e_excel_termina_em_falha(self):
        """Texto começado por "=" vira fórmula no Excel e volta vazio; texto enorme é cortado. O programa percebia e dizia 0."""
        for nome, texto in (("fórmula", "=1+1"), ("texto enorme", "X" * 40_000)):
            with self.subTest(nome):
                self.con.execute("UPDATE decisao SET lotacao = ? WHERE id = 'd1'", (texto,)); self.con.commit()
                codigo, paridade = self.rodar()
                self.assertEqual(1, paridade["decisoes"]["campos_divergentes"])
                self.assertEqual(1, codigo)

    def test_painel_csv_guarda_listas_e_vazios(self):
        r = mestre.painel_csv({"estado": "X", "rows": [{"id": "1", "a": ["b"], "c": None, "d": True}, {"id": "2"}]},
                              self.dados / "painel.csv")
        self.assertEqual((2, ["a", "c", "d", "id"]), (r["linhas"], r["colunas"]))
        self.assertEqual('a;c;d;id\n"[""b""]";;true;1\n;;;2\n', (self.dados / "painel.csv").read_text(encoding="utf-8"))
        self.assertEqual({"estado": "X"}, json.loads((self.dados / "painel.meta.json").read_text(encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
