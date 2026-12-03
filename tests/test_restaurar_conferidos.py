"""O valor que ela conferiu volta para a base quando uma releitura lê pior (base SINTÉTICA, 03/12/2026)."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import gabarito as G, gabarito_completo as GC, precisao, previa_sintetica
from observatorio.painel.exportacao import xlsx


def _linha(**kv):
    return [kv.get(c, "") for c in G.COLUNAS]


class TestRestaurarConferidos(unittest.TestCase):
    def _preparar(self, tmp, linhas):
        pasta = Path(tmp)
        (pasta / "treino").mkdir(exist_ok=True)
        (pasta / "treino" / "gabarito-completo.xlsx").write_bytes(xlsx({"Gabarito": [G.COLUNAS] + linhas}))
        return pasta, pasta / "observatorio.sqlite3"

    def test_sim_devolve_valor_conferido_e_registra_auditoria(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            previa_sintetica.criar_base_local_sintetica(pasta, publicar_snapshot=False)
            with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
                i, nome, mat = con.execute("SELECT id, servidor, matricula FROM decisao WHERE vigente = 1 "
                                           "AND servidor != '' LIMIT 1").fetchone()
                con.execute("UPDATE decisao SET servidor = 'CORTADO', matricula = '' WHERE id = ?", (i,))
            pasta, banco = self._preparar(tmp, [_linha(ID_Decisao=i, Resposta="SIM", Servidor_Gabarito=nome,
                                                        Matricula_Gabarito=mat,
                                                        Cargo_Gabarito="(deixar em branco, o ato não informa cargo)")])
            r = GC.restaurar_da_conferencia(pasta)
            with sqlite3.connect(banco) as con:
                s, m, c = con.execute("SELECT servidor, matricula, cargo FROM decisao WHERE id = ?", (i,)).fetchone()
                aud = con.execute("SELECT COUNT(*) FROM auditoria WHERE acao = 'RESTAURAR_CONFERIDO'").fetchone()[0]
        self.assertEqual((s, m), (nome, mat))
        self.assertNotIn("deixar", c or "")                    # a instrução nunca vira valor
        self.assertEqual(r["decisoes_restauradas"], 1)
        self.assertEqual(aud, r["campos_restaurados"])

    def test_classe_e_nao_sem_valor(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            previa_sintetica.criar_base_local_sintetica(pasta, publicar_snapshot=False)
            with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
                ids = [r[0] for r in con.execute("SELECT id FROM decisao WHERE vigente = 1 LIMIT 2")]
                con.execute("UPDATE decisao SET detalhe = '{}' WHERE id = ?", (ids[0],))
            pasta, banco = self._preparar(tmp, [_linha(ID_Decisao=ids[0], Resposta="SIM", Nivel_Classe_Gabarito="A → E"),
                                                _linha(ID_Decisao=ids[1], Resposta="NAO", Correcao="nome errado")])
            r = GC.restaurar_da_conferencia(pasta)
            with sqlite3.connect(banco) as con:
                det = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (ids[0],)).fetchone()[0])
        self.assertEqual((det["classe_anterior"], det["classe_posterior"]), ("A", "E"))
        self.assertEqual(r["decisoes_restauradas"], 1)        # "Não" sem Campo=valor não muda nada

    def test_instrucao_em_branco_nao_e_divergencia(self):
        self.assertEqual(precisao._sem_instrucao("(deixar em branco, o ato não informa cargo)"), "")
        self.assertEqual(precisao._sem_instrucao("ENFERMEIRO"), "ENFERMEIRO")


if __name__ == "__main__":
    unittest.main()
