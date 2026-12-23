"""Recorte da lateral (bastão da Dot de 21/12/2026): imagem limpa da página publicada, sem grifo; a identificação
(resenha, processo ou Nº do documento) e o link da página original vão no manifesto, não pintados na imagem.
PDF sintético com dados FICTÍCIOS."""
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from PIL import Image
    TEM = True
except ImportError:                                   # pragma: no cover
    TEM = False

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "rodada_teste"))


def _pdf(caminho: Path):
    c = canvas.Canvas(str(caminho), pagesize=A4)
    c.setFont("Helvetica", 9)
    c.drawString(60, 760, "RESENHA Nº 099/2026 - DEREH/GS/SEAD")
    for y in (740, 720, 700):
        c.line(50, y, 330, y)
    c.line(50, 700, 50, 740); c.line(330, 700, 330, 740)
    c.drawString(60, 726, "PROCESSO NOME MATRICULA")
    c.drawString(60, 706, "SAD-PSE-2025/99001 PESSOA FICTICIA 9990001")
    c.save()


@unittest.skipUnless(TEM, "reportlab/PIL indisponíveis")
class TesteRecorteLimpo(unittest.TestCase):
    def setUp(self):
        import recortes_atos
        self.R = recortes_atos
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        _pdf(self.pasta / "diario-ficticio.pdf")

    def tearDown(self):
        self.tmp.cleanup()

    def test_imagem_sem_grifo(self):
        img, como = self.R.recortar(self.pasta / "diario-ficticio.pdf", 1, "SAD-PSE-2025/99001")
        self.assertIsNotNone(img, como)
        amarelos = sum(1 for r, g, b in img.convert("RGB").getdata() if r - b > 40 and g - b > 25)
        self.assertEqual(amarelos, 0)                                  # nenhum pixel do grifo amarelo

    def test_tabela_sem_processo_acha_a_linha_pelo_nome_na_imagem(self):
        """076 de 11/02/2026: o Nº do Documento se repete nas sete linhas; a linha é achada pelo nome, se for único."""
        palavras = ["RESENHA", "DOC-1", "PESSOA", "FICTICIA", "UM", "DOC-1", "PES5OA", "FICTICIA", "DOIS", "TRES"]
        n = len(palavras)
        lido = {"text": palavras, "left": [10] * n, "top": [100 * k for k in range(n)], "width": [50] * n, "height": [20] * n}
        with mock.patch.object(self.R, "_dados", return_value=lido) as d:
            self.assertEqual("PESSOA", self.R._linha_ocr(None, "", ("x", 1), "PESSOA FICTICIA UM")["text"])
            self.assertEqual("FICTICIA", self.R._linha_ocr(None, "", ("x", 1), "PESSOA FICTICIA DOIS TRES".replace("PESSOA", "OUTRA"))["text"])
            self.assertIsNone(self.R._linha_ocr(None, "", ("x", 1), "NINGUEM AQUI"))
            self.assertIsNone(self.R._linha_ocr(None, "", ("x", 1), ""))
            self.assertTrue(d.called)

    def test_manifesto_traz_resenha_referencia_e_link_da_pagina(self):
        painel = self.pasta / "painel.csv"
        painel.write_text("id;page;process;resenha;url\n"
                          "x1;1;SAD-PSE-2025/99001;99/2026 · DEREH/GS/SEAD;https://exemplo.invalid/diario-ficticio.pdf\n",
                          encoding="utf-8")
        saida = self.pasta / "rec"
        self.R.principal(painel, self.pasta, saida)
        m = json.loads((saida / "recortes.json").read_text())["x1"]
        self.assertEqual(m["arquivo"], "x1.jpg")
        self.assertEqual(m["resenha"], "99/2026 · DEREH/GS/SEAD")
        self.assertEqual((m["referencia_tipo"], m["referencia"]), ("Processo", "SAD-PSE-2025/99001"))
        self.assertEqual(m["link"], "https://exemplo.invalid/diario-ficticio.pdf#page=1")
        self.assertFalse(m["grifo"])


if __name__ == "__main__":
    unittest.main()
