"""Releitura de nível com a grade DESENHADA COMO IMAGEM (sem camada de texto) — A/B de 09/01 p. 23, Resenha 002.
PDF sintético: a tabela é só uma imagem. Dados FICTÍCIOS. Positivo, negativo (branco legítimo) e proteção do lido."""
import hashlib
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

try:
    import pytesseract
    pytesseract.get_tesseract_version()
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    FONTE = next(p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf") if Path(p).exists())
    OK = True
except Exception:
    OK = False

from observatorio.leitura import releitura_celula as R

LINHAS = [("SAD-PSE-2025/90001", "900001-1", "III", "IV"),   # alvo: perdeu os dois na extração
          ("SAD-PSE-2025/90002", "900002-2", "", ""),        # negativo: células em branco no impresso
          ("SAD-PSE-2025/90003", "900003-3", "V", "VI")]     # já lido: não pode mudar


def _pdf_imagem(caminho: Path):
    k = 300 / 72
    W, H = int(400 * k), int(110 * k)
    im = Image.new("L", (W, H), 255); dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONTE, int(9 * k)); fr = ImageFont.truetype(FONTE, int(11 * k))
    x = [int(v * k) for v in (5, 135, 215, 255, 290)]          # Niv. Ant. 40 pt, Atual 35 pt (como no DOE)
    ys = [int(v * k) for v in (5, 29, 53, 77, 101)]
    for y in ys:
        dr.line([(x[0], y), (x[-1], y)], fill=0, width=2)
    for xx in x:
        dr.line([(xx, ys[0]), (xx, ys[-1])], fill=0, width=2)
    fc = ImageFont.truetype(FONTE, int(7 * k))
    for i, t in enumerate(["Nº Processo", "Matricula", "Niv. Ant.", "Atual"]):
        dr.text((x[i] + int(3 * k), ys[0] + int(8 * k)), t, font=f if i < 2 else fc, fill=0)
    for n, (p, m, a, b) in enumerate(LINHAS):
        y = ys[n + 1] + int(7 * k)
        dr.text((x[0] + int(4 * k), y), p, font=f, fill=0)
        dr.text((x[1] + int(4 * k), y), m, font=f, fill=0)
        if a:
            dr.text((x[2] + int(13 * k), y - int(1 * k)), a, font=fr, fill=0)
        if b:
            dr.text((x[3] + int(11 * k), y - int(1 * k)), b, font=fr, fill=0)
    png = caminho.with_suffix(".png"); im.save(png)
    c = canvas.Canvas(str(caminho), pagesize=A4)
    c.drawImage(str(png), 40, 600, width=400, height=110)        # sem nenhum texto na página
    c.save(); png.unlink()


def _base(pasta: Path, pdf: Path, detalhes):
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    b = pasta / "observatorio.sqlite3"
    con = sqlite3.connect(b)
    con.executescript("CREATE TABLE ato (id TEXT, gerencia TEXT, eixo TEXT, natureza TEXT, modalidade TEXT);"
                      "CREATE TABLE decisao (id TEXT, ato_id TEXT, sha256 TEXT, pagina INTEGER, processo TEXT, matricula TEXT, detalhe TEXT);")
    con.execute("INSERT INTO ato VALUES ('a1','GEDIV','PROGRESSAO','ORIGINAL','HORIZONTAL')")
    for i, ((p, m, _, _), det) in enumerate(zip(LINHAS, detalhes)):
        con.execute("INSERT INTO decisao VALUES (?,?,?,?,?,?,?)", (f"d{i}", "a1", sha, 1, p, m, json.dumps(det)))
    con.commit(); con.close()
    return b


