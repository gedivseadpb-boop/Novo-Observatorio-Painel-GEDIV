"""Conferência do painel contra o gabarito COMPLETO (todas as linhas conferidas, não só a amostra). Dados FICTÍCIOS."""
from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import concordancia as K
from observatorio.operacao import gabarito_completo as GC
from observatorio.painel.exportacao import xlsx
from tests.test_csv_diario import BLOCO

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("manha_gediv_gc", RAIZ / "scripts" / "manha_gediv.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)

CAB = ["ID_Decisao", "Resenha", "Processo", "Servidor", "Concorda (SIM/NAO)", "Correcao_se_NAO"]


def _planilha(caminho: Path, linhas, mtime=1000):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(xlsx({"corrigida": [CAB] + linhas}))
    os.utime(caminho, (mtime, mtime))


def _base(pasta: Path):
    banco = Banco(pasta / "observatorio.sqlite3")
    try:
        sha = "b" * 64
        banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
        banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                    "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
        PROC.classificar_pendentes(banco)
        return banco.con.execute("SELECT id, processo, servidor FROM decisao ORDER BY rowid").fetchall()
    finally:
        banco.fechar()


class TesteGabaritoCompleto(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.dados = self.raiz / "dados"; self.dados.mkdir()
        self.baixados = self.raiz / "Downloads"; self.baixados.mkdir()
        self.d = _base(self.dados)
        todas = {r[0] for r in self.d}
        # o painel: tudo o que o consenso confirmou, menos as linhas com "Não" em qualquer conferência
        p = mock.patch.object(K, "confirmadas", lambda banco: todas - K.rejeitadas_na_conferencia(Path(banco).parent))
        p.start(); self.addCleanup(p.stop)

    def test_sem_nenhuma_conferencia_trava_e_diz_qual_arquivo_falta(self):
        r = GC.verificar(self.dados, [self.baixados])
        self.assertEqual(r["situacao"], "SEM_GABARITO")
        self.assertIn("gabarito-conferencias.xlsx", " ".join(GC.texto(r)))

    def test_nao_numa_planilha_baixada_tira_a_linha_do_painel_e_da_erro_0(self):
        (a, pa, sa), (b, pb, _sb) = self.d[0], self.d[1]
        _planilha(self.dados / "revisao" / "conferencia-1.xlsx", [[a, "Resenha 301/2026", pa, sa, "SIM", ""]])
        _planilha(self.baixados / "amostra-conferencia-2026-12-01.xlsx",
                  [[b, "Resenha 301/2026", pb, "NOME ERRADO", "NAO", "Servidor=OUTRO NOME"]])
        _planilha(self.baixados / "planilha-qualquer.xlsx", [[a, "Resenha 301/2026", pa, sa, "NAO", ""]])  # nome não é de conferência
        r = GC.verificar(self.dados, [self.baixados])
        self.assertEqual(r["situacao"], "OK", r)
        fixas = len(K.CONFERIDAS_PELA_RESPONSAVEL)            # linhas 2 a 17 da planilha de dúvidas (03/12)
        self.assertEqual((r["linhas_conferidas"], r["sim"], r["nao"]), (2 + fixas, 1 + fixas, 1))
        self.assertEqual(r["erradas_que_iriam_ao_painel"], 0)
        self.assertEqual(r["conferidas_sim_que_estao_no_painel"], 1)
        self.assertEqual(r["conferidas_nao_que_estao_no_painel"], 0)
        self.assertIn(b, K.rejeitadas_na_conferencia(self.dados))
        self.assertTrue((self.dados / "treino" / GC.ARQUIVO).is_file())
        self.assertIn("ERRO 0", " ".join(GC.texto(r)))

    def test_sim_que_nao_bate_mais_com_a_base_trava(self):
        a, pa, _sa = self.d[0]
        _planilha(self.dados / "revisao" / "conferencia-1.xlsx", [[a, "Resenha 301/2026", pa, "NOME QUE VOCE CONFERIU", "SIM", ""]])
        r = GC.verificar(self.dados, [])
        self.assertEqual(r["situacao"], "ERRO_IRIA_AO_PAINEL")
        self.assertEqual(r["erradas_que_iriam_ao_painel"], 1)
        self.assertIn("travada", " ".join(GC.texto(r)))

    def test_um_nao_em_qualquer_arquivo_vale_mesmo_com_sim_mais_novo(self):
        a, pa, sa = self.d[0]
        _planilha(self.baixados / "revisao-antiga.xlsx", [[a, "Resenha 301/2026", pa, sa, "NAO", ""]], mtime=1000)
        _planilha(self.dados / "revisao" / "conferencia-nova.xlsx", [[a, "Resenha 301/2026", pa, sa, "SIM", ""]], mtime=5000)
        c = GC.consolidar(self.dados, [self.baixados])
        self.assertEqual([l["Resposta"] for l in c["linhas"] if l["ID_Decisao"] == a], ["NAO"])
        self.assertEqual(c["conflitos"], 1)

    def test_publicar_recusa_sem_erro_0_e_nao_envia_nada(self):
        with mock.patch.object(CF, "enviar") as enviar, mock.patch.object(CF, "implantar") as implantar:
            r = M.publicar(self.dados, entrada=lambda _: "PUBLICAR", mostrar=lambda *_: None, gabarito_extras=[])
        self.assertEqual(r["situacao"], "TRAVADO_PELO_GABARITO")
        enviar.assert_not_called(); implantar.assert_not_called()


if __name__ == "__main__":
    unittest.main()


class TesteSimDaResponsavelEntraNoPainel(unittest.TestCase):
    """03/12/2026: a conferência dela prevalece. "Sim" entra no painel mesmo sem consenso; um "Não" em qualquer arquivo
    tira; a planilha duvidas-para-conferir é lida na 1ª aba, onde ela preenche."""

    def setUp(self):
        import sqlite3
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dados = Path(tmp.name)
        self.d = _base(self.dados)
        with sqlite3.connect(self.dados / "observatorio.sqlite3") as con:
            for i, _p, _s in self.d:
                con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em) "
                            "VALUES (?, 'y', 'DIVERGENTE', '[]', '{}', ?, '2026-12-03')", (i, K.VERSAO))

    def test_sim_na_aba_de_duvidas_confirma_e_nao_tira(self):
        (a, pa, sa), (b, pb, sb) = self.d[0], self.d[1]
        cab = ["ID_Decisao", "Resenha", "Processo", "Servidor", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
        arq = self.dados / "revisao" / "duvidas-para-conferir.xlsx"; arq.parent.mkdir()
        arq.write_bytes(xlsx({"duvidas-para-conferir": [cab, [a, "Resenha 301/2026", pa, sa, "SIM", ""],
                                                        [b, "Resenha 301/2026", pb, sb, "SIM", ""]],
                              "corrigida": [cab, [b, "Resenha 301/2026", pb, sb, "NAO", "Cargo=OUTRO"]]}))
        conf = K.confirmadas(self.dados / "observatorio.sqlite3")
        self.assertIn(a, conf)
        self.assertNotIn(b, conf)                       # basta um "Não"

    def test_linhas_2_a_17_fixas_e_so_as_vigentes(self):
        self.assertEqual(len(K.CONFERIDAS_PELA_RESPONSAVEL), 16)
        self.assertIn("2b2f2734925202df2113", K.aprovadas_na_conferencia(self.dados))
        conf = K.confirmadas(self.dados / "observatorio.sqlite3")
        self.assertFalse(conf & K.CONFERIDAS_PELA_RESPONSAVEL)   # não existem nesta base fictícia: nada entra

    def test_so_a_lista_fixa_nao_e_gabarito(self):
        self.assertEqual(GC.verificar(self.dados, [])["situacao"], "SEM_GABARITO")


class TesteRepublicacaoEntreConsultas(unittest.TestCase):
    def test_original_numa_consulta_e_republicacao_na_outra_contam_uma_vez(self):
        from observatorio.operacao import publico as PUB
        original = {"id": "o", "tipo": "RESENHA", "resenha": "165/2026", "sufixo": "-DEREH", "processo": "SAD-PSE-2026/04753"}
        republicada = {**original, "id": "r", "republicada": True}
        outra = {**original, "id": "x", "processo": "SAD-PSE-2026/00001"}
        self.assertEqual([l["id"] for l in PUB.uma_vez([original, outra, republicada])], ["x", "r"])


class TesteLinhaQueNaoBateFicaForaDoPainel(unittest.TestCase):
    """03/12/2026: uma linha conferida que não bate mais com a base sai do painel; o painel não fica travado por ela."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dados = Path(tmp.name) / "dados"; self.dados.mkdir()
        self.d = _base(self.dados)

    def _gravar_gabarito(self, linhas):
        _planilha(self.dados / "revisao" / "conferencia-1.xlsx", linhas)
        GC.consolidar(self.dados, [])

    def test_sim_com_valor_diferente_da_base_e_divergente(self):
        (a, pa, _sa), (b, pb, sb) = self.d[0], self.d[1]
        self._gravar_gabarito([[a, "Resenha 301/2026", pa, "NOME QUE VOCE CONFERIU", "SIM", ""],
                               [b, "Resenha 301/2026", pb, sb, "SIM", ""]])
        self.assertEqual(GC.divergentes(self.dados), {a})

    def test_sem_gabarito_gravado_nada_e_divergente(self):
        self.assertEqual(GC.divergentes(self.dados), set())

    def test_confirmadas_tira_a_divergente_e_o_painel_passa(self):
        a, pa, _sa = self.d[0]
        todas = {r[0] for r in self.d}
        self._gravar_gabarito([[a, "Resenha 301/2026", pa, "NOME QUE VOCE CONFERIU", "SIM", ""]])
        banco = Banco(self.dados / "observatorio.sqlite3")
        try:
            K.garantir_coluna_resenhas(banco.con)
            for i in todas:
                banco.con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, "
                                  "conferido_em) VALUES (?, ?, 'CONFIRMADA', '[]', '{}', ?, 'agora')", (i, "b" * 64, K.VERSAO))
            banco.con.commit()
        finally:
            banco.fechar()
        with mock.patch.object(K, "_barradas_pela_resenha", lambda con, ids: set()):
            painel = K.confirmadas(self.dados / "observatorio.sqlite3")
            self.assertNotIn(a, painel)
            self.assertEqual(painel, todas - {a})
            r = GC.verificar(self.dados, [])
        self.assertEqual(r["erradas_que_iriam_ao_painel"], 0, r)
        self.assertEqual(r["situacao"], "OK", r)

    def test_relatorio_privado_mostra_a_que_ia_ao_painel(self):
        (a, pa, sa), (b, pb, sb) = self.d[0], self.d[1]
        self._gravar_gabarito([[a, "Resenha 301/2026", pa, "NOME QUE VOCE CONFERIU", "SIM", ""],
                               [b, "Resenha 301/2026", pb, sb, "SIM", ""]])
        with mock.patch.object(K, "confirmadas", lambda banco, aplicar_gabarito=True: {a, b} if not aplicar_gabarito else {b}):
            linhas = GC.fora_do_painel(self.dados)
        self.assertEqual(linhas[0], GC.CABECALHO_FORA)
        self.assertEqual(len(linhas), 2)
        l = dict(zip(GC.CABECALHO_FORA, linhas[1]))
        self.assertEqual((l["Campo"], l["Na sua conferência"], l["Ia ao painel sem esta regra?"], l["ID_Decisao"]),
                         ("Servidor", "NOME QUE VOCE CONFERIU", "SIM", a))
        self.assertEqual(l["Por que ficou fora"], "a base mudou depois que você conferiu")

    def test_relatorio_sem_gabarito_so_cabecalho(self):
        self.assertEqual(GC.fora_do_painel(self.dados), [GC.CABECALHO_FORA])
