"""Modo nuvem: acesso à fonte pela porta no Brasil (Supabase em São Paulo), sem mudar as regras de rede."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from observatorio.nucleo import rede

FONTE = "https://auniao.pb.gov.br"


class _Porta(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        corpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("Authorization") != "Bearer identidade-teste":
            return self._responder(401, b'{"ok":false}', {})
        assert corpo["transparente"] is True
        caminho = corpo["url"].removeprefix(FONTE)
        if caminho == "/pdf":
            self._responder(200, b"%PDF-1.7 abc", {"x-porta-content-length": "12", "Content-Type": "application/pdf"})
        elif caminho == "/curto":
            self._responder(200, b"%PDF", {"x-porta-content-length": "99"})
        elif caminho == "/velho":
            self._responder(302, b"", {"Location": FONTE + "/pdf"})
        elif caminho == "/fora":
            self._responder(302, b"", {"Location": "https://exemplo.com/x"})
        elif caminho == "/geo":
            self._responder(403, "Acesso permitido somente a partir do Brasil".encode(), {})
        elif caminho == "/lento":
            self._responder(504, b'{"ok":false}', {}, origem=False)
        else:
            self._responder(404, b"nao", {})

    def _responder(self, codigo, corpo, cabecalhos, origem=True):
        self.send_response(codigo)
        if origem and codigo != 401:
            self.send_header("x-porta-status-origem", str(codigo))
        for k, v in cabecalhos.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


class PortaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.servidor = HTTPServer(("127.0.0.1", 0), _Porta)
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()

    def setUp(self):
        url = f"http://127.0.0.1:{self.servidor.server_port}/"
        amb = mock.patch.dict(os.environ, {"GEDIV_PORTA_URL": url, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"})
        amb.start()
        self.addCleanup(amb.stop)
        rede._IDENTIDADE.update(valor="identidade-teste", ate=float("inf"))
        self.addCleanup(rede._IDENTIDADE.clear)
        self.politica = rede.Politica(servidores=frozenset({"auniao.pb.gov.br"}), tentativas=1, pausa=0)

    def test_baixa_pela_porta_com_tamanho_do_site(self):
        r = rede.obter(FONTE + "/pdf", self.politica)
        self.assertEqual((r.status, r.corpo, r.content_length), (200, b"%PDF-1.7 abc", 12))

    def test_tamanho_menor_que_o_anunciado_pelo_site_e_truncado(self):
        with self.assertRaises(rede.ErroRede) as c:
            rede.obter(FONTE + "/curto", self.politica)
        self.assertEqual(c.exception.categoria, "TRUNCADO")

    def test_redirecionamento_segue_as_regras_do_robo(self):
        r = rede.obter(FONTE + "/velho", self.politica)
        self.assertEqual(r.redirecionamentos, [FONTE + "/pdf"])
        with self.assertRaises(rede.ErroRede) as c:
            rede.obter(FONTE + "/fora", self.politica)
        self.assertEqual(c.exception.categoria, "URL_NAO_PERMITIDA")

    def test_robots_e_consultado_em_cada_salto(self):
        vistos = []
        politica = rede.Politica(servidores=frozenset({"auniao.pb.gov.br"}), tentativas=1, pausa=0,
                                 autorizar=vistos.append)
        rede.obter(FONTE + "/velho", politica)
        self.assertEqual(vistos, [FONTE + "/velho", FONTE + "/pdf"])

    def test_recusa_do_site_continua_recusa(self):
        with self.assertRaises(rede.ErroRede) as c:
            rede.obter(FONTE + "/geo", self.politica)
        self.assertEqual(c.exception.categoria, "HTTP_403")
        self.assertTrue(c.exception.recusa)
        self.assertIn("GEOBLOQUEIO", str(c.exception))

    def test_falhas_da_propria_porta(self):
        with self.assertRaises(rede.ErroRede) as c:
            rede.obter(FONTE + "/lento", self.politica)
        self.assertEqual(c.exception.categoria, "TEMPO_ESGOTADO")
        rede._IDENTIDADE.update(valor="outra")
        with self.assertRaises(rede.ErroRede) as c:
            rede.obter(FONTE + "/pdf", self.politica)
        self.assertEqual(c.exception.categoria, "PORTA_RECUSOU")

    def test_sem_porta_nada_muda(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GEDIV_PORTA_URL")
            with mock.patch.object(rede._ABRIDOR, "open", side_effect=OSError("sem rede")) as aberto:
                with self.assertRaises(rede.ErroRede):
                    rede.obter(FONTE + "/pdf", self.politica)
            self.assertEqual(aberto.call_args.args[0].full_url, FONTE + "/pdf")


if __name__ == "__main__":
    unittest.main()
