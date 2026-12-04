"""Planilha PRIVADA "PAINEL - dados publicados GEDIV" (base SINTÉTICA) e painel retido por ordem dela."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import rodar  # noqa: E402
from observatorio.operacao import planilha_painel, previa_sintetica  # noqa: E402
from observatorio.operacao.revisao_planilha import ler_xlsx  # noqa: E402


class TestPlanilhaDoPainel(unittest.TestCase):
    def test_abas_publicada_entrada_ato_totais_listas(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            previa_sintetica.criar_base_local_sintetica(pasta, publicar_snapshot=False)
            with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
                ids = [r[0] for r in con.execute("SELECT id FROM decisao WHERE vigente = 1 ORDER BY id")]
            painel = set(ids[:5])
            conteudo, resumo = planilha_painel.gerar(pasta, {"rows": [{"id": i} for i in painel]})
            arq = pasta / "p.xlsx"
            arq.write_bytes(conteudo)
            pub = ler_xlsx(arq, aba="Publicada")
            ent = ler_xlsx(arq, aba="Entrada")
            ato = ler_xlsx(arq, aba="Conferir por ato")
            tot = ler_xlsx(arq, aba="Totais")
            listas = ler_xlsx(arq, aba="Listas oficiais")
            leia = ler_xlsx(arq, aba="Leia-me")
        self.assertEqual(pub[0], planilha_painel.COLUNAS)
        self.assertEqual({l[13] for l in pub[1:]}, painel)
        self.assertEqual(resumo["publicadas"], 5)
        self.assertEqual(sum(1 for l in ent[1:] if l[14] == "SIM"), 5)
        self.assertTrue(all(l[15] for l in ent[1:] if l[14] == "NÃO"))          # toda linha fora diz o porquê
        self.assertEqual(sum(int(l[4]) for l in ato[1:]), len(ent) - 1 - 5)    # fora do painel, agrupado por ato
        self.assertEqual(str(tot[0][1]), "5")
        self.assertIn("Classe (vertical)", listas[0])
        texto = " ".join(str(c) for l in leia for c in l)
        self.assertIn("actType", texto)                                          # explica o nome que ela não entendeu
        for l in pub[1:]:                                                        # só valores das listas oficiais
            self.assertIn(l[7], ("Progressão", "Tempo de serviço"))
            self.assertNotIn("PLENA", " ".join(str(c) for c in l))

    def test_publicacao_ligada_pela_palavra_dela(self):
        # 03/12/2026 23:56 BRT: "eu vou dizer sim mesmo sem conferir. Eu quero conferir depois e poder mudar o dado."
        self.assertEqual(rodar.PUBLICAR_PAINEL, "1")


if __name__ == "__main__":
    unittest.main()
