"""D-48: painel só com Progressão Funcional e Tempo de Serviço; Abono de Permanência dentro do Tempo de Serviço;
filtro inteligente (vários campos combinados) que vale para cartões, gráficos, lista e exportação.

Dados FICTÍCIOS. A tela é conferida em navegador real (capturas da entrega); aqui ficam as garantias que a bateria
Python consegue verificar sozinha: dados que chegam ao painel, regra de filtro do servidor, exportação, cabeçalho
idêntico ao de antes e nenhuma cor nova."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import catalogo as C
from observatorio.painel import adaptador, indicadores

RAIZ = Path(__file__).resolve().parent.parent
INDEX = RAIZ / "observatorio" / "web" / "unificado" / "index.html"
PALETA = RAIZ / "observatorio" / "web" / "unificado" / "paleta-aprovada.json"
CAMADA = RAIZ / "scripts" / "camada_filtro_inteligente.py"

# Impressões do cabeçalho na página da versão 7a99bcb (antes da D-48). Regra máxima: não mexer no cabeçalho.
SHA_HEADER_7A99BCB = "ad390db15cea6163a3a675d27940985d6b363f960a57c4eaf347b0a791fe3249"
SHA_ESTILO_CABECALHO_7A99BCB = "df0d3a6758b7b30cf0c554f53c816781cf98b1f24cf852100bd5785af208aae4"
SHA_REGRAS_CSS_CABECALHO_7A99BCB = "53a5608064b89d2df8a68e9fe1edd316d6b34870084d423ce01ba2d069afb814"
# Cores rgb()/rgba() da página 7a99bcb (as hexadecimais estão em paleta-aprovada.json).
RGB_7A99BCB = frozenset({
    "rgba(16,43,77,.03)", "rgba(16,43,77,.18)", "rgba(16,43,77,.28)", "rgba(16,43,77,.58)", "rgba(18,46,77,.04)",
    "rgba(255,187,87,.13)", "rgba(255,255,255,.1)", "rgba(255,255,255,.11)", "rgba(255,255,255,.12)",
    "rgba(255,255,255,.13)", "rgba(255,255,255,.17)", "rgba(255,255,255,.18)", "rgba(255,255,255,.2)",
    "rgba(255,255,255,.25)", "rgba(255,255,255,.26)", "rgba(255,255,255,.45)", "rgba(7,45,100,.14)",
})


def _linha_backend(i, eixo, **kw):
    d = {"id": i, "ato_id": "ato-" + i, "eixo": eixo, "resultado": "DEFERIDO", "validacao": "CONFERIDO",
         "data": "2026-04-01", "processo": "SEAD-PRC-2026/00" + i, "servidor": "SERVIDOR TESTE " + i,
         "matricula": "12345" + i + "-0", "detalhe": {}, "pendencias": []}
    d.update(kw)
    return d


class TesteAdaptadorSoDoisEixos(unittest.TestCase):
    def setUp(self):
        self.resp = {"meta": {"dados_individuais": True}, "linhas": [
            _linha_backend("1", C.PROGRESSAO, modalidade=C.VERTICAL),
            _linha_backend("2", C.TEMPO, subcategoria="ABONO_PERMANENCIA", processo="SEAD-PRC-2026/0001"),
            _linha_backend("3", "OUTROS"),
        ]}
        self.outras = [
            # mesma concessão da decisão "2" (mesmo processo): não aparece duas vezes
            {"id": "pdf-x1", "tipo": "PORTARIA", "titulo": "Portaria 9/2026", "data": "2026-04-02",
             "trecho": "concede ABONO DE PERMANENCIA SEAD-PRC-2026/0001"},
            {"id": "pdf-x2", "tipo": "PORTARIA", "titulo": "Portaria 10/2026", "data": "2026-04-02",
             "trecho": "concede ABONO DE PERMANENCIA SEAD-PRC-2026/0002"},
            {"id": "pdf-x3", "tipo": "ATO_NORMATIVO", "titulo": "Lei 1/2026", "data": "2026-04-02", "trecho": "lei"},
            {"id": "pdf-x4", "tipo": "PORTARIA", "titulo": "Portaria 11/2026", "data": "2026-04-02", "trecho": "assunto geral"},
        ]

    def test_constante_documentada_e_padrao(self):
        self.assertEqual(adaptador.EIXOS_NO_PAINEL, ("progressao", "tempo"))
        self.assertEqual(adaptador.EIXO_BACKEND["progressao"], C.PROGRESSAO)
        self.assertEqual(adaptador.EIXO_BACKEND["tempo"], C.TEMPO)

    def test_nenhum_outros_chega_ao_painel(self):
        p = adaptador.projetar_para_dashboard_2910(self.resp, self.outras)
        self.assertEqual({r["axis"] for r in p["rows"]}, {"progressao", "tempo"})
        self.assertEqual([o for o in p["otherPublications"] if o["axis"] not in ("progressao", "tempo")], [])
        self.assertNotIn('"axis": "outros"', json.dumps(p, ensure_ascii=False))
        self.assertEqual(p["otherPublicationsSummary"]["ocultasPorEnquanto"], 2)   # lei + portaria comum

    def test_abono_e_tempo_de_servico_e_segue_pendente(self):
        p = adaptador.projetar_para_dashboard_2910(self.resp, self.outras)
        abonos = [r for r in p["rows"] + p["otherPublications"] if r["category"] == "ABONO_PERMANENCIA"]
        self.assertEqual(len(abonos), 2)
        self.assertTrue(all(a["axis"] == "tempo" for a in abonos))
        lido_fora = [o for o in p["otherPublications"] if o["category"] == "ABONO_PERMANENCIA"]
        self.assertEqual([o["id"] for o in lido_fora], ["pdf-x2"])
        self.assertEqual(lido_fora[0]["validation"], "pendente")            # nunca vira confirmado sozinho
        self.assertTrue(lido_fora[0]["isOtherPublication"])
        resumo = p["otherPublicationsSummary"]
        self.assertEqual(resumo["abonoEmTempoDeServico"], 1)
        self.assertEqual(resumo["abonoRepetidoEmDecisao"], 1)

    def test_abono_lido_fora_nao_entra_nos_totais_de_decisoes(self):
        p = adaptador.projetar_para_dashboard_2910(self.resp, self.outras)
        self.assertEqual(len(p["rows"]), 2)
        self.assertNotIn("pdf-x2", [r["id"] for r in p["rows"]])

    def test_reativar_outros_e_um_parametro(self):
        p = adaptador.projetar_para_dashboard_2910(self.resp, self.outras, eixos_no_painel=("progressao", "tempo", "outros"))
        self.assertEqual([r["axis"] for r in p["rows"]], ["progressao", "tempo", "outros"])
        self.assertEqual(sorted(o["id"] for o in p["otherPublications"]), ["pdf-x2", "pdf-x3", "pdf-x4"])
        self.assertEqual(p["otherPublicationsSummary"]["ocultasPorEnquanto"], 0)


def _linha(eixo, **kw):
    d = {"eixo": eixo, "modalidade": None, "condicao": None, "grupo": None, "grupo_expressao": "", "subcategoria": None,
         "resultado": "DEFERIDO", "vinculo": "EXPRESSO", "detalhe": {}, "lotacao": "", "sufixo": "", "servidor": "",
         "matricula": "", "processo": "", "resenha": "", "cargo": "", "nivel_info": {}}
    d.update(kw)
    return d


class TesteFiltroInteligenteServidor(unittest.TestCase):
    G = indicadores.GERENCIA_PERFIL

    def f(self, **bruto):
        return indicadores.normalizar_filtros(bruto, self.G)

    def test_varios_valores_no_mesmo_campo_valem_juntos(self):
        f = self.f(grupo="MAG,SSA")
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, grupo="MAG"), f))
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, grupo="SSA"), f))
        self.assertFalse(indicadores._passa(_linha(C.PROGRESSAO, grupo="AST"), f))
        f = self.f(resultados="DEFERIDO,INDEFERIDO")
        self.assertTrue(indicadores._passa(_linha(C.TEMPO, resultado="INDEFERIDO"), f))
        self.assertFalse(indicadores._passa(_linha(C.TEMPO, resultado="NAO_INFORMADO"), f))

    def test_campos_diferentes_valem_todos_ao_mesmo_tempo(self):
        f = self.f(grupo="MAG,SSA", resultados="DEFERIDO", orgao=["SEAD", "SEE"])
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, grupo="MAG", lotacao="SEAD"), f))
        self.assertFalse(indicadores._passa(_linha(C.PROGRESSAO, grupo="MAG", lotacao="SES"), f))
        self.assertFalse(indicadores._passa(_linha(C.PROGRESSAO, grupo="MAG", lotacao="SEE", resultado="INDEFERIDO"), f))
        self.assertFalse(indicadores._passa(_linha(C.TEMPO, lotacao="SEAD"), f))       # grupo só existe na Progressão

    def test_eixos_e_modalidades(self):
        f = self.f(eixos="PROGRESSAO,TEMPO_SERVICO")
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO), f))
        self.assertTrue(indicadores._passa(_linha(C.TEMPO), f))
        self.assertFalse(indicadores._passa(_linha("OUTROS"), f))
        f = self.f(modalidades="HORIZONTAL,SEM_MODALIDADE")
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.HORIZONTAL), f))
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO), f))
        self.assertFalse(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.VERTICAL), f))
        self.assertFalse(indicadores._passa(_linha(C.TEMPO), f))

    def test_nivel_horizontal_numero_e_romano_contam_juntos(self):
        f = self.f(niveis="H:IV")
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.HORIZONTAL, detalhe={"nivel_atual": "IV"}), f))
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.HORIZONTAL, detalhe={"nivel_atual": "NIVEL 4"}), f))
        self.assertFalse(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.HORIZONTAL, detalhe={"nivel_atual": "V"}), f))
        f = self.f(niveis="H:SEM")
        self.assertTrue(indicadores._passa(_linha(C.PROGRESSAO, modalidade=C.HORIZONTAL), f))

    def test_orgao_usa_lotacao_ou_sufixo_e_nao_informado(self):
        f = self.f(orgao=["SEDUC"])
        self.assertTrue(indicadores._passa(_linha(C.TEMPO, sufixo=" /SEDUC"), f))
        f = self.f(orgao=[indicadores.NAO_INFORMADO_FILTRO])
        self.assertTrue(indicadores._passa(_linha(C.TEMPO), f))
        self.assertFalse(indicadores._passa(_linha(C.TEMPO, lotacao="SEAD"), f))

    def test_valores_pessoais_nao_sao_cortados_em_virgulas(self):
        f = self.f(servidor=["SILVA, JOAO TESTE"], processo=["SEAD-PRC-2026/0001", "SEE-PRC-2026/0002"])
        self.assertEqual(f["servidores"], ["SILVA, JOAO TESTE"])
        self.assertEqual(len(f["processos"]), 2)

    def test_sem_login_nao_filtra_por_pessoa(self):
        f = indicadores.normalizar_filtros({"servidor": "X", "matricula": "1", "processo": "P", "grupo": "MAG"},
                                           indicadores.PUBLICO)
        self.assertEqual((f["servidores"], f["matriculas"], f["processos"]), ([], [], []))
        self.assertEqual(f["grupo"], ["MAG"])

    def test_valores_desconhecidos_sao_ignorados(self):
        f = self.f(eixos="OUTROS_INVENTADO", modalidades="X", resultados="TALVEZ", niveis="<script>")
        self.assertEqual((f["eixos"], f["modalidades"], f["resultados"], f["niveis"]), ([], [], [], []))


class TesteExportacaoSoDoisEixos(unittest.TestCase):
    def setUp(self):
        import tempfile
        from tests.apoio_snapshot import criar_servidor_promovido
        from observatorio.nucleo.banco import Banco
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        Banco(self.pasta / "observatorio.sqlite3").fechar()
        self.token = "credencial-sintetica-de-teste-d48-12345"
        self.servidor = criar_servidor_promovido(self.pasta, self.token, porta=0)
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)
        self.url = f"http://127.0.0.1:{self.servidor.server_address[1]}"

    def consulta_enviada(self, caminho):
        with mock.patch.object(indicadores, "painel", wraps=indicadores.painel) as espiao:
            req = urllib.request.Request(self.url + caminho, headers={"Authorization": "Bearer " + self.token})
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertEqual(r.status, 200)
        return espiao.call_args[0][1]

    def test_exportacao_padrao_leva_so_os_dois_eixos(self):
        self.assertEqual(self.consulta_enviada("/api/exportar?formato=csv")["eixos"], "PROGRESSAO,TEMPO_SERVICO")

    def test_exportacao_respeita_eixo_escolhido_e_campos_repetidos(self):
        c = self.consulta_enviada("/api/exportar?formato=csv&eixos=TEMPO_SERVICO&orgao=SEAD&orgao=SEE&grupo=MAG%2CSSA")
        self.assertEqual(c["eixos"], "TEMPO_SERVICO")
        self.assertEqual(c["orgao"], ["SEAD", "SEE"])
        self.assertEqual(c["grupo"], "MAG,SSA")


class TestePaginaGerada(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_camada_aplicada_uma_vez_com_os_dois_eixos(self):
        self.assertEqual(self.html.count('<style id="fx-filtro-inteligente">'), 1)
        self.assertEqual(self.html.count('id="fxPanel"'), 1)
        self.assertEqual(self.html.count('id="fxToggle"'), 1)
        self.assertIn('const PAINEL_EIXOS=["progressao", "tempo"]', self.html)
        self.assertIn("painelSoEixos(data)", self.html)
        self.assertIn("window.GEDIV_FX_OK", self.html)
        self.assertIn("fxExportParams(q)", self.html)

    def test_dados_embutidos_sem_outros(self):
        i = self.html.index("window.GEDIV_BOOTSTRAP=") + len("window.GEDIV_BOOTSTRAP=")
        boot, _ = json.JSONDecoder().raw_decode(self.html, i)
        self.assertIn("rows", boot)
        self.assertEqual([r for r in boot.get("rows") or [] if r.get("axis") == "outros"], [])
        self.assertEqual([r for r in boot.get("otherPublications") or [] if r.get("axis") == "outros"], [])

    def test_carga_de_dados_na_tela_descarta_outros_e_poe_abono_no_tempo(self):
        """Roda a função da própria página (node, já usado pelo npm test do projeto) sobre dados fictícios."""
        ini = self.html.index("const PAINEL_EIXOS=")
        fim = self.html.index("painelSoEixos(data);", ini)
        js = self.html[ini:fim] + """
