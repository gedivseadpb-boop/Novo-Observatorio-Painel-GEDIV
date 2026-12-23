"""D-24: Portarias e Atos normativos ficam ocultos na seção Outros por enquanto; nada é apagado (futuras seções próprias).
Dados FICTÍCIOS."""
import tempfile
import unittest
from pathlib import Path

from observatorio.nucleo.banco import Banco
from observatorio.painel import indicadores


class TesteOutrosOcultos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.banco = Banco(Path(tmp.name) / "o.sqlite3")
        self.addCleanup(self.banco.fechar)
        self.banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", ("a" * 64,))
        linhas = [("o1", "PORTARIA", "Portaria nº 237/2026 /SEAD", "Portaria sobre assunto geral"),
                  ("o2", "ATO_NORMATIVO", "Lei nº 14.386/2026", "Lei"),
                  ("o3", "PORTARIA", "Portaria nº 9/2026", "concede ABONO DE PERMANENCIA ao servidor"),
                  ("o4", "REPUBLICADO_POR_INCORRECAO", "Resenha nº 473/2026 — republicada por incorreção", "carimbo"),
                  ("o5", "TEMA_FORA_DOS_EIXOS", "Resenha nº 5/2026", "tema fora"),
                  ("o6", "ALTERACAO_LEI", "Alteração de lei", "texto")]
        for i, tipo, titulo, trecho in linhas:
            self.banco.con.execute("INSERT INTO outra_publicacao VALUES (?, 'GEDIV', ?, ?, 1, '2026-04-07', ?, 'EXPRESSO', ?)",
                                   (i, "a" * 64, tipo, titulo, trecho))
        self.banco.con.commit()

    def tipos(self, **kw):
        return sorted(o["tipo"] for o in indicadores.outras_publicacoes(self.banco, indicadores.GERENCIA_PERFIL, **kw))

    def test_atos_normas_alteracao_lei_e_fora_dos_eixos_ocultos_mas_abono_e_republicacao_ficam(self):
        self.assertEqual(self.tipos(), ["PORTARIA", "REPUBLICADO_POR_INCORRECAO"])
        titulos = [o["titulo"] for o in indicadores.outras_publicacoes(self.banco, indicadores.GERENCIA_PERFIL)]
        self.assertIn("Portaria nº 9/2026", titulos)                       # portaria de Abono de Permanência não some
        self.assertNotIn("Portaria nº 237/2026 /SEAD", titulos)
        self.assertNotIn("Lei nº 14.386/2026", titulos)
        self.assertNotIn("Alteração de lei", titulos)
        self.assertNotIn("Resenha nº 5/2026", titulos)
        resumo = indicadores._resumo_outras_publicacoes(self.banco)
        self.assertEqual(resumo["total"], 2)
        self.assertEqual(resumo["abono_permanencia"], 1)
        self.assertEqual(indicadores._resumo_outras_publicacoes(self.banco, incluir_ocultas=True)["total"], 6)

    def test_nada_e_apagado_e_tudo_volta_para_as_futuras_secoes(self):
        self.assertEqual(len(self.tipos(incluir_ocultas=True)), 6)
        self.assertEqual(self.banco.con.execute("SELECT COUNT(*) FROM outra_publicacao").fetchone()[0], 6)

    def test_lista_vazia_devolve_tudo_a_tela(self):
        original = indicadores.OUTRAS_OCULTAS_POR_ENQUANTO
        indicadores.OUTRAS_OCULTAS_POR_ENQUANTO = frozenset()
        try:
            self.assertEqual(len(self.tipos()), 6)
        finally:
            indicadores.OUTRAS_OCULTAS_POR_ENQUANTO = original


if __name__ == "__main__":
    unittest.main()
