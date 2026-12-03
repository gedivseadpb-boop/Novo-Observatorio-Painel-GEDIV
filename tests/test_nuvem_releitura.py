"""Releitura na nuvem das edições que ficaram sem PDF na passagem (dados FICTÍCIOS, sem rede)."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import releitura  # noqa: E402
from observatorio.coleta import coletor  # noqa: E402
from observatorio.gerencias.gediv import processo as PROC  # noqa: E402
from observatorio.nucleo import banco as B  # noqa: E402
from observatorio.nucleo.acervo import Acervo  # noqa: E402
from observatorio.operacao import concordancia as K  # noqa: E402
from tests.test_csv_diario import BLOCO  # noqa: E402

FILA = "RECONCILIACAO: ARQUIVO_AUSENTE_NO_ACERVO"


def _pub(con, pid, estado, sha, erro, quando="x"):
    con.execute("INSERT INTO publicacao (id, fonte, url, data_publicacao, tipo, ordem, estado, sha256, tentativas, "
                "ultimo_erro, descoberta_em, atualizada_em) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, "auniao", f"u{pid}", "2026-11-01", "DOE", pid, estado, sha, 0, erro, "x", quando))


class TestBaixarLote(unittest.TestCase):
    def test_baixa_so_a_fila_da_passagem_no_limite_e_refaz_conferencia_sem_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            b = B.Banco(pasta / "observatorio.sqlite3")
            K.garantir_coluna_resenhas(b.con)
            with b.con:
                for sha in "abcd":
                    b.con.execute("INSERT INTO arquivo (sha256, tamanho, caminho, guardado_em) VALUES (?,1,?,'x')", (sha, sha))
                _pub(b.con, 1, B.FALHA_DOWNLOAD, "a", FILA, "2026-12-03T10")
                _pub(b.con, 2, B.FALHA_DOWNLOAD, "b", FILA, "2026-12-03T09")
                _pub(b.con, 3, B.FALHA_DOWNLOAD, "c", "HTTP 500")
                _pub(b.con, 4, B.FALHA_DOWNLOAD, "d", FILA, "2026-12-03T11")
                b.con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, "
                              "conferido_em) VALUES ('x1','b','SEM_PDF','[]','{}',?, 'x'), ('x2','b','DIVERGENTE','[]','{}',?, 'x')",
                              (K.VERSAO, K.VERSAO))
            b.fechar()
            chamadas = []

            def falso(fonte, banco, acervo, politica, linha, transporte=None, guarda=None):
                chamadas.append(linha["id"])
                return coletor.Desfecho("IGUAL", linha["sha256"])
            with mock.patch.object(coletor, "baixar_publicacao", falso):
                r = releitura.baixar_lote(pasta, limite=2, fonte=mock.Mock(sigla="auniao", servidores=()), politica=coletor.rede.Politica(
                    servidores=frozenset()))
            self.assertEqual(chamadas, [2, 1])                    # quem espera há mais tempo primeiro; a de erro 500 não
            self.assertEqual((r["na_fila"], r["tentadas"], r["baixadas"]), (3, 2, 2))
            b = B.Banco(pasta / "observatorio.sqlite3")
            restantes = [x[0] for x in b.con.execute("SELECT decisao_id FROM consenso ORDER BY 1")]
            b.fechar()
            self.assertEqual(restantes, ["x2"])

    def test_lote_zero_nao_baixa(self):
        with tempfile.TemporaryDirectory() as tmp:
            B.Banco(Path(tmp) / "observatorio.sqlite3").fechar()
            self.assertEqual(releitura.baixar_lote(Path(tmp), limite=0)["tentadas"], 0)


class TestEncerrarLidas(unittest.TestCase):
    def _edicao(self, pasta):
        b = B.Banco(pasta / "observatorio.sqlite3")
        sha = "e" * 64
        b.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
        b.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
        PROC.classificar_pendentes(b)
        K.garantir_coluna_resenhas(b.con)
        ids = [r[0] for r in b.con.execute("SELECT id FROM decisao WHERE vigente = 1")]
        b.con.commit()
        b.fechar()
        caminho = Acervo(pasta / "acervo").caminho(sha)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(b"%PDF")
        return sha, ids

    def _consenso(self, pasta, ids, situacao):
        b = B.Banco(pasta / "observatorio.sqlite3")
        with b.con:
            for i in ids:
                b.con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, "
                              "conferido_em) VALUES (?, ?, ?, '[]', '{}', ?, 'x') ON CONFLICT (decisao_id) DO UPDATE "
                              "SET situacao = excluded.situacao", (i, "e" * 64, situacao, K.VERSAO))
        b.fechar()

    def _descartes(self, pasta):
        b = B.Banco(pasta / "observatorio.sqlite3")
        d = b.descartados()
        b.fechar()
        return d

    def test_lida_e_conferida_sem_consenso_nao_volta_a_fila(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            sha, ids = self._edicao(pasta)
            self.assertTrue(ids)
            self._consenso(pasta, ids, "DIVERGENTE")
            self.assertEqual(releitura.encerrar_lidas(pasta), 1)
            self.assertIn(sha, self._descartes(pasta))

    def test_conferida_sem_pdf_ou_sem_conferencia_fica_para_a_proxima(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            sha, ids = self._edicao(pasta)
            self.assertEqual(releitura.encerrar_lidas(pasta), 0)          # ainda não conferida
            self._consenso(pasta, ids, "SEM_PDF")
            self.assertEqual(releitura.encerrar_lidas(pasta), 0)
            self.assertNotIn(sha, self._descartes(pasta))

    def test_sem_o_pdf_na_pasta_nao_marca(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            sha, ids = self._edicao(pasta)
            self._consenso(pasta, ids, "DIVERGENTE")
            Acervo(pasta / "acervo").caminho(sha).unlink()
            self.assertEqual(releitura.encerrar_lidas(pasta), 0)


if __name__ == "__main__":
    unittest.main()
