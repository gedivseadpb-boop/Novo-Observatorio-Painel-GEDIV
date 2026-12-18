"""Modo sem acervo, planilha do painel no Drive e checagem da rotina (02/12/2026). Dados FICTÍCIOS, sem rede."""
from __future__ import annotations

import csv
import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from observatorio.coleta import coletor, inventario
from observatorio.gerencias.gediv import processo as PROC
from observatorio.leitura.leitor import VERSAO
from observatorio.nucleo.acervo import Acervo
from observatorio.nucleo.banco import Banco
from observatorio.operacao import concordancia, diagnostico, painel_drive, rotina, sem_acervo
from observatorio.operacao.__main__ import main as cli
from tests.test_csv_diario import BLOCO


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dados = Path(tmp.name) / "dados"
        self.dados.mkdir()
        self.acervo = Acervo(self.dados / "acervo")
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            self.sha, _ = self.acervo.guardar(b"%PDF-1.4 edicao ficticia\n%%EOF")
            banco.con.execute("INSERT INTO arquivo VALUES (?, ?, ?, 'agora')",
                              (self.sha, self.acervo.caminho(self.sha).stat().st_size, self.acervo.caminho_relativo(self.sha)))
            banco.con.execute("INSERT INTO verificacao_arquivo VALUES (?, 3, 'ESTRUTURA_VERIFICADA', 'agora')", (self.sha,))
            banco.con.execute("INSERT INTO publicacao (fonte, url, data_publicacao, tipo, estado, sha256, descoberta_em, "
                              "atualizada_em) VALUES ('auniao', 'https://exemplo.invalid/doe-2026-11-10.pdf', '2026-11-10', "
                              "'EDICAO', 'BAIXADA', ?, 'agora', 'agora')", (self.sha,))
            banco.registrar_leitura(self.sha, "LIDA", VERSAO, [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                                "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            # leitura múltipla já conferiu tudo (os testes da votação estão em test_leitura_multipla)
            for (i,) in banco.con.execute("SELECT id FROM decisao").fetchall():
                banco.con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, "
                                  "conferido_em) VALUES (?, ?, 'CONFIRMADA', '[]', '{}', ?, 'agora')",
                                  (i, self.sha, concordancia.VERSAO))
            banco.con.commit()
        finally:
            banco.fechar()


class TesteSemAcervo(Base):
    def test_apaga_pdf_lido_e_classificado_sem_rebaixar_nem_perder_cobertura(self):
        caminho = self.acervo.caminho(self.sha)
        simulado = sem_acervo.descartar(self.dados, simular=True)
        self.assertEqual(simulado["apagados"], 1)
        self.assertTrue(caminho.is_file())                       # simulação não apaga

        r = sem_acervo.descartar(self.dados)
        self.assertEqual((r["apagados"], r["pdfs_que_continuam_no_pc"], r["total_descartados"]), (1, 0, 1))
        self.assertFalse(caminho.exists())

        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            rec = coletor.reconciliar(banco, self.acervo)
            self.assertEqual((rec["reobter"], rec["descartados_de_proposito"]), (0, 1))
            self.assertEqual(banco.con.execute("SELECT estado FROM publicacao").fetchone()[0], "BAIXADA")
            self.assertEqual(banco.arquivos_sem_leitura(VERSAO), [])
            self.assertEqual(banco.arquivos_sem_leitura("versao-futura"), [])   # não tenta reler PDF apagado
            linhas = inventario.cobertura(banco, date(2026, 11, 10), date(2026, 11, 10), ["auniao"], self.acervo)
            self.assertNotIn("ARQUIVO_AUSENTE_NO_ACERVO", json.dumps(linhas))
        finally:
            banco.fechar()
        self.assertEqual(sem_acervo.descartar(self.dados)["apagados"], 0)   # idempotente

    def test_mesmo_conteudo_baixado_de_novo_volta_ao_acervo(self):
        sem_acervo.descartar(self.dados)
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            sha, _ = self.acervo.guardar(b"%PDF-1.4 edicao ficticia\n%%EOF")
            pub = banco.con.execute("SELECT id FROM publicacao").fetchone()[0]
            banco.registrar_arquivo(pub, sha, 10, self.acervo.caminho_relativo(sha))
            self.assertEqual(banco.descartados(), set())
        finally:
            banco.fechar()

    def test_leitura_com_pendencia_nao_e_apagada(self):
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            banco.con.execute("UPDATE leitura SET paginas_com_pendencia = 1")
            banco.con.commit()
        finally:
            banco.fechar()
        self.assertEqual(sem_acervo.descartar(self.dados)["apagados"], 0)
        self.assertTrue(self.acervo.caminho(self.sha).is_file())


class TestePainelDrive(Base):
    def test_planilha_sem_dado_individual_e_sem_duplicar(self):
        drive = self.dados.parent / "Meu Drive" / "painel"
        for _ in range(2):                                        # duas execuções no mesmo dia
            r = painel_drive.exportar(self.dados, drive)
        self.assertEqual(r["situacao"], "GERADO")
        texto = (drive / painel_drive.ARQUIVO_CSV).read_text(encoding="utf-8-sig")
        linhas = list(csv.DictReader(io.StringIO(texto), delimiter=";"))
        self.assertEqual(len(linhas), r["decisoes"])
        self.assertGreater(len(linhas), 0)
        self.assertEqual(len({l["id"] for l in linhas}), len(linhas))
        for proibido in ("PESSOA FICTICIA", "9000305", "SAD-PSE-2026/90301"):
            self.assertNotIn(proibido, texto)
        self.assertTrue(all(l["process"].startswith("P-") for l in linhas))
        self.assertTrue(all(l["conferencia_automatica"] in ("ALTA", "BAIXA") for l in linhas))
        self.assertTrue((drive / painel_drive.ARQUIVO_JSON).is_file())
        self.assertEqual(list(drive.glob("*.tmp")), [])


class TesteDiagnostico(Base):
    def test_relatorio_so_com_contagens(self):
        (self.dados / "rotina").mkdir()
        (self.dados / "rotina" / "20261201-090400.json").write_text(json.dumps({
            "codigo_de_saida": 3, "janela": {"inicio": "2026-11-28", "fim": "2026-12-01"},
            "etapas": [{"etapa": "coleta", "codigo": 0}, {"etapa": "leitura_e_classificacao", "codigo": 3}]}), encoding="utf-8")
        rel = diagnostico.diagnosticar(self.dados, date(2026, 11, 9), date(2026, 11, 11))
        self.assertEqual(rel["execucoes"][0]["etapas_com_aviso"], [{"etapa": "leitura_e_classificacao", "codigo": 3}])
        dia = {d["data"]: d for d in rel["edicoes"]}["2026-11-10"]
        self.assertEqual((dia["baixadas"], dia["mesmo_arquivo_repetido"], dia["decisoes_em_duplicidade"]), (1, 0, 0))
        self.assertGreater(dia["decisoes_vigentes"], 0)
        self.assertIn("Dias úteis sem edição baixada: 2026-11-09, 2026-11-11", rel["leitura_do_aviso"])
        texto = json.dumps(rel, ensure_ascii=False)
        for proibido in ("PESSOA FICTICIA", "9000305", "SAD-PSE", str(self.dados)):
            self.assertNotIn(proibido, texto)

    def test_comandos_registrados(self):
        with self.assertRaises(SystemExit):
            cli(["exportar-painel", "--dados", str(self.dados)])      # sem --saida: erro de uso


class TesteMotivoDoAviso(unittest.TestCase):
    def test_motivos_do_relatorio_de_leitura_e_de_coleta(self):
        leitura = json.dumps({"resultado": {"codigo": 3, "motivos": ["2 arquivo(s) lido(s) com páginas pendentes"]}})
        self.assertEqual(rotina.motivos_do_aviso("aviso\n" + leitura), ["2 arquivo(s) lido(s) com páginas pendentes"])
        coleta = json.dumps({"reconciliacao": {"reobter": 2}, "fontes": {"auniao": {
            "robots": "PERMITE", "varreduras": [{"ano": 2026, "mes": 12, "erro": "HTTP 403"}], "recentes": {},
            "downloads": {"FALHA_DOWNLOAD": 1}}}})
        m = rotina.motivos_do_aviso(coleta)
        self.assertIn("2 arquivo(s) a obter de novo (ausente ou divergente no acervo)", m)
        self.assertIn("auniao: 1 varredura(s) com erro", m)
        self.assertIn("auniao: 1 download(s) falha_download", m)
        self.assertEqual(rotina.motivos_do_aviso("sem json"), [])


class TesteRotinaComNovasEtapas(unittest.TestCase):
    def test_etapas_ligadas_por_variavel_de_ambiente(self):
        from unittest import mock
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        dados = Path(tmp.name) / "dados"
        chamadas = []

        def falso(argumentos):
            chamadas.append(argumentos)
            (dados / "observatorio.sqlite3").touch()
            return 0
        amb = {"GEDIV_PAINEL_DRIVE_DIR": str(Path(tmp.name) / "drive"), "GEDIV_SEM_ACERVO": "1"}
        with mock.patch.object(rotina, "_cli", side_effect=falso), mock.patch.dict("os.environ", amb, clear=False):
            r = rotina.executar(dados, hoje=date(2026, 12, 2))
        etapas = [e["etapa"] for e in r["etapas"]]
        self.assertLess(etapas.index("planilha_do_painel"), etapas.index("descartar_pdfs"))
        self.assertLess(etapas.index("leitura_e_classificacao"), etapas.index("descartar_pdfs"))
        self.assertIn(["exportar-painel", "--dados", str(dados), "--saida", amb["GEDIV_PAINEL_DRIVE_DIR"]], chamadas)


class TesteConferenciaPlanilha(Base):
    def test_gabarito_da_equipe_mede_acerto_sem_expor_dados(self):
        from observatorio.operacao import conferencia_planilha as CP
        from observatorio.painel.exportacao import xlsx
        self.assertEqual(CP.chave_processo("SAD-PSE-2026/90301"), "2026/90301")
        self.assertEqual(CP.chave_processo("90301/2026"), "2026/90301")
        self.assertEqual(CP._data("10/11/2026"), "2026-11-10")
        self.assertEqual(CP._data("46336"), "2026-11-10")
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            r = banco.con.execute("SELECT d.processo, d.matricula, a.numero FROM decisao d JOIN ato a ON a.id = d.ato_id "
                                  "ORDER BY d.rowid").fetchall()
        finally:
            banco.fechar()
        (p1, m1, res), (p2, m2, _) = r[0], r[1]
        cab = ["Executor", "Mês_2026", "Nº Processo", "Matricula", "Data de Entrada", "Progressão", "Situação",
               "Categoria", "Nº da Resenha", "Data de Publicação", "OBSERVAÇÃO"]
        linhas = [cab,
                  ["A", "11", p1, m1, "", "Horizontal", "Deferido", "", str(res), "10/11/2026", ""],
                  ["A", "11", p2.replace("90302", "90392"), m2, "", "", "", "", str(res), "10/11/2026", ""],   # processo trocado
                  ["A", "11", "SAD-PSE-2026/99999", "1234561", "", "", "", "", "", "", ""]]                   # não publicado
        arq = self.dados.parent / "Progressoes.xlsx"
        arq.write_bytes(xlsx({"Base_BI": linhas}))
        rel = CP.conferir(self.dados, arq)
        c = rel["contagens"]
        self.assertEqual((c["linhas_na_planilha"], c["publicadas_segundo_a_planilha"], c["achadas_pelo_robo"],
                          c["achadas_com_processo_diferente"]), (3, 2, 1, 1))
        self.assertEqual(rel["acerto_por_campo"]["data"]["acerto_%"], 100.0)
        self.assertEqual(rel["trocas_de_algarismo"]["processo"], {"9→0": 1})
        texto = json.dumps(rel, ensure_ascii=False)
        for proibido in (p1, m1, "90392", "PESSOA"):
            self.assertNotIn(proibido, texto)
        self.assertTrue((self.dados / "treino" / "divergencias-planilha-PRIVADO.csv").is_file())


if __name__ == "__main__":
    unittest.main()
