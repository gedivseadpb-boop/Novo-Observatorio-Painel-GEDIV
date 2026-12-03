"""Rotina da manhã (03/12/2026): passo 1 prepara e NUNCA publica; passo 2 só envia depois de PUBLICAR."""
from __future__ import annotations

import importlib.util
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nucleo.banco import Banco
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import gabarito_completo as GC

RAIZ = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("manha_gediv", RAIZ / "scripts" / "manha_gediv.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


def _dados(t: str) -> Path:
    pasta = Path(t) / "dados"
    pasta.mkdir()
    Banco(pasta / "observatorio.sqlite3").fechar()
    with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
        con.execute("INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em) "
                    "VALUES ('x', 'y', 'DIVERGENTE', '[]', '{}', '1.0', '2026-12-03')")
    return pasta


class TestManha(unittest.TestCase):
    def test_acha_pasta_do_projeto_no_drive(self):
        with tempfile.TemporaryDirectory() as t:
            alvo = Path(t) / "Meu Drive" / "Trabalho" / M.PASTA_PROJETO
            alvo.mkdir(parents=True)
            self.assertEqual(M.pasta_drive([Path(t) / "Meu Drive"]), alvo)
            self.assertIsNone(M.pasta_drive([Path(t) / "nada"]))

    def test_preparar_nao_publica_e_grava_planilhas(self):
        with tempfile.TemporaryDirectory() as t:
            dados = _dados(t)
            drive = Path(t) / M.PASTA_PROJETO
            drive.mkdir()
            with mock.patch.object(CF, "enviar") as enviar, mock.patch.object(CF, "implantar") as implantar:
                r = M.preparar(dados, mostrar=lambda *_: None, foto=False, abrir=lambda _: None, drive=drive,
                               conferir=False, gabarito_extras=[])
            enviar.assert_not_called()
            implantar.assert_not_called()
            self.assertEqual(r["decisoes_no_painel"], 0)
            self.assertTrue((drive / "painel" / "situacao-leituras.csv").is_file())
            self.assertTrue((dados / "nuvem" / "previa-painel.html").is_file())
            self.assertTrue(Path(r["backup"]).is_file())

    def test_publicar_sem_digitar_publicar_nao_envia(self):
        with tempfile.TemporaryDirectory() as t:
            dados = _dados(t)
            with mock.patch.object(GC, "verificar", return_value={"situacao": "OK"}), \
                    mock.patch.object(GC, "texto", return_value=[]), mock.patch.object(CF, "enviar") as enviar, mock.patch.object(CF, "implantar") as implantar:
                r = M.publicar(dados, entrada=lambda _: "sim", mostrar=lambda *_: None)
            self.assertEqual(r["situacao"], "NAO_ENVIADO")
            enviar.assert_not_called()
            implantar.assert_not_called()

    def test_publicar_envia_tela_completa_depois_de_publicar(self):
        with tempfile.TemporaryDirectory() as t:
            dados = _dados(t)
            with mock.patch.object(GC, "verificar", return_value={"situacao": "OK"}), \
                    mock.patch.object(GC, "texto", return_value=[]), \
                    mock.patch.object(CF, "enviar", return_value={"situacao": "ENVIADO"}) as enviar, \
                    mock.patch.object(CF, "implantar") as implantar, mock.patch.object(CF, "atualizar_login"), \
                    mock.patch.object(CF, "dominio", create=True) as dominio:
                M.publicar(dados, entrada=lambda _: "publicar", mostrar=lambda *_: None)
            implantar.assert_called_once()
            enviar.assert_called_once_with(dados, liberar=True, completo=True)
            dominio.assert_not_called()                     # domínio/DNS ficam como estão

    def test_arquivos_de_dois_cliques_existem_e_sao_ascii(self):
        pasta = RAIZ / "scripts" / "windows"
        nomes = sorted(p.name for p in pasta.glob("*.bat"))
        self.assertEqual(nomes, ["1 - PREPARAR painel (nao publica).bat", "2 - PUBLICAR painel completo.bat",
                                 "3 - CONSERTAR LOGIN e PUBLICAR de novo.bat", "4 - VER RETRATO do Observatorio.bat"])
        quatro = (pasta / nomes[3]).read_bytes()
        quatro.decode("ascii")
        self.assertIn(b"retrato_gediv.py", quatro)
        self.assertNotIn(b"publicar", quatro.lower())       # o retrato so le a base
        self.assertNotIn(b"repo-staging", quatro)          # baixa em pasta separada, sem mexer no passo 2
        tres = (pasta / nomes[2]).read_bytes()
        tres.decode("ascii")
        self.assertIn(b"\r\n", tres)
        self.assertIn(b"publicar --dados", tres)           # passa pela mesma confirmacao: ela digita PUBLICAR
        self.assertNotIn(b"powershell", tres.lower())
        um = (pasta / nomes[0]).read_bytes()
        um.decode("ascii")
        self.assertIn(b"preparar", um)
        self.assertNotIn(b"publicar --dados", um)          # o passo 1 nunca chama a publicação
        self.assertNotIn(b"powershell", um.lower())


if __name__ == "__main__":
    unittest.main()
