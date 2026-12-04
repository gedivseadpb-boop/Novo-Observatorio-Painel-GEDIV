import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import regra_niveis


def _base(pasta: Path, linhas) -> Path:
    banco = pasta / "observatorio.sqlite3"
    con = sqlite3.connect(banco)
    con.execute("CREATE TABLE ato (id TEXT, modalidade TEXT, grupo TEXT)")
    con.execute("CREATE TABLE decisao (id TEXT, ato_id TEXT, vigente INT, resultado TEXT, detalhe TEXT)")
    for i, (mod, grupo, res, de, para) in enumerate(linhas):
        con.execute("INSERT INTO ato VALUES (?,?,?)", (f"a{i}", mod, grupo))
        con.execute("INSERT INTO decisao VALUES (?,?,1,?,?)",
                    (f"d{i}", f"a{i}", res, json.dumps({"nivel_anterior": de, "nivel_atual": para})))
    con.commit()
    con.close()
    return banco


class TesteRegraNiveis(unittest.TestCase):
    def test_horizontal_so_sobe_um_nivel_fora_do_gaj(self):
        with tempfile.TemporaryDirectory() as t:
            banco = _base(Path(t), [
                ("HORIZONTAL", "AST", "DEFERIDO", "I", "II"),     # certo
                ("HORIZONTAL", "AST", "DEFERIDO", "II", "IV"),    # pula: conferir
                ("HORIZONTAL", "MAG", "DEFERIDO", "III", "II"),   # volta: conferir
                ("HORIZONTAL", "GAJ", "DEFERIDO", "I", "III"),    # GAJ tem regra própria
                ("HORIZONTAL", "AST", "INDEFERIDO", "I", "III"),  # indeferida não muda nível
                ("VERTICAL", "AST", "DEFERIDO", "I", "III"),      # vertical não entra
            ])
            self.assertEqual(regra_niveis.saltos_horizontais(banco), {"d1": ("II", "IV"), "d2": ("III", "II")})

    def test_sem_base(self):
        self.assertEqual(regra_niveis.saltos_horizontais(Path("/nao/existe.sqlite3")), {})


if __name__ == "__main__":
    unittest.main()


class TesteChecagemPainel(unittest.TestCase):
    def test_motivos(self):
        from observatorio.operacao.checagem_painel import motivo
        P, T, V, H = "PROGRESSAO", "TEMPO_SERVICO", "VERTICAL", "HORIZONTAL"
        self.assertIsNone(motivo(P, V, "DEFERIDO", "AST", "", None, {"classe_anterior": "C", "classe_posterior": "B"}))
        self.assertIn("anterior", motivo(P, V, "DEFERIDO", "AST", "", None, {"classe_posterior": "B"}))
        self.assertIn("igual", motivo(P, V, "DEFERIDO", "AST", "", None, {"classe_anterior": "B", "classe_posterior": "B"}))
        self.assertIsNone(motivo(P, V, "INDEFERIDO", "AST", "", None, {}))
        self.assertIsNone(motivo(P, H, "DEFERIDO", "AST", "", None, {"nivel_anterior": "I", "nivel_atual": "II"}))
        self.assertIn("1 nível", motivo(P, H, "DEFERIDO", "AST", "", None, {"nivel_anterior": "II", "nivel_atual": "IV"}))
        self.assertIsNone(motivo(P, H, "DEFERIDO", "GAJ", "", None, {"nivel_anterior": "II", "nivel_atual": "IV"}))
        self.assertIn("não lido", motivo(P, H, "DEFERIDO", "AST", "", None, {}))
        self.assertIn("grupo", motivo(P, H, "DEFERIDO", None, "", None, {"nivel_anterior": "I", "nivel_atual": "II"}))
        self.assertIsNone(motivo(T, None, "DEFERIDO", None, "", "TS-01", {}))
        self.assertIn("tipo", motivo(T, None, "DEFERIDO", None, "", None, {}))


class TesteSemNaoInformado(unittest.TestCase):
    """Regra dela (04/12/2026): nada de "não informado"/"outros" no painel; sem classificação completa não vai,
    nem com SIM dela. Diferenças de regra (classe igual, salto de nível) continuam podendo ser liberadas pelo SIM."""

    def test_falta_classificacao(self):
        from observatorio.operacao.checagem_painel import falta_classificacao as F
        P, T, V, H = "PROGRESSAO", "TEMPO_SERVICO", "VERTICAL", "HORIZONTAL"
        self.assertIn("resultado", F(P, V, None, "AST", "", None, {}))
        self.assertIn("resultado", F(P, V, "NAO_INFORMADO", "AST", "", None, {}))
        self.assertIn("resultado", F(T, None, None, None, "", "TS-01", {}))
        self.assertIn("grupo", F(P, V, "INDEFERIDO", None, "", None, {}))
        self.assertIn("vertical ou horizontal", F(P, None, "INDEFERIDO", "AST", "", None, {}))
        self.assertIn("classe nova", F(P, V, "DEFERIDO", "AST", "", None, {}))
        self.assertIn("nível", F(P, H, "DEFERIDO", "AST", "", None, {"nivel_anterior": "I"}))
        self.assertIn("tipo", F(T, None, "DEFERIDO", None, "", None, {}))
        self.assertIsNone(F(T, None, "INDEFERIDO", None, "", "ABONO_PERMANENCIA", {}))   # TS sem grupo é normal
        self.assertIsNone(F(P, V, "INDEFERIDO", "AST", "", None, {}))                    # indeferida não tem classe nova
        # regra (não classificação): o SIM dela ainda pode liberar
        self.assertIsNone(F(P, V, "DEFERIDO", "AST", "", None, {"classe_anterior": "B", "classe_posterior": "B"}))
        self.assertIsNone(F(P, H, "DEFERIDO", "AST", "", None, {"nivel_anterior": "II", "nivel_atual": "IV"}))

    def test_planilha_sem_rotulo_de_vazio(self):
        from observatorio.operacao import planilha_painel as PP
        linha = PP._linha({"detalhe": "{}", "eixo": "TEMPO_SERVICO", "modalidade": None, "resultado": None,
                           "numero": None, "sufixo": None, "data_publicacao": "2026-12-01", "pagina": 3,
                           "servidor": "X", "matricula": "1", "grupo": None, "grupo_expressao": "",
                           "subcategoria": None, "url": "", "id": "a"})
        texto = " ".join(str(c) for c in linha).lower()
        for proibido in ("não informado", "não lid", "outros", "pendente", "não se aplica"):
            self.assertNotIn(proibido, texto)
        self.assertNotIn("Não informado no Diário", " ".join(" ".join(map(str, l)) for l in PP._listas()))
