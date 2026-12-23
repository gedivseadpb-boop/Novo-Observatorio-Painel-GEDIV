"""Assistente de uma vez só: cria o 1º usuário, gera e valida o painel e só envia com PUBLICAR digitado."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nuvem import assistente as A
from observatorio.nuvem import cloudflare as CF
from tests.test_nuvem_completo import completo

RAIZ = Path(__file__).resolve().parent.parent
PRELIMINAR = RAIZ / "publicacao" / "preliminar.json"


@unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
class TestConcluir(unittest.TestCase):
    def _rodar(self, respostas, usuarios=()):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        pasta = Path(t.name)
        (pasta / "nuvem").mkdir()
        (pasta / "nuvem" / "cloudflare.json").write_text(json.dumps({"projeto": "t", "kv_id": "k", "implantado_em": "x"}))
        (pasta / "nuvem" / "pimenta-senha.txt").write_text("p" * 40)

        def exportar(dados, saida, inicio, fim):
            (Path(dados) / "exportacao").mkdir(exist_ok=True)
            (Path(dados) / "exportacao" / "preliminar.json").write_bytes(PRELIMINAR.read_bytes())

        gravados, ditos = [], []
        entradas = iter(respostas)
        with mock.patch.object(CF, "_kv_gravar", lambda cfg, k, c: gravados.append(k)), \
             mock.patch.object(CF, "_kv_listar", lambda cfg, p: list(usuarios)), \
             mock.patch.object(CF, "gerar_completo", lambda d, *a: completo()), \
             mock.patch.object(A, "atalhos", lambda d: None), \
             mock.patch.object(A, "_abrir", lambda c: None), \
             mock.patch.object(CF, "implantar", lambda d: {}), \
             mock.patch.object(CF, "dominio", lambda d: {"dominio": CF.DOMINIO_PADRAO}):
            r = A.concluir(pasta, entrada=lambda _: next(entradas), senha_fn=lambda _: "senha-boa-12345",
                           mostrar=ditos.append, exportar=exportar)
        return r, gravados, "\n".join(ditos), pasta

    def test_sem_publicar_nada_vai_ao_ar(self):
        r, gravados, texto, pasta = self._rodar(["ylena", "Ylena", "nao"])
        self.assertEqual(r["situacao"], "NAO_ENVIADO")
        self.assertEqual(gravados, ["pagina:login.html", "usuario:ylena"])
        self.assertFalse(CF.configurado(pasta))
        self.assertIn("Decisões confirmadas", texto)

    def test_publicar_envia_e_libera_a_rotina(self):
        r, gravados, _, pasta = self._rodar(["PUBLICAR"], usuarios=["usuario:ylena"])
        self.assertEqual(r["situacao"], "ENVIADO")
        self.assertEqual(sorted(gravados), ["pagina:login.html", "painel:estado.json", "painel:index.html"])
        self.assertTrue(CF.configurado(pasta))


    def test_depois_do_primeiro_envio_nao_pergunta_de_novo(self):
        r, gravados, _, pasta = self._rodar(["PUBLICAR"], usuarios=["usuario:ylena"])
        cfg = json.loads((pasta / "nuvem" / "cloudflare.json").read_text())
        cfg["ultimo_envio_sha256"] = "outro"
        (pasta / "nuvem" / "cloudflare.json").write_text(json.dumps(cfg))
        self.assertTrue(CF.configurado(pasta))


class TestNome(unittest.TestCase):
    def test_nome_escolhido_no_login_e_no_painel(self):
        self.assertIn("<h1>Observatório de Dados da GEDIV</h1>", CF.pagina_login())
        if PRELIMINAR.is_file():
            html, _ = CF.montar_painel(json.loads(PRELIMINAR.read_text(encoding="utf-8")))
            self.assertIn("<title>Observatório de Dados da GEDIV</title>", html)
            self.assertNotIn("Observatório DOE", html)
            self.assertNotIn("Observatório de Dados GEDIV", html)


class TestAtalho(unittest.TestCase):
    def test_atalho_chama_o_menu(self):
        with tempfile.TemporaryDirectory() as t:
            alvo = A.atalhos(Path(t) / "dados", Path(t))
            texto = alvo.read_bytes().decode("utf-8")
            self.assertIn("observatorio.nuvem usuarios", texto)
            self.assertIn("\r\n", texto)


if __name__ == "__main__":
    unittest.main()
