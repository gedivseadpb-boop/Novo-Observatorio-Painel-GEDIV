"""Versão de TESTE (staging) atrás do mesmo login: só chaves staging:*, deploy só no ramo staging, liberações do painel
oficial intactas, faixa de aviso sem mexer no cabeçalho, e o _worker.js separando os dois endereços."""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nuvem import __main__ as CLI
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao.preliminar import Recusado

from tests.test_nuvem_completo import PRELIMINAR, completo

try:
    import tomllib                     # Python 3.11+
except ImportError:                    # pragma: no cover - Python 3.10
    tomllib = None

RAIZ = Path(__file__).resolve().parent.parent
COMMIT_ANTERIOR = "6dfa332"            # último _worker.js antes do endereço de teste (painel oficial no ar)
OFICIAIS = {"envio_liberado": True, "completo_liberado": True, "ultimo_envio_sha256": "abc123",
            "ultimo_envio_em": "2026-12-02T12:00:00+00:00", "implantado_em": "2026-12-02T11:00:00+00:00"}


def _pasta(case, **cfg) -> Path:
    t = tempfile.TemporaryDirectory()
    case.addCleanup(t.cleanup)
    pasta = Path(t.name)
    (pasta / "nuvem").mkdir()
    (pasta / "nuvem" / "cloudflare.json").write_text(json.dumps({"projeto": "observatorio-gediv-pb", "kv_id": "kv123",
                                                                 **cfg}), encoding="utf-8")
    (pasta / "nuvem" / "pimenta-senha.txt").write_text("pimenta-do-pc", encoding="utf-8")
    return pasta


@unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
class TestStaging(unittest.TestCase):
    def _rodar(self, pasta, pacote=None):
        gravado, comandos = {}, []
        self.gravado, self.comandos = gravado, comandos

        def wrangler(args, entrada=None, cwd=None):
            comandos.append({"args": list(args), "entrada": entrada, "cwd": cwd})
            return ""
        with mock.patch.object(CF, "_kv_gravar", lambda cfg, k, v: gravado.__setitem__(k, v)), \
             mock.patch.object(CF, "_wrangler", wrangler), \
             mock.patch.object(CF, "gerar_completo", lambda d, *a: pacote or completo()):
            r = CF.staging(pasta)
        return r, gravado, comandos

    def test_so_chaves_de_teste_e_deploy_no_ramo_staging(self):
        pasta = _pasta(self, **OFICIAIS)
        antes = json.loads((pasta / "nuvem" / "cloudflare.json").read_text(encoding="utf-8"))
        r, gravado, comandos = self._rodar(pasta)
        self.assertEqual(sorted(gravado), ["staging:estado.json", "staging:index.html"])
        deploys = [c["args"] for c in comandos if c["args"][:2] == ["pages", "deploy"]]
        self.assertEqual(len(deploys), 1)
        self.assertEqual(deploys[0][deploys[0].index("--branch") + 1], "staging")
        self.assertNotIn("main", deploys[0])
        self.assertEqual(r["endereco"], "https://staging.observatorio-gediv-pb.pages.dev")
        depois = json.loads((pasta / "nuvem" / "cloudflare.json").read_text(encoding="utf-8"))
        for chave, valor in antes.items():          # nenhuma liberação nem marca do painel oficial muda
            self.assertEqual(depois[chave], valor, chave)
        self.assertTrue(depois["staging_configurado"])

    def test_nao_libera_nada_quando_o_oficial_ainda_nao_foi_liberado(self):
        pasta = _pasta(self, implantado_em="x")
        self._rodar(pasta)
        cfg = json.loads((pasta / "nuvem" / "cloudflare.json").read_text(encoding="utf-8"))
        for chave in ("envio_liberado", "completo_liberado", "ultimo_envio_sha256"):
            self.assertNotIn(chave, cfg)
        self.assertFalse(CF.configurado(pasta))     # a rotina continua sem enviar sozinha

    def test_faixa_de_teste_sem_mexer_no_cabecalho(self):
        pasta = _pasta(self, **OFICIAIS)
        _, gravado, _ = self._rodar(pasta)
        html = gravado["staging:index.html"]
        oficial, estado = CF.montar_painel(completo())
        self.assertEqual(html.count("VERSÃO DE TESTE — não é o painel oficial"), 1)
        self.assertIn('<body class="estado-preliminar estado-publico">' + CF.FAIXA_TESTE, html)
        self.assertEqual(html.replace(CF.FAIXA_TESTE, "", 1), oficial)   # todo o resto byte a byte igual
        sem_hora = lambda t: {k: v for k, v in json.loads(t).items() if k != "gerado_em"}
        self.assertEqual(sem_hora(gravado["staging:estado.json"]), sem_hora(estado))
        for cor in ("#fff3e6", "#f7d6ad", "#99540a"):  # só cores que o painel aprovado já usa
            self.assertIn(cor, CF.HTML_APROVADO.read_text(encoding="utf-8"))
        self.assertEqual(html.count('id="sairNuvem"'), 1)

    def test_segredos_do_preview_uma_vez_so(self):
        pasta = _pasta(self, **OFICIAIS)
        _, _, comandos = self._rodar(pasta)
        segredos = [c for c in comandos if c["args"][:3] == ["pages", "secret", "put"]]
        self.assertEqual([c["args"][3] for c in segredos], ["PIMENTA_SENHA", "SEGREDO_SESSAO"])
        for c in segredos:
            self.assertEqual(c["args"][c["args"].index("--env") + 1], "preview")
        self.assertEqual(segredos[0]["entrada"], "pimenta-do-pc\n")   # a mesma pimenta: as mesmas senhas valem
        self.assertGreater(len(segredos[1]["entrada"].strip()), 40)
        ordem = [c["args"][1] for c in comandos]
        self.assertLess(ordem.index("secret"), ordem.index("deploy"))  # segredos antes do deploy
        _, _, comandos2 = self._rodar(pasta)                           # segunda vez: não repete
        self.assertFalse([c for c in comandos2 if c["args"][:2] == ["pages", "secret"]])
        self.assertEqual(len([c for c in comandos2 if c["args"][:2] == ["pages", "deploy"]]), 1)

    @unittest.skipIf(tomllib is None, "Python sem tomllib")
    def test_wrangler_toml_da_ao_preview_o_mesmo_armazenamento(self):
        pasta = _pasta(self, **OFICIAIS)
        _, _, comandos = self._rodar(pasta)
        toml = tomllib.loads((comandos[-1]["cwd"] / "wrangler.toml").read_text(encoding="utf-8"))
        self.assertEqual(toml["name"], "observatorio-gediv-pb")
        self.assertEqual(toml["kv_namespaces"], [{"binding": "GEDIV", "id": "kv123"}])
        self.assertEqual(toml["env"]["preview"]["kv_namespaces"], [{"binding": "GEDIV", "id": "kv123"}])
        self.assertNotIn("production", toml["env"])
        site = comandos[-1]["cwd"] / "site"
        self.assertEqual(sorted(p.name for p in site.iterdir()), ["_worker.js"])   # nenhum dado vai no deploy

    def test_pacote_recusado_nada_sai(self):
        pasta = _pasta(self, **OFICIAIS)
        pac = completo()
        pac["rows"][0]["registration"] = "123.456-7"
        with self.assertRaises(Recusado):
            self._rodar(pasta, pac)
        self.assertEqual(self.gravado, {})             # validação antes de qualquer envio
        self.assertEqual(self.comandos, [])
        self.assertNotIn("staging_configurado", json.loads((pasta / "nuvem" / "cloudflare.json").read_text()))

    def test_comando_mostra_endereco_e_mesmo_login(self):
        pasta = _pasta(self, **OFICIAIS)
        saida_txt = io.StringIO()
        with mock.patch.object(CF, "_kv_gravar", lambda *a: None), \
             mock.patch.object(CF, "_wrangler", lambda *a, **k: ""), \
             mock.patch.object(CF, "gerar_completo", lambda d, *a: completo()), \
             contextlib.redirect_stdout(saida_txt):
            rc = CLI.main(["staging", "--dados", str(pasta)])
        self.assertEqual(rc, 0)
        texto = saida_txt.getvalue()
        self.assertIn("Versão de teste no ar: https://staging.observatorio-gediv-pb.pages.dev", texto)
        self.assertIn("Entre com o mesmo usuário e a mesma senha do painel oficial", texto)

    def test_sem_configuracao_recusa(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        with self.assertRaises(CF.ErroNuvem):
            CF.staging(t.name)


class TestRotinaNuncaChamaStaging(unittest.TestCase):
    def test_rotina_e_envio_nao_usam_o_teste(self):
        for arq in ("observatorio/operacao/rotina.py", "observatorio/operacao/__main__.py"):
            texto = (RAIZ / arq).read_text(encoding="utf-8")
            self.assertNotIn("staging", texto.lower(), arq)
        import inspect
        self.assertNotIn("staging", inspect.getsource(CF.enviar))
        self.assertNotIn("staging", inspect.getsource(CF.implantar))


@unittest.skipUnless(shutil.which("node"), "sem Node.js")
class TestWorker(unittest.TestCase):
    def test_worker_oficial_e_teste(self):
        env = dict(os.environ)
        with tempfile.TemporaryDirectory() as t:
            anterior = subprocess.run(["git", "show", f"{COMMIT_ANTERIOR}:nuvem/cloudflare/_worker.js"], cwd=RAIZ,
                                      capture_output=True, text=True, encoding="utf-8")
            if anterior.returncode == 0:             # compara o endereço oficial com o programa que está no ar
                (Path(t) / "anterior.js").write_text(anterior.stdout, encoding="utf-8")
                env["GEDIV_WORKER_ANTERIOR"] = str(Path(t) / "anterior.js")
            r = subprocess.run(["node", "--test", str(RAIZ / "tests" / "test_worker_nuvem.mjs")], cwd=RAIZ, env=env,
                               capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        self.assertIn("# fail 0", r.stdout)
        if anterior.returncode == 0:
            self.assertIn("# skipped 0", r.stdout)


if __name__ == "__main__":
    unittest.main()
