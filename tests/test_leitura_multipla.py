"""Leitura múltipla com votação, reanálise automática e trava do painel (02/12/2026). Dados FICTÍCIOS, sem rede."""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import processo as PROC
from observatorio.leitura.leitor import VERSAO
from observatorio.nucleo.acervo import Acervo
from observatorio.nucleo.banco import Banco
from observatorio.operacao import concordancia as K
from observatorio.operacao import painel_drive, reanalise, sem_acervo, triagem
from tests.apoio import pdf_com_texto
from tests.test_csv_diario import BLOCO


class TesteAchar(unittest.TestCase):
    def test_codigo_com_pontuacao_ou_espacos_do_ocr(self):
        self.assertTrue(K.achar("matricula", "900.030-5", "SAD-PSE-2026/90301 9000305 PESSOA"))
        self.assertTrue(K.achar("matricula", "9000305", "matr. 900.030 - 5 PESSOA"))
        self.assertTrue(K.achar("processo", "SAD-PSE-2026/90301", "SEC SAD-PSE-2026 / 90301 x"))
        self.assertFalse(K.achar("matricula", "9000350", "SAD-PSE-2026/90301 9000305 PESSOA"))   # dígitos trocados
        self.assertFalse(K.achar("matricula", "900030", "9000305"))                               # pedaço de número

    def test_nome_colado_nao_passa_e_nome_quebrado_na_tabela_passa(self):
        pagina = "9000305 PESSOA FICTICIA DA\n12/2026 DEFERIDO\nSILVA TREZENTOS"
        self.assertTrue(K.achar("servidor", "PESSOA FICTÍCIA DA SILVA TREZENTOS", pagina))
        self.assertFalse(K.achar("servidor", "PESSOAFICTICIA DA SILVA", pagina))
        self.assertFalse(K.achar("servidor", "PESSOA FICTICIA DA SILVA ESCOLA", pagina))


class TesteVotar(unittest.TestCase):
    PAGINA = "SAD-PSE-2026/90301 9000305 PESSOA FICTICIA DA SILVA DEFERIDO"
    D = {"processo": "SAD-PSE-2026/90301", "matricula": "9000305", "servidor": "PESSOA FICTICIA DA SILVA"}

    def test_confirmada_so_com_todas_as_leituras_iguais(self):
        tres = {"pypdf": self.PAGINA, "pdfium": self.PAGINA, "ocr": self.PAGINA}
        self.assertEqual(K.votar(self.D, self.PAGINA, tres), ("CONFIRMADA", {}))

    def test_um_leitor_discordando_basta_para_divergir(self):
        ocr_errado = self.PAGINA.replace("9000305", "9000306")
        situacao, div = K.votar(self.D, self.PAGINA, {"pypdf": self.PAGINA, "ocr": ocr_errado})
        self.assertEqual((situacao, div), ("DIVERGENTE", {"matricula": ["ocr"]}))

    def test_sem_matricula_e_poucas_leituras(self):
        sem = dict(self.D, matricula="")
        self.assertEqual(K.votar(sem, self.PAGINA, {"pypdf": self.PAGINA, "pdfium": self.PAGINA})[0], "INCOMPLETA")
        self.assertEqual(K.votar(self.D, self.PAGINA, {"pypdf": self.PAGINA})[0], "POUCAS_LEITURAS")


