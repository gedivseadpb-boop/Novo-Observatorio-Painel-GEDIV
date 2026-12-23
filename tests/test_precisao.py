"""Medição de precisão contra a conferência humana. Dados FICTÍCIOS."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import precisao as P
from observatorio.painel.exportacao import xlsx
from tests.test_csv_diario import BLOCO


class TestePrecisao(unittest.TestCase):
    def test_corrigidos_formato_campo_valor(self):
        self.assertEqual(P.corrigidos("Servidor=ANA DA SILVA; Cargo=TECNICO ADMINISTRATIVO; Nivel/Classe=A → E"),
                         {"Servidor": "ANA DA SILVA", "Cargo": "TECNICO ADMINISTRATIVO", "Nivel/Classe": "A → E"})
        self.assertEqual(P.corrigidos("Matrícula=123"), {"Matricula": "123"})

    def test_mede_acerto_antes_e_agora(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            sha = "b" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            d = banco.con.execute("SELECT id, processo, servidor FROM decisao ORDER BY rowid").fetchall()
        finally:
            banco.fechar()
        cab = ["ID_Decisao", "Resenha", "Data_Publicacao", "Processo", "Servidor", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
        linhas = [cab,
                  [d[0][0], "Resenha 301/2026", "2026-11-10", d[0][1], d[0][2], "SIM", ""],
                  [d[1][0], "Resenha 301/2026", "2026-11-10", d[1][1], "NOME ERRADO", "NAO", f"Servidor={d[1][2]}"]]
        arq = pasta / "p.xlsx"
        arq.write_bytes(xlsx({"duvidas": [["x"]], "corrigida": linhas}))
        r = P.medir(arq, pasta)
        self.assertEqual(r["situacao"], "MEDIDO")
        self.assertEqual(r["respostas"], {"SIM": 1, "NAO": 1})
        s = r["precisao_por_campo"]["Servidor"]
        self.assertEqual((s["campos_conferidos"], s["acerto_antes_%"], s["acerto_agora_%"]), (2, 50.0, 100.0))
        self.assertEqual(r["divergencias_ainda_abertas"], 0)


if __name__ == "__main__":
    unittest.main()


class TesteLinhaFalsa(unittest.TestCase):
    def test_nao_e_servidor_sem_correspondencia_conta_como_resolvido(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        Banco(pasta / "observatorio.sqlite3").fechar()
        cab = ["ID_Decisao", "Resenha", "Processo", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
        arq = pasta / "p.xlsx"
        arq.write_bytes(xlsx({"corrigida": [cab, ["zz", "Resenha 1/2026", "SAD-PSE-2026/1", "NAO", "FULANO — não é servidor"]]}))
        r = P.medir(arq, pasta)
        self.assertEqual(r["linhas_falsas_nao_e_servidor"], {"conferidas": 1, "ainda_na_base": 0})


class TesteEquivalencia(unittest.TestCase):
    def test_leitura_mais_completa_da_classe_nao_e_erro(self):
        self.assertTrue(P._equivale("A → D", "D", "Nivel/Classe"))
        self.assertTrue(P._equivale("II → IV", "IV", "Nivel/Classe"))
        self.assertFalse(P._equivale("A → E", "D", "Nivel/Classe"))
        self.assertFalse(P._equivale("A → D", "A → E", "Nivel/Classe"))
        self.assertFalse(P._equivale("A → D", "D", "Cargo"))


class TesteAmostraCerto(unittest.TestCase):
    """Amostra de conferência D-39 ("-CERTO"): aba "Amostra", colunas Resenha_Ano, "Confere? (Sim/Não)",
    "Campo errado" e "Observação". Antes da correção, medir-precisao devolvia COLUNA_AUSENTE para ela."""

    def _base(self, pasta):
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            sha = "c" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
            PROC.classificar_pendentes(banco)
            return banco.con.execute("SELECT id, processo, servidor FROM decisao ORDER BY rowid").fetchall()
        finally:
            banco.fechar()

    def test_le_a_amostra_certo(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        d = self._base(pasta)
        cab = ["ID_Decisao", "Resenha_Ano", "Data_Publicacao", "Servidor", "Processo", "Confere? (Sim/Não)",
               "Campo errado", "Observação"]
        linhas = [cab,
                  [d[0][0], "301/2026", "2026-11-10", d[0][2], d[0][1], "Sim", "", ""],
                  [d[1][0], "301/2026", "2026-11-10", "NOME ERRADO", d[1][1], "Não", "Servidor", f"Servidor={d[1][2]}"]]
        arq = pasta / "amostra-conferencia-2026-12-01-CERTO.xlsx"
        arq.write_bytes(xlsx({"Amostra": linhas, "Resultado": [["x"]]}))
        r = P.medir(arq, pasta)
        self.assertEqual(r["situacao"], "MEDIDO")
        self.assertEqual(r["respostas"], {"SIM": 1, "NAO": 1})
        s = r["precisao_por_campo"]["Servidor"]
        self.assertEqual((s["campos_conferidos"], s["acerto_antes_%"], s["acerto_agora_%"]), (2, 50.0, 100.0))
        self.assertEqual(r["nao_sem_valor_correto_por_campo"], {})

    def test_nao_sem_valor_correto_nao_some(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        d = self._base(pasta)
        cab = ["ID_Decisao", "Resenha_Ano", "Processo", "Confere? (Sim/Não)", "Campo errado", "Observação"]
        arq = pasta / "a.xlsx"
        arq.write_bytes(xlsx({"Amostra": [cab, [d[0][0], "301/2026", d[0][1], "Não", "Processo", ""]]}))
        r = P.medir(arq, pasta)
        self.assertEqual(r["respostas"], {"NAO": 1})
        self.assertEqual(r["nao_sem_valor_correto_por_campo"], {"Processo": 1})
        self.assertEqual(sum(v["linhas_conferidas"] for v in r["linhas_100pct_corretas_por_confianca"].values()), 1)
        self.assertEqual(sum(v["100%_corretas_%"] or 0 for v in r["linhas_100pct_corretas_por_confianca"].values()), 0)


class TesteTravaDoPainel(TesteAmostraCerto):
    """Erro 0: a medida diz quantas linhas erradas da amostra passariam pela trava (consenso das leituras)."""

    def _medir(self, confirmadas):
        from observatorio.operacao import concordancia
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        d = self._base(pasta)
        cab = ["ID_Decisao", "Resenha_Ano", "Servidor", "Processo", "Confere? (Sim/Não)", "Campo errado", "Observação"]
        arq = pasta / "a.xlsx"
        arq.write_bytes(xlsx({"Amostra": [cab, [d[0][0], "301/2026", "NOME ERRADO", d[0][1], "Não", "Servidor",
                                                f"Servidor={d[0][2]}x"]]}))
        original = concordancia.confirmadas
        concordancia.confirmadas = lambda _b: (confirmadas(d) if callable(confirmadas) else confirmadas)
        try:
            return P.medir(arq, pasta)["trava_do_painel"]
        finally:
            concordancia.confirmadas = original

    def test_sem_conferencia_das_leituras(self):
        self.assertEqual(self._medir(None), {"situacao": "CONFERENCIA_DAS_LEITURAS_AINDA_NAO_RODOU"})

    def test_linha_errada_confirmada_iria_ao_painel(self):
        r = self._medir(lambda d: {d[0][0]})
        sim = r.pop("simulacao_sem_ocr_psm6")
        nome = r.pop("simulacao_psm6_so_nao_vota_no_nome")
        self.assertEqual(r.pop("diagnostico_resenha"), [])
        r.pop("confirmadas_na_base_que_vao_ao_painel")
        self.assertEqual(r, {"linhas_com_erro": 1, "iriam_ao_painel": 1, "barradas_pela_trava": 0,
                             "iriam_ao_painel_onde": {"301/2026 · Servidor": 1}})
        self.assertEqual(sim["iriam_ao_painel"], 1)             # a simulação nunca solta menos que a regra atual
        self.assertEqual(nome["iriam_ao_painel"], 1)

    def test_linha_errada_sem_consenso_e_barrada(self):
        r = self._medir(set())
        sim = r.pop("simulacao_sem_ocr_psm6")
        nome = r.pop("simulacao_psm6_so_nao_vota_no_nome")
        self.assertEqual(r.pop("diagnostico_resenha"), [])
        r.pop("confirmadas_na_base_que_vao_ao_painel")
        self.assertEqual(r, {"linhas_com_erro": 1, "iriam_ao_painel": 0, "barradas_pela_trava": 1,
                             "iriam_ao_painel_onde": {}})
        self.assertEqual(sim["confirmadas_na_base_simulado"], 0)
