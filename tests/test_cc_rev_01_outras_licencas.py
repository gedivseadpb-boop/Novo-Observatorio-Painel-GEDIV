"""CC-02 (23/12/2026): a rotina diária grava as Outras Licenças, com os PDFs ainda na pasta, sem mudar o total da GEDIV e sem
perder, no dia seguinte, o que a grade completou antes de o PDF ser descartado. Dados FICTÍCIOS."""
import contextlib
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest import mock

from observatorio.gerencias.gediv import outras_licencas as OL
from observatorio.leitura import ocr
from observatorio.operacao import __main__ as CLI
from observatorio.operacao import rotina, saida

PDF = b"%PDF ficticio"
SHA = hashlib.sha256(PDF).hexdigest()
CAB = ("Nº da Resenha: 018/2099\nDIRETORIA EXECUTIVA DE RECURSOS HUMANOS GERÊNCIA EXECUTIVA CONC. DE DIREITOS E VANTAGENS\n"
       "TIPO DE LICENÇA => MATERNIDADE (180 DIAS)\n")
INTEIRA = "SEC.EST.SAUDE PESSOA FICTICIA UM 9100001 RGPS 180 28/12/2098 25/06/2099\n"
PARTIDA = "180 20/12/2098 17/06/2099\n"
CELULAS = {"matricula": "9200003", "regime": "RGPS", "dias": "180", "inicio": "20/12/2098", "termino": "17/06/2099"}


def _grade(itens, pdf, cache=None):
    """No lugar do OCR: a grade completa as linhas partidas (o OCR de verdade é provado em test_outras_licencas_grade)."""
    for it in itens:
        if it.situacao != "LIDA":
            for c, v in CELULAS.items():
                setattr(it, c, v)
            it.situacao, it.pendencias = "LIDA", ["campos lidos célula a célula na grade (OCR local, duas leituras iguais)"]
    return {"campos_completados": 5}


class OutrasLicencasNaRotina(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.dados = Path(t.name)
        self.banco = self.dados / "observatorio.sqlite3"
        self.pdf = self.dados / "acervo" / SHA[:2] / f"{SHA}.pdf"          # como a pasta do robô guarda
        self.pdf.parent.mkdir(parents=True); self.pdf.write_bytes(PDF)
        with closing(sqlite3.connect(self.banco)) as con:
            con.executescript("CREATE TABLE publicacao(sha256, data_publicacao); CREATE TABLE pagina(sha256, numero, texto);"
                              "CREATE TABLE decisao(id, vigente); INSERT INTO decisao VALUES('d1', 1);")
            con.execute("INSERT INTO publicacao VALUES(?, '2099-01-09')", (SHA,))
            con.execute("INSERT INTO pagina VALUES(?, 1, ?)", (SHA, CAB + INTEIRA + PARTIDA)); con.commit()

    def _linhas(self):
        with closing(sqlite3.connect(self.banco)) as con:
            con.row_factory = sqlite3.Row
            return [dict(r) for r in con.execute("SELECT * FROM outra_licenca ORDER BY rowid")]

    def _comando(self):
        with contextlib.redirect_stdout(io.StringIO()) as tela:
            codigo = CLI.main(["outras-licencas", "--dados", str(self.dados)])
        return codigo, tela.getvalue()

    def test_comando_acha_o_pdf_na_subpasta_e_nao_muda_as_decisoes(self):
        with mock.patch.object(OL, "completar_pela_grade", side_effect=_grade):
            codigo, tela = self._comando()
        self.assertEqual(saida.SUCESSO, codigo)
        self.assertEqual([("9100001", "LIDA"), ("9200003", "LIDA")], [(x["matricula"], x["situacao"]) for x in self._linhas()])
        with closing(sqlite3.connect(self.banco)) as con:
            self.assertEqual([("d1", 1)], con.execute("SELECT * FROM decisao").fetchall())
        self.assertNotIn("9200003", tela)                    # o relatório só tem contagem

    def test_no_dia_seguinte_sem_o_pdf_nada_se_perde(self):
        with mock.patch.object(OL, "completar_pela_grade", side_effect=_grade):
            OL.gravar(self.banco, self.dados / "acervo")
        antes = self._linhas()
        self.pdf.unlink()
        r = OL.gravar(self.banco, self.dados / "acervo")
        self.assertEqual(antes, self._linhas())
        self.assertEqual(1, r["devolvidas_da_grade_anterior"])

    def test_linha_que_mudou_na_releitura_nao_recebe_valor_antigo(self):
        with mock.patch.object(OL, "completar_pela_grade", side_effect=_grade):
            OL.gravar(self.banco, self.dados / "acervo")
        self.pdf.unlink()
        with closing(sqlite3.connect(self.banco)) as con:
            con.execute("UPDATE pagina SET texto = ?", (CAB + INTEIRA + "180 21/12/2098 18/06/2099\n",)); con.commit()
        OL.gravar(self.banco, self.dados / "acervo")
        x = self._linhas()[1]
        self.assertEqual((None, "PENDENTE_DE_LEITURA"), (x["matricula"], x["situacao"]))

    def test_falha_na_grade_deixa_pendente_e_avisa_sem_derrubar_a_rotina(self):
        for erro in (ocr.OcrEsgotado("limite"), RuntimeError("PDF ruim")):
            with self.subTest(erro=type(erro).__name__), mock.patch.object(OL, "completar_pela_grade", side_effect=erro):
                codigo, tela = self._comando()
                self.assertEqual(saida.CONCLUIDO_COM_PENDENCIAS, codigo)
                self.assertEqual({type(erro).__name__: 1}, json.loads(tela)["edicoes_com_falha_na_grade"])
                x = self._linhas()[1]
                self.assertEqual("PENDENTE_DE_LEITURA", x["situacao"])
                self.assertIn(type(erro).__name__, x["pendencias"])

    def test_queda_no_meio_mantem_a_tabela_anterior(self):
        with mock.patch.object(OL, "completar_pela_grade", side_effect=_grade):
            OL.gravar(self.banco, self.dados / "acervo")
        antes = self._linhas()
        with mock.patch.object(OL, "marcar_registros", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            OL.gravar(self.banco, self.dados / "acervo")
        self.assertEqual(antes, self._linhas())

    def test_rotina_chama_depois_da_releitura_e_antes_do_descarte(self):
        with mock.patch.object(rotina, "_cli", return_value=0), mock.patch.dict("os.environ", {"GEDIV_SEM_ACERVO": "1"}):
            etapas = [e["etapa"] for e in rotina.executar(self.dados, hoje=date(2026, 12, 23))["etapas"]]
        self.assertEqual(etapas.index("releitura_das_celulas") + 1, etapas.index("outras_licencas"))
        self.assertLess(etapas.index("outras_licencas"), etapas.index("descartar_pdfs"))


if __name__ == "__main__":
    unittest.main()
