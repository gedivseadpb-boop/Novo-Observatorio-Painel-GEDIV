"""Achados da revisão independente de 22/12/2026. Dados FICTÍCIOS."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import republicacao_pares as RP
from observatorio.leitura import leitor, ocr, releitura_celula as R
from observatorio.nuvem import cloudflare as CF
from observatorio.operacao import publico as PUB
from tests.test_republicacao_pares import ORIG, montar


class Republicacao(unittest.TestCase):
    def _nivel(self, b, ident, nivel):
        with closing(sqlite3.connect(b)) as con:
            con.execute("UPDATE decisao SET detalhe=? WHERE id=?", (json.dumps({"nivel_atual": nivel}), ident)); con.commit()

    def _linhas(self, b):
        with closing(sqlite3.connect(b)) as con:
            return {r[0]: r for r in con.execute("SELECT id, vigente, representada_por, detalhe FROM decisao")}

    def test_conteudo_diferente_segura_a_original_e_nao_conta_duas_vezes(self):
        tmp, b = montar(ORIG); self.addCleanup(tmp.cleanup)
        self._nivel(b, "o7-1", "II"); self._nivel(b, "r22-1", "III")
        self.assertEqual(RP.vincular(b)["conteudo_diferente"], 1)
        l = self._linhas(b)
        self.assertEqual(l["r22-1"][1], 0)
        self.assertEqual(json.loads(l["o7-1"][3])["republicacao_diverge"], ["nivel_atual"])
        self.assertNotIn("republicacao_diverge", l["o7-0"][3] or "{}")

    def test_vinculo_que_deixa_de_valer_devolve_as_linhas(self):
        tmp, b = montar(ORIG); self.addCleanup(tmp.cleanup)
        RP.vincular(b)
        self.assertEqual({v[1] for k, v in self._linhas(b).items() if k.startswith("r22")}, {0})
        with closing(sqlite3.connect(b)) as con:
            con.execute("DELETE FROM decisao WHERE id='o7-0'"); con.commit()
        RP.vincular(b)
        for k, v in self._linhas(b).items():
            if k.startswith("r22"):
                self.assertEqual((v[1], v[2]), (1, None))


class Releitura(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.pasta = Path(t.name); self.banco = self.pasta / "observatorio.sqlite3"
        with closing(sqlite3.connect(self.banco)) as con:
            con.executescript("CREATE TABLE ato(id,modalidade,gerencia,eixo,natureza); CREATE TABLE decisao(id,ato_id,sha256,pagina,processo,matricula,servidor,detalhe);"
                              "INSERT INTO ato VALUES('J','HORIZONTAL','GEDIV','PROGRESSAO','ORIGINAL');"
                              "INSERT INTO decisao VALUES('dj','J','s1',1,'X-PSE-2026/00001','123456-7','FULANA','{}');"
                              "INSERT INTO decisao VALUES('df','J','s2',1,'X-PSE-2026/00001','123456-7','FULANA','{}');")

    def sql(self, q, *p):
        with closing(sqlite3.connect(self.banco)) as con:
            r = con.execute(q, p).fetchall(); con.commit()
        return r

    CHEIO = json.dumps({"nivel_atual": "IV", "nivel_atual_estado": "LIDO_POR_OCR_LOCAL",
                        "releitura_celula": {"nivel_atual": {"estado": "LIDO_POR_OCR_LOCAL"}}})

    def test_releitura_volta_depois_da_reclassificacao_sem_pdf(self):
        self.sql("UPDATE decisao SET detalhe=? WHERE id='dj'", self.CHEIO)
        self.assertEqual(R.guardar_memoria(self.pasta), 1)
        self.sql("UPDATE decisao SET detalhe='{}'")
        self.assertEqual(R.aplicar_memoria(self.pasta), 1)
        self.assertEqual(json.loads(self.sql("SELECT detalhe FROM decisao WHERE id='dj'")[0][0])["nivel_atual"], "IV")
        self.assertEqual(self.sql("SELECT detalhe FROM decisao WHERE id='df'")[0][0], "{}")

    def test_documento_que_so_o_pdf_mostrava_tambem_volta(self):
        self.sql("UPDATE decisao SET detalhe=? WHERE id='dj'", json.dumps({"processo_impresso": {"texto": "X-PSE-202600001"}}))
        R.guardar_memoria(self.pasta)
        self.sql("UPDATE decisao SET detalhe='{}'")
        R.aplicar_memoria(self.pasta)
        self.assertEqual("X-PSE-202600001", json.loads(self.sql("SELECT detalhe FROM decisao WHERE id='dj'")[0][0])["processo_impresso"]["texto"])

    def test_memoria_nao_passa_por_cima_do_que_foi_lido(self):
        self.sql("UPDATE decisao SET detalhe=? WHERE id='dj'", self.CHEIO)
        R.guardar_memoria(self.pasta)
        self.sql("UPDATE decisao SET detalhe=? WHERE id='dj'", json.dumps({"nivel_atual": "V"}))
        self.assertEqual(R.aplicar_memoria(self.pasta), 0)

    def test_acervo_em_subpasta_e_ocr_esgotado_so_deixa_pendente(self):
        import pdfplumber
        (self.pasta / "acervo" / "ab").mkdir(parents=True)
        (self.pasta / "acervo" / "ab" / "x.pdf").write_bytes(b"pdf")
        sha = hashlib.sha256(b"pdf").hexdigest()
        self.assertEqual(list(R._pdfs(self.pasta / "acervo")), [sha])
        self.sql("UPDATE decisao SET sha256=?", sha)

        def estoura(*a, **k):
            raise ocr.OcrEsgotado("limite")
        with mock.patch.object(pdfplumber, "open", lambda f: mock.MagicMock()), mock.patch.object(R, "_linha", estoura):
            r = R.reler(self.banco, self.pasta / "acervo")
        self.assertEqual(r["ocr_esgotado"], 2)
        for (d,) in self.sql("SELECT detalhe FROM decisao"):
            self.assertEqual(json.loads(d)["nivel_atual_estado"], "PENDENTE_DE_LEITURA")


class Traco(unittest.TestCase):
    def _img(self, x0):
        from PIL import Image, ImageDraw
        im = Image.new("L", (100, 20), 255); d = ImageDraw.Draw(im)
        for x in range(0, 70, 10):
            d.rectangle((x, 0, x + 5, 19), fill=0)
        d.rectangle((x0, 9, 82, 11), fill=0)
        d.rectangle((90, 0, 95, 19), fill=0)
        return im

    def test_traco_solto_vale_e_braco_colado_nao(self):
        self.assertTrue(R._tem_traco(self._img(74)))
        self.assertFalse(R._tem_traco(self._img(66)))


class FiguraIgnorada(unittest.TestCase):
    def test_figura_sem_palavra_mas_com_linhas_e_avisada(self):
        for faltam, esperado in ((5, 1), (1, 0)):
            ign = []
            with mock.patch.object(leitor, "_ocr_com_conferencia", lambda *a, **k: ([], [], faltam)):
                leitor._ler_regioes_sem_texto(mock.MagicMock(), [], [(0, 0, 9, 9)], ign)
            self.assertEqual(len(ign), esperado)


class Comando(unittest.TestCase):
    def test_a_etapa_da_rotina_existe_no_programa_e_roda(self):
        from observatorio.operacao import __main__ as M
        with mock.patch.object(R, "etapa_da_rotina", return_value={"ok": 1}) as etapa, mock.patch("builtins.print"):
            self.assertEqual(0, M.main(["reler-celulas", "--dados", "x"]))
        etapa.assert_called_once()


class Publicacao(unittest.TestCase):
    def test_processo_so_de_algarismos_e_recusado(self):
        for ruim in ("83999990000", "123.456.789-09", "1234567"):
            self.assertIsNone(PUB._PROCESSO.match(ruim))
        for bom in ("", "SAD-PSE-2026/00001", "2027/2025"):
            self.assertIsNotNone(PUB._PROCESSO.match(bom))

    def test_nivel_so_romano_ou_classe(self):
        for ruim in ("7", "123", "IIII", "G", "VX"):
            self.assertIsNone(PUB._NIVEL.match(ruim))
        for bom in ("", "I", "IV", "VIII", "IX", "X", "A", "F"):
            self.assertIsNotNone(PUB._NIVEL.match(bom))

    def test_endereco_de_teste_usa_so_os_meses_aprovados(self):
        class Parou(Exception):
            pass
        recebidos = []

        def gerar(_, meses=None):
            recebidos.append(meses); raise Parou
        with mock.patch.object(CF, "gerar_completo", gerar), mock.patch.object(PUB, "meses_aprovados", lambda *a: {"2026-01"}), \
             mock.patch.object(CF, "ler_config", lambda *a: {"projeto": "p", "kv_id": "k"}):
            self.assertRaises(Parou, CF.staging, "x")
        self.assertEqual(recebidos, [{"2026-01"}])


if __name__ == "__main__":
    unittest.main()
