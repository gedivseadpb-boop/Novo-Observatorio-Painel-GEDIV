"""Rodada sem nenhuma retida: o diagnóstico grava só o cabeçalho e termina bem (caso real: 08/01 com a 014 liberada)."""
import csv, tempfile, unittest
from pathlib import Path
from scripts.rodada_teste import diagnostico_retidas as D


class TesteSemRetidas(unittest.TestCase):
    def test_lista_vazia_grava_cabecalho(self):
        with tempfile.TemporaryDirectory() as t:
            for nome, extra in (("a.csv", D.COLUNAS_PRIVADO), ("b.csv", D.COLUNAS_PUBLICO)):
                D.gravar(Path(t) / nome, [], extra)
                with open(Path(t) / nome, encoding="utf-8") as f:
                    linhas = list(csv.reader(f, delimiter=";"))
                self.assertEqual(linhas, [D.COLUNAS_BASE + extra])


if __name__ == "__main__":
    unittest.main()
