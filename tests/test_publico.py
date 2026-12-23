"""Site COM DADOS (D-37): nome, processo e cargo; matrícula só com os 2 últimos dígitos; só decisões confirmadas.
Dados FICTÍCIOS (os nomes trocados no pacote do site, porque o site recusa a marca de carga fictícia)."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import publico as PUB
from observatorio.operacao.preliminar import Recusado
from observatorio.painel import indicadores
from tests.test_csv_diario import BLOCO

RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pacote_pub", RAIZ / "scripts" / "preparar_pacote_oficial_pages.py")
PAC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PAC)


class TestePublico(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        banco = Banco(self.pasta / "observatorio.sqlite3")
        try:
            sha = "e" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            self.linhas = indicadores.painel(banco, {"escopo": "pendente"}, indicadores.GERENCIA_PERFIL)["linhas"]
        finally:
            banco.fechar()
        self.ids = [l["id"] for l in self.linhas]

    def test_mascara(self):
        self.assertEqual(PUB.mascarar("123.456-7"), "*****67")
        self.assertEqual(PUB.mascarar("9000305"), "*****05")
        self.assertEqual(PUB.mascarar("12"), "")
        self.assertEqual(PUB.mascarar(None), "")

    def test_so_confirmadas_com_nome_e_matricula_parcial(self):
        pacote = PUB.montar(self.linhas, {self.ids[0]}, date(2026, 1, 1), date(2026, 12, 31))
        self.assertEqual(len(pacote["rows"]), 1)
        self.assertEqual(pacote["retidas_sem_consenso"], 1)
        r = pacote["rows"][0]
        self.assertTrue(r["server"])
        self.assertEqual(r["registration"], "*****05")
        self.assertTrue(r["process"].startswith("SAD-PSE-2026/"))
        self.assertEqual((r["lotacao"], r["evidence"]), ("", ""))
        texto = json.dumps(pacote, ensure_ascii=False)
        self.assertNotIn("9000305", texto)
        self.assertNotIn("9000313", texto)
        PUB.validar(pacote)

    def test_validacao_recusa(self):
        base = PUB.montar(self.linhas, set(self.ids), date(2026, 1, 1), date(2026, 12, 31))
        casos = (("registration", "123.456-7"), ("server", "ANA 9000305"), ("lotacao", "SECRETARIA"), ("extra", "x"),
                 ("cargo", "CPF 123.456.789-01"), ("date", "2025-12-31"))
        for campo, valor in casos:
            with self.subTest(campo=campo):
                ruim = json.loads(json.dumps(base))
                ruim["rows"][0][campo] = valor
                with self.assertRaises(Recusado):
                    PUB.validar(ruim)
        ruim = json.loads(json.dumps(base))
        ruim["rows"].append(dict(ruim["rows"][0]))
        with self.assertRaises(Recusado):
            PUB.validar(ruim)

    def test_matricula_colada_em_outro_campo_e_barrada(self):
        linhas = json.loads(json.dumps(self.linhas))
        linhas[0]["cargo"] = "TECNICO 9000305"
        with self.assertRaises(Recusado):
            PUB.montar(linhas, set(self.ids), date(2026, 1, 1), date(2026, 12, 31))

    def test_exportar_exige_conferencia_das_leituras(self):
        with self.assertRaises(Recusado):
            PUB.exportar(self.pasta, None, None, self.pasta / "publico.json")
        self.assertFalse((self.pasta / "publico.json").exists())

    def _pacote_publico(self) -> Path:
        pacote = PUB.montar(self.linhas, set(self.ids), date(2026, 1, 1), date(2026, 12, 31))
        for i, r in enumerate(pacote["rows"]):
            r["server"] = ("ANA TESTE DE SOUZA", "BRUNO TESTE LIMA")[i % 2]
        arq = self.pasta / "publico.json"
        arq.write_text(json.dumps(pacote, ensure_ascii=False), encoding="utf-8")
        return arq

    def test_pacote_do_site_em_modo_publico(self):
        orig = (PAC.PUBLICO_JSON, PAC.PRELIMINAR_JSON)
        PAC.PUBLICO_JSON = self._pacote_publico()
        try:
            site = self.pasta / "site"
            PAC.construir_pacote_oficial(site)
            r = PAC.validar_pacote_oficial(site)
            html = (site / "index.html").read_text(encoding="utf-8")
            estado = json.loads((site / "estado-publicacao.json").read_text(encoding="utf-8"))
        finally:
            PAC.PUBLICO_JSON, PAC.PRELIMINAR_JSON = orig
        self.assertEqual((r["estado"], r["registros"]), ("PUBLICO", 2))
        self.assertEqual(estado["estado"], "PUBLICO")
        self.assertIn("ANA TESTE DE SOUZA", html)
        self.assertIn("*****05", html)
        self.assertNotIn("9000305", html)
        self.assertIn("if(window.GEDIV_PUBLICO)return raw;", html)
        self.assertIn("window.GEDIV_OFICIAL_VAZIO=true", html)       # o workflow confere este marcador

        # uma matrícula completa injetada no pacote pronto reprova a validação
        ruim = html.replace("*****05", "900030-5", 1)
        (site / "index.html").write_text(ruim, encoding="utf-8")
        with self.assertRaises(AssertionError):
            PAC.validar_pacote_oficial(site)


if __name__ == "__main__":
    unittest.main()
