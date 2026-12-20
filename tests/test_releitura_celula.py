"""Releitura dirigida de nível/classe vazios. PDF sintético com grade real; dados FICTÍCIOS.

Controles (bastão 19/12): branco legítimo com vizinha preenchida; célula impressa perdida na extração; valor já lido
não é sobrescrito; linha não localizada vira PENDENTE; grade sem a coluna vira NAO_PUBLICADO; nunca copia a vizinha.
"""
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
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    OK = True
except Exception:          # sem Tesseract/reportlab o teste é pulado (não "passa" por omissão)
    OK = False

from observatorio.leitura import releitura_celula as R

LINHAS = [("SAD-PSE-2025/90001", "900001-1", "III", "IV"),
          ("SAD-PSE-2025/90002", "900002-2", "II", ""),       # branco legítimo na coluna Atual
          ("SAD-PSE-2025/90003", "900003-3", "V", "VI")]


def _pdf(caminho: Path, com_colunas=True):
    c = canvas.Canvas(str(caminho), pagesize=A4)
    x = [40, 170, 250, 330, 390] if com_colunas else [40, 170, 250]
    topo = 700
    cab = ["Nº Processo", "Matricula", "Niv. Ant.", "Atual"] if com_colunas else ["Nº Processo", "Matricula"]
    c.setFont("Helvetica", 9)
    for i, t in enumerate(cab):
        c.drawString(x[i] + 4, topo + 6, t)
    ys = [topo + 20, topo] + [topo - 20 * (k + 1) for k in range(len(LINHAS))]
    for y in ys:
        c.line(x[0], y, x[-1], y)
    for xx in x:
        c.line(xx, ys[0], xx, ys[-1])
    for k, (p, m, a, b) in enumerate(LINHAS):
        y = topo - 20 * (k + 1) + 6
        c.drawString(x[0] + 4, y, p)
        c.drawString(x[1] + 4, y, m)
        if com_colunas:
            c.setFont("Helvetica", 11)
            c.drawString(x[2] + 22, y, a)
            if b:
                c.drawString(x[3] + 22, y, b)
            c.setFont("Helvetica", 9)
    c.save()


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


def _det(b):
    con = sqlite3.connect(b)
    r = {i: json.loads(d) for i, d in con.execute("SELECT id, detalhe FROM decisao")}
    con.close()
    return r


@unittest.skipUnless(OK, "Tesseract ou reportlab ausentes")
class TesteReleituraCelula(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.acervo = self.tmp / "acervo"; self.acervo.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_celula_perdida_e_lida_branco_legitimo_e_valor_existente_preservado(self):
        _pdf(self.acervo / "doe.pdf")
        b = _base(self.tmp, self.acervo / "doe.pdf", [
            {},                                                   # perdeu os dois na extração
            {"nivel_anterior": "II"},                             # Atual em branco legítimo; vizinhas preenchidas
            {"nivel_anterior": "V", "nivel_atual": "VI"}])        # já lido: não mexer
        r = R.reler(b, self.acervo, self.tmp / "cache.json")
        d = _det(b)
        self.assertEqual((d["d0"]["nivel_anterior"], d["d0"]["nivel_atual"]), ("III", "IV"))
        self.assertEqual(d["d0"]["releitura_celula"]["nivel_atual"]["resolucoes"], [300, 450])
        self.assertNotIn("nivel_atual", {k for k, v in d["d1"].items() if v and k == "nivel_atual"})   # não copiou IV/VI
        self.assertEqual(d["d1"]["nivel_atual_estado"], "NAO_PUBLICADO")
        self.assertEqual(d["d2"], {"nivel_anterior": "V", "nivel_atual": "VI"})
        self.assertEqual(r["lidos_por_ocr"], 2)

    def test_rerrodar_usa_cache_e_nao_muda_nada(self):
        _pdf(self.acervo / "doe.pdf")
        b = _base(self.tmp, self.acervo / "doe.pdf", [{}, {}, {}])
        R.reler(b, self.acervo, self.tmp / "cache.json")
        antes = _det(b)
        r2 = R.reler(b, self.acervo, self.tmp / "cache.json")
        self.assertEqual(_det(b), antes)
        self.assertEqual(r2["campos_vazios_examinados"], 0)          # estados já registrados: nada a refazer

    def test_grade_sem_coluna_e_linha_nao_localizada(self):
        _pdf(self.acervo / "doe.pdf", com_colunas=False)
        b = _base(self.tmp, self.acervo / "doe.pdf", [{}, {}, {}])
        con = sqlite3.connect(b); con.execute("UPDATE decisao SET processo = 'SAD-PSE-2025/99999', matricula = '' WHERE id = 'd2'"); con.commit(); con.close()
        R.reler(b, self.acervo)
        d = _det(b)
        self.assertEqual(d["d0"]["nivel_anterior_estado"], "NAO_PUBLICADO")
        self.assertEqual(d["d2"]["nivel_anterior_estado"], "PENDENTE_DE_LEITURA")
        self.assertNotIn("nivel_anterior", d["d0"])


if __name__ == "__main__":
    unittest.main()
