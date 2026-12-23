"""CC-05 (23/12/2026): comandos da Cloudflare com um wrangler de mentira. Nada sai do computador. Dados FICTÍCIOS."""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import publico

RAIZ = Path(__file__).resolve().parent.parent
PRELIMINAR = RAIZ / "publicacao" / "preliminar.json"


class Conta:
    """Guarda projetos, armazenamentos, chaves e segredos como a Cloudflare; `recusar` faz um comando falhar."""

    def __init__(self):
        self.kv, self.espacos, self.projetos, self.segredos, self.ramos = {}, [], [], [], []
        self.recusar, self.cria = None, True

    def __call__(self, args, entrada=None, cwd=None):
        if self.recusar and self.recusar in " ".join(args):
            raise CF.ErroNuvem("a Cloudflare recusou o comando")
        op = tuple(args[:3])
        if op == ("kv", "key", "put"):
            self.kv[args[3]] = Path(args[args.index("--path") + 1]).read_text(encoding="utf-8")
        elif op == ("kv", "key", "delete"):
            del self.kv[args[3]]
        elif op == ("kv", "key", "list"):
            prefixo = args[args.index("--prefix") + 1]
            return "aviso do programa\n" + json.dumps([{"name": k} for k in self.kv if k.startswith(prefixo)])
        elif op == ("kv", "namespace", "list"):
            return "aviso do programa\n" + json.dumps(self.espacos)
        elif op == ("kv", "namespace", "create"):
            self.espacos += [{"id": f"kv{len(self.espacos)}", "title": args[3]}] if self.cria else []
        elif op == ("pages", "project", "list"):
            return json.dumps(self.projetos)
        elif op == ("pages", "project", "create"):
            self.projetos.append(args[3])
        elif op == ("pages", "secret", "put"):
            self.segredos.append((args[3], "preview" if "preview" in args else "main", entrada))
        elif op[:2] == ("pages", "deploy"):
            self.ramos.append(args[args.index("--branch") + 1])
        return ""


