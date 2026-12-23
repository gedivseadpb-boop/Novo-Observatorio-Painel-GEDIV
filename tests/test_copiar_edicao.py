from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

from observatorio.nucleo.banco import Banco
from observatorio.operacao import copiar_edicao as C


class TesteCopiar(unittest.TestCase):
    def test_copia_o_pdf_do_dia(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        b = Banco(pasta / "observatorio.sqlite3")
        sha = "ab" + "0" * 62
        b.con.execute("INSERT INTO arquivo VALUES (?, 3, 'x', 'agora')", (sha,))
        b.con.execute("INSERT INTO publicacao (fonte, url, data_publicacao, tipo, ordem, estado, sha256, descoberta_em, atualizada_em) "
                      "VALUES ('auniao','u','2026-04-11','EDICAO',0,'BAIXADA',?,'a','a')", (sha,))
        b.con.commit(); b.fechar()
        (pasta / "acervo" / "ab").mkdir(parents=True)
        (pasta / "acervo" / "ab" / f"{sha}.pdf").write_bytes(b"%PDF-teste")
        r = C.copiar(pasta, date(2026, 4, 11))
        self.assertEqual(r["situacao"], "COPIADA")
        self.assertEqual(Path(r["arquivos"][0]["arquivo"]).read_bytes(), b"%PDF-teste")
        self.assertEqual(C.copiar(pasta, date(2026, 1, 1))["situacao"], "NAO_ENCONTRADA")


if __name__ == "__main__":
    unittest.main()
