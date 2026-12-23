from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from observatorio.nucleo.acervo import Acervo
from observatorio.nucleo.banco import Banco
from observatorio.operacao import reler as R


class TesteReler(unittest.TestCase):
    def test_rele_so_o_periodo_e_registra_a_comparacao(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        acervo = Acervo(pasta / "acervo")
        dentro, _ = acervo.guardar(b"%PDF-dentro")
        fora, _ = acervo.guardar(b"%PDF-fora")
        b = Banco(pasta / "observatorio.sqlite3")
        for sha, dia in ((dentro, "2026-04-11"), (fora, "2026-09-01")):
            b.con.execute("INSERT OR IGNORE INTO arquivo VALUES (?, 3, 'x', 'agora')", (sha,))
            b.con.execute("INSERT INTO publicacao (fonte, url, data_publicacao, tipo, ordem, estado, sha256, descoberta_em, atualizada_em) "
                          "VALUES ('auniao',?,?,'EDICAO',0,'BAIXADA',?,'a','a')", (dia, dia, sha))
        b.con.commit(); b.fechar()
        lidos = []

        def falso(caminho):
            lidos.append(Path(caminho).name)
            return {"paginas": [{"numero": 1, "metodo": "TEXTO", "colunas": 1, "texto": "texto " * 40, "palavras": 40,
                                 "qualidade": "OK", "confianca": None}], "numero_edicao": "1", "data_edicao": "2026-04-11"}
        with mock.patch("observatorio.leitura.leitor.ler_arquivo", falso):
            r = R.reler(pasta, date(2026, 4, 1), date(2026, 4, 30))
        self.assertEqual((r["edicoes"], r["erros"], len(lidos)), (1, 0, 1))
        self.assertEqual(r["comparacao"], {"PRIMEIRA": 1})


if __name__ == "__main__":
    unittest.main()


class TesteMesclar(unittest.TestCase):
    def test_pagina_que_piorou_mantem_a_antiga_e_a_que_melhorou_vale(self):
        def pg(n, texto, q="OK"):
            return {"numero": n, "metodo": "TEXTO", "colunas": 1, "texto": texto, "qualidade": q, "confianca": None, "palavras": 5}
        antigas = [pg(4, "velho quatro", "INCONSISTENTE"), pg(5, "velho cinco", "OK")]
        novas = [pg(4, "novo quatro", "OK"), pg(5, "novo cinco", "INCONSISTENTE")]
        merged, mantidas = R.mesclar_paginas(antigas, novas)
        self.assertEqual([m["texto"] for m in merged], ["novo quatro", "velho cinco"])
        self.assertEqual(mantidas, [5])
