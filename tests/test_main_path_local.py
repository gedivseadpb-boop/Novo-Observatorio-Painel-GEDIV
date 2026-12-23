"""Regressão (03/12/2026): um 'from pathlib import Path' dentro de main() tornava Path local na função inteira,
e os comandos subir-base-conferencia e verificar-gabarito quebravam com UnboundLocalError na nuvem."""
import ast
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.operacao import __main__ as cli


class TestPathNaoFicaLocal(unittest.TestCase):
    def test_main_nao_importa_path_dentro_da_funcao(self):
        arvore = ast.parse(Path(cli.__file__).read_text(encoding="utf-8"))
        main = next(n for n in arvore.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        locais = [n.lineno for n in ast.walk(main) if isinstance(n, ast.ImportFrom)
                  and any((a.asname or a.name) == "Path" for a in n.names)]
        self.assertEqual(locais, [])

    def test_subir_base_conferencia_sem_token_nao_quebra(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"GOOGLE_TOKEN": ""}):
            self.assertEqual(cli.main(["subir-base-conferencia", "--dados", tmp]), 0)


if __name__ == "__main__":
    unittest.main()
