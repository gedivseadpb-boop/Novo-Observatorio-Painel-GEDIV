"""03/12/2026 (responsável): "publique o site com 0. Na medida que ler e reler e der o ok pra tudo, o número atualiza
na planilha e no painel". A tela completa precisa montar vazia (estado honesto) quando a conferência das leituras já
rodou e ainda não confirmou nada; e continua recusando quando a conferência nunca rodou."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.nucleo.banco import Banco
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import painel_drive
from observatorio.operacao import publico as PUB
from observatorio.operacao.preliminar import Recusado

RAIZ = Path(__file__).resolve().parent.parent
PRELIMINAR = RAIZ / "publicacao" / "preliminar.json"


def _pasta_com_banco(com_consenso: bool) -> tuple[tempfile.TemporaryDirectory, Path]:
    t = tempfile.TemporaryDirectory()
    pasta = Path(t.name)
    Banco(pasta / "observatorio.sqlite3").fechar()
    if com_consenso:
        with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
            con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em) "
                        "VALUES ('x', 'y', 'DIVERGENTE', '[]', '{}', '1.0', '2026-12-03')")
    return t, pasta


class TestPainelCompletoZero(unittest.TestCase):
    def test_conferencia_nunca_rodou_continua_recusada(self):
        t, pasta = _pasta_com_banco(com_consenso=False)
        self.addCleanup(t.cleanup)
        with self.assertRaises(Recusado):
            PUB.exportar(pasta, None, None, pasta / "publico.json")

    def test_conferencia_rodou_sem_confirmadas_gera_pacote_vazio(self):
        t, pasta = _pasta_com_banco(com_consenso=True)
        self.addCleanup(t.cleanup)
        r = PUB.exportar(pasta, None, None, pasta / "publico.json")
        self.assertEqual(r["registros"], 0)
        pacote = json.loads((pasta / "publico.json").read_text(encoding="utf-8"))
        self.assertEqual(pacote["estado"], PUB.ESTADO)
        self.assertEqual(pacote["rows"], [])

    @unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
    def test_tela_completa_monta_com_zero_decisoes(self):
        p = json.loads(PRELIMINAR.read_text(encoding="utf-8"))
        p.pop("processos_planilha_total", None)
        p.update(estado=PUB.ESTADO, versao=PUB.VERSAO, retidas_sem_consenso=10, rows=[], events=[])
        html, estado = CF.montar_painel(p)
        self.assertEqual(html.count("</body>"), 1)
        self.assertIn("__GEDIV_USUARIO_NOME__", html)          # nome de quem entrou continua vindo do login
        self.assertIn('"rows":[]', html.replace(" ", ""))


class TestSituacaoLeituras(unittest.TestCase):
    def test_planilha_de_situacao_sem_dado_individual(self):
        t, pasta = _pasta_com_banco(com_consenso=True)
        self.addCleanup(t.cleanup)
        linhas = painel_drive.situacao_leituras(pasta)
        self.assertEqual(linhas[0], list(painel_drive.COLUNAS_SITUACAO))
        self.assertTrue(all(l[-1] == "NAO" and l[-2] != "CONFIRMADA" for l in linhas[1:]))
        texto = json.dumps(linhas, ensure_ascii=False)
        for padrao, _ in __import__("observatorio.operacao.preliminar", fromlist=["PROIBIDOS"]).PROIBIDOS:
            self.assertIsNone(padrao.search(texto))


if __name__ == "__main__":
    unittest.main()
