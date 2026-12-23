"""Cópias com o mesmo nome em outras pastas do Drive não podem travar a atualização das planilhas do robô.

Caso real (05/12/2026): cópias de painel-observatorio.csv, preliminar.json e situacao-leituras.csv apareceram em
outras pastas do projeto. A busca por nome passou a achar 4, 8 e 3 arquivos e o robô parou de atualizar os três.
Regra: havendo mais de um, vale só o arquivo da pasta onde está a base do robô; se ali também não houver
exatamente um, nada é gravado (como antes).
"""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import estado  # noqa: E402
import rodar  # noqa: E402

PASTA_ROBO = "PASTA_ROBO"


class _Resposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _drive_falso(arquivos, gravados):
    """arquivos: lista de (id, nome, pasta). Responde buscas e registra uploads."""
    def pedir(url, *, metodo="GET", dados=None, cabecalhos=None, tempo=300):
        if url.startswith(estado.UPLOAD):
            gravados.append(url.split("/")[-1].split("?")[0])
            return _Resposta(b"{}")
        partes = urllib.parse.urlparse(url)
        q = urllib.parse.parse_qs(partes.query).get("q", [""])[0]
        if partes.path.endswith("/files") and q:
            nome = q.split("name = '")[1].split("'")[0]
            achados = [a for a in arquivos if a[1] == nome]
            if " in parents" in q:
                pasta = q.split(" in parents")[0].split("'")[-2]
                achados = [a for a in achados if a[2] == pasta]
            return _Resposta(json.dumps({"files": [{"id": a[0], "parents": [a[2]]} for a in achados]}).encode())
        raise AssertionError("chamada inesperada: " + url)
    return pedir


class TestPlanilhasNaPastaDoRobo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        for nome in rodar.PLANILHAS:
            (self.pasta / nome).write_text("x", encoding="utf-8")
        os.environ["GOOGLE_TOKEN"] = "t"

    def tearDown(self):
        self.tmp.cleanup()

    def _rodar(self, arquivos, pasta_da_base=PASTA_ROBO):
        gravados = []
        base = {"id": "BASE", "parents": [pasta_da_base]} if pasta_da_base else {"id": "BASE"}
        with mock.patch.object(estado, "_pedir", _drive_falso(arquivos, gravados)), \
                mock.patch.object(estado, "localizar", return_value=base):
            feitos = rodar._atualizar_planilhas(self.pasta)
        return feitos, gravados

    def test_copias_em_outras_pastas_nao_travam(self):
        arquivos = []
        for i, nome in enumerate(rodar.PLANILHAS):
            arquivos.append((f"robo{i}", nome, PASTA_ROBO))
            arquivos += [(f"copia{i}{k}", nome, f"OUTRA{k}") for k in range(3)]
        feitos, gravados = self._rodar(arquivos)
        self.assertEqual(feitos, list(rodar.PLANILHAS))
        self.assertEqual(gravados, ["robo0", "robo1", "robo2"])   # nunca uma cópia

    def test_arquivo_unico_continua_igual(self):
        arquivos = [(f"u{i}", nome, "QUALQUER") for i, nome in enumerate(rodar.PLANILHAS)]
        feitos, gravados = self._rodar(arquivos)
        self.assertEqual(gravados, ["u0", "u1", "u2"])

    def test_duas_na_pasta_do_robo_nao_grava(self):
        nome = rodar.PLANILHAS[0]
        arquivos = [("a", nome, PASTA_ROBO), ("b", nome, PASTA_ROBO), ("c", nome, "OUTRA")]
        feitos, gravados = self._rodar(arquivos)
        self.assertNotIn(nome, feitos)
        self.assertEqual(gravados, [])

    def test_nenhuma_na_pasta_do_robo_nao_grava_copia(self):
        nome = rodar.PLANILHAS[0]
        arquivos = [("c1", nome, "OUTRA1"), ("c2", nome, "OUTRA2")]
        feitos, gravados = self._rodar(arquivos)
        self.assertEqual(gravados, [])

    def test_sem_pasta_da_base_mantem_regra_antiga(self):
        nome = rodar.PLANILHAS[0]
        arquivos = [("r", nome, PASTA_ROBO), ("c", nome, "OUTRA")]
        feitos, gravados = self._rodar(arquivos, pasta_da_base=None)
        self.assertEqual(gravados, [])


if __name__ == "__main__":
    unittest.main()
