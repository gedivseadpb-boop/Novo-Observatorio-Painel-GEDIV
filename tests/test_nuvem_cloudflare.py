"""Painel na Cloudflare (D-47): senha igual à do _worker.js, painel validado, envio só depois do primeiro manual."""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import preliminar as P

RAIZ = Path(__file__).resolve().parent.parent
PRELIMINAR = RAIZ / "publicacao" / "preliminar.json"


class TestSenha(unittest.TestCase):
    def test_mesmo_hash_do_worker(self):
        # vetor calculado pelo Web Crypto (mesma conta do nuvem/cloudflare/_worker.js)
        self.assertEqual(CF.hash_senha("pimenta-fixa", "senha-correta-123", bytes([7] * 16)),
                         "lD3wEQ92XgUQIqplW/83PKYK2/3jjqLz+dCqFW2n4zs=")

    def test_registro_nunca_guarda_senha(self):
        reg = CF.registro_usuario("p", "Maria", "senha-correta-123")
        self.assertNotIn("senha-correta-123", json.dumps(reg))
        self.assertEqual(reg["iteracoes"], CF.ITERACOES)
        self.assertTrue(reg["ativo"])

    def test_senha_curta_recusada(self):
        with self.assertRaises(ValueError):
            CF.registro_usuario("p", "Maria", "curta")

    def test_worker_usa_os_mesmos_parametros(self):
        js = (RAIZ / "nuvem" / "cloudflare" / "_worker.js").read_text(encoding="utf-8")
        self.assertIn('hash: "SHA-256"', js)
        self.assertIn("PBKDF2", js)
        self.assertIn(str(CF.ITERACOES), js)
        self.assertIn("HttpOnly; Secure; SameSite=Strict", js)
        # nenhum dado embutido no programa do site
        for padrao, motivo in P.PROIBIDOS:
            self.assertIsNone(padrao.search(js), motivo)


class TestPaginas(unittest.TestCase):
    def test_login_com_logomarca_original(self):
        html = CF.pagina_login()
        aprovado = CF.HTML_APROVADO.read_text(encoding="utf-8")
        logo = re.search(r'<img src="data:image/png;base64,[^"]+" alt="Governo da Para[ií]ba">', aprovado).group(0)
        self.assertIn(logo, html)
        self.assertEqual(html.count("{{ERRO}}"), 1)
        self.assertIn('action="/login"', html)

    @unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
    def test_painel_validado_com_botao_sair(self):
        pre = json.loads(PRELIMINAR.read_text(encoding="utf-8"))
        html, estado = CF.montar_painel(pre)
        self.assertEqual(html.count('id="sairNuvem"'), 1)
        self.assertIn("window.GEDIV_PRELIMINAR=true", html)
        self.assertEqual(json.loads(estado)["registros_agregados"], len(pre["rows"]))

    def test_painel_recusa_outro_eixo(self):
        pre = {"estado": "PRELIMINAR", "periodo": {"inicio": "2026-11-01", "fim": "2026-11-02"}, "rows": [
            {"id": "x", "date": "2026-11-01", "axis": "vacancia"}]}
        with self.assertRaises(Exception):
            CF.montar_painel(pre)


class TestEnvio(unittest.TestCase):
    def _cfg(self, pasta, **extra):
        (pasta / "nuvem").mkdir()
        (pasta / "nuvem" / "cloudflare.json").write_text(json.dumps({
            "projeto": "t", "kv_id": "k", "implantado_em": "2026-12-02", **extra}), encoding="utf-8")

    def test_rotina_so_envia_depois_do_primeiro_manual(self):
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t)
            self._cfg(pasta)
            self.assertFalse(CF.configurado(pasta))
            with self.assertRaises(CF.ErroNuvem):
                CF.enviar(pasta)                     # envio automático antes do "pode publicar": recusado

    @unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
    def test_envio_manual_libera_e_nao_repete(self):
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t)
            self._cfg(pasta)
            (pasta / "exportacao").mkdir()
            (pasta / "exportacao" / "preliminar.json").write_bytes(PRELIMINAR.read_bytes())
            gravados = []
            with mock.patch.object(CF, "_kv_gravar", lambda cfg, chave, conteudo: gravados.append(chave)):
                with mock.patch("observatorio.operacao.publico.meses_aprovados", return_value=set()):
                    self.assertRaisesRegex(CF.ErroNuvem, "não aprovado", CF.enviar, pasta, liberar=True)
                self.assertEqual([], gravados)       # sem mês aprovado, nem o envio manual sai
            with mock.patch.object(CF, "_kv_gravar", lambda cfg, chave, conteudo: gravados.append(chave)), \
                 mock.patch("observatorio.operacao.publico.meses_aprovados", lambda *a: {r["date"][:7] for r in json.loads(PRELIMINAR.read_text(encoding="utf-8"))["rows"]}):
                r = CF.enviar(pasta, liberar=True)
                self.assertEqual(r["situacao"], "ENVIADO")
                self.assertEqual(sorted(gravados), ["painel:estado.json", "painel:index.html"])
                self.assertTrue(CF.configurado(pasta))
                self.assertEqual(CF.enviar(pasta)["situacao"], "SEM_MUDANCA")
            self.assertEqual(len(gravados), 2)


if __name__ == "__main__":
    unittest.main()
