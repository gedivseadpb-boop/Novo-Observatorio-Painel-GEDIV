"""Caso 022 (10/01) → 007 (07/01) de ponta a ponta: pareamento na base → aba 'eventos' do Excel mestre/CSV
(mesma consulta). Dados FICTÍCIOS com o formato real. Pedido da responsável em 20/12/2026."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import republicacao_pares as RP
from observatorio.operacao import mestre

ESQ = """
CREATE TABLE ato (id TEXT, gerencia TEXT, numero TEXT, data_publicacao TEXT, natureza TEXT, eixo TEXT,
                  subcategoria TEXT, resultado TEXT);
CREATE TABLE decisao (id TEXT, ato_id TEXT, processo TEXT, matricula TEXT, vigente INTEGER, representada_por TEXT, servidor TEXT, detalhe TEXT);
CREATE TABLE evento (id TEXT, ato_id TEXT, tipo TEXT, subtipo TEXT, pagina INTEGER, data_publicacao TEXT,
                     modificador TEXT, resenhas_citadas TEXT, processos_citados TEXT, vinculo TEXT,
                     ato_original_id TEXT, estado TEXT, ato_sugerido_id TEXT, fundamento TEXT, sha256 TEXT);
"""
PARES_007 = [("SAD-PSE-2025/90001", "900001-1"), ("SAD-PSE-2025/90002", "900002-2"), ("SAD-PSE-2025/90003", "900003-3")]
CONTA = ("SELECT COUNT(*) FROM decisao d JOIN ato a ON a.id = d.ato_id "
         "WHERE a.natureza = 'ORIGINAL' AND d.vigente = 1")          # mesma regra de conta_como_decisao


def montar(pares_022):
    tmp = tempfile.TemporaryDirectory()
    b = Path(tmp.name) / "observatorio.sqlite3"
    con = sqlite3.connect(b)
    con.executescript(ESQ)
    cls = ("TEMPO_SERVICO", "TS-01", "INDEFERIDO")
    con.execute("INSERT INTO ato VALUES ('o007','GEDIV','7/2026','2026-01-07','ORIGINAL',?,?,?)", cls)
    con.execute("INSERT INTO ato VALUES ('r022','GEDIV','22/2026','2026-01-10','REPUBLICACAO',?,?,?)", cls)
    con.execute("INSERT INTO ato VALUES ('o022b','GEDIV','22/2026','2026-01-13','ORIGINAL','PROGRESSAO','VERTICAL','DEFERIDO')")
    for i, (p, m) in enumerate(PARES_007):
        con.execute("INSERT INTO decisao(id,ato_id,processo,matricula,vigente) VALUES (?,?,?,?,1)", (f"o007-{i}", "o007", p, m))
    for i, (p, m) in enumerate(pares_022):
        con.execute("INSERT INTO decisao(id,ato_id,processo,matricula,vigente) VALUES (?,?,?,?,1)", (f"r022-{i}", "r022", p, m))
    con.execute("INSERT INTO evento VALUES ('ev022','r022','REPUBLICACAO',NULL,15,'2026-01-10',NULL,?,NULL,'EXPRESSO',"
                "NULL,'PENDENTE_VINCULACAO',NULL,NULL,'sha')", (json.dumps(["22/2026", "7/2026"]),))
    con.commit(); con.close()
    return tmp, b


def aba_eventos(b):
    con = sqlite3.connect(b); con.row_factory = sqlite3.Row
    linhas = [dict(r) for r in con.execute(mestre.ABAS["eventos"])]
    conta = con.execute(CONTA).fetchone()[0]
    con.close()
    return linhas, conta


class TesteRepublicacao022(unittest.TestCase):
    def test_tres_pares_corretos_um_evento_em_10_01_e_zero_decisoes_novas(self):
        tmp, b = montar(list(reversed(PARES_007)))           # ordem das linhas diferente da original
        _, antes = aba_eventos(b)
        r = RP.vincular(b)
        ev, depois = aba_eventos(b)
        self.assertEqual(r["vinculados_por_pares"], 1)
        self.assertEqual(len(ev), 1)                                          # um evento
        e = ev[0]
        self.assertEqual(e["data_publicacao"], "2026-01-10")                  # na data de 10/01
        self.assertEqual(e["tipo"], "REPUBLICACAO")
        self.assertEqual(e["vinculo_por_pares"], "COMPROVADO_POR_PARES")
        self.assertEqual((e["linhas_republicadas"], e["pares_comprovados"], e["decisoes_novas"]), (3, 3, 0))
        self.assertEqual(e["ato_original_comprovado"], "o007")               # não a 022 de 13/01
        self.assertEqual(e["estado"], "SUGERIDO")                             # validação humana não foi trocada
        self.assertEqual((antes, depois), (3, 3))                             # zero decisões novas
        tmp.cleanup()

    def test_pares_cruzados_sao_recusados(self):
        cruzados = [(PARES_007[0][0], PARES_007[1][1]), (PARES_007[1][0], PARES_007[0][1]), PARES_007[2]]
        tmp, b = montar(cruzados)
        r = RP.vincular(b)
        ev, conta = aba_eventos(b)
        e = ev[0]
        self.assertEqual(r["vinculados_por_pares"], 0)
        self.assertEqual(e["vinculo_por_pares"], "SEM_PROVA")
        self.assertIsNone(e["ato_original_comprovado"])
        self.assertEqual(e["pares_comprovados"], 0)
        self.assertTrue((e["fundamento"] or "").startswith("RECUSADO pelo pareamento"))   # recusa registrada no evento
        self.assertEqual(conta, 3)                                            # o original segue contando 3
        con = sqlite3.connect(b)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM decisao WHERE representada_por IS NOT NULL").fetchone()[0], 0)
        con.close()
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()


class TesteRepublicacaoSemOriginal(unittest.TestCase):
    """009 de 07/01 (bastão da Dot de 21/12/2026): republicação PENDENTE_VINCULACAO sem original localizado. As linhas
    ficam guardadas e com prova, mas a aba de eventos não pode dizer que são decisões novas quando a aba de decisões
    diz que não contam: uma regra só para as duas abas."""

    def test_linhas_sem_par_nao_sao_decisoes_novas(self):
        tmp, b = montar(PARES_007)
        con = sqlite3.connect(b)
        con.execute("INSERT INTO ato VALUES ('r009','GEDIV','9/2026','2026-01-07','REPUBLICACAO','PROGRESSAO','HORIZONTAL','DEFERIDO')")
        for i in range(3):
            con.execute("INSERT INTO decisao(id,ato_id,processo,matricula,vigente) VALUES (?,?,NULL,?,1)", (f"r009-{i}", "r009", f"90009{i}-9"))
        con.execute("INSERT INTO evento VALUES ('ev009','r009','REPUBLICACAO','POR_INCORRECAO',2,'2026-01-07',NULL,"
                    "?,NULL,'EXPRESSO',NULL,'PENDENTE_VINCULACAO',NULL,NULL,'sha')", (json.dumps(["9/2026"]),))
        con.commit(); con.close()
        ev, conta = aba_eventos(b)
        e = next(x for x in ev if x["id"] == "ev009")
        self.assertEqual((e["linhas_republicadas"], e["pares_comprovados"], e["decisoes_novas"], e["linhas_sem_par"]),
                         (3, 0, 0, 3))
        self.assertEqual(e["vinculo_por_pares"], "SEM_PROVA")
        self.assertEqual(e["estado"], "PENDENTE_VINCULACAO")                  # não é promovido a validado
        self.assertIsNone(e["ato_original_comprovado"])                       # original não é inventado
        self.assertEqual(conta, 3)                                            # só as 3 originais da 007 contam
        tmp.cleanup()

    def test_republicacao_com_par_faltando_nao_e_comprovada(self):
        tmp, b = montar(PARES_007[:2] + [("SAD-PSE-2025/99999", "999999-9")])  # 2 pares e 1 linha sem par
        RP.vincular(b)
        ev, _ = aba_eventos(b)
        e = ev[0]
        self.assertNotEqual(e["vinculo_por_pares"], "COMPROVADO_POR_PARES")
        self.assertEqual(e["decisoes_novas"], 0)
        tmp.cleanup()
