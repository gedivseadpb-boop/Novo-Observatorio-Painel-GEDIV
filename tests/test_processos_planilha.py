"""Seção Processos: planilha Excel diária, acumulativa, auditada, com login e senha na importação. Dados FICTÍCIOS."""
from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from observatorio.nucleo.banco import Banco
from observatorio.painel.exportacao import xlsx
from observatorio.processos import planilha as P
from observatorio.web.contas import Contas
from observatorio.web.servidor import criar_servidor
from tests.test_republicacao import ORIGINAL, banco_com

CAB = ["Nº do Processo", "Data de Entrada", "Nome do Servidor", "Matrícula", "Órgão", "Cargo", "Assunto", "Status", "Observação interna"]


def planilha(linhas, cab=CAB) -> bytes:
    return xlsx({"Processos": [cab] + linhas})


class TesteImportacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.rep = P.Processos(Path(self.tmp.name) / P.ARQUIVO_BANCO)

    def test_importa_reconhece_sinonimos_data_do_excel_e_guarda_colunas_extras(self):
        conteudo = planilha([
            ["SAD-PSE-2099/90001", "45000", "PESSOA FICTICIA UM", "900001-1", "ORGAO FICTICIO", "AGENTE", "Progressão", "Em análise", "nota a"],
            ["SAD-PSE-2099/90002", "05/03/2099", "PESSOA FICTICIA DOIS", "900002-2", "", "", "Abono", "", ""],
        ])
        r = self.rep.importar(conteudo, "dia1.xlsx", "Analista Ficticia (analista)")
        self.assertEqual((r["situacao"], r["novos"], r["atualizados"], r["recusadas"], r["total_acumulado"]), ("IMPORTADO", 2, 0, 0, 2))
        self.assertIn("Observação interna", r["colunas_extras"])
        itens = {i["numero"]: i for i in self.rep.listar()["itens"]}
        self.assertEqual(itens["SAD-PSE-2099/90001"]["data_entrada"], "2023-03-15")      # número de série do Excel
        self.assertEqual(itens["SAD-PSE-2099/90002"]["data_entrada"], "2099-03-05")
        self.assertEqual(itens["SAD-PSE-2099/90001"]["extras"], {"Observação interna": "nota a"})
        self.assertTrue(all(i["novo"] for i in itens.values()))

    def test_acumula_sem_duplicar_atualiza_so_o_preenchido_e_mantem_quem_sumiu(self):
        self.rep.importar(planilha([["SAD-PSE-2099/90001", "01/03/2099", "PESSOA FICTICIA UM", "900001-1", "", "", "", "Em análise", ""],
                                    ["SAD-PSE-2099/90002", "02/03/2099", "PESSOA FICTICIA DOIS", "900002-2", "", "", "", "Em análise", ""]]),
                          "dia1.xlsx", "analista")
        # dia 2: 90001 muda de situação (e vem com a célula de servidor vazia), 90002 não aparece, 90003 é novo
        r = self.rep.importar(planilha([["sad-pse-2099/90001", "", "", "", "", "", "", "Deferido", ""],
                                        ["SAD-PSE-2099/90003", "03/03/2099", "PESSOA FICTICIA TRES", "900003-3", "", "", "", "Novo", ""]]),
                              "dia2.xlsx", "analista")
        self.assertEqual((r["novos"], r["atualizados"], r["total_acumulado"]), (1, 1, 3))
        itens = {i["numero"]: i for i in self.rep.listar()["itens"]}
        self.assertEqual(itens["SAD-PSE-2099/90001"]["situacao"], "Deferido")
        self.assertEqual(itens["SAD-PSE-2099/90001"]["servidor"], "PESSOA FICTICIA UM")      # vazio não apaga
        self.assertIn("SAD-PSE-2099/90002", itens)                                          # continua acumulado
        self.assertEqual([i["numero"] for i in self.rep.listar()["itens"] if i["novo"]], ["SAD-PSE-2099/90003"])
        with self.rep._con() as con:
            hist = [(h["campo"], h["anterior"], h["novo"]) for h in con.execute("SELECT * FROM processo_historico")]
        self.assertEqual(hist, [("situacao", "Em análise", "Deferido")])
        self.assertEqual(self.rep.resumo()["total"], 3)

    def test_mesmo_arquivo_nao_e_importado_duas_vezes(self):
        c = planilha([["SAD-PSE-2099/90001", "", "", "", "", "", "", "", ""]])
        self.assertEqual(self.rep.importar(c, "a.xlsx", "analista")["situacao"], "IMPORTADO")
        self.assertEqual(self.rep.importar(c, "a.xlsx", "analista")["situacao"], "JA_IMPORTADO")
        self.assertEqual(self.rep.resumo()["importacoes"], 1)

    def test_linhas_sem_processo_repetidas_e_data_invalida_viram_avisos(self):
        r = self.rep.importar(planilha([
            ["SAD-PSE-2099/90001", "data errada", "PESSOA FICTICIA UM", "", "", "", "", "", ""],
            ["SAD-PSE-2099/90001", "", "", "900001-1", "", "", "", "", ""],
            ["", "01/01/2099", "PESSOA SEM PROCESSO", "", "", "", "", "", ""]]), "a.xlsx", "analista")
        self.assertEqual((r["novos"], r["recusadas"], r["repetidas_no_arquivo"], r["total_acumulado"]), (1, 1, 1, 1))
        self.assertTrue(any("data de entrada fora do formato" in a for a in r["avisos"]))
        item = self.rep.listar()["itens"][0]
        self.assertEqual((item["matricula"], item["data_entrada"]), ("900001-1", "data errada"))

    def test_planilha_sem_coluna_de_processo_ou_ilegivel_e_recusada(self):
        with self.assertRaises(P.PlanilhaInvalida):
            self.rep.importar(planilha([["PESSOA FICTICIA UM"]], cab=["Nome"]), "a.xlsx", "analista")
        with self.assertRaises(P.PlanilhaInvalida):
            self.rep.importar(b"isto nao e uma planilha", "a.xlsx", "analista")
        with self.assertRaises(P.PlanilhaInvalida):
            self.rep.importar(planilha([]), "vazia.xlsx", "analista")

    def test_csv_com_ponto_e_virgula_e_busca_e_filtro(self):
        csv = ("Processo;Servidor;Situação\nSAD-PSE-2099/90001;PESSOA FICTICIA UM;Em análise\n"
               "SAD-PSE-2099/90002;PESSOA FICTICIA DOIS;Deferido\n").encode("utf-8")
        r = self.rep.importar(csv, "dia.csv", "analista")
        self.assertEqual(r["novos"], 2)
        self.assertEqual([i["numero"] for i in self.rep.listar(busca="dois")["itens"]], ["SAD-PSE-2099/90002"])
        self.assertEqual([i["numero"] for i in self.rep.listar(busca="2099 90001")["itens"]], ["SAD-PSE-2099/90001"])
        self.assertEqual(self.rep.listar(situacao="Deferido")["total_filtrado"], 1)

    def test_modelo_xlsx_e_vazio_e_importavel_quando_preenchido(self):
        from observatorio.operacao.revisao_planilha import ler_xlsx
        import io
        linhas = ler_xlsx(io.BytesIO(P.modelo_xlsx()))
        self.assertEqual(linhas, [[P.ROTULOS[c] for c in P.CAMPOS]])
        with self.assertRaises(P.PlanilhaInvalida):
            self.rep.importar(P.modelo_xlsx(), "modelo.xlsx", "analista")                    # modelo vazio não importa nada

    def test_liga_o_processo_ao_que_o_diario_oficial_ja_publicou(self):
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11")])
        self.addCleanup(tmp.cleanup)
        doe = P.publicacoes_do_doe(banco)
        banco.fechar()
        self.rep.importar(planilha([["SAD-PSE-2026/90001", "", "", "", "", "", "", "", ""],
                                    ["SAD-PSE-2026/99999", "", "", "", "", "", "", "", ""]]), "a.xlsx", "analista")
        self.assertEqual(self.rep.resumo(set(doe))["publicados_no_doe"], 1)
        itens = {i["numero"]: i for i in self.rep.listar(publicados=doe)["itens"]}
        self.assertTrue(itens["SAD-PSE-2026/90001"]["doe"][0]["resenha"].startswith("Resenha 174"))
        self.assertEqual(itens["SAD-PSE-2026/99999"]["doe"], [])


