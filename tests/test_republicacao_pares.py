"""Republicação × original por pares completos processo+matrícula (caso-tipo 022 → 007). Dados FICTÍCIOS."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import republicacao_pares as RP

ESQ = """
CREATE TABLE ato (id TEXT, gerencia TEXT, numero TEXT, data_publicacao TEXT, natureza TEXT, eixo TEXT, subcategoria TEXT, resultado TEXT);
CREATE TABLE decisao (id TEXT, ato_id TEXT, processo TEXT, matricula TEXT, vigente INTEGER, representada_por TEXT, servidor TEXT, detalhe TEXT);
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
        con.execute("INSERT INTO decisao(id,ato_id,processo,matricula,vigente) VALUES (?,?,?,?,1)", (f"o7-{i}", "o7", p, m))
    for i, (p, m) in enumerate(rep_pares):
        con.execute("INSERT INTO decisao(id,ato_id,processo,matricula,vigente) VALUES (?,?,?,?,1)", (f"r22-{i}", "r22", p, m))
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

    def test_carimbo_sem_numero_e_sem_data_herda_da_original_unica(self):
        """Regra da responsável de 22/12/2026. Antes, sem número citado, nada era procurado."""
        for citadas in ((), ("22/2026",)):
            tmp, b = montar(ORIG, citadas=citadas)
            r = RP.vincular(b)
            dec, ev = estado(b)
            self.assertEqual((1, 3, 1), (r["vinculados_por_pares"], r["decisoes_republicadas_nao_contadas"], r["datas_atribuidas"]))
            self.assertEqual("o7", ev[0])
            self.assertIn("7/2026 de 2026-01-07", ev[1])
            self.assertIn("ATRIBUÍDOS", ev[1])
            tmp.cleanup()

    def test_sem_referencia_nao_adivinha(self):
        def recusa(pares=ORIG, sql=None):
            tmp, b = montar(pares, citadas=())
            if sql:
                con = sqlite3.connect(b); con.executescript(sql); con.commit(); con.close()
            r = RP.vincular(b)
            dec, ev = estado(b)
            self.assertEqual((0, 0), (r["vinculados_por_pares"], r["datas_atribuidas"]))
            self.assertEqual(3, sum(v for k, v in dec.items() if k.startswith("r22")))
            self.assertIsNone(ev[0])
            tmp.cleanup()
        recusa([("P-9/2025", "900009-9"), ORIG[1], ORIG[2]])                                  # uma pessoa diferente
        recusa(sql="UPDATE ato SET data_publicacao = '2026-01-11' WHERE id = 'o7'")           # publicada depois
        recusa(sql="UPDATE ato SET resultado = 'DEFERIDO' WHERE id = 'o7'")                   # resultado diferente
        recusa(sql="INSERT INTO ato SELECT 'o5', gerencia, '5/2026', '2026-01-06', natureza, eixo, subcategoria, resultado "
                   "FROM ato WHERE id = 'o7'; INSERT INTO decisao SELECT 'o5' || id, 'o5', processo, matricula, 1, NULL, NULL, NULL "
                   "FROM decisao WHERE ato_id = 'o7'")                                        # duas originais possíveis

    def test_numero_impresso_continua_mandando(self):
        tmp, b = montar(ORIG, citadas=("22/2026", "5/2026"))      # cita a 5; a 7, com os mesmos pares, não serve
        self.assertEqual(RP.vincular(b)["vinculados_por_pares"], 0)
        tmp.cleanup()

    def test_data_impressa_sem_numero_nao_e_trocada(self):
        tmp, b = montar(ORIG, citadas=())
        con = sqlite3.connect(b)
        con.execute("ALTER TABLE evento ADD COLUMN publicacoes_citadas TEXT")
        con.execute("UPDATE evento SET publicacoes_citadas = '[\"2026-01-05\"]'"); con.commit(); con.close()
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
