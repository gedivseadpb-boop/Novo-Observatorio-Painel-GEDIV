"""Camada de usabilidade no index.html gerado: D-46 sem "Outros benefícios" à vista e um só vocabulário de situação.

A tela em si é testada por tests/test_usabilidade_painel.cjs (npm test, com jsdom); aqui ficam as garantias que não
precisam de navegador, para a bateria Python também perceber se a camada sumiu do arquivo gerado."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
INDEX = RAIZ / "observatorio" / "web" / "unificado" / "index.html"
PALETA = RAIZ / "observatorio" / "web" / "unificado" / "paleta-aprovada.json"


class TestCamadaUsabilidade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = INDEX.read_text(encoding="utf-8")

    def test_camada_aplicada_uma_vez(self):
        self.assertEqual(self.html.count('<style id="ux-camada-usabilidade">'), 1)
        self.assertEqual(self.html.count('<script id="ux-camada-cartoes">'), 1)

    def test_outros_beneficios_oculto_sem_apagar(self):
        # aba, opção do eixo e legenda do gráfico Evolução das publicações: ocultas, nada removido (D-46)
        self.assertIn('<button data-view="outras" hidden>Outros benefícios</button>', self.html)
        self.assertIn('<option value="outros" hidden disabled>Outros benefícios</option>', self.html)
        self.assertIn("data-tl-ser=\"${s.k}\"${s.k==='outros'?' hidden':''}", self.html)
        self.assertIn(".delicate-lg-btn[hidden]", self.html)
        self.assertIn("{k:'outros',name:'Outros benefícios',color:'#7c5ce6'}", self.html)
        self.assertNotIn("tlOffSeries.size<TL_SERIES.length-1", self.html)

    def test_escopo_confirmado_diz_confirmadas(self):
        for antigo in ("Decisões conferidas", "DECISÕES CONFERIDAS", "decisões conferidas", "'conferência registrada'",
                       "'Conferido':", "Conferidos (", " conferidos · ", "${confCnt} conferidos"):
            self.assertNotIn(antigo, self.html, antigo)
        self.assertIn("'Decisões confirmadas'", self.html)
        self.assertIn("`Decisões confirmadas`", self.html)

    def test_cabecalho_e_cores_intocados(self):
        self.assertEqual(self.html.count('<style id="layout-cabecalho-2026-11-28">'), 1)
        aprovadas = set(json.loads(PALETA.read_text(encoding="utf-8"))["cores_hex"])
        usadas = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}\b", self.html)}
        self.assertEqual(usadas - aprovadas, set())


if __name__ == "__main__":
    unittest.main()
