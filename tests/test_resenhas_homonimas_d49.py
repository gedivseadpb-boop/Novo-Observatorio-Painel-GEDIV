"""D-49: resenhas diferentes com o mesmo número não se anulam, e a mesma resenha não conta em dobro. Dados sintéticos."""
import tempfile
import unittest
from pathlib import Path

from observatorio.nucleo import banco as B


class TesteResenhasHomonimas(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.b = B.Banco(Path(self.pasta.name) / "t.sqlite3")
        self.n = 0

    def tearDown(self):
        self.b.fechar()
        self.pasta.cleanup()

    def ato(self, sha, data, eixo, sufixo, processos, sub=None, guardado="2026-01-01"):
        con = self.b.con
        con.execute("INSERT OR IGNORE INTO arquivo (sha256, tamanho, caminho, guardado_em) VALUES (?,1,?,?)",
                    (sha, sha, guardado))
        self.n += 1
        aid = f"a{self.n}"
        chave = B.chave_ato("GEDIV", "RESENHA", "175/2026", sufixo, "ORIGINAL")
        con.execute("INSERT INTO ato (id, gerencia, sha256, tipo, numero, sufixo, pagina, pagina_final, vinculo, natureza, "
                    "eixo, subcategoria, resultado, texto, versao_regras, data_publicacao, chave_logica) "
                    "VALUES (?,?,?,?,?,?,1,1,'',?,?,?,'DEFERIDO','',?,?,?)",
                    (aid, "GEDIV", sha, "RESENHA", "175/2026", sufixo, "ORIGINAL", eixo, sub, "t", data, chave))
        for i, p in enumerate(processos):
            con.execute("INSERT INTO decisao (id, ato_id, sha256, pagina, processo, matricula, resultado, trecho, chave_logica) "
                        "VALUES (?,?,?,1,?,?,'DEFERIDO','',?)",
                        (f"{aid}-{i}", aid, sha, p, f"{100000 + i}", B.chave_decisao(chave, p, None)))
        con.commit()
        return aid

    def vigentes(self, aid):
        return self.b.con.execute("SELECT COUNT(*) FROM decisao WHERE ato_id = ? AND vigente = 1", (aid,)).fetchone()[0]

    def test_mesmo_numero_em_eixo_e_edicao_diferentes_vale_as_duas(self):
        prog = self.ato("s1", "2026-08-11", "PROGRESSAO", "DEREHGSSEAD", [f"P-{i}" for i in range(22)])
        abono = self.ato("s2", "2026-04-24", "TEMPO_SERVICO", "", [f"A-{i}" for i in range(10)], sub="ABONO_PERMANENCIA",
                         guardado="2026-09-01")
        self.b._reconciliar_atos({r[0] for r in self.b.con.execute("SELECT chave_logica FROM ato")})   # o defeito antigo
        self.b.separar_todas_as_resenhas_homonimas()
        self.assertEqual((self.vigentes(prog), self.vigentes(abono)), (22, 10))

    def test_mesmo_eixo_edicoes_diferentes_sem_processo_em_comum_vale_as_duas(self):
        jan = self.ato("s1", "2026-01-10", "TEMPO_SERVICO", "", ["A-1", "A-2"], sub="ABONO_PERMANENCIA")
        mai = self.ato("s2", "2026-05-06", "TEMPO_SERVICO", "", ["B-1"], sub="ABONO_PERMANENCIA", guardado="2026-06-01")
        self.b.separar_todas_as_resenhas_homonimas()
        self.assertEqual((self.vigentes(jan), self.vigentes(mai)), (2, 1))

    def test_mesma_resenha_com_orgao_lido_diferente_conta_uma_vez(self):
        a = self.ato("s1", "2026-04-10", "PROGRESSAO", "DEREHGSSEAD", [f"P-{i}" for i in range(14)])
        b = self.ato("s2", "2026-05-05", "PROGRESSAO", "", [f"P-{i}" for i in range(14)], guardado="2026-06-01")
        self.b.separar_todas_as_resenhas_homonimas()
        self.assertEqual(self.vigentes(a) + self.vigentes(b), 14)

    def test_versoes_do_mesmo_pdf_continuam_uma_so(self):
        a = self.ato("s1", "2026-05-01", "PROGRESSAO", "DEREHGSSEAD", ["P-1", "P-2"])
        b = self.ato("s2", "2026-05-01", "PROGRESSAO", "DEREHGSSEAD", ["P-1", "P-2"], guardado="2026-06-01")
        self.b.separar_todas_as_resenhas_homonimas()
        self.assertEqual(self.vigentes(a) + self.vigentes(b), 2)

    def test_idempotente(self):
        self.ato("s1", "2026-08-11", "PROGRESSAO", "", ["P-1"])
        self.ato("s2", "2026-04-24", "TEMPO_SERVICO", "", ["A-1"], sub="ABONO_PERMANENCIA")
        r1 = self.b.separar_todas_as_resenhas_homonimas()
        r2 = self.b.separar_todas_as_resenhas_homonimas()
        self.assertEqual(r1["vigentes_depois"], r2["vigentes_antes"])
        self.assertEqual(r2["vigentes_antes"], r2["vigentes_depois"])


if __name__ == "__main__":
    unittest.main()
