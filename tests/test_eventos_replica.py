"""Eventos reais da base na réplica PRIVADA de teste (bastão da Dot de 21/12/2026: "a cópia esvazia eventos na
montagem; teste a passagem do CSV real à tela"). O pacote público continua sem eventos. Dados FICTÍCIOS."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.rodada_teste import painel_da_base as PB


def _base(pasta: Path):
    con = sqlite3.connect(pasta / "observatorio.sqlite3")
    con.executescript("""
        CREATE TABLE publicacao (sha256 TEXT, url TEXT, data_publicacao TEXT);
        CREATE TABLE ato (id TEXT, numero TEXT, data_publicacao TEXT, gerencia TEXT);
        CREATE TABLE evento (id TEXT, gerencia TEXT, sha256 TEXT, ato_id TEXT, tipo TEXT, subtipo TEXT, pagina INT,
                             data_publicacao TEXT, modificador TEXT, texto TEXT, ato_sugerido_id TEXT,
                             ato_original_id TEXT, estado TEXT);
        INSERT INTO publicacao VALUES ('s10','https://exemplo.invalid/diario-10.pdf','2026-01-10'),
                                      ('s07','https://exemplo.invalid/diario-07.pdf','2026-01-07');
        INSERT INTO ato VALUES ('r22','22/2026','2026-01-10','GEDIV'),('o07','7/2026','2026-01-07','GEDIV'),
                               ('r09','9/2026','2026-01-07','GEDIV');
        INSERT INTO evento VALUES
          ('e22','GEDIV','s10','r22','REPUBLICACAO','POR_INCORRECAO',15,'2026-01-10','Resenha nº 22/2026',
           'PESSOA FICTICIA NOME 900001-1','o07',NULL,'SUGERIDO'),
          ('e09','GEDIV','s07','r09','REPUBLICACAO','POR_INCORRECAO',2,'2026-01-07','Resenha nº 9/2026',
           'texto do carimbo','',NULL,'PENDENTE_VINCULACAO'),
          ('eX','GEDIV','s07','r09','SEM_EFEITO',NULL,2,'2026-01-07','Resenha nº 9/2026','x',NULL,NULL,'REJEITADO');
    """)
    con.commit(); con.close()


class TesteEventosNaReplica(unittest.TestCase):
    def test_estado_de_validacao_data_e_sem_dados_pessoais(self):
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t); _base(pasta)
            ev = {e["id"]: e for e in PB.eventos_da_base(pasta / "observatorio.sqlite3")}
        self.assertEqual(set(ev), {"e22", "e09", "eX"})
        self.assertEqual((ev["e22"]["type"], ev["e22"]["validation"], ev["e22"]["date"]), ("Republicação", "pendente", "2026-01-10"))
        self.assertEqual(ev["e22"]["suggestedAct"], "o07")
        self.assertIn("Resenha 7/2026 de 07/01/2026", ev["e22"]["description"])
        self.assertEqual(ev["e09"]["validation"], "pendente")
        self.assertIn("original não localizado", ev["e09"]["description"])
        self.assertEqual((ev["eX"]["type"], ev["eX"]["validation"]), ("Tornado sem efeito", "rejeitado"))
        self.assertEqual(ev["e22"]["url"], "https://exemplo.invalid/diario-10.pdf")
        self.assertEqual(ev["e22"]["page"], 15)
        texto = json.dumps(list(ev.values()), ensure_ascii=False)
        self.assertNotIn("PESSOA FICTICIA", texto)                     # o texto do carimbo não vai para a tela
        self.assertNotIn("900001", texto)

    def test_validado_vira_confirmado(self):
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t); _base(pasta)
            con = sqlite3.connect(pasta / "observatorio.sqlite3")
            con.execute("UPDATE evento SET estado='VALIDADO' WHERE id='e22'"); con.commit(); con.close()
            ev = {e["id"]: e for e in PB.eventos_da_base(pasta / "observatorio.sqlite3")}
        self.assertEqual(ev["e22"]["validation"], "conferido")


if __name__ == "__main__":
    unittest.main()
