"""O script que a cópia de teste injeta no painel precisa ser JavaScript válido (21/12/2026: uma aspa sobrando na
legenda do recorte quebrou a página inteira e só o teste no navegador pegou)."""
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

FONTE = Path(__file__).resolve().parents[1] / "scripts" / "rodada_teste" / "copia_teste_interface.py"


@unittest.skipUnless(shutil.which("node"), "node indisponível")
class TesteScriptDaCopiaDeTeste(unittest.TestCase):
    def test_script_injetado_e_javascript_valido(self):
        texto = FONTE.read_text(encoding="utf-8")
        bloco = texto[texto.index('js = r"""') + len('js = r"""'):]
        bloco = bloco[:bloco.index('"""')]
        codigo = re.search(r"<script[^>]*>(.*)</script>", bloco, re.S).group(1)
        codigo = codigo.replace("__MAPA__", "{}").replace("__OUTRAS__", "[]").replace("__CONT__", "{}")
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(codigo)
        r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        Path(f.name).unlink()
        self.assertEqual(r.returncode, 0, r.stderr[-400:])


if __name__ == "__main__":
    unittest.main()
