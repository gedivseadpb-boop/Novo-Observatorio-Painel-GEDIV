"""Prova pela foto (22/12/2026): libera só a linha e os valores conferidos. Nomes fictícios."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from observatorio.operacao import checagem_painel, concordancia as C, duplicidade, prova_foto as P

SHA = "a" * 64


def prova(**k):
    p = dict(sha256=SHA, pagina=2, resenha="3/2026", resultado="DEFERIDO", modalidade="HORIZONTAL", processo="SAD-PSE-2026/00001",
             matricula="123456-7", servidor="FULANA DE TESTE", cargo="MEDICO", anterior="I", posterior="II",
             autor="teste", quando="2026-12-22")
    p.update(k)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pasta = Path(self.tmp.name)
        (self.pasta / "revisao").mkdir()
        self.banco = self.pasta / "observatorio.sqlite3"
        with closing(sqlite3.connect(self.banco)) as con:
            con.executescript("CREATE TABLE ato(id,numero,modalidade); CREATE TABLE consenso(decisao_id); INSERT INTO consenso VALUES('x');"
                              "CREATE TABLE decisao(id,ato_id,sha256,pagina,processo,matricula,servidor,cargo,detalhe,resultado,vigente);"
                              "INSERT INTO ato VALUES('A','003/2026','HORIZONTAL')")
            det = json.dumps({"nivel_anterior": "I", "nivel_atual": "II"})
            for i, (proc, mat, nome) in enumerate([("SAD-PSE-2026/00001", "123456-7", "FULANA DE TESTE"),
                                                   ("SAD-PSE-2026/00002", "765432-1", "BELTRANO DE TESTE")]):
                con.execute("INSERT INTO decisao VALUES(?,?,?,?,?,?,?,?,?,?,1)",
                            (f"d{i}", "A", SHA, 2, proc, mat, nome, "MEDICO", det, "DEFERIDO"))
            con.commit()

    def gravar(self, *provas):
        (self.pasta / "revisao" / P.ARQUIVO).write_text(json.dumps(list(provas)), encoding="utf-8")

    def avaliar(self):
        with closing(sqlite3.connect(self.banco)) as con:
            return P.avaliar(con, self.pasta)

    def confirmadas(self, trava=("d0", "d1"), listas=None, repetidas=None, dispensadas=(), **k):
        with mock.patch.object(C, "_avaliar", return_value=(set(), set(), {})), \
                mock.patch.object(C, "_barradas_pela_resenha", side_effect=lambda con, ids: set(ids) & set(trava)), \
                mock.patch.object(checagem_painel, "barradas", return_value=listas or {}), \
                mock.patch.object(checagem_painel, "sem_classificacao", return_value={}), \
                mock.patch.object(C, "aprovadas_na_conferencia", return_value=set()), \
                mock.patch.object(duplicidade, "analisar", side_effect=repetidas or (lambda b, ids: {"repetidas": []})), \
                mock.patch("observatorio.operacao.aprendizado.estado", return_value={"dispensadas": set(dispensadas)}), \
                mock.patch("observatorio.operacao.correcao_painel.corrigidas", return_value=set()):
            return C.confirmadas(self.banco, **k)


class ProvaPelaFoto(Base):
    def test_sem_arquivo_nada_muda(self):
        self.assertEqual(set(), self.confirmadas())

    def test_libera_so_a_linha_conferida(self):
        self.gravar(prova())
        self.assertEqual({"d0"}, self.confirmadas())

    def test_qualquer_campo_diferente_nao_libera(self):
        for campo, valor in dict(servidor="FULANA DE TESTES", cargo="ENFERMEIRO", anterior="II", posterior="III",
                                 resenha="4/2026", resultado="INDEFERIDO", modalidade="VERTICAL", dias="90").items():
            self.gravar(prova(**{campo: valor}))
            r = self.avaliar()
            self.assertEqual((set(), {"d0": [campo]}), (r["provadas"], r["divergentes"]), campo)
            self.assertEqual(set(), self.confirmadas())

    def test_outro_pdf_pagina_processo_ou_matricula_nao_acha_linha(self):
        for k in (dict(sha256="b" * 64), dict(pagina=3), dict(processo="SAD-PSE-2026/00009"), dict(matricula="123456-8")):
            self.gravar(prova(**k))
            self.assertEqual([0], self.avaliar()["sem_linha"])
            self.assertEqual(set(), self.confirmadas())

    def test_salto_de_nivel_exige_autorizacao_da_responsavel(self):
        self.gravar(prova())
        self.assertEqual(set(), self.confirmadas(listas={"d0": "salto"}))
        self.gravar(prova(autoriza_salto=True))             # sem quem e quando autorizou, continua retido
        self.assertEqual(set(), self.confirmadas(listas={"d0": "salto"}))
        self.gravar(prova(autoriza_salto=True, autorizado_por="responsável de teste, DUV-000", autorizado_em="2026-12-22"))
        self.assertEqual({"d0"}, self.confirmadas(listas={"d0": "salto"}))

    def test_prova_incompleta_ou_repetida_e_recusada(self):
        self.gravar(prova(autor=""))
        self.assertRaises(ValueError, self.avaliar)
        self.gravar(prova(), prova())
        self.assertRaises(ValueError, self.avaliar)

    def test_linha_sem_processo_exige_o_documento_impresso(self):
        with closing(sqlite3.connect(self.banco)) as con:
            con.execute("UPDATE decisao SET processo = NULL WHERE id = 'd0'"); con.commit()
        self.gravar(prova(processo=""))
        self.assertRaises(ValueError, self.avaliar)
        self.gravar(prova(processo="", documento="SDS-OFI-2026/00053"))
        self.assertEqual({"d0"}, self.confirmadas())

    def test_foto_que_desmente_vence_o_padrao_dispensado(self):
        self.gravar(prova(anterior="II", posterior="III"))
        self.assertEqual(set(), self.confirmadas(trava=(), dispensadas=("d0",)))

    def test_republicacao_que_diverge_segura_a_original(self):
        self.gravar(prova())
        with closing(sqlite3.connect(self.banco)) as con:
            con.execute("UPDATE decisao SET detalhe = ? WHERE id = 'd0'", (json.dumps({"nivel_anterior": "I", "nivel_atual": "II", "republicacao_diverge": ["dias"]}),))
            con.commit()
        self.assertEqual(set(), self.confirmadas())

    def test_repetida_de_mes_nao_aprovado_nao_derruba_a_do_mes_aprovado(self):
        """d0 é de janeiro, d1 (a mais nova) de fevereiro: com só janeiro aprovado, d0 tem de ficar."""
        self.gravar(prova(), prova(processo="SAD-PSE-2026/00002", matricula="765432-1", servidor="BELTRANO DE TESTE"))
        with closing(sqlite3.connect(self.banco)) as con:
            con.executescript("ALTER TABLE ato ADD COLUMN data_publicacao; UPDATE ato SET data_publicacao = '2026-01-10';"
                              "INSERT INTO ato VALUES('B','003/2026','HORIZONTAL','2026-02-10'); UPDATE decisao SET ato_id = 'B' WHERE id = 'd1'")
            con.commit()
        rep = lambda b, ids: {"repetidas": ["d0"] if {"d0", "d1"} <= set(ids) else []}
        self.assertEqual({"d1"}, self.confirmadas(repetidas=rep))
        self.assertIn("d0", self.confirmadas(repetidas=rep, meses={"2026-01"}))

    def test_nao_dela_vence_a_prova(self):
        self.gravar(prova())
        with mock.patch.object(C, "rejeitadas_na_conferencia", return_value={"d0"}):
            self.assertEqual(set(), self.confirmadas())


if __name__ == "__main__":
    unittest.main()
