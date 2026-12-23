"""ERR-30 (achado pela Dot, 23/12/2026): sem --acervo, as Outras Licenças não releem a grade e campos impressos ficam vazios."""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


class Roteiros(unittest.TestCase):
    def test_todo_roteiro_passa_o_acervo_as_outras_licencas(self):
        achados = 0
        for arq in sorted([*RAIZ.glob("scripts/**/*.sh"), *RAIZ.glob("scripts/**/*.py")]):
            for m in re.finditer(r"gediv\.outras_licencas(.{0,240})", arq.read_text(encoding="utf-8"), re.S):
                if "--dados" in m.group(1):
                    achados += 1
                    self.assertIn("--acervo", m.group(1), arq.name)
        self.assertGreaterEqual(achados, 3)


if __name__ == "__main__":
    unittest.main()
