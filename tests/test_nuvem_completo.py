"""Tela completa na nuvem (D-37 atrás do login): coluna das resenhas visível, nomes e matrícula parcial, só 2 eixos,
e a rotina só envia a tela completa depois do PUBLICAR dela."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.nuvem import assistente as A
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import publico as PUB
from observatorio.operacao.preliminar import Recusado

RAIZ = Path(__file__).resolve().parent.parent
PRELIMINAR = RAIZ / "publicacao" / "preliminar.json"


def completo() -> dict:
    """Pacote completo de teste a partir do preliminar do repositório, com nomes inventados (sem marca de fictício)."""
    p = json.loads(PRELIMINAR.read_text(encoding="utf-8"))
    for i, r in enumerate(p["rows"]):
        r.update(server=f"Maria das Dores Silva {chr(65 + i % 26)}", registration=f"*****{i % 90 + 10}",
                 process=f"SEAD-PRC-2026/{i + 1:05d}", cargo="Agente Administrativo")
    p.pop("processos_planilha_total", None)
    p["events"] = []                 # o completo só aceita atos de alteração VALIDADOS; os do preliminar são sinais
    p.update(estado=PUB.ESTADO, versao=PUB.VERSAO, retidas_sem_consenso=3)
    return p


@unittest.skipUnless(PRELIMINAR.is_file(), "sem publicacao/preliminar.json")
class TestCompleto(unittest.TestCase):
    def test_tela_completa_mostra_coluna_das_resenhas_e_nomes(self):
        pac = completo()
        PUB.validar(pac)
        html, estado = CF.montar_painel(pac)
        self.assertIn('<body class="estado-preliminar estado-publico">', html)
        self.assertIn("body.estado-preliminar:not(.estado-publico) .right-pane{display:none!important}", html)
        self.assertNotIn("body.estado-preliminar .right-pane", html)
        self.assertIn("Maria das Dores Silva", html)
        self.assertIn("*****10", html)
        self.assertEqual(json.loads(estado)["estado"], "PUBLICO")
        self.assertIn("Observatório de Dados da GEDIV", html)

    def test_matricula_completa_recusada(self):
        pac = completo()
        pac["rows"][0]["registration"] = "123.456-7"
        with self.assertRaises(Recusado):
            CF.montar_painel(pac)

    def test_outro_eixo_recusado(self):
        pac = completo()
        pac["rows"][0]["axis"] = "vacancia"
        with self.assertRaises(Recusado):
            CF.montar_painel(pac)

    def test_preliminar_continua_sem_coluna(self):
        html, _ = CF.montar_painel(json.loads(PRELIMINAR.read_text(encoding="utf-8")))
        self.assertIn('<body class="estado-preliminar">', html)
        # o preliminar continua no escopo "em conferência", como diz a sua faixa
        self.assertIn("defaultScope:'pendente'", html)
        self.assertNotIn("r.validation='conferido'", html)

    def test_tela_completa_mostra_todas_como_confirmadas(self):
        # Item 1 da usabilidade: o pacote completo só traz decisões confirmadas pelas leituras, homologadas ou não pela
        # GEDIV. Antes, o escopo "pendente" escondia as já homologadas e chamava as demais de "em conferência".
        pac = completo()
        pac["rows"][0]["validation"] = "conferido"
        html, _ = CF.montar_painel(pac)
        self.assertIn("d.rows.forEach(r=>{r.validation='conferido';});", html)
        self.assertIn("defaultScope:'conferido'", html)
        self.assertNotIn("defaultScope:'pendente'", html)
        self.assertIn("body.estado-publico .pending-card{display:none!important}", html)
        # a carga publicada continua a original (a troca é só na tela), e a validação fechada a aceita
        self.assertIn('"validation":"conferido"', html)
        self.assertIn('"validation":"pendente"', html)

    def _pasta(self, **cfg):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        pasta = Path(t.name)
        (pasta / "nuvem").mkdir()
        (pasta / "nuvem" / "cloudflare.json").write_text(json.dumps({"projeto": "t", "kv_id": "k", "implantado_em": "x", **cfg}))
        (pasta / "nuvem" / "pimenta-senha.txt").write_text("p" * 40)
        (pasta / "exportacao").mkdir()
        (pasta / "exportacao" / "preliminar.json").write_bytes(PRELIMINAR.read_bytes())
        return pasta

    def test_rotina_sem_liberacao_envia_versao_sem_nomes(self):
        pasta = self._pasta(envio_liberado=True)
        gravado = {}
        with mock.patch.object(CF, "_kv_gravar", lambda cfg, k, c: gravado.__setitem__(k, c)), \
             mock.patch.object(CF, "gerar_completo", lambda d, *a: self.fail("não pode gerar a tela completa")), \
             mock.patch("observatorio.operacao.publico.meses_aprovados", return_value={f"2026-{m:02d}" for m in range(1, 13)}):
            r = CF.enviar(pasta)
        self.assertFalse(r["completo"])
        self.assertIn('<body class="estado-preliminar">', gravado["painel:index.html"])

    def _concluir(self, respostas, **cfg):
        pasta = self._pasta(**cfg)
        gravado, ditos = {}, []
        entradas = iter(respostas)
        with mock.patch.object(CF, "_kv_gravar", lambda c, k, v: gravado.__setitem__(k, v)), \
             mock.patch.object(CF, "_kv_listar", lambda c, p: ["usuario:ylena"]), \
             mock.patch.object(CF, "gerar_completo", lambda d, *a: completo()), \
             mock.patch.object(A, "atalhos", lambda d: None), \
             mock.patch.object(A, "_abrir", lambda c: None), \
             mock.patch.object(CF, "implantar", lambda d: {}), \
             mock.patch.object(CF, "dominio", lambda d: {"dominio": CF.DOMINIO_PADRAO}):
            r = A.concluir(pasta, entrada=lambda _: next(entradas), mostrar=ditos.append, exportar=lambda *a: None)
        return r, gravado, "\n".join(ditos), pasta

    def test_concluir_pergunta_publicar_mesmo_com_envio_antigo(self):
        r, gravado, texto, _ = self._concluir(["nao"], envio_liberado=True)
        self.assertEqual(r["situacao"], "NAO_ENVIADO")
        self.assertNotIn("painel:index.html", gravado)
        self.assertIn("Fora por falta de confirmação das leituras: 3", texto)
        previa = (pasta_previa := Path(r["previa"])).read_text(encoding="utf-8")
        self.assertIn('<body class="estado-preliminar estado-publico">', previa)
        self.assertNotIn("__GEDIV_USUARIO_NOME__", previa)
        self.assertTrue(pasta_previa.name == "previa-painel.html")

    def test_concluir_publicar_libera_a_tela_completa(self):
        r, gravado, _, pasta = self._concluir(["PUBLICAR"], envio_liberado=True)
        self.assertEqual(r["situacao"], "ENVIADO")
        self.assertIn('<body class="estado-preliminar estado-publico">', gravado["painel:index.html"])
        self.assertTrue(json.loads((pasta / "nuvem" / "cloudflare.json").read_text())["completo_liberado"])


if __name__ == "__main__":
    unittest.main()