class Base(unittest.TestCase):
    """Edição fictícia com camada de texto real: pypdf, pdfium e pdftotext leem a mesma página."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dados = Path(tmp.name) / "dados"
        self.dados.mkdir()
        ambiente = mock.patch.dict(os.environ, {"GEDIV_OCR_CONFERENCIA": "0"})
        ambiente.start()
        self.addCleanup(ambiente.stop)
        os.environ.pop("GEDIV_IA_COMANDO", None)
        os.environ.pop("GEDIV_PLANILHA_BI", None)
        self.acervo = Acervo(self.dados / "acervo")
        pdf = pdf_com_texto(["Pagina 3"] * 2 + BLOCO.splitlines())
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            self.sha, _ = self.acervo.guardar(pdf)
            banco.con.execute("INSERT INTO arquivo VALUES (?, ?, ?, 'agora')",
                              (self.sha, len(pdf), self.acervo.caminho_relativo(self.sha)))
            banco.con.execute("INSERT INTO verificacao_arquivo VALUES (?, 3, 'ESTRUTURA_VERIFICADA', 'agora')", (self.sha,))
            banco.con.execute("INSERT INTO publicacao (fonte, url, data_publicacao, tipo, estado, sha256, descoberta_em, "
                              "atualizada_em) VALUES ('auniao', 'https://exemplo.invalid/doe-2026-11-10.pdf', '2026-11-10', "
                              "'EDICAO', 'BAIXADA', ?, 'agora', 'agora')", (self.sha,))
            # o PDF fictício tem uma página só; a decisão aponta a página 1
            banco.registrar_leitura(self.sha, "LIDA", VERSAO, [{"numero": 1, "metodo": "TEXTO", "colunas": 1, "texto": BLOCO,
                                                                "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            banco.con.commit()
            self.ids = [r[0] for r in banco.con.execute("SELECT id FROM decisao WHERE vigente = 1 ORDER BY id")]
        finally:
            banco.fechar()

    def estragar_matricula(self, decisao_id: str, valor: str) -> None:
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            with banco.con:
                banco.con.execute("UPDATE decisao SET matricula = ? WHERE id = ?", (valor, decisao_id))
        finally:
            banco.fechar()

    def situacoes(self) -> dict[str, tuple]:
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            return {r[0]: (r[1], r[2]) for r in banco.con.execute("SELECT decisao_id, situacao, ia_situacao FROM consenso")}
        finally:
            banco.fechar()


class TesteConferencia(Base):
    def _simulacao(self, errada):
        """Ignorar o OCR psm6 só solta quem falhou APENAS nele; o erro de dígito continua fora."""
        banco = self.dados / "observatorio.sqlite3"
        base = K.confirmadas(banco)
        self.assertEqual(K.confirmadas_simuladas(banco), base)
        b = Banco(banco)
        try:
            with b.con:
                outra = self.ids[1]
                b.con.execute("UPDATE consenso SET situacao = 'DIVERGENTE', divergencias = ?, leitores = ? WHERE decisao_id = ?",
                              (json.dumps({"servidor": ["ocr_psm6"]}),
                               json.dumps(["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]), outra))
        finally:
            b.fechar()
        sim = K.confirmadas_simuladas(banco)
        self.assertIn(self.ids[1], sim)
        self.assertNotIn(self.ids[1], K.confirmadas(banco))
        self.assertNotIn(errada, sim)
        self.assertIn(self.ids[1], K.confirmadas_simuladas(banco, {"servidor": ("ocr_psm6",)}))
        self.assertNotIn(self.ids[1], K.confirmadas_simuladas(banco, {"processo": ("ocr_psm6",)}))
        from observatorio.operacao import precisao as P
        diag = P._diagnostico_resenha(banco, [self.ids[1]])
        self.assertEqual(len(diag), 1)
        self.assertTrue(diag[0]["processo_achado_na_pagina"])
        self.assertNotIn("PESSOA", json.dumps(diag, ensure_ascii=False))     # só números de resenha e página

    def test_tres_leitores_confirmam_e_erro_de_digito_fica_fora_do_painel(self):
        self.assertGreaterEqual(len(self.ids), 2)
        errada = self.ids[0]
        self.estragar_matricula(errada, "9000350")
        r = K.conferir(self.dados)
        self.assertEqual(r["conferidas_agora"], len(self.ids))
        self.assertGreaterEqual(len(r["leituras_por_leitor"]), 2)
        sit = self.situacoes()
        self.assertEqual(sit[errada][0], "DIVERGENTE")
        self.assertTrue(all(sit[i][0] == "CONFIRMADA" for i in self.ids[1:]), sit)
        self.assertEqual(r["divergentes_por_campo"]["matricula"], 1)        # onde discordam, sem dado pessoal
        self.assertTrue(all(k.startswith("matricula · ") for k in r["divergentes_por_leitor_que_nao_achou"]))
        self.assertEqual(K.conferir(self.dados)["conferidas_agora"], 0)          # idempotente

        drive = self.dados.parent / "Meu Drive" / "painel"
        p = painel_drive.exportar(self.dados, drive)
        linhas = list(csv.DictReader(io.StringIO((drive / painel_drive.ARQUIVO_CSV).read_text(encoding="utf-8-sig")),
                                     delimiter=";"))
        self.assertEqual({l["id"] for l in linhas}, set(self.ids[1:]))
        self.assertEqual(p["retidas_sem_consenso"], 1)
        pacote = json.loads((drive / painel_drive.ARQUIVO_JSON).read_text(encoding="utf-8"))
        self.assertNotIn(errada, {r["id"] for r in pacote["rows"]})
        texto = json.dumps(r, ensure_ascii=False) + json.dumps(self.situacoes(), ensure_ascii=False)
        for proibido in ("PESSOA FICTICIA", "9000305", "9000350"):
            self.assertNotIn(proibido, texto)
        self._simulacao(errada)

    def test_sem_conferencia_o_painel_nao_publica_nada(self):
        p = painel_drive.exportar(self.dados, self.dados.parent / "painel")
        self.assertEqual((p["decisoes"], p["retidas_sem_consenso"]), (0, len(self.ids)))


class TesteReanalise(Base):
    def ia_falsa(self, resposta: dict) -> str:
        script = self.dados.parent / "ia_falsa.py"
        script.write_text("import sys, json\nsys.stdin.read()\nprint('Resposta:', json.dumps(%r))\n" % (resposta,),
                          encoding="utf-8")
        return f'"{sys.executable}" "{script}"'

    def test_ia_que_le_outro_valor_vira_caso_dificil_com_trecho_marcado(self):
        errada = self.ids[0]
        self.estragar_matricula(errada, "9000350")
        K.conferir(self.dados)
        comando = self.ia_falsa({"processo": "SAD-PSE-2026/90301", "matricula": "9000305",
                                 "servidor": "PESSOA FICTICIA DA SILVA TREZENTOS", "resultado": "DEFERIDO"})
        r = reanalise.reanalisar(self.dados, comando=comando, votos=2)
        self.assertEqual(r["resultado"], {"CASO_DIFICIL": 1})
        self.assertEqual(self.situacoes()[errada], ("DIVERGENTE", "CASO_DIFICIL"))
        casos = (self.dados / reanalise.PASTA_CASOS / reanalise.ARQUIVO_CASOS).read_text(encoding="utf-8-sig")
        self.assertIn("matrícula", casos)
        self.assertIn("https://exemplo.invalid/doe-2026-11-10.pdf", casos)
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            self.assertEqual(sem_acervo.candidatos(banco), [])  # PDF fica no PC
        finally:
            banco.fechar()  # no Windows, banco aberto impede apagar a pasta temporária

    def test_sem_ia_aguarda_e_nao_apaga_o_pdf(self):
        self.estragar_matricula(self.ids[0], "9000350")
        K.conferir(self.dados)
        r = reanalise.reanalisar(self.dados)
        self.assertEqual(r["resultado"], {"AGUARDA_IA": 1})
        self.assertFalse(r["ia_configurada"])
        self.assertEqual(sem_acervo.descartar(self.dados, simular=True)["apagados"], 0)

    def test_alerta_de_lotacao_no_nome_so_passa_se_a_ia_ler_igual(self):
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            with banco.con:
                banco.con.execute("UPDATE decisao SET servidor = 'SEC EST SAUDE PESSOA' WHERE id = ?", (self.ids[0],))
        finally:
            banco.fechar()
        K.conferir(self.dados)
        self.assertEqual(self.situacoes()[self.ids[0]][0], "ALERTA")
        comando = self.ia_falsa({"processo": "SAD-PSE-2026/90301", "matricula": "9000305",
                                 "servidor": "PESSOA FICTICIA DA SILVA TREZENTOS", "resultado": "DEFERIDO"})
        reanalise.reanalisar(self.dados, comando=comando)
        self.assertEqual(self.situacoes()[self.ids[0]][1], "CASO_DIFICIL")


class TesteTriagem(Base):
    def test_conta_por_tipo_de_ato_com_exemplos_publicos_e_sem_dado_pessoal(self):
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            with banco.con:
                banco.con.execute("UPDATE decisao SET matricula = NULL WHERE id = ?", (self.ids[0],))
                banco.con.execute("UPDATE decisao SET servidor = 'ESCOLA ESTADUAL PESSOA' WHERE id = ?", (self.ids[1],))
        finally:
            banco.fechar()
        K.conferir(self.dados)
        r = triagem.triar(self.dados)
        self.assertEqual(r["decisoes"], len(self.ids))
        self.assertEqual(r["motivos_na_base"]["matrícula ausente"], 1)
        self.assertEqual(r["motivos_na_base"]["nome contém lotação (possível coluna a mais)"], 1)
        self.assertIn("leitura múltipla: INCOMPLETA", r["motivos_na_base"])
        exemplo = r["por_tipo_de_ato"][0]["motivos"][0]["exemplos"][0]
        self.assertIn("resenha 301", exemplo)
        texto = json.dumps(r, ensure_ascii=False)
        for proibido in ("PESSOA", "9000305", "9000313", "SAD-PSE"):
            self.assertNotIn(proibido, texto)


if __name__ == "__main__":
    unittest.main()
