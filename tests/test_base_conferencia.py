"""Base oficial de conferência (planilha duvidas-para-conferir.xlsx no Drive). Dados FICTÍCIOS.
Regras dela (03/12/2026): o robô só acrescenta linhas novas; nunca mexe no que ela preencheu nem na OBSERVAÇÃO."""
from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import base_conferencia as B
from observatorio.operacao import concordancia as K
from observatorio.operacao.revisao_planilha import ler_xlsx
from observatorio.painel.exportacao import xlsx
from tests.test_csv_diario import BLOCO


def _base(pasta: Path):
    banco = Banco(pasta / "observatorio.sqlite3")
    try:
        sha = "b" * 64
        banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
        banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "TEXTO", "colunas": 2, "texto": BLOCO,
                                                    "palavras": 60, "qualidade": "OK"}], "1890", "2026-11-10", None)
        PROC.classificar_pendentes(banco)
        return banco.con.execute("SELECT id, processo FROM decisao WHERE vigente = 1 ORDER BY rowid").fetchall()
    finally:
        banco.fechar()


class TesteBaseDeConferencia(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.dados = Path(tmp.name)
        self.d = _base(self.dados)
        self.arq = self.dados / "drive" / B.NOME

    def test_cria_quando_nao_existe_com_as_colunas_dela_em_branco(self):
        self.arq.parent.mkdir()
        r = B.acrescentar(self.dados, self.arq)
        self.assertEqual(r["situacao"], "CRIADA")
        linhas = ler_xlsx(self.arq, aba=B.ABA)
        self.assertEqual(linhas[0], B.COLUNAS_BASE)
        self.assertEqual(len(linhas) - 1, len(self.d))
        for c in B.COLUNAS_DELA:
            self.assertTrue(all(not (l[linhas[0].index(c)] if linhas[0].index(c) < len(l) else "") for l in linhas[1:]))

    def test_so_acrescenta_e_nunca_mexe_no_que_ela_preencheu(self):
        (a, pa), (b, _pb) = self.d[0], self.d[1]
        self.arq.parent.mkdir()
        cab = B.COLUNAS_BASE
        dela = [a, "Resenha 301/2026", "07/04/2026", "3", "", "", "", "", "", "Técnicos Administrativos", "", "", pa,
                "NOME QUE ELA CONFERIU", "", "", "", "", "SIM", "", "", "Republicado por Incorreção"]
        self.arq.write_bytes(xlsx({B.ABA: [cab, dela], "corrigida": [["ID_Decisao", "Concorda (SIM/NAO)"], ["zz", "NAO"]]}))
        antes = zipfile.ZipFile(self.arq).read("xl/worksheets/sheet2.xml")
        r = B.acrescentar(self.dados, self.arq)
        self.assertEqual(r["situacao"], "ACRESCENTADAS")
        self.assertEqual(r["linhas_novas"], len(self.d) - 1)          # a linha dela (mesmo id) não volta
        linhas = ler_xlsx(self.arq, aba=B.ABA)
        self.assertEqual(linhas[1][:len(dela)], dela)                 # a linha dela ficou exatamente igual
        self.assertIn(b, [l[0] for l in linhas[2:]])
        obs = cab.index("OBSERVAÇÃO"); conc = cab.index("Concorda (SIM/NAO)")
        for l in linhas[2:]:                                          # o robô não escreve nas colunas dela
            self.assertEqual(l[obs] if obs < len(l) else "", "")
            self.assertEqual(l[conc] if conc < len(l) else "", "")
        self.assertEqual(zipfile.ZipFile(self.arq).read("xl/worksheets/sheet2.xml"), antes)   # outra aba intacta
        self.assertEqual(B.acrescentar(self.dados, self.arq)["situacao"], "SEM_NOVIDADE")     # 2ª coleta: nada

    def test_mesma_resenha_e_processo_com_outro_id_nao_duplica(self):
        self.arq.parent.mkdir()
        _a, pa = self.d[0]
        cab = B.COLUNAS_BASE
        self.arq.write_bytes(xlsx({B.ABA: [cab, ["id-de-outra-base", "Resenha 301/2026", "", "", "", "", "", "", "", "",
                                                 "", "", pa]]}))
        r = B.acrescentar(self.dados, self.arq)
        self.assertEqual(r["linhas_novas"], len(self.d) - 1)

    def test_planilha_aberta_nao_perde_nada(self):
        self.arq.parent.mkdir()
        self.arq.write_bytes(xlsx({B.ABA: [B.COLUNAS_BASE]}))
        from unittest import mock
        with mock.patch.object(B.os, "replace", side_effect=PermissionError):
            r = B.acrescentar(self.dados, self.arq)
        self.assertEqual(r["situacao"], "ARQUIVO_ABERTO")
        self.assertEqual(r["linhas_esperando"], len(self.d))
        self.assertFalse(list(self.arq.parent.glob("*.gravando")))


class TesteDataDaPrimeiraPublicacao(unittest.TestCase):
    def test_observacao_dela_da_a_data_da_primeira_publicacao(self):
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t); (pasta / "revisao").mkdir()
            cab = ["ID_Decisao", "Concorda (SIM/NAO)", "OBSERVAÇÃO"]
            (pasta / "revisao" / "duvidas-para-conferir.xlsx").write_bytes(xlsx({"duvidas-para-conferir": [
                cab, ["d1", "SIM", "PUBLIQUE-SE  - Publicado no D.O.E Edição do dia 08/04/2026   Republicado por Incorreção"],
                ["d2", "NAO", "Publicado no D.O.E Edição do dia07/04/2026 Republicado por Incorreção"]]}))
            datas = K.datas_da_primeira_publicacao(pasta)
            self.assertEqual(datas["d1"], "2026-04-08")
            self.assertNotIn("d2", datas)
            self.assertEqual(datas["1b71754d53d6ac426030"], "2026-04-07")      # linhas 2 a 17 (lista fixa)

    def test_painel_usa_a_data_mais_antiga(self):
        from datetime import date
        from observatorio.operacao import publico as PUB
        from observatorio.painel import indicadores
        with tempfile.TemporaryDirectory() as t:
            pasta = Path(t)
            _base(pasta)
            banco = Banco(pasta / "observatorio.sqlite3")
            try:
                linhas = indicadores.painel(banco, {"escopo": "pendente"}, indicadores.GERENCIA_PERFIL)["linhas"]
            finally:
                banco.fechar()
            ids = {l["id"] for l in linhas}
            alvo = sorted(ids)[0]
            p = PUB.montar(linhas, ids, date(2026, 1, 1), date(2026, 12, 31), {alvo: "2026-04-08"})
            datas = {r["id"]: r["date"] for r in p["rows"]} if p["rows"] and "id" in p["rows"][0] else None
            self.assertTrue(any(r["date"] == "2026-04-08" for r in p["rows"]))


