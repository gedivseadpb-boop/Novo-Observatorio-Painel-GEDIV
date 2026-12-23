"""Gabarito único de conferências. Dados FICTÍCIOS."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from observatorio.operacao import gabarito as G
from observatorio.operacao.revisao_planilha import ler_xlsx
from observatorio.painel.exportacao import xlsx


def planilha(caminho: Path, aba: str, cab, linhas, mtime):
    caminho.write_bytes(xlsx({aba: [cab] + linhas}))
    os.utime(caminho, (mtime, mtime))


class TesteGabarito(unittest.TestCase):
    def test_junta_dedup_pega_o_mais_recente_e_aponta_conflito(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name); entrada = pasta / "revisao"; entrada.mkdir()
        cab = ["ID_Decisao", "Resenha", "Servidor", "Cargo", "Concorda (SIM/NAO)", "Correcao_se_NAO"]
        planilha(entrada / "a.xlsx", "corrigida", cab, [["d1", "Resenha 1/2026", "ANA", "TEC", "SIM", ""],
                                                      ["d2", "Resenha 1/2026", "BIA", "TEC", "NAO", "Cargo=TECNICO ADMINISTRATIVO"]], 1000)
        planilha(entrada / "b.xlsx", "corrigida", cab, [["d1", "Resenha 1/2026", "ANA", "TEC", "NAO", "Cargo=TECNICO ADMINISTRATIVO"],
                                                      ["d3", "Resenha 2/2026", "CAI", "X", "", ""]], 2000)
        cab2 = ["ID_Decisao", "Resenha_Ano", "Servidor", "Confere? (Sim/Não)", "Campo errado", "Observação"]
        planilha(entrada / "amostra.xlsx", "Amostra", cab2, [["d4", "Resenha 9/2026", "DAN", "Sim", "", "ok"]], 3000)
        r = G.consolidar(pasta)
        self.assertEqual((r["arquivos_lidos"], r["decisoes_distintas"], r["sim"], r["nao"], r["conflitos"]), (3, 3, 1, 2, 1))
        linhas = ler_xlsx(Path(r["arquivo"]), aba="Gabarito")
        d1 = next(l for l in linhas if l[0] == "d1")
        self.assertEqual(d1[4], "NAO")                                        # a resposta do arquivo mais novo vale
        cargo = linhas[0].index("Cargo_Gabarito")
        self.assertEqual(d1[cargo], "TECNICO ADMINISTRATIVO")                  # o gabarito traz o valor corrigido
        self.assertEqual(r["erros_por_campo"], {"Cargo": 2})

    def test_pasta_vazia(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(G.consolidar(t)["decisoes_distintas"], 0)


if __name__ == "__main__":
    unittest.main()


class TesteAmostraComCorrecaoNaObservacao(unittest.TestCase):
    def test_correcao_escrita_na_observacao_entra_no_gabarito(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name); entrada = pasta / "revisao"; entrada.mkdir()
        cab = ["ID_Decisao", "Resenha_Ano", "Cargo", "Confere? (Sim/Não)", "Campo errado", "Observação"]
        planilha(entrada / "amostra.xlsx", "Amostra", cab,
                 [["d1", "Resenha nº 1/2026", "TEC", "Não", "Cargo", "11/04/2026 p.4 | conferido; Cargo=TECNICO ADMINISTRATIVO"]], 1000)
        r = G.consolidar(pasta)
        self.assertEqual((r["nao"], r["erros_por_campo"]), (1, {"Cargo": 1}))
        linhas = ler_xlsx(Path(r["arquivo"]), aba="Gabarito")
        self.assertEqual(linhas[1][linhas[0].index("Cargo_Gabarito")], "TECNICO ADMINISTRATIVO")
