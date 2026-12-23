"""Servidor local do painel: recusa clara quando a porta já está em uso (janela antiga do painel aberta) e
resposta 500 sem rastros internos, com dica para o banco gravado por versão mais nova. Dados SINTÉTICOS."""
import contextlib
import io
import json
import os
import socket
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from observatorio.nucleo.banco import VERSAO_ESQUEMA
from observatorio.painel import indicadores
from observatorio.web import __main__ as cli
from observatorio.web import servidor as S
from tests import test_painel as TP

AMBIENTE_LIMPO = {k: v for k, v in os.environ.items()
                  if k not in ("GEDIV_HABILITAR_TOKEN_TECNICO", "GEDIV_ORIGENS_ADMIN", "GEDIV_MODO_PRODUCAO", "GEDIV_TOKEN_GERENCIA")}


def socket_escutando() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen(1)
    return s


class TestePortaOcupada(TP.Base):
    def subir(self):
        srv = S.criar_servidor(self.pasta, None, porta=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def test_segundo_painel_na_mesma_porta_e_recusado(self):
        porta = self.subir().server_address[1]
        with self.assertRaises(S.PortaOcupada) as ctx:
            S.criar_servidor(self.pasta, None, porta=porta)
        self.assertEqual(ctx.exception.porta, porta)
        self.assertIn(str(porta), str(ctx.exception))

    def test_porta_ocupada_nao_mexe_no_banco(self):
        sock = socket_escutando()
        self.addCleanup(sock.close)
        with mock.patch.object(S, "Banco") as banco:
            with self.assertRaises(S.PortaOcupada):
                S.criar_servidor(self.pasta, None, porta=sock.getsockname()[1])
        banco.assert_not_called()          # nada de migrar o banco enquanto o painel antigo atende

    def test_porta_reservada_sem_escutar_tambem_e_recusada(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)     # só bind, sem listen: falha no próprio bind
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        with self.assertRaises(S.PortaOcupada):
            S.criar_servidor(self.pasta, None, porta=sock.getsockname()[1])

    def test_linha_de_comando_explica_e_sai_com_codigo_diferente_de_zero(self):
        sock = socket_escutando()
        self.addCleanup(sock.close)
        porta = sock.getsockname()[1]
        erro, saida = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, AMBIENTE_LIMPO, clear=True), \
                contextlib.redirect_stderr(erro), contextlib.redirect_stdout(saida):
            codigo = cli.main(["--dados", str(self.pasta), "--porta", str(porta)])
        self.assertEqual(codigo, cli.SAIDA_PORTA_OCUPADA)
        self.assertNotEqual(codigo, 0)
        texto = erro.getvalue()
        self.assertIn(f"O painel NÃO foi aberto: a porta {porta} deste computador já está em uso.", texto)
        self.assertIn("outra janela do painel", texto)
        self.assertIn(f"Get-NetTCPConnection -LocalPort {porta} -State Listen | "
                      "ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }", texto)
        self.assertIn("python -m observatorio.web --dados ", texto)
        self.assertIn(f"--porta {porta}", texto)
        self.assertEqual(saida.getvalue(), "")            # nada de "painel no ar" quando não abriu
        self.assertNotIn("Traceback", texto)

    def test_porta_livre_continua_abrindo(self):
        srv = self.subir()
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/saude", timeout=10) as r:
            self.assertEqual(r.status, 200)


class TesteMensagemESocket(unittest.TestCase):
    def test_mensagem_usa_a_porta_e_o_comando_informados(self):
        texto = S.mensagem_porta_ocupada(8080, "python -m observatorio.web --porta 8080")
        self.assertIn("Get-NetTCPConnection -LocalPort 8080 -State Listen", texto)
        self.assertIn("python -m observatorio.web --porta 8080", texto)
        self.assertNotIn("8000", texto)

    def test_comando_com_espacos_vai_entre_aspas(self):
        self.assertEqual(cli._comando_painel(["--dados", r"C:\Meus Dados\GEDIV"]),
                         r'python -m observatorio.web --dados "C:\Meus Dados\GEDIV"')

    def test_opcao_exclusiva_e_aplicada_quando_existe(self):
        sock = mock.Mock()
        S._configurar_socket_exclusivo(sock, opcao=1234)
        sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, 1234, 1)
        sock = mock.Mock()
        S._configurar_socket_exclusivo(sock, opcao=None)
        sock.setsockopt.assert_not_called()

    def test_reuso_de_endereco_desligado_onde_ha_porta_exclusiva(self):
        self.assertEqual(S._ServidorHTTP.allow_reuse_address, S._OPCAO_EXCLUSIVA is None)
        if sys.platform == "win32":
            self.assertIsNotNone(S._OPCAO_EXCLUSIVA)
            self.assertFalse(S._ServidorHTTP.allow_reuse_address)


class TesteFalhaInterna(TP.Base):
    def setUp(self):
        super().setUp()
        self.servidor = S.criar_servidor(self.pasta, None, porta=0)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"

    def pedir(self, caminho):
        erro = io.StringIO()
        with contextlib.redirect_stderr(erro):
            try:
                with urllib.request.urlopen(self.url + caminho, timeout=10) as r:
                    return r.status, r.read(), erro.getvalue()
            except urllib.error.HTTPError as e:
                return e.code, e.read(), erro.getvalue()

    def assert_corpo_limpo(self, corpo: bytes):
        texto = corpo.decode("utf-8")
        for proibido in ("Traceback", "File ", str(self.pasta), "sqlite3", ".py", "\\", "/home", "C:"):
            self.assertNotIn(proibido, texto)

    def test_banco_mais_novo_devolve_dica_sem_rastros(self):
        self.banco.con.execute(f"PRAGMA user_version = {VERSAO_ESQUEMA + 1}")
        status, corpo, console = self.pedir("/api/saude?busca=FULANO%20FICTICIO")
        self.assertEqual(status, 500)
        dados = json.loads(corpo)
        self.assertEqual(set(dados), {"erro", "tipo", "dica"})
        self.assertEqual(dados["erro"], "falha interna")
        self.assertIn("versão mais nova do programa", dados["dica"])
        self.assertIn("git pull", dados["dica"])
        self.assertNotIn(str(VERSAO_ESQUEMA + 1), corpo.decode())
        self.assert_corpo_limpo(corpo)
        # Console do servidor: explicação curta, a dica e o rastro técnico; nada da busca (pode ter nome).
        self.assertIn("[painel] Falha interna ao atender GET /api/saude", console)
        self.assertIn("[painel] Dica:", console)
        self.assertIn("Traceback", console)
        self.assertIn("EsquemaMaisNovo", console)
        self.assertNotIn("FULANO", console)

    def test_outra_falha_nao_tem_dica_nem_detalhe(self):
        with mock.patch.object(indicadores, "cobertura", side_effect=ValueError(r"C:\Users\pessoa\segredo.sqlite3")):
            status, corpo, console = self.pedir("/api/saude")
        self.assertEqual(status, 500)
        self.assertEqual(json.loads(corpo), {"erro": "falha interna", "tipo": "ValueError"})
        self.assert_corpo_limpo(corpo)
        self.assertNotIn("segredo", corpo.decode())
        self.assertIn("[painel] Falha interna ao atender GET /api/saude", console)
        self.assertNotIn("Dica", console)
        self.assertIn("Traceback", console)


if __name__ == "__main__":
    unittest.main()