class TesteArquivoDoDrive(unittest.TestCase):
    def test_aceita_relacoes_com_target_antes_do_id(self):
        """O arquivo da planilha mãe no Drive escreve Target antes de Id; o robô acha a aba do mesmo jeito."""
        import io
        with tempfile.TemporaryDirectory() as t:
            dados = Path(t); ids = _base(dados)
            arq = dados / "mae.xlsx"
            original = xlsx({"corrigida": [["ID_Decisao"]], B.ABA: [B.COLUNAS_BASE]})
            zin, buf = zipfile.ZipFile(io.BytesIO(original)), io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
                for n in zin.namelist():
                    dado = zin.read(n)
                    if n == "xl/_rels/workbook.xml.rels":
                        import re
                        dado = re.sub(rb'<Relationship Id="([^"]+)" ([^>]*?)Target="([^"]+)"',
                                      rb'<Relationship \2Target="\3" Id="\1"', dado)
                    zout.writestr(n, dado)
            arq.write_bytes(buf.getvalue())
            r = B.acrescentar(dados, arq)
            self.assertEqual(r["situacao"], "ACRESCENTADAS")
            self.assertEqual([l[0] for l in ler_xlsx(arq, aba=B.ABA)[1:]], [i for i, _ in ids])


class TesteLinhasVaziasDoEditor(unittest.TestCase):
    def test_linhas_vazias_formatadas_no_fim_nao_empurram_as_novas(self):
        xml = ('<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>ID_Decisao</t></is></c></row>'
               '<row r="2"><c r="A2"><v>1</v></c></row><row r="3" s="4"><c r="A3" s="4"/></row><row r="4"/></sheetData>')
        saida = B._sem_linhas_vazias_no_fim(xml)
        self.assertIn('<row r="2">', saida)
        self.assertNotIn('r="3"', saida)
        self.assertNotIn('r="4"', saida)
