"""Passagem da base do computador para a nuvem pela Cloudflare: em partes, conferida, gravada no Drive e apagada."""
import os
import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nuvem" / "producao"))
import estado  # noqa: E402
import migracao  # noqa: E402


class _KVFalso:
    """Faz o papel do armazenamento da Cloudflare: o wrangler do computador grava, a API da nuvem lê e apaga."""

    def __init__(self):
        self.chaves = {}

    def wrangler(self, args):
        assert args[:3] == ["kv", "key", "put"] and "--remote" in args
        self.chaves[args[3]] = Path(args[args.index("--path") + 1]).read_bytes()
        return ""

    def cf(self, metodo, caminho, bruto=False):
        if caminho.endswith("/storage/kv/namespaces?per_page=100"):
            return {"result": [{"id": "ns1", "title": migracao.NAMESPACE_TITULO}]}
        chave = caminho.rsplit("/values/", 1)[1].replace("%3A", ":")
        if metodo == "GET":
            return self.chaves.get(chave)
        if metodo == "DELETE":
            self.chaves.pop(chave, None)
            return {}
        raise AssertionError(metodo)


def _base(pasta: Path) -> None:
    pasta.mkdir(parents=True)
    with closing(sqlite3.connect(pasta / "observatorio.sqlite3")) as con, con:
        con.execute("CREATE TABLE t (v)")
        con.executemany("INSERT INTO t VALUES (?)", [(os.urandom(64).hex(),) for _ in range(3000)])


class MigracaoTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.kv = _KVFalso()
        self.gravado = {}
        patches = [mock.patch.object(migracao, "PARTE", 50_000), mock.patch.object(migracao, "_cf", self.kv.cf),
                   mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "t", "CLOUDFLARE_ACCOUNT_ID": "c"}),
                   mock.patch.object(estado, "gravar_conteudo",
                                     lambda i, p: self.gravado.update({i: p.read_bytes()}))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        dados = Path(self.tmp.name) / "dados"
        _base(dados)
        self.pacote = Path(self.tmp.name) / "pacote.tar.gz"
        estado.empacotar(dados, self.pacote)

    def test_envia_em_partes_e_a_nuvem_grava_no_drive_e_apaga(self):
        manifesto = migracao.enviar_do_computador(self.pacote, "ns1", self.kv.wrangler)
        self.assertGreater(manifesto["partes"], 1)
        with mock.patch.object(estado, "localizar", return_value={"id": "arq", "size": "10"}):
            self.assertEqual(migracao.importar_para_drive(), "IMPORTADA")
        self.assertEqual(self.gravado["arq"], self.pacote.read_bytes())
        self.assertEqual(self.kv.chaves, {})

    def test_nao_substitui_base_que_ja_esta_na_nuvem(self):
        migracao.enviar_do_computador(self.pacote, "ns1", self.kv.wrangler)
        with mock.patch.object(estado, "localizar", return_value={"id": "arq", "size": "999999"}):
            self.assertEqual(migracao.importar_para_drive(), "IGNORADA_BASE_JA_NA_NUVEM")
        self.assertEqual(self.gravado, {})
        self.assertEqual(self.kv.chaves, {})

    def test_pacote_alterado_nao_e_gravado(self):
        migracao.enviar_do_computador(self.pacote, "ns1", self.kv.wrangler)
        self.kv.chaves[migracao.PREFIXO + "parte-000"] = b"x" + self.kv.chaves[migracao.PREFIXO + "parte-000"][1:]
        with mock.patch.object(estado, "localizar", return_value={"id": "arq", "size": "10"}):
            with self.assertRaises(migracao.ErroMigracao):
                migracao.importar_para_drive()
        self.assertEqual(self.gravado, {})

    def test_sem_pacote_nao_faz_nada(self):
        self.assertEqual(migracao.importar_para_drive(), "SEM_PACOTE")
        with mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": ""}):
            self.assertEqual(migracao.importar_para_drive(), "SEM_TOKEN")


if __name__ == "__main__":
    unittest.main()