class ComConta(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.dados, self.conta = Path(t.name), Conta()
        alvo = mock.patch.object(CF, "_wrangler", self.conta); alvo.start(); self.addCleanup(alvo.stop)

    def config(self, **extra):
        CF._gravar_config(self.dados, {"projeto": "t", "kv_id": "k", "implantado_em": "x", **extra})

    def lida(self):
        return CF.ler_config(self.dados)


class Configurar(ComConta):
    def test_repetir_nao_duplica_nada_nem_troca_a_chave_de_sessao(self):
        r = CF.configurar(self.dados, "painel-teste")
        self.assertEqual("https://painel-teste.pages.dev", r["endereco_provisorio"])
        CF.configurar(self.dados, "outro-nome")
        self.assertEqual((1, ["painel-teste"], ["main", "main"]), (len(self.conta.espacos), self.conta.projetos, self.conta.ramos))
        self.assertEqual(1, sum(s[0] == "SEGREDO_SESSAO" for s in self.conta.segredos))
        pimentas = {s[2] for s in self.conta.segredos if s[0] == "PIMENTA_SENHA"}
        self.assertEqual({CF._pimenta(self.dados) + "\n"}, pimentas)
        self.assertFalse(CF.configurado(self.dados), "configurar não pode liberar o envio sozinho")
        self.assertNotIn("painel:index.html", self.conta.kv)

    def test_pasta_do_site_so_leva_o_programa(self):
        CF.configurar(self.dados)
        base = CF.pasta_nuvem(self.dados) / "implantacao"
        self.assertEqual({"site/_worker.js", "wrangler.toml"},
                         {p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()})

    def test_nome_de_projeto_invalido_ou_armazenamento_nao_criado(self):
        self.assertRaises(ValueError, CF.configurar, self.dados, "Nome Errado")
        with mock.patch.object(self.conta, "cria", False):
            self.assertRaisesRegex(CF.ErroNuvem, "armazenamento", CF.configurar, self.dados)
        self.assertIsNone(self.lida())

    def test_sem_configuracao_nada_roda(self):
        for f in (CF.implantar, CF.enviar, CF.staging, CF.usuario_listar, CF.dominio, CF.atualizar_login):
            with self.subTest(f.__name__):
                self.assertRaises(CF.ErroNuvem, f, self.dados)
        self.assertEqual(({}, []), (self.conta.kv, self.conta.ramos))

    def test_implantacao_recusada_nao_marca_como_implantado(self):
        self.config(implantado_em="antes")
        self.conta.recusar = "pages deploy"
        self.assertRaises(CF.ErroNuvem, CF.implantar, self.dados)
        self.assertEqual("antes", self.lida()["implantado_em"])


@unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
class Enviar(ComConta):
    def setUp(self):
        super().setUp()
        (self.dados / "exportacao").mkdir()
        (self.dados / "exportacao" / "preliminar.json").write_bytes(PRELIMINAR.read_bytes())
        self.meses = {r["date"][:7] for r in json.loads(PRELIMINAR.read_text(encoding="utf-8"))["rows"]}
        self.config(envio_liberado=True, ultimo_envio_sha256="anterior")
        self.conta.kv.update({"painel:index.html": "ANTERIOR", "painel:estado.json": "ANTERIOR"})

    def enviar(self, meses=None):
        with mock.patch.object(publico, "meses_aprovados", return_value=self.meses if meses is None else meses):
            return CF.enviar(self.dados)

    def test_um_mes_sem_aprovacao_barra_o_envio_inteiro(self):
        antes = (dict(self.conta.kv), self.lida())
        for meses in (set(), self.meses - {max(self.meses)}):
            self.assertRaisesRegex(CF.ErroNuvem, "não aprovado", self.enviar, meses)
        self.assertEqual(antes, (self.conta.kv, self.lida()))

    def test_sem_pacote_gerado(self):
        (self.dados / "exportacao" / "preliminar.json").unlink()
        self.assertRaisesRegex(CF.ErroNuvem, "ainda não foi gerado", self.enviar)
        self.assertEqual("ANTERIOR", self.conta.kv["painel:index.html"])

    def test_painel_recusado_mantem_o_anterior_e_a_proxima_vez_reenvia(self):
        self.conta.recusar = "painel:index.html"
        self.assertRaises(CF.ErroNuvem, self.enviar)
        self.assertEqual(("ANTERIOR", "anterior"), (self.conta.kv["painel:index.html"], self.lida()["ultimo_envio_sha256"]))
        self.conta.recusar = None
        self.assertEqual("ENVIADO", self.enviar()["situacao"])
        self.assertIn("GEDIV_PRELIMINAR=true", self.conta.kv["painel:index.html"])
        self.assertEqual("SEM_MUDANCA", self.enviar()["situacao"])

    def test_versao_de_teste_nao_toca_no_painel_oficial(self):
        pacote = json.loads(PRELIMINAR.read_text(encoding="utf-8"))
        with mock.patch.object(CF, "gerar_completo", return_value=pacote):
            self.assertTrue(CF.staging(self.dados)["segredos_de_teste_criados"])
            self.assertFalse(CF.staging(self.dados)["segredos_de_teste_criados"])
        self.assertEqual(("ANTERIOR", "ANTERIOR"), (self.conta.kv["painel:index.html"], self.conta.kv["painel:estado.json"]))
        self.assertIn("VERSÃO DE TESTE", self.conta.kv["staging:index.html"])
        self.assertEqual({"staging"}, set(self.conta.ramos))
        self.assertEqual("anterior", self.lida()["ultimo_envio_sha256"])
        self.assertRaises(CF.ErroNuvem, CF.com_faixa_teste, "<p>sem corpo</p>")


class Usuarios(ComConta):
    def test_criar_listar_remover_sem_guardar_a_senha(self):
        self.config()
        CF.usuario_criar(self.dados, " Pessoa.Teste ", "Pessoa Teste", "senha-ficticia-1")
        self.assertEqual(["pessoa.teste"], CF.usuario_listar(self.dados)["usuarios"])
        self.assertNotIn("senha-ficticia-1", json.dumps(self.conta.kv))
        CF.usuario_remover(self.dados, "PESSOA.TESTE")
        self.assertEqual([], CF.usuario_listar(self.dados)["usuarios"])

    def test_entrada_invalida_nao_grava(self):
        self.config()
        self.assertRaises(ValueError, CF.usuario_criar, self.dados, "a b", "X", "senha-ficticia-1")
        self.assertRaises(ValueError, CF.usuario_criar, self.dados, "pessoa", "X", "curta")
        with mock.patch.object(CF.getpass, "getpass", side_effect=["senha-ficticia-1", "senha-ficticia-2"]):
            self.assertRaisesRegex(ValueError, "não conferem", CF.usuario_criar, self.dados, "pessoa", "X")
        self.assertEqual({}, self.conta.kv)


class Dominio(ComConta):
    def ligar(self, respostas):
        self.config()
        self.pedidos = []

        def api(token, metodo, caminho, corpo=None):
            self.pedidos.append((metodo, caminho))
            return respostas[metodo, caminho.rsplit("/", 1)[1]]
        with mock.patch.object(CF, "_token_wrangler", return_value="ficticio"), mock.patch.object(CF, "_api", api):
            return CF.dominio(self.dados, "teste.exemplo")

    def test_ligar_repetir_e_recusa(self):
        contas = {("GET", "accounts"): {"result": [{"id": "c"}]}}
        recusa = {"success": False, "errors": [{"message": "motivo"}]}
        ok = {"success": True, "result": {"status": "active"}}
        self.assertEqual("active", self.ligar({**contas, ("POST", "domains"): ok})["estado"])
        self.assertEqual("t.pages.dev", self.ligar({**contas, ("POST", "domains"): recusa,
                                                    ("GET", "teste.exemplo"): ok})["cname_no_registro_br"])
        with self.assertRaisesRegex(CF.ErroNuvem, "motivo"):
            self.ligar({**contas, ("POST", "domains"): recusa, ("GET", "teste.exemplo"): recusa})
        self.assertNotIn("dominio", self.lida())
        with self.assertRaisesRegex(CF.ErroNuvem, "conta"):
            self.ligar({("GET", "accounts"): {}})

    def test_credencial_do_wrangler_e_resposta_de_erro(self):
        arq = self.dados / ".wrangler" / "config" / "default.toml"
        ambiente = {"XDG_CONFIG_HOME": str(self.dados), "APPDATA": str(self.dados)}
        with mock.patch.dict(os.environ, ambiente), mock.patch.object(Path, "home", return_value=self.dados / "casa"):
            self.assertRaisesRegex(CF.ErroNuvem, "login do wrangler", CF._token_wrangler)
            arq.parent.mkdir(parents=True)
            arq.write_text('oauth_token = "ficticio"\n', encoding="utf-8")
            self.assertEqual("ficticio", CF._token_wrangler())
        erro = urllib.error.HTTPError("u", 502, "x", {}, None)
        erro.read = lambda: b"<html>"
        with mock.patch.object(CF.urllib.request, "urlopen", side_effect=erro):
            self.assertEqual("HTTP 502", CF._api("t", "GET", "/x")["errors"][0]["message"])


class Programa(unittest.TestCase):
    def test_comando_recusado_ou_node_ausente_vira_aviso_claro(self):
        with mock.patch.object(CF, "_npx", return_value=sys.executable):      # o Python não conhece "--yes": termina com erro
            self.assertRaisesRegex(CF.ErroNuvem, "recusou o comando whoami", CF._wrangler, ["whoami"])
        with mock.patch.object(CF.shutil, "which", return_value=None):
            self.assertRaisesRegex(CF.ErroNuvem, "Node.js", CF._wrangler, ["whoami"])

    def test_o_arquivo_temporario_do_painel_e_apagado_mesmo_com_recusa(self):
        vistos = []

        def recusa(args, **k):
            vistos.append(Path(args[args.index("--path") + 1])); self.assertTrue(vistos[0].is_file())
            raise CF.ErroNuvem("x")
        with mock.patch.object(CF, "_wrangler", recusa):
            self.assertRaises(CF.ErroNuvem, CF._kv_gravar, {"kv_id": "k"}, "c", "conteúdo")
        self.assertFalse(vistos[0].exists())


if __name__ == "__main__":
    unittest.main()