@unittest.skipUnless(OK, "Tesseract, Pillow com fonte TrueType ou reportlab ausentes")
class TesteReleituraPelaImagem(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.acervo = self.tmp / "acervo"; self.acervo.mkdir()
        _pdf_imagem(self.acervo / "doe.pdf")
        import pdfplumber
        with pdfplumber.open(self.acervo / "doe.pdf") as d:
            self.assertEqual((d.pages[0].extract_text() or "").strip(), "")     # prova: não há camada de texto

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_positivo_negativo_e_protecao(self):
        pend = {"estado": "PENDENTE_DE_LEITURA", "motivo": "linha física não localizada pelo processo/matrícula impressos"}
        b = _base(self.tmp, self.acervo / "doe.pdf", [
            {"nivel_anterior_estado": "PENDENTE_DE_LEITURA", "nivel_atual_estado": "PENDENTE_DE_LEITURA",
             "releitura_celula": {"nivel_anterior": pend, "nivel_atual": pend}},      # como ficou na rodada de 20/12
            {},
            {"nivel_anterior": "V", "nivel_atual": "VI"}])
        R.reler(b, self.acervo, self.tmp / "cache.json")
        con = sqlite3.connect(b); d = {i: json.loads(x) for i, x in con.execute("SELECT id, detalhe FROM decisao")}; con.close()
        # positivo: lido pela imagem, duas resoluções concordando
        self.assertEqual((d["d0"]["nivel_anterior"], d["d0"]["nivel_atual"]), ("III", "IV"))
        self.assertEqual(d["d0"]["releitura_celula"]["nivel_atual"]["metodo"], "releitura-local-celula-pela-imagem")
        self.assertEqual(d["d0"]["releitura_celula"]["nivel_anterior"]["literal"], ["III", "III"])
        # negativo: branco impresso não vira valor (nem copia a vizinha)
        self.assertNotIn("nivel_anterior", d["d1"]); self.assertNotIn("nivel_atual", d["d1"])
        self.assertEqual((d["d1"]["nivel_anterior_estado"], d["d1"]["nivel_atual_estado"]), ("NAO_PUBLICADO", "NAO_PUBLICADO"))
        # proteção: valor já lido intacto
        self.assertEqual(d["d2"], {"nivel_anterior": "V", "nivel_atual": "VI"})


if __name__ == "__main__":
    unittest.main()


def _pdf_grade(caminho: Path, titulos, linhas, larguras, empilhado=None, alturas=None):
    """Grade só em imagem. `empilhado`: índice do título escrito em duas linhas; `alturas`: altura de cada linha (pt)."""
    k = 300 / 72
    x = [5]
    for w in larguras:
        x.append(x[-1] + w)
    alturas = alturas or [22] * len(linhas)
    ys = [5, 35]
    for h in alturas:
        ys.append(ys[-1] + h)
    W, H = int((x[-1] + 10) * k), int((ys[-1] + 10) * k)
    im = Image.new("L", (W, H), 255); dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONTE, int(8 * k)); fr = ImageFont.truetype(FONTE, int(10 * k))
    for y in ys:
        dr.line([(x[0] * k, y * k), (x[-1] * k, y * k)], fill=0, width=2)
    for xx in x:
        dr.line([(xx * k, ys[0] * k), (xx * k, ys[-1] * k)], fill=0, width=2)
    for i, t in enumerate(titulos):
        if i == empilhado:
            a, b = t.split(" ", 1)
            dr.text(((x[i] + 4) * k, (ys[0] + 4) * k), a, font=f, fill=0)
            dr.text(((x[i] + 4) * k, (ys[0] + 16) * k), b, font=f, fill=0)
        else:
            dr.text(((x[i] + 4) * k, (ys[0] + 10) * k), t, font=f, fill=0)
    for n, cel in enumerate(linhas):
        for i, v in enumerate(cel):
            if v:
                partes = v.split("|")
                for m, pt in enumerate(partes):
                    dr.text(((x[i] + 4) * k, (ys[n + 1] + 5 + 11 * m) * k), pt, font=fr if len(pt) <= 3 else f, fill=0)
    png = caminho.with_suffix(".png"); im.save(png)
    c = canvas.Canvas(str(caminho), pagesize=A4)
    c.drawImage(str(png), 30, 820 - (ys[-1] + 10), width=x[-1] + 10, height=ys[-1] + 10)
    c.save(); png.unlink()


def _base_mod(pasta: Path, pdf: Path, modalidade, linhas):
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    b = pasta / "observatorio.sqlite3"
    con = sqlite3.connect(b)
    con.executescript("CREATE TABLE ato (id TEXT, gerencia TEXT, eixo TEXT, natureza TEXT, modalidade TEXT);"
                      "CREATE TABLE decisao (id TEXT, ato_id TEXT, sha256 TEXT, pagina INTEGER, processo TEXT, matricula TEXT, detalhe TEXT);")
    con.execute("INSERT INTO ato VALUES ('a1','GEDIV','PROGRESSAO','ORIGINAL',?)", (modalidade,))
    for i, (p, m) in enumerate(linhas):
        con.execute("INSERT INTO decisao VALUES (?,?,?,?,?,?,?)", (f"d{i}", "a1", sha, 1, p, m, "{}"))
    con.commit(); con.close()
    return b


