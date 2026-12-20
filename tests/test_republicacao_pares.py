"""Republicação × original por pares completos processo+matrícula (caso-tipo 022 → 007). Dados FICTÍCIOS."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import republicacao_pares as RP

ESQ = """
CREATE TABLE ato (id TEXT, gerencia TEXT, numero TEXT, data_publicacao TEXT, natureza TEXT, eixo TEXT, subcategoria TEXT, resultado TEXT);
CREATE TABLE decisao (id TEXT, ato_id TEXT, processo TEXT, matricula TEXT, vigente INTEGER, representada_por TEXT);
CREATE TABLE evento (id TEXT, ato_id TEXT, tipo TEXT, estado TEXT, resenhas_citadas TEXT, ato_sugerido_id TEXT, fundamento TEXT);
"""
ORIG = [("P-1/2025", "900001-1"), ("P-2/2025", "900002-2"), ("P-3/2025", "900003-3")]


def montar(rep_pares, citadas=("22/2026", "7/2026"), outro_ato_mesmo_numero=False):
    tmp = tempfile.TemporaryDirectory()
    b = Path(tmp.name) / "observatorio.sqlite3"
    con = sqlite3.connect(b)
    con.executescript(ESQ)
    ts = ("GEDIV", "TEMPO_SERVICO", "TS-01", "INDEFERIDO")
    con.execute("INSERT INTO ato VALUES ('o7','GEDIV','7/2026','2026-01-07','ORIGINAL',?,?,?)", ts[1:])
    con.execute("INSERT INTO ato VALUES ('r22','GEDIV','22/2026','2026-01-10','REPUBLICACAO',?,?,?)", ts[1:])
    if outro_ato_mesmo_numero:     # a 022 de 13/01 é outra matéria: não pode ser confundida
        con.execute("INSERT INTO ato VALUES ('o22b','GEDIV','22/2026','2026-01-13','ORIGINAL','PROGRESSAO','VERTICAL','DEFERIDO')")
    for i, (p, m) in enumerate(ORIG):
        con.execute("INSERT INTO decisao VALUES (?,?,?,?,1,NULL)", (f"o7-{i}", "o7", p, m))
    for i, (p, m) in enumerate(rep_pares):
        con.execute("INSERT INTO decisao VALUES (?,?,?,?,1,NULL)", (f"r22-{i}", "r22", p, m))
    con.execute("INSERT INTO evento VALUES ('e1','r22','REPUBLICACAO','PENDENTE_VINCULACAO',?,NULL,NULL)", (json.dumps(list(citadas)),))
    con.commit(); con.close()
    return tmp, b


def estado(b):
    con = sqlite3.connect(b)
    dec = dict(con.execute("SELECT id, vigente FROM decisao").fetchall())
    ev = con.execute("SELECT ato_sugerido_id, fundamento FROM evento").fetchone()
    con.close()
    return dec, ev


class TesteRepublicacaoPorPares(unittest.TestCase):
    def test_pares_identicos_vinculam_sem_decisao_nova(self):
        tmp, b = montar(list(reversed(ORIG)), outro_ato_mesmo_numero=True)    # ordem das linhas pode mudar
        r = RP.vincular(b)
        dec, ev = estado(b)
        self.assertEqual((r["vinculados_por_pares"], r["decisoes_republicadas_nao_contadas"]), (1, 3))
        self.assertEqual(sum(v for k, v in dec.items() if k.startswith("r22")), 0)    # nenhuma decisão nova
        self.assertEqual(sum(v for k, v in dec.items() if k.startswith("o7")), 3)     # original intacto
        self.assertEqual(ev[0], "o7")                                                  # não a 022 de 13/01
        self.assertIn("3/3 pares", ev[1])
        tmp.cleanup()

    def test_troca_entre_linhas_falha(self):
        trocado = [("P-1/2025", "900002-2"), ("P-2/2025", "900001-1"), ORIG[2]]
        tmp, b = montar(trocado)
        r = RP.vincular(b)
        dec, ev = estado(b)
        self.assertEqual(r["vinculados_por_pares"], 0)
        self.assertEqual(sum(v for k, v in dec.items() if k.startswith("r22")), 3)    # nada alterado sem prova
        self.assertIsNone(ev[0])
        tmp.cleanup()

    def test_sem_original_citado_nao_vincula(self):
        tmp, b = montar(ORIG, citadas=("22/2026",))
        self.assertEqual(RP.vincular(b)["vinculados_por_pares"], 0)
        tmp.cleanup()

    def test_par_incompleto_nao_casa(self):
        tmp, b = montar([("P-1/2025", ""), ORIG[1], ORIG[2]])
        self.assertEqual(RP.vincular(b)["vinculados_por_pares"], 0)
        tmp.cleanup()

    def test_reprocessar_e_idempotente(self):
        tmp, b = montar(ORIG)
        RP.vincular(b)
        antes = estado(b)
        RP.vincular(b)
        self.assertEqual(antes, estado(b))
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
