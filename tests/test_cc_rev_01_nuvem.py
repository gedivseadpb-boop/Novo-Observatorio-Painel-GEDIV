"""CC-05 e CC-16 a CC-18 (23/12/2026): o que roda sozinho na nuvem, com falhas provocadas. Um servidor local faz o papel do
Google Drive: nada sai do computador. Em toda falha, a base guardada no Drive continua a anterior. Dados FICTÍCIOS."""
import contextlib
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import tarfile
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nuvem" / "producao"))
import estado  # noqa: E402
import migracao  # noqa: E402
import rodar  # noqa: E402

from observatorio.nucleo.banco import Banco  # noqa: E402
from observatorio.operacao import rotina  # noqa: E402


class Drive:
    """Guarda arquivos por nome e responde como a API usada pelo robô (procurar, baixar, regravar)."""

    def __init__(self):
        self.arquivos, self.cortar_em, self.recusar, self.regravados = {}, None, (), []
        drive = self

        class Pedido(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _responder(self, corpo=b"{}", codigo=200, **cab):
                self.send_response(codigo)
                for k, v in cab.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                partes = urllib.parse.urlsplit(self.path)
                consulta = urllib.parse.parse_qs(partes.query)
                if "q" in consulta:
                    nome = re.search(r"name = '([^']+)'", consulta["q"][0]).group(1)
                    achados = [drive.ficha(nome)] if nome in drive.arquivos else []
                    return self._responder(json.dumps({"files": achados}).encode())
                corpo = drive.arquivos[partes.path.rsplit("/", 1)[1]]
                self._responder(corpo if drive.cortar_em is None else corpo[:drive.cortar_em])

            def do_PATCH(self):
                nome = urllib.parse.urlsplit(self.path).path.rsplit("/", 1)[1]
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if nome in drive.recusar:
                    return self._responder(codigo=500)
                if "uploadType=resumable" in self.path:
                    return self._responder(Location=f"{drive.url}/sessao/{nome}")
                drive.gravar(nome, corpo)
                self._responder()

            def do_PUT(self):
                nome = self.path.rsplit("/", 1)[1]
                corpo = self.rfile.read(int(self.headers["Content-Length"]))
                if "sessao" in drive.recusar:
                    return self._responder(codigo=503)
                drive.gravar(nome, corpo)
                self._responder()

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
        self.url = f"http://127.0.0.1:{self.servidor.server_port}"
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    def gravar(self, nome, corpo):
        self.arquivos[nome] = corpo
        self.regravados.append(nome)

    def ficha(self, nome):
        c = self.arquivos[nome]
        return {"id": nome, "version": "1", "size": str(len(c)), "md5Checksum": hashlib.md5(c).hexdigest(), "parents": ["p"]}

    def desligar(self):
        self.servidor.shutdown(); self.servidor.server_close()


class ComDrive(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True); self.addCleanup(t.cleanup)
        self.raiz = Path(t.name)
        self.drive = Drive(); self.addCleanup(self.drive.desligar)
        for alvo in (mock.patch.object(estado, "API", self.drive.url + "/files"),
                     mock.patch.object(estado, "UPLOAD", self.drive.url + "/upload"),
                     mock.patch.dict(os.environ, {"GOOGLE_TOKEN": "ficticio", "no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})):
            alvo.start(); self.addCleanup(alvo.stop)
        for v in ("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "GEDIV_NUVEM_TESTE", "GITHUB_STEP_SUMMARY",
                  "GEDIV_BACKUP_CHAVE", "GEDIV_BACKUP_CHAVE_ARQUIVO"):
            os.environ.pop(v, None)
        self.base = self.raiz / "base"
        self.base.mkdir()
        Banco(self.base / estado.BANCO).fechar()
        (self.base / "releituras.json").write_text(json.dumps({"k": "relido"}), encoding="utf-8")
        (self.base / "revisao").mkdir()
        (self.base / "revisao" / "gabarito.bin").write_bytes(os.urandom(60_000))
        with contextlib.redirect_stderr(io.StringIO()):
            estado.empacotar(self.base, self.raiz / "p.tar.gz")
        self.guardada = (self.raiz / "p.tar.gz").read_bytes()
        self.drive.arquivos[estado.NOME_NO_DRIVE] = self.guardada

    def baixar(self, nome="dados"):
        with contextlib.redirect_stderr(io.StringIO()):
            return estado.baixar(self.raiz / nome)

    def subir(self, versao, nome="dados"):
        with contextlib.redirect_stderr(io.StringIO()):
            return estado.subir(self.raiz / nome, versao)

    def assertBaseAnterior(self):
        self.assertEqual(self.guardada, self.drive.arquivos[estado.NOME_NO_DRIVE], "a base do Drive foi trocada")


class BaseNoDrive(ComDrive):
    def test_ida_e_volta_leva_a_memoria_das_releituras(self):
        versao = self.baixar()
        (self.raiz / "dados" / "releituras.json").write_text('{"k": "novo"}', encoding="utf-8")
        self.subir(versao)
        self.baixar("de-novo")
        self.assertEqual({"k": "novo"}, json.loads((self.raiz / "de-novo" / "releituras.json").read_text(encoding="utf-8")))

    def test_base_cortada_no_caminho_e_recusada_em_qualquer_ponto(self):
        total = len(self.guardada)
        for i, corte in enumerate([200, total // 4, total // 2, total * 3 // 4, total - 2000, total - 200, total - 30, total - 8, total - 1]):
            with self.subTest(corte=corte, de=total):
                self.drive.cortar_em = corte
                with self.assertRaises(estado.ErroEstado):
                    self.baixar(f"corte{i}")
                self.assertFalse((self.raiz / f"corte{i}" / estado.BANCO).exists(), "sobrou base pela metade")

    def test_drive_fora_do_ar_vira_aviso_do_programa(self):
        versao = self.baixar()
        with mock.patch.object(estado, "API", "http://127.0.0.1:9/files"):
            for acao in (lambda: self.baixar("x"), lambda: self.subir(versao)):
                with self.assertRaises(estado.ErroEstado):
                    acao()
        self.assertBaseAnterior()

    def test_envio_recusado_ou_interrompido_mantem_a_base(self):
        versao = self.baixar()
        for recusa in (estado.NOME_NO_DRIVE, "sessao"):
            with self.subTest(recusa=recusa):
                self.drive.recusar = (recusa,)
                with self.assertRaises(estado.ErroEstado):
                    self.subir(versao)
                self.assertBaseAnterior()

    def test_outra_execucao_regravou_antes_nada_e_trocado(self):
        versao = self.baixar()
        self.drive.arquivos[estado.NOME_NO_DRIVE] = outra = self.guardada + b"outra"
        with self.assertRaisesRegex(estado.ErroEstado, "mudou durante"):
            self.subir(versao)
        self.assertEqual(outra, self.drive.arquivos[estado.NOME_NO_DRIVE])

    def test_base_local_estragada_nao_sobe(self):
        versao = self.baixar()
        (self.raiz / "dados" / estado.BANCO).write_bytes(b"isto nao e um banco" * 500)
        with self.assertRaises((estado.ErroEstado, sqlite3.DatabaseError)):
            self.subir(versao)
        self.assertBaseAnterior()

    def test_linha_de_comando(self):
        with contextlib.redirect_stdout(io.StringIO()) as tela, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, estado.principal(["baixar", str(self.raiz / "cli")]))
            versao = tela.getvalue().strip()
            self.assertEqual(0, estado.principal(["subir", str(self.raiz / "cli"), versao]))
            self.assertEqual(0, estado.principal(["empacotar", str(self.raiz / "cli"), str(self.raiz / "x.tar.gz")]))
            self.assertEqual(2, estado.principal(["subir", str(self.raiz / "cli"), "versao-velha"]))
            self.assertEqual(64, estado.principal([]))


class LeituraDiaria(ComDrive):
    def rodar(self, rotina_falsa=None):
        def feliz(dados, hoje=None):
            (dados / "releituras.json").write_text('{"k": "hoje"}', encoding="utf-8")
            pasta = Path(os.environ["GEDIV_PAINEL_DRIVE_DIR"]); pasta.mkdir()
            (pasta / "preliminar.json").write_text("{}", encoding="utf-8")
            return {"codigo_de_saida": 0, "janela": {"inicio": "a", "fim": "b"}, "etapas": [{"etapa": "e", "codigo": 0, "situacao": "OK"}]}
        with mock.patch.object(rotina, "executar", side_effect=rotina_falsa or feliz), \
                mock.patch.dict(os.environ), \
                mock.patch.object(rodar.releitura, "baixar_lote", return_value={"baixadas": 0, "tentadas": 0, "na_fila": 0}), \
                contextlib.redirect_stdout(io.StringIO()) as tela, contextlib.redirect_stderr(io.StringIO()):
            codigo = rodar._principal_com_aviso()
        return codigo, tela.getvalue()

    def memoria_no_drive(self):
        with tarfile.open(fileobj=io.BytesIO(self.drive.arquivos[estado.NOME_NO_DRIVE])) as t:
            return json.loads(t.extractfile("releituras.json").read())

    def test_dia_normal_regrava_a_base_e_a_planilha(self):
        self.drive.arquivos["preliminar.json"] = b"velho"
        codigo, tela = self.rodar()
        self.assertEqual((0, {"k": "hoje"}, b"{}"), (codigo, self.memoria_no_drive(), self.drive.arquivos["preliminar.json"]))
        self.assertIn("RESUMO_NUVEM", tela)

    def test_planilha_recusada_pelo_drive_nao_joga_fora_a_leitura_do_dia(self):
        self.drive.arquivos["preliminar.json"] = b"velho"
        self.drive.recusar = ("preliminar.json",)
        codigo, tela = self.rodar()
        self.assertEqual({"k": "hoje"}, self.memoria_no_drive(), "a leitura do dia se perdeu")
        self.assertIn("PLANILHAS: não atualizadas (ErroEstado)", tela)
        self.assertEqual(1, codigo, "a falha precisa aparecer em vermelho")

    def test_rotina_interrompida_no_meio_mantem_a_base(self):
        def quebra(dados, hoje=None):
            (dados / "releituras.json").write_text("pela metade", encoding="utf-8")
            raise RuntimeError("queda")
        with self.assertRaises(RuntimeError):
            self.rodar(quebra)
        self.assertBaseAnterior()
        self.assertEqual([], self.drive.regravados)

    def test_rotina_com_falha_guarda_o_que_foi_lido_e_fica_vermelha(self):
        falha = {"codigo_de_saida": 1, "janela": {}, "etapas": [{"etapa": "e", "codigo": 1, "situacao": "FALHA"}]}
        codigo, _ = self.rodar(lambda d, hoje=None: (d / "releituras.json").write_text('{"k": "parcial"}') and falha)
        self.assertEqual((1, {"k": "parcial"}), (codigo, self.memoria_no_drive()))

    def test_base_cortada_para_antes_da_rotina(self):
        self.drive.cortar_em = len(self.guardada) - 200
        chamada = mock.Mock()
        codigo, tela = self.rodar(chamada)
        chamada.assert_not_called()
        self.assertEqual(1, codigo)
        self.assertIn("FALHOU:", tela)
        self.assertBaseAnterior()

    def test_sem_base_ou_so_com_a_reserva_nao_faz_nada(self):
        for conteudo in (None, b"x"):
            with self.subTest(conteudo=conteudo):
                self.drive.arquivos.pop(estado.NOME_NO_DRIVE, None)
                if conteudo:
                    self.drive.arquivos[estado.NOME_NO_DRIVE] = conteudo
                codigo, tela = self.rodar()
                self.assertEqual(0, codigo)
                self.assertIn("AGUARDANDO_BASE", tela)
                self.assertEqual([], self.drive.regravados)

    def test_drive_com_erro_ou_base_em_dobro_fica_vermelho(self):
        """Antes o robô dizia "aguardando a base" e terminava em verde: a coleta podia parar por dias sem aviso."""
        def recusa(url, **k):
            raise estado.ErroEstado("Drive respondeu HTTP 401")
        dobro = io.BytesIO(json.dumps({"files": [self.drive.ficha(estado.NOME_NO_DRIVE)] * 2}).encode())
        for nome, troca in (("erro", {"side_effect": recusa}), ("dobro", {"return_value": dobro})):
            with self.subTest(nome), mock.patch.object(estado, "_pedir", **troca):
                codigo, tela = self.rodar()
                self.assertEqual(1, codigo)
                self.assertIn("FALHOU:", tela)
                self.assertNotIn("AGUARDANDO_BASE", tela)

    def test_cloudflare_fora_do_ar_nao_impede_a_leitura_do_dia(self):
        """CC-19: com a base já no Drive, a Cloudflare só serve ao painel (retido). A leitura é feita e guardada, em vermelho."""
        real, falhar = urllib.request.urlopen, []

        def rede(pedido, *a, **k):
            url = pedido if isinstance(pedido, str) else pedido.full_url
            if "api.cloudflare.com" not in url:
                return real(pedido, *a, **k)
            falhar.append(url)
            raise urllib.error.URLError("fora do ar")
        for conta in ({}, {"CLOUDFLARE_ACCOUNT_ID": "conta"}):          # falha ao achar a conta; falha na importação
            with self.subTest(conta=conta), mock.patch.object(urllib.request, "urlopen", rede), \
                    mock.patch.dict(os.environ, {"CLOUDFLARE_API_TOKEN": "ficticio", **conta}):
                self.drive.arquivos[estado.NOME_NO_DRIVE] = self.guardada
                falhar.clear()
                codigo, tela = self.rodar()
                self.assertTrue(falhar)
                self.assertEqual({"k": "hoje"}, self.memoria_no_drive(), "a leitura do dia não foi feita")
                self.assertIn("CLOUDFLARE: ", tela)
                self.assertEqual(1, codigo, "a falha precisa aparecer em vermelho")

    def test_cloudflare_fora_do_ar_antes_da_primeira_importacao_para_tudo(self):
        self.drive.arquivos[estado.NOME_NO_DRIVE] = b"x"
        chamada = mock.Mock()
        with mock.patch.object(rodar.migracao, "importar_para_drive", side_effect=migracao.ErroMigracao("Cloudflare respondeu HTTP 500")):
            codigo, tela = self.rodar(chamada)
        chamada.assert_not_called()
        self.assertEqual(1, codigo)
        self.assertIn("IMPORTACAO_FALHOU", tela)
        self.assertEqual([], self.drive.regravados)

    def test_painel_continua_retido(self):
        visto = {}
        self.rodar(lambda d, hoje=None: visto.update(os.environ) or
                   {"codigo_de_saida": 0, "janela": {}, "etapas": []})
        self.assertEqual("0", visto["GEDIV_PUBLICAR_PAINEL"])


if __name__ == "__main__":
    unittest.main()
