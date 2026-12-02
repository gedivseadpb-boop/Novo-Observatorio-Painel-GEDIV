"""Publicação PRELIMINAR (D-16): agregados em conferência, sem dado individual. Dados FICTÍCIOS."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import preliminar as P
from tests.test_csv_diario import BLOCO

RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pacote", RAIZ / "scripts" / "preparar_pacote_oficial_pages.py")
PAC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(PAC)


class TestePreliminar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        banco = Banco(self.pasta / "observatorio.sqlite3")
        try:
            for i, data in enumerate(("2026-11-10", "2026-10-09")):
                sha = str(i) * 64
                banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
                banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                            "palavras": 60, "qualidade": "OK"}], f"189{i}", data, None)
            PROC.classificar_pendentes(banco)
        finally:
            banco.fechar()
        self.saida = self.pasta / "preliminar.json"
        self.r = P.exportar(self.pasta, date(2026, 11, 1), date(2026, 11, 25), self.saida)

    def test_so_o_periodo_e_sem_dado_individual(self):
        self.assertEqual(self.r["registros"], 2)                       # só a edição de novembro
        texto = self.saida.read_text(encoding="utf-8")
        for proibido in ("FICTICIA", "9000301", "SAD-PSE-2026"):
            self.assertNotIn(proibido, texto)
        pacote = json.loads(texto)
        self.assertEqual({r["process"] for r in pacote["rows"]}, {"P-0001", "P-0002"})
        self.assertTrue(all(r["server"] == "" and r["registration"] == "" for r in pacote["rows"]))

    def test_validacao_recusa_nome_e_periodo(self):
        pacote = json.loads(self.saida.read_text(encoding="utf-8"))
        ruim = json.loads(json.dumps(pacote)); ruim["rows"][0]["server"] = "ALGUEM"
        with self.assertRaises(P.Recusado):
            P.validar(ruim)
        ruim = json.loads(json.dumps(pacote)); ruim["rows"][0]["date"] = "2026-12-01"
        with self.assertRaises(P.Recusado):
            P.validar(ruim)
        ruim = json.loads(json.dumps(pacote)); ruim["rows"][0]["process"] = "SAD-PSE-2026/90301"
        with self.assertRaises(P.Recusado):
            P.validar(ruim)

    def test_so_os_2_eixos_vao_ao_ar(self):
        pacote = json.loads(self.saida.read_text(encoding="utf-8"))
        self.assertTrue(all(r["axis"] in P.EIXOS_NO_AR for r in pacote["rows"]))
        ruim = json.loads(json.dumps(pacote)); ruim["rows"][0]["axis"] = "outros"
        with self.assertRaises(P.Recusado):
            P.validar(ruim)

    def test_detalhe_leva_so_nivel_e_classe(self):
        det = {"nivel_anterior": "I", "nivel_atual": "NIVEL 4", "classe_posterior": "E", "classe_anterior_nao_lida": True,
               "observacoes": ["texto livre"], "lotacao": "SEC", "classe_anterior": "ALGUEM"}
        self.assertEqual(P.detalhe_seguro(det), {"nivel_anterior": "I", "nivel_atual": "NIVEL 4", "classe_posterior": "E",
                                                 "classe_anterior_nao_lida": True})
        pacote = json.loads(self.saida.read_text(encoding="utf-8"))
        pacote["rows"][0]["detalhe"] = {"nivel_atual": "II"}
        P.validar(pacote)                                                   # nível é permitido
        pacote["rows"][0]["detalhe"] = {"nivel_atual": "II", "observacoes": ["x"]}
        with self.assertRaises(P.Recusado):
            P.validar(pacote)                                               # qualquer outro campo é recusado

    def test_pacote_do_site_em_modo_preliminar(self):
        original = PAC.PRELIMINAR_JSON
        PAC.PRELIMINAR_JSON = self.saida
        try:
            site = self.pasta / "site"
            PAC.construir_pacote_oficial(site)
            r = PAC.validar_pacote_oficial(site)
        finally:
            PAC.PRELIMINAR_JSON = original
        self.assertEqual((r["estado"], r["registros"]), ("PRELIMINAR", 2))
        html = (site / "index.html").read_text(encoding="utf-8")
        self.assertIn("Dados PRELIMINARES · em conferência (01/11 a 25/11/2026)", html)
        estado = json.loads((site / "estado-publicacao.json").read_text(encoding="utf-8"))
        self.assertIs(estado["dados_individuais"], False)
        self.assertIs(estado["dados_conferidos"], False)
        self.assertIn("processosPlanilha:0", html)
        self.assertIn("semBaseCarregada:false", html)
        self.assertIn("body.estado-preliminar .right-pane,body.estado-preliminar #kpiProcUpload{display:none!important}", html)
        self.assertNotIn("Registros extraídos</span>", html)
        self.assertNotIn("Deferidos · extraídos", html)
        self.assertNotIn("Indeferidos · extraídos", html)

    def test_espelhamento_periodo_completo_e_total_processos_planilha(self):
        from observatorio.painel.exportacao import xlsx
        from observatorio.processos import planilha as PP
        rep = PP.Processos(self.pasta / PP.ARQUIVO_BANCO)
        arq_xlsx = xlsx({"Processos": [["Processo", "Servidor"], ["SAD-PSE-2099/90001", "PESSOA FICTICIA UM"],
                                       ["SAD-PSE-2099/90002", "PESSOA FICTICIA DOIS"]]})
        rep.importar(arq_xlsx, "dia.xlsx", "admin.ficticia")
        saida_full = self.pasta / "preliminar-completo.json"
        r = P.exportar(self.pasta, None, None, saida_full)
        self.assertEqual(r["registros"], 2)
        self.assertEqual(r["processos_planilha_total"], 2)
        texto = saida_full.read_text(encoding="utf-8")
        self.assertNotIn("PESSOA FICTICIA", texto)
        self.assertNotIn("SAD-PSE-2099", texto)


if __name__ == "__main__":
    unittest.main()
