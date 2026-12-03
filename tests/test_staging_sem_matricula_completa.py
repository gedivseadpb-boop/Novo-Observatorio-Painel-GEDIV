"""O banco de teste público (dados-staging) não pode ter matrícula completa em nenhum texto: só a metade."""
import importlib.util
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("mascarar", RAIZ / "scripts" / "mascarar_matriculas_staging.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)
BANCO = RAIZ / "dados-staging" / "observatorio-staging.sqlite3"


class TesteStagingSemMatriculaCompleta(unittest.TestCase):
    """Roda com unittest (a suíte do CI não tem pytest)."""

    def test_esconde_metade_no_estilo_da_coluna(self):
        self.assertEqual(M.mascarar_texto("SILVA 1681234 JOSE"), "SILVA 168**** JOSE")
        self.assertEqual(M.mascarar_texto("mat. 123.456-7 e 1234567-8"), "mat. 123.***-* e 123****-*")

    def test_nao_mexe_em_processo_hash_ou_matricula_ja_escondida(self):
        for texto in ("Processo nº 1234567-8", "SAD-PSE-2025/20494", "a8474a1234567bab6e5", "168****", "em 2026-04-24"):
            self.assertEqual(M.mascarar_texto(texto), texto)

    @unittest.skipUnless(BANCO.is_file(), "sem banco de teste")
    def test_banco_de_teste_publico_sem_matricula_completa(self):
        with closing(sqlite3.connect(f"file:{BANCO.as_posix()}?mode=ro", uri=True)) as con:
            self.assertEqual(M.contar(con), {})


if __name__ == "__main__":
    unittest.main()
