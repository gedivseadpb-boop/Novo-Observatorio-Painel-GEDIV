"""Edições já lidas que a passagem para a nuvem deixou sem PDF não podem ser baixadas de novo."""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import reparo  # noqa: E402
from observatorio.nucleo import banco as B  # noqa: E402


def _pub(con, pid, estado, sha, erro):
    con.execute("INSERT INTO publicacao (id, fonte, url, data_publicacao, tipo, ordem, estado, sha256, tentativas, "
                "ultimo_erro, descoberta_em, atualizada_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, "auniao", f"u{pid}", "2026-11-01", "DOE", pid, estado, sha, 0, erro, "x", "x"))


class TestReparo(unittest.TestCase):
    def test_so_volta_a_baixada_a_que_tem_descarte(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = B.Banco(Path(tmp) / "observatorio.sqlite3")
            with b.con:
                for sha in "abc":
                    b.con.execute("INSERT INTO arquivo (sha256, tamanho, caminho, guardado_em) VALUES (?,1,?,'x')",
                                  (sha, sha))
                _pub(b.con, 1, B.FALHA_DOWNLOAD, "a", "RECONCILIACAO: ARQUIVO_AUSENTE_NO_ACERVO")
                _pub(b.con, 2, B.FALHA_DOWNLOAD, "b", "RECONCILIACAO: ARQUIVO_AUSENTE_NO_ACERVO")
                _pub(b.con, 3, B.FALHA_DOWNLOAD, "c", "HTTP 500")
                b.con.execute("INSERT INTO descarte (sha256, descartado_em, motivo) VALUES ('a','x','LIDO'),('c','x','LIDO')")
            b.fechar()
            r = reparo.restaurar_lidas(Path(tmp))
            self.assertEqual(r, {"restauradas": 1, "continuam_na_fila": 1})
            self.assertEqual(reparo.restaurar_lidas(Path(tmp))["restauradas"], 0)     # idempotente
            b = B.Banco(Path(tmp) / "observatorio.sqlite3")
            estados = dict(b.con.execute("SELECT id, estado FROM publicacao"))
            b.fechar()
            self.assertEqual(estados, {1: B.BAIXADA, 2: B.FALHA_DOWNLOAD, 3: B.FALHA_DOWNLOAD})


if __name__ == "__main__":
    unittest.main()