class TesteServidorComLoginESenha(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        pasta = Path(self.tmp.name)
        Banco(pasta / "observatorio.sqlite3").fechar()
        contas = Contas(pasta / "contas.sqlite3")
        contas.criar("admin.ficticia", "Admin Ficticia", "SenhaAdmin#2099", papel="admin")
        contas.criar("gerente.ficticio", "Gerente Ficticio", "SenhaGerente#2099")
        self.srv = criar_servidor(pasta, None, "127.0.0.1", 0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.pasta = pasta

    def _req(self, caminho, corpo=None, token=None):
        h = {"Content-Type": "application/json"} if corpo is not None else {}
        if token:
            h["Authorization"] = f"Bearer {token}"
        req = Request(self.base + caminho, data=json.dumps(corpo).encode() if corpo is not None else None, headers=h,
                      method="POST" if corpo is not None else "GET")
        try:
            with urlopen(req) as r:
                bruto = r.read()
                return r.status, (json.loads(bruto) if r.headers.get("Content-Type", "").startswith("application/json") else bruto)
        except HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def _entrar(self, usuario, senha):
        return self._req("/api/login", {"usuario": usuario, "senha": senha, "modo_token": True})[1]["token"]

    def _corpo_importacao(self, usuario, senha, conteudo=None):
        conteudo = conteudo or planilha([["SAD-PSE-2099/90001", "01/03/2099", "PESSOA FICTICIA UM", "900001-1", "", "", "Progressão", "Em análise", ""]])
        return {"usuario": usuario, "senha": senha, "nome_arquivo": "dia.xlsx", "conteudo_base64": base64.b64encode(conteudo).decode()}

    def test_publico_nao_ve_nem_importa(self):
        self.assertEqual(self._req("/api/processos")[0], 401)
        self.assertEqual(self._req("/api/processos/modelo.xlsx")[0], 401)
        self.assertEqual(self._req("/api/admin/processos/importar", self._corpo_importacao("admin.ficticia", "SenhaAdmin#2099"))[0], 401)

    def test_gerencia_comum_ve_a_lista_mas_nao_importa(self):
        t = self._entrar("gerente.ficticio", "SenhaGerente#2099")
        status, j = self._req("/api/processos", token=t)
        self.assertEqual(status, 200)
        self.assertFalse(j["pode_importar"])
        self.assertEqual(self._req("/api/admin/processos/importar", self._corpo_importacao("gerente.ficticio", "SenhaGerente#2099"), t)[0], 403)
        status, modelo = self._req("/api/processos/modelo.xlsx", token=t)
        self.assertEqual(status, 200)
        self.assertTrue(modelo.startswith(b"PK"))

    def test_importacao_exige_senha_de_novo_da_mesma_conta_e_fica_na_auditoria(self):
        t = self._entrar("admin.ficticia", "SenhaAdmin#2099")
        self.assertTrue(self._req("/api/processos", token=t)[1]["pode_importar"])
        # senha errada, e senha de OUTRA conta com o nome de outro usuário: recusadas
        self.assertEqual(self._req("/api/admin/processos/importar", self._corpo_importacao("admin.ficticia", "senhaerrada123"), t)[0], 401)
        self.assertEqual(self._req("/api/admin/processos/importar", self._corpo_importacao("gerente.ficticio", "SenhaGerente#2099"), t)[0], 401)
        self.assertEqual(self._req("/api/processos", token=t)[1]["resumo"]["total"], 0)             # nada entrou
        # senha certa: importa
        corpo_ok = self._corpo_importacao("admin.ficticia", "SenhaAdmin#2099")
        status, r = self._req("/api/admin/processos/importar", corpo_ok, t)
        self.assertEqual((status, r["novos"], r["total_acumulado"]), (200, 1, 1))
        j = self._req("/api/processos", token=t)[1]
        self.assertEqual(j["resumo"]["ultima_importacao"]["autor"], "Admin Ficticia (admin.ficticia)")
        self.assertEqual(j["itens"][0]["numero"], "SAD-PSE-2099/90001")
        self.assertEqual(self._req("/api/processos?busca=nada-encontrado", token=t)[1]["total_filtrado"], 0)
        acoes = [a["acao"] for a in self._req("/api/auditoria", token=t)[1]["trilha"]]
        self.assertIn("IMPORTAR_PROCESSOS", acoes)
        self.assertEqual(acoes.count("IMPORTACAO_PROCESSOS_NEGADA"), 2)
        # reenviar o mesmo arquivo não duplica
        status, r2 = self._req("/api/admin/processos/importar", corpo_ok, t)
        self.assertEqual((status, r2["situacao"]), (200, "JA_IMPORTADO"))

    def test_planilha_invalida_volta_422_sem_alterar_nada(self):
        t = self._entrar("admin.ficticia", "SenhaAdmin#2099")
        status, r = self._req("/api/admin/processos/importar",
                              self._corpo_importacao("admin.ficticia", "SenhaAdmin#2099", planilha([["x"]], cab=["Nome"])), t)
        self.assertEqual(status, 422)
        self.assertIn("coluna do número do processo", r["erro"])


class TesteHtmlDoPainel(unittest.TestCase):
    def test_painel_tem_cartao_janela_e_importacao_com_senha(self):
        html = (Path(__file__).resolve().parents[1] / "observatorio" / "web" / "unificado" / "index.html").read_text(encoding="utf-8")
        for trecho in ("kpiProcPlan", "kpiProcUpload", 'id="procDialog"', 'aria-labelledby="procDialogTitle"', 'id="procImportDialog"',
                       'id="procImpUser"', 'id="procImpPass"', "/api/admin/processos/importar", "/api/processos/modelo.xlsx"):
            self.assertIn(trecho, html)
        self.assertNotIn('id="procAbrirImport"', html)

    def test_subtitulo_e_ordem_dos_cartoes(self):
        import re
        html = (Path(__file__).resolve().parents[1] / "observatorio" / "web" / "unificado" / "index.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Observatório de Dados GEDIV</h1><p>Eixos Operacionais Progressões e Tempo de Serviço</p>", html)
        self.assertNotIn("Publicações, progressões e tempo de serviço", html)
        m = re.search(r'<section class="kpis" id="kpis"[^>]*>(.*?)</section>', html, re.S)
        self.assertIsNotNone(m)
        ordem_estatica = re.findall(r'data-card="([^"]+)"', m.group(1))
        self.assertEqual(ordem_estatica, ["resenhas", "deferidos", "indeferidos", "decisions", "refeitos", "semEfeito", "processes"])
        self.assertIn("const resCard=k.querySelector('[data-card=\"resenhas\"]');", html)
        self.assertIn("k.insertBefore(b,resCard.nextSibling)", html)

    def test_tela_inicial_somente_login_sem_criar_conta(self):
        html = (Path(__file__).resolve().parents[1] / "observatorio" / "web" / "unificado" / "index.html").read_text(encoding="utf-8")
        for trecho in ('id="loginGate"', 'id="gateLoginForm"', 'id="gateRecForm"', 'id="gateRedefForm"',
                       'id="loginGateMedia"', "Recuperar Senha", "/api/recuperar-senha", "/api/redefinir-senha",
                       "login-obrigatorio-ativo"):
            self.assertIn(trecho, html)
        self.assertNotIn("Criar conta", html)
        self.assertNotIn("Criar Conta", html)


if __name__ == "__main__":
    unittest.main()
