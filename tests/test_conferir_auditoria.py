"""Conferência contra a auditoria independente: bate/diverge por ato, mesmo número na mesma edição separado pelo eixo,
e o que só um dos lados tem. Dados FICTÍCIOS."""
import sqlite3
import unittest

from scripts.rodada_teste import conferir_auditoria as CA


def _base():
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE ato (id TEXT, gerencia TEXT, numero TEXT, data_publicacao TEXT, eixo TEXT, natureza TEXT, pagina INT);
        CREATE TABLE decisao (id TEXT, ato_id TEXT, vigente INT);
        CREATE TABLE outra_licenca (data_publicacao TEXT, subtipo TEXT, registro TEXT);
        INSERT INTO ato VALUES ('h9','GEDIV','9/2026','2026-01-07','PROGRESSAO','REPUBLICACAO',2),
                               ('t9','GEDIV','9/2026','2026-01-07','TEMPO_SERVICO','ORIGINAL',2),
                               ('x5','GEDIV','5/2026','2026-01-06','PROGRESSAO','ORIGINAL',10),
                               ('z8','GEDIV','8/2026','2026-01-20','PROGRESSAO','ORIGINAL',1);
        INSERT INTO decisao VALUES ('a','h9',1),('b','h9',1),('c','h9',1),('d','t9',1),('e','x5',1),('f','z8',1);
        INSERT INTO outra_licenca VALUES ('2026-01-06','MATERNIDADE','r1'),('2026-01-06','MATERNIDADE','r1'),
                                         ('2026-01-06','PATERNIDADE','r2');
    """)
    return con


REF = [{"edicao": "2026-01-07", "resenha": "9", "eixo": "TEMPO_SERVICO", "materia": "TS-04", "linhas_fisicas": "1",
        "linhas_distintas": "1", "onde_na_auditoria": "x"},
       {"edicao": "2026-01-07", "resenha": "9", "eixo": "PROGRESSAO", "materia": "H", "linhas_fisicas": "4",
        "linhas_distintas": "3", "onde_na_auditoria": "x"},
       {"edicao": "2026-01-06", "resenha": "5", "eixo": "PROGRESSAO", "materia": "H", "linhas_fisicas": "3",
        "linhas_distintas": "3", "onde_na_auditoria": "x"},
       {"edicao": "2026-01-13", "resenha": "27", "eixo": "PROGRESSAO", "materia": "V", "linhas_fisicas": "3",
        "linhas_distintas": "3", "onde_na_auditoria": "x"}]


class TesteConferirAuditoria(unittest.TestCase):
    def test_estados_por_ato(self):
        r = {(x["edicao"], str(x["resenha"]), x["eixo_auditoria"] or x["eixo_base"]): x for x in CA.conferir_gediv(_base(), REF)}
        self.assertEqual(r[("2026-01-07", "9", "TEMPO_SERVICO")]["ato_id"], "t9")       # separado pelo eixo
        self.assertEqual(r[("2026-01-07", "9", "PROGRESSAO")]["estado"], "BATE")
        self.assertEqual(r[("2026-01-07", "9", "PROGRESSAO")]["linhas_que_contam_base"], 0)  # republicação não conta
        self.assertEqual(r[("2026-01-06", "5", "PROGRESSAO")]["estado"], "DIVERGE")      # 1 linha na base × 3
        self.assertEqual(r[("2026-01-13", "27", "PROGRESSAO")]["estado"], "SO_NA_AUDITORIA")
        self.assertEqual(r[("2026-01-20", "8", "PROGRESSAO")]["estado"], "SO_NA_BASE")

    def test_outras_licencas_por_edicao_e_registros(self):
        ref = [{"edicao": "2026-01-06", "resenhas": "7", "maternidade": "2", "paternidade": "1", "total": "3",
                "divisao_explicita": "sim", "onde_na_auditoria": "x"},
               {"edicao": "2026-01-24", "resenhas": "54", "maternidade": "2", "paternidade": "0", "total": "2",
                "divisao_explicita": "sim", "onde_na_auditoria": "x"}]
        r = {x["edicao"]: x for x in CA.conferir_outras(_base(), ref)}
        self.assertEqual((r["2026-01-06"]["estado"], r["2026-01-06"]["registros_distintos_base"]), ("BATE", 2))
        self.assertEqual(r["2026-01-24"]["estado"], "DIVERGE")



class TesteReferenciaVersionada(unittest.TestCase):
    def test_referencia_json_versionada_tem_os_totais_da_auditoria(self):
        from pathlib import Path
        d = Path(__file__).resolve().parents[1] / "scripts" / "rodada_teste" / "referencia"
        g = CA._ler(d / "referencia-auditoria-gediv.json")
        o = CA._ler(d / "referencia-auditoria-outras-licencas.json")
        self.assertEqual((len(g), sum(int(x["linhas_fisicas"]) for x in g), sum(int(x["linhas_distintas"]) for x in g)),
                         (48, 246, 245))
        self.assertEqual(sum(int(x["total"]) for x in o), 74)
        texto = (d / "referencia-auditoria-gediv.json").read_text(encoding="utf-8")
        self.assertNotRegex(texto, r"\d{6,}|SAD-PSE")                 # só números de contagem, sem matrícula/processo


if __name__ == "__main__":
    unittest.main()
