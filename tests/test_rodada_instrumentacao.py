"""A rodada de teste nunca transforma falha em verde e preserva o registro por etapa (causa do log mudo de 20/12)."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
SCRIPT = RAIZ / "scripts" / "rodada_teste" / "rodar_janeiro.py"


def _pdf(caminho: Path):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(caminho)); c.drawString(72, 720, "DIARIO OFICIAL - TESTE SINTETICO"); c.save()


def _rodar(acervo, saida):
    r = subprocess.run([sys.executable, str(SCRIPT), "--modo", "offline", "--acervo", str(acervo), "--saida", str(saida),
                        "--so-leitura"], capture_output=True, text=True, cwd=RAIZ)
    eventos = [json.loads(l) for l in (Path(saida) / "provas" / "etapas.jsonl").read_text().splitlines()]
    return r, eventos


class TesteInstrumentacao(unittest.TestCase):
    def test_zero_pdf_falha_e_registra(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "acervo").mkdir()
            r, ev = _rodar(Path(t) / "acervo", Path(t) / "saida")
            self.assertEqual(r.returncode, 1)
            self.assertTrue(any(e["etapa"] == "preparar" and e["evento"] == "falha" and e["motivo"] == "nenhum PDF" for e in ev))
            self.assertEqual(ev[-1]["etapa"], "rodada"); self.assertEqual(ev[-1]["evento"], "fim")

    def test_arquivo_sem_data_no_nome_falha_com_erro_visivel(self):
        """Reproduz 20/12: PDF com nome por SHA (sem data) era recusado e o processo saía 0."""
        with tempfile.TemporaryDirectory() as t:
            a = Path(t) / "acervo"; a.mkdir(); _pdf(a / ("ab" * 32 + ".pdf"))
            r, ev = _rodar(a, Path(t) / "saida")
            self.assertEqual(r.returncode, 1)
            fim = [e for e in ev if e["etapa"] == "leitura" and e["evento"] == "fim"]
            self.assertEqual(len(fim), 1); self.assertFalse(fim[0]["ok"]); self.assertEqual(fim[0]["codigo"], 1)
            self.assertTrue(any(e["etapa"] == "verificar_leitura" and e["evento"] == "falha" for e in ev))
            self.assertIn("ETAPA", r.stdout)                     # o resumo sai no terminal antes de sair por erro

    def test_ler_uma_recusa_sai_com_codigo_1(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / ("cd" * 32 + ".pdf"); _pdf(p)
            r = subprocess.run([sys.executable, "scripts/rodada_teste/ler_uma.py", str(p), str(Path(t) / "dados")],
                               capture_output=True, text=True, cwd=RAIZ, env={"PYTHONPATH": str(RAIZ), "PATH": "/usr/bin:/bin"})
            self.assertEqual(r.returncode, 1)
            self.assertIn("DATA_NAO_INFORMADA_NEM_NO_NOME", r.stdout)

    def test_sanitizar_mascara_processo_e_matricula(self):
        sys.path.insert(0, str(SCRIPT.parent))
        from rodar_janeiro import sanitizar
        s = sanitizar("erro na linha SAD-PSE-2025/90077 matrícula 900077-7 em /home/x/y.pdf")
        self.assertNotIn("90077", s); self.assertNotIn("900077", s); self.assertNotIn("/home/", s)


if __name__ == "__main__":
    unittest.main()