@unittest.skipUnless(OK, "Tesseract, Pillow com fonte TrueType ou reportlab ausentes")
class TesteFormasDaGrade(unittest.TestCase):
    """Formas vistas no DOE de janeiro (20/12/2026): título 'Niv./Ant.' em duas linhas com registro de duas alturas
    (09/01 p.24, Resenha 014), classe vertical (09/01 p.24, Resenha 017) e grade sem coluna de classe (13/01 e 31/01)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()); self.acervo = self.tmp / "acervo"; self.acervo.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _ler(self, b):
        R.reler(b, self.acervo, self.tmp / "cache.json")
        con = sqlite3.connect(b); d = {i: json.loads(x) for i, x in con.execute("SELECT id, detalhe FROM decisao")}; con.close()
        return d

    def test_titulo_empilhado_e_linha_de_duas_alturas(self):
        _pdf_grade(self.acervo / "doe.pdf", ["Nº Processo", "Matricula", "Nome", "Niv. Ant.", "Atual"],
                   [("SAD-PSE-2025/90011", "900011-1", "FULANO|DE TAL SOBRENOME", "I", "III")], [95, 55, 80, 34, 30],
                   empilhado=3, alturas=[30])
        d = self._ler(_base_mod(self.tmp, self.acervo / "doe.pdf", "HORIZONTAL", [("SAD-PSE-2025/90011", "900011-1")]))
        self.assertEqual((d["d0"].get("nivel_anterior"), d["d0"].get("nivel_atual")), ("I", "III"))

    def test_classe_vertical(self):
        _pdf_grade(self.acervo / "doe.pdf", ["Processo", "Matricula", "Nome", "Classe", "P/Classe"],
                   [("SAD-PSE-2025/90021", "900021-2", "FULANA DE TAL", "C", "D")], [95, 55, 80, 34, 40])
        d = self._ler(_base_mod(self.tmp, self.acervo / "doe.pdf", "VERTICAL", [("SAD-PSE-2025/90021", "900021-2")]))
        self.assertEqual((d["d0"].get("classe_anterior"), d["d0"].get("classe_posterior")), ("C", "D"))

    def test_grade_sem_coluna_de_classe_vira_nao_publicado(self):
        _pdf_grade(self.acervo / "doe.pdf", ["Processo", "Matricula", "Nome", "Cargo"],
                   [("SAD-PSE-2025/90031", "900031-3", "BELTRANO", "ENFERMEIRO")], [95, 55, 80, 70])
        d = self._ler(_base_mod(self.tmp, self.acervo / "doe.pdf", "VERTICAL", [("SAD-PSE-2025/90031", "900031-3")]))
        self.assertNotIn("classe_anterior", d["d0"]); self.assertNotIn("classe_posterior", d["d0"])
        self.assertEqual((d["d0"]["classe_anterior_estado"], d["d0"]["classe_posterior_estado"]), ("NAO_PUBLICADO", "NAO_PUBLICADO"))


@unittest.skipUnless(OK, "Tesseract, Pillow com fonte TrueType ou reportlab ausentes")
class TesteGradeVariasLinhas(unittest.TestCase):
    """Linhas abaixo da primeira e coluna Nome larga (13/01 e 31/01, indeferimentos): o título é lido na faixa logo
    abaixo da linha de topo, não na faixa acima do registro."""

    def test_quarta_linha_de_indeferimento_sem_classe(self):
        tmp = Path(tempfile.mkdtemp()); acervo = tmp / "acervo"; acervo.mkdir()
        try:
            regs = [(f"SAD-PSE-2025/9004{i}", f"90004{i}-0", "FULANO DE TAL", "AUDITOR FISCAL") for i in range(4)]
            _pdf_grade(acervo / "doe.pdf", ["Processo", "Matricula", "Nome", "Cargo"], regs, [95, 55, 135, 90])
            b = _base_mod(tmp, acervo / "doe.pdf", "VERTICAL", [(r[0], r[1]) for r in regs])
            R.reler(b, acervo, tmp / "cache.json")
            con = sqlite3.connect(b); d = {i: json.loads(x) for i, x in con.execute("SELECT id, detalhe FROM decisao")}; con.close()
            self.assertEqual({d[k]["classe_anterior_estado"] for k in d}, {"NAO_PUBLICADO"})
        finally:
            shutil.rmtree(tmp)