const d={rows:[{id:'1',axis:'progressao',modality:'Vertical'},{id:'2',axis:'tempo',category:'TS-01'},{id:'3',axis:'outros'},{id:'4',axis:'progressao',modality:''}],
 otherPublications:[{id:'pdf-ab',axis:'tempo',category:'ABONO_PERMANENCIA',validation:'pendente'},
                    {id:'pdf-po',axis:'outros',category:'',validation:'pendente'}]};
painelSoEixos(d);process.stdout.write(JSON.stringify(d));"""
        saida = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30, check=True).stdout
        d = json.loads(saida)
        self.assertEqual([(r["id"], r["axis"]) for r in d["rows"]], [("1", "progressao"), ("2", "tempo"), ("pdf-ab", "tempo")])
        abono = d["rows"][-1]
        self.assertEqual((abono["category"], abono["validation"], abono["isOtherPublication"]), ("ABONO_PERMANENCIA", "pendente", True))
        self.assertEqual(d["otherPublications"], [])

    def test_cabecalho_identico_ao_de_antes(self):
        header = re.search(r'<header class="topbar".*?</header>', self.html, re.S).group(0)
        self.assertEqual(hashlib.sha256(header.encode()).hexdigest(), SHA_HEADER_7A99BCB)
        estilo = re.search(r'<style id="layout-cabecalho-2026-11-28">.*?</style>', self.html, re.S).group(0)
        self.assertEqual(hashlib.sha256(estilo.encode()).hexdigest(), SHA_ESTILO_CABECALHO_7A99BCB)
        regras = []
        for st in re.findall(r"<style[^>]*>(.*?)</style>", self.html, re.S):
            for r in re.finditer(r"([^{}]*)\{([^{}]*)\}", st):
                if re.search(r"topbar|\.brand|header-title|<header|\bheader\b", r.group(1)):
                    regras.append(re.sub(r"\s+", " ", r.group(0)).strip())
        self.assertEqual(hashlib.sha256("\n".join(regras).encode()).hexdigest(), SHA_REGRAS_CSS_CABECALHO_7A99BCB)
        self.assertEqual(len(re.findall(r"<header\b", self.html)), 1)

    def test_nenhuma_cor_nova(self):
        aprovadas = set(json.loads(PALETA.read_text(encoding="utf-8"))["cores_hex"])
        usadas = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}\b", self.html)}
        self.assertEqual(usadas - aprovadas, set())
        rgb = {re.sub(r"\s+", "", c).lower() for c in re.findall(r"rgba?\([^)]*\)", self.html)}
        self.assertEqual(rgb - RGB_7A99BCB, set())
        self.assertEqual(re.findall(r"hsla?\(", self.html), [])

    def test_camada_nao_toca_no_cabecalho_nem_usa_cor_por_nome(self):
        fonte = CAMADA.read_text(encoding="utf-8")
        css = re.search(r'<style id="fx-filtro-inteligente">(.*?)</style>', self.html, re.S).group(1)
        self.assertNotRegex(css, r"topbar|\.brand|header-title|\bheader\b")
        valores = re.findall(r"(?:color|background|border[a-z-]*|fill|stroke|outline|box-shadow)\s*:\s*([^;}{]+)", css)
        for v in valores:
            sem_hex = re.sub(r"#[0-9a-fA-F]{3,8}\b|\d+(?:\.\d+)?(?:px|%)?|solid|none|var\([^)]*\)|currentColor|inherit|transparent", "", v)
            self.assertEqual(sem_hex.strip(" ,"), "", v)
        self.assertNotIn("<header", fonte)


if __name__ == "__main__":
    unittest.main()
