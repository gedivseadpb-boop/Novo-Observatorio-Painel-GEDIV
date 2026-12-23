"""File 5 não pode ficar esperando uma leitura que não existe (trava órfã de computador desligado no meio)."""
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import migrar  # noqa: E402


class TestTravaOrfa(unittest.TestCase):
    def test_trava_de_processo_que_nao_existe_e_limpa_na_hora(self):
        with tempfile.TemporaryDirectory() as tmp:
            trava = Path(tmp) / ".rotina.lock"
            trava.write_text("999999999", encoding="utf-8")
            migrar.esperar_rotina(Path(tmp), espera=0, vezes=1)
            self.assertFalse(trava.exists())

    def test_sem_trava_segue(self):
        with tempfile.TemporaryDirectory() as tmp:
            migrar.esperar_rotina(Path(tmp), espera=0, vezes=1)

    def test_leitura_viva_espera_e_desiste_sem_apagar(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            trava = Path(tmp) / ".rotina.lock"
            trava.write_text(str(os.getpid()), encoding="utf-8")
            with self.assertRaises(SystemExit):
                migrar.esperar_rotina(Path(tmp), espera=0, vezes=2)
            self.assertTrue(trava.exists())


if __name__ == "__main__":
    unittest.main()
