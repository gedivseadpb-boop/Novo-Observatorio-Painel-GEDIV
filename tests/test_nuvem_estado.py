"""Pacote da base para o Drive (modo nuvem): leva bancos e configuração, nunca PDFs do Diário nem o segredo das senhas."""
import importlib.util
import sqlite3
from contextlib import closing
import tarfile
import tempfile
import unittest
from pathlib import Path

_ARQ = Path(__file__).resolve().parents[1] / "nuvem" / "producao" / "estado.py"
_spec = importlib.util.spec_from_file_location("estado_nuvem", _ARQ)
estado = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(estado)


class EmpacotarTest(unittest.TestCase):
    def test_leva_bancos_e_deixa_de_fora_pdfs_e_segredo(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp) / "dados"
            for rel in ("acervo/ab/abc.pdf", "nuvem/pimenta-senha.txt", "nuvem/cloudflare.json",
                        "revisao/gabarito.csv", "rotina/x.json", ".rotina.lock", "cache/p.bin"):
                (dados / rel).parent.mkdir(parents=True, exist_ok=True)
                (dados / rel).write_text("x")
            with closing(sqlite3.connect(dados / "observatorio.sqlite3")) as con, con:
                con.execute("CREATE TABLE t (v)")
                con.execute("INSERT INTO t VALUES (42)")
            destino = Path(tmp) / "estado.tar.gz"
            estado.empacotar(dados, destino)
            with tarfile.open(destino) as pacote:
                nomes = sorted(pacote.getnames())
                pacote.extractall(Path(tmp) / "volta", filter="data")
            self.assertEqual(nomes, ["nuvem/cloudflare.json", "observatorio.sqlite3", "revisao/gabarito.csv"])
            with closing(sqlite3.connect(Path(tmp) / "volta" / "observatorio.sqlite3")) as con:
                self.assertEqual(con.execute("SELECT v FROM t").fetchone(), (42,))


if __name__ == "__main__":
    unittest.main()
