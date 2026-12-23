"""Publicação por mês aprovado e barreira de dado pessoal (22/12/2026). Tudo fictício."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from observatorio.operacao import publico as P


def linha(i, data, **k):
    r = {c: "" for c in P.CAMPOS}
    r.update({c: "" for c in P.VAZIOS})
    r.update(id=f"d{i}", act=f"a{i}", date=data, natureza="original", validation="pendente", axis="tempo", modality="", category="TS-05",
             merit="deferido", server="FULANA DE TESTE", registration="*****67", cargo="MEDICO", process="SAD-PSE-2026/00001",
             semEfeito=False, detalhe={}, retificacoesAplicadas=[], conflitoAberto=False, page=1, resenha="3/2026")
    r.update(k)
    return r


def pacote(*rows, meses=None):
    p = {"estado": P.ESTADO, "periodo": {"inicio": "2026-01-01", "fim": "2026-12-31"}, "rows": list(rows), "events": []}
    if meses is not None:
        p["meses_aprovados"] = meses
    return p


class Meses(unittest.TestCase):
    def test_lista_do_projeto_e_valida(self):
        P.meses_aprovados()

    def test_lista_ausente_ou_malfeita(self):
        with tempfile.TemporaryDirectory() as t:
            arq = Path(t) / "m.json"
            self.assertEqual(set(), P.meses_aprovados(arq))
            for ruim in (["janeiro"], ["2026-13"], "2026-01", None):
                arq.write_text(json.dumps({"meses": ruim}), encoding="utf-8")
                self.assertRaises(P.Recusado, P.meses_aprovados, arq)
            arq.write_text(json.dumps({"meses": ["2026-01"]}), encoding="utf-8")
            self.assertEqual({"2026-01"}, P.meses_aprovados(arq))

    def test_sem_mes_aprovado_nada_e_gerado(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertRaisesRegex(P.Recusado, "nenhum mês aprovado", P.exportar, t, None, None, Path(t) / "x.json", set())

    def test_limites_do_mes(self):
        self.assertEqual((date(2026, 1, 1), date(2026, 1, 31)), P._limites({"2026-01"}))
        self.assertEqual((date(2025, 11, 1), date(2025, 12, 31)), P._limites({"2025-11", "2025-12"}))

    def test_decisao_de_mes_nao_aprovado_e_recusada(self):
        P.validar(pacote(linha(1, "2026-01-09"), meses=["2026-01"]))
        self.assertRaisesRegex(P.Recusado, "não aprovado", P.validar, pacote(linha(1, "2026-02-04"), meses=["2026-01"]))


class DadoPessoal(unittest.TestCase):
    def test_recusa_numero_pessoal_colado(self):
        for campo, valor in (("process", "12345678901"), ("orgao", "SEC 12345678901"), ("orgao", "SEC (83) 98888-7777"),
                             ("orgao", "FONE 3218-6500"), ("cargo", "MEDICO 32186500"), ("process", "123.456-7"),
                             ("orgao", "AGENCIA 1234 CONTA 56789"), ("resenha", "123.456.789-01")):
            with self.assertRaises(P.Recusado, msg=f"{campo}={valor}"):
                P.validar(pacote(linha(1, "2026-01-09", **{campo: valor})))

    def test_aceita_o_que_o_diario_publica(self):
        for campo, valor in (("process", "SDS-OFI-2026/00053"), ("process", "SES-PRC-2026/123456"), ("process", "SAD-PSE-202600189"),
                             ("orgao", "SEC.EST.INFRA.RECUR. HIDRICOS"), ("resenha", "0025/2026"), ("groupExpression", "GAJ-1700"),
                             ("cargo", "PROFESSOR DE EDUCACAO BAS III")):
            try:
                P.validar(pacote(linha(1, "2026-01-09", **{campo: valor})))
            except P.Recusado as e:
                self.assertIn("processo em formato", str(e), f"{campo}={valor}")


if __name__ == "__main__":
    unittest.main()
