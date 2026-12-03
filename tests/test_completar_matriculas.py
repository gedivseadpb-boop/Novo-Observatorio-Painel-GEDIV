"""Ajuste único: matrículas cortadas completadas pela v2 (dados fictícios)."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.operacao import completar_matriculas as M
from observatorio.operacao import drive_base
from observatorio.operacao.base_conferencia import ABA
from observatorio.operacao.revisao_planilha import ler_xlsx
from observatorio.painel.exportacao import xlsx

CAB = ["ID_Decisao", "Tipo_Duvida", "Motivos_da_Duvida", "Matricula", "Nome", "Concorda (SIM/NAO)",
       "Correcao_se_NAO", "OBSERVAÇÃO"]
AV = "matrícula só com os 3 primeiros dígitos na base: completar pelo PDF"


def _linha(id_, mat, tipo="A", mot=f"x; {AV}", conc="", corr="", obs=""):
    return [id_, tipo, mot, mat, "Fulano Fictício", conc, corr, obs]


class Completar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.mae, self.v2 = self.tmp / "mae.xlsx", self.tmp / "v2.xlsx"
        self.mae.write_bytes(xlsx({ABA: [CAB,
                                         _linha("d1", "123"),
                                         _linha("d2", "456", conc="SIM"),          # já respondida: não muda
                                         _linha("d3", "789", tipo="B", mot=AV),
                                         _linha("d4", "111"),                     # v2 mexeu em outro motivo
                                         _linha("d5", "222", obs="dela")],
                                   "corrigida": [["ID_Decisao"], ["zz"]]}))
        self.v2.write_bytes(xlsx({ABA: [CAB,
                                        _linha("d5", "2229999", mot="x", obs="outra"),  # ordem diferente
                                        _linha("d1", "123.456-7", mot="x"),
                                        _linha("d2", "4560000", mot="x"),
                                        _linha("d3", "7891234", tipo="", mot=""),
                                        _linha("d4", "1115555", mot="y")]}))

    def test_so_muda_o_permitido(self):
        r = M.aplicar(self.mae, self.v2)
        self.assertEqual(r["linhas_mudadas"], 3)
        l = {x[0]: x for x in ler_xlsx(self.mae, aba=ABA)[1:]}
        self.assertEqual(l["d1"][1:4], ["A", "x", "123.456-7"])
        self.assertEqual(l["d2"][3], "456")
        self.assertEqual(l["d3"][1:4], ["", "", "7891234"])
        self.assertEqual(l["d4"][2:4], [f"x; {AV}", "111"])
        self.assertEqual(l["d5"][3], "2229999")
        self.assertEqual(l["d5"][7], "dela")                                  # OBSERVAÇÃO dela fica
        self.assertEqual(ler_xlsx(self.mae, aba="corrigida"), [["ID_Decisao"], ["zz"]])
        self.assertEqual(M.aplicar(self.mae, self.v2)["situacao"], "NADA_A_MUDAR")

    def test_colunas_diferentes_nao_mexe(self):
        self.v2.write_bytes(xlsx({ABA: [CAB[:-1]]}))
        antes = self.mae.read_bytes()
        with self.assertRaises(ValueError):
            M.aplicar(self.mae, self.v2)
        self.assertEqual(self.mae.read_bytes(), antes)

    def test_na_rotina_sem_token_e_desliga_quando_feito(self):
        dados = self.tmp / "dados"
        with mock.patch.dict("os.environ", {}, clear=False):
            with mock.patch.object(drive_base, "ativo", return_value=False):
                mae = drive_base.copia_local(dados)
                mae.parent.mkdir(parents=True)
                mae.write_bytes(self.mae.read_bytes())
                self.assertEqual(M.na_rotina(dados)["situacao"], "SEM_TOKEN")

        def baixa(id_, destino):
            Path(destino).parent.mkdir(parents=True, exist_ok=True)
            Path(destino).write_bytes(self.v2.read_bytes())
            return {"situacao": "BAIXADA"}
        with mock.patch.object(drive_base, "baixar_arquivo", side_effect=baixa):
            self.assertEqual(M.na_rotina(dados)["linhas_mudadas"], 3)
            self.assertFalse((dados / M.PASTA / "v2-matriculas.xlsx").exists())   # a v2 não fica guardada
            self.assertEqual(M.na_rotina(dados)["situacao"], "NADA_A_MUDAR")
            self.assertEqual(M.na_rotina(dados)["situacao"], "JA_FEITO")


if __name__ == "__main__":
    unittest.main()
