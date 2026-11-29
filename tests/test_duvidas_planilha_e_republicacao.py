"""Testes de D-28 (leitura completa de 'republicação' + data no filtro ou 'N/A'),
planilha diária em Excel (.xlsx) com listas suspensas ('opções em colapso') e coluna Motivo,
e comando aplicar-duvidas com trava de versão e trilha de auditoria.

Todos os dados abaixo são 100% FICTÍCIOS.
"""
from __future__ import annotations

import tempfile
import unittest
import zipfile
from datetime import date
from pathlib import Path

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv import classificador as K
from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.operacao import duvidas_csv as D
from observatorio.painel import exportacao as EXP
from observatorio.painel import indicadores, republicacao
from tests.test_csv_diario import BLOCO


CAB_REP = (
    "SECRETARIA DE ESTADO DA ADMINISTRACAO RESENHA Nº : 910/2099 - DEREH/GS/SEAD\n"
    "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS EXPEDIENTE DO DIA : 14-05-2099\n"
    "GERENCIA EXECUTIVA DE CONC. DE DIREITOS E VANTAGENS\n"
    "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os Processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo TEC. ADM.\n"
    "Processo Matricula Nome Cargo Classe P/Classe\n"
    "SAD-PSE-2099/91001 910001-1 SERVIDOR FICTICIO ALFA TECNICO ADMINISTRATIVO A B\n"
)


class TesteD28RepublicacaoCompleta(unittest.TestCase):
    def test_leitura_completa_da_palavra_republicacao_e_flexoes(self):
        for frase in (
            "REPUBLICAÇÃO POR INCORREÇÃO",
            "REPUBLICAÇÕES DE ATOS ANTERIORES",
            "REPUBLICANDO POR INCORREÇÃO",
            "REPUBLICA-SE POR INCORREÇÃO",
            "RepublIcacao por incorrecao",
        ):
            self.assertEqual(K._natureza(C.normalizar(frase))[0], C.REPUBLICACAO, frase)
        self.assertEqual(K._natureza(C.normalizar("REPÚBLICA FEDERATIVA DO BRASIL")), (C.ORIGINAL, None))

    def test_republicacao_com_data_vai_para_o_filtro_e_sem_data_marca_na(self):
        com_data = CAB_REP + "Publicado no D.O.E. Edição do dia: 10/05/2099\nREPUBLICAÇÃO POR INCORREÇÃO\nPUBLIQUE-SE\n"
        sem_data = CAB_REP + "REPUBLICAÇÃO POR INCORREÇÃO\nPUBLIQUE-SE\n"

        r_com = K.classificar([(1, com_data)], "a" * 64)
        self.assertEqual(r_com.atos[0].natureza, C.REPUBLICACAO)
        self.assertIn("publicação original em 2099-05-10", " ".join(r_com.atos[0].pendencias))
        self.assertIn("(publicação original em 10/05/2099)", r_com.outras[0].titulo)

        r_sem = K.classificar([(1, sem_data)], "b" * 64)
        self.assertEqual(r_sem.atos[0].natureza, C.REPUBLICACAO)
        self.assertIn("publicação original: N/A", " ".join(r_sem.atos[0].pendencias))
        self.assertIn("(publicação original: N/A)", r_sem.outras[0].titulo)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        banco = Banco(Path(tmp.name) / "observatorio.sqlite3")
        try:
            for idx, (txt, dt) in enumerate(((com_data, "2099-05-15"), (sem_data.replace("910/2099", "911/2099"), "2099-05-16")), 1):
                sha = str(idx) * 64
                banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
                banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 1, "metodo": "TEXTO", "colunas": 2, "texto": txt,
                                                            "palavras": 80, "qualidade": "OK"}], str(19000 + idx), dt, None)
            PROC.classificar_pendentes(banco)
            linhas = indicadores._linhas(banco)
            por_res = {l["resenha"]: l for l in linhas}
            self.assertEqual(por_res["910/2099"]["data"], "2099-05-10")
            self.assertEqual(por_res["910/2099"]["data_original"], "2099-05-10")
            self.assertEqual(por_res["911/2099"]["data_original"], "N/A")
        finally:
            banco.fechar()


class TestePlanilhaDiariaComColapsoEAplicarDuvidas(unittest.TestCase):
    def _criar_banco(self, pasta: Path) -> None:
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            sha = "c" * 64
            banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', 'agora')", (sha,))
            banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 3, "metodo": "OCR", "colunas": 2, "texto": BLOCO,
                                                        "palavras": 60, "qualidade": "OK"}], "1990", "2099-05-10", None)
            PROC.classificar_pendentes(banco)
            banco.con.execute("UPDATE decisao SET matricula = NULL WHERE rowid = (SELECT MIN(rowid) FROM decisao)")
            banco.con.commit()
        finally:
            banco.fechar()

    def test_gera_planilha_xlsx_do_dia_com_listas_em_colapso_e_coluna_motivo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        self._criar_banco(pasta)

        r = D.gerar(pasta, data_ref=date(2099, 5, 10))
        self.assertEqual(r["situacao"], "GERADO")
        arq = Path(r["planilha_do_dia"])
        self.assertEqual(arq.name, "duvidas-do-dia-2099-05-10.xlsx")
        self.assertTrue(arq.is_file())

        with zipfile.ZipFile(arq) as z:
            xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        self.assertIn('<dataValidations count="4">', xml)
        self.assertIn("&quot;SIM,NAO&quot;", xml)
        self.assertIn("&quot;Confirmar,Corrigir,Rejeitar&quot;", xml)
        self.assertIn("Classe_Anterior", xml)
        self.assertIn("Motivo", xml)
        self.assertIn("Data_Original_Republicacao", xml)

    def test_aplicar_duvidas_xlsx_corrige_com_auditoria_e_recusa_desatualizada(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        self._criar_banco(pasta)

        r = D.gerar(pasta, data_ref=date(2099, 5, 10))
        linhas = D.linhas_planilha_do_dia(pasta)
        self.assertEqual(len(linhas), 1)
        idx = {c: i for i, c in enumerate(D.COLUNAS_PLANILHA)}

        # Preenche resposta válida com Corrigir + Motivo
        linha_ok = list(linhas[0])
        linha_ok[idx["Concorda"]] = "NAO"
        linha_ok[idx["Acao"]] = "Corrigir"
        linha_ok[idx["Consultei_PDF"]] = "SIM"
        linha_ok[idx["Campo_Corrigido"]] = "Matricula"
        linha_ok[idx["Valor_Corrigido"]] = "999111-2"
        linha_ok[idx["Motivo"]] = "Conferido no PDF oficial ficticio"

        arq_ok = pasta / "exportacao" / "preenchida-ok.xlsx"
        arq_ok.write_bytes(EXP.xlsx({"Duvidas_do_Dia": [D.COLUNAS_PLANILHA, linha_ok]}))
        res = D.aplicar(pasta, arq_ok, autor="gestora.ficticia")
        self.assertEqual((res["situacao"], res["aplicadas"], res["recusadas"]), ("APLICADO", 1, 0))

        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            row = banco.con.execute("SELECT matricula, validacao FROM decisao WHERE id = ?", (linha_ok[0],)).fetchone()
            self.assertEqual((row["matricula"], row["validacao"]), ("999111-2", "CONFERIDO"))
            corr = banco.con.execute("SELECT campo, valor_corrigido, justificativa FROM correcao WHERE alvo_id = ?", (linha_ok[0],)).fetchone()
            self.assertEqual(corr["campo"], "matricula")
            self.assertIn("Conferido no PDF oficial ficticio", corr["justificativa"])
        finally:
            banco.fechar()

        # Tentar aplicar de novo com a impressão digital antiga deve ser recusado (trava de versão)
        res_antiga = D.aplicar(pasta, arq_ok, autor="gestora.ficticia")
        self.assertEqual((res_antiga["aplicadas"], res_antiga["recusadas"]), (0, 1))

    def test_aplicar_duvidas_csv_rejeita_linha_e_exige_pdf_para_confirmar(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        pasta = Path(tmp.name)
        self._criar_banco(pasta)

        linhas = D.linhas_planilha_do_dia(pasta)
        did = linhas[0][0]
        csv_path = pasta / "exportacao" / "resposta.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        csv_path.write_text(
            "ID_Decisao;Concorda (SIM/NAO);Correcao_se_NAO;Motivo\n"
            f"{did};NAO;EXCLUIR LINHA;Linha de rodape ficticia\n",
            encoding="utf-8",
        )
        res = D.aplicar(pasta, csv_path, autor="gestora.ficticia")
        self.assertEqual((res["situacao"], res["aplicadas"], res["recusadas"]), ("APLICADO", 1, 0))
        banco = Banco(pasta / "observatorio.sqlite3")
        try:
            val = banco.con.execute("SELECT validacao FROM decisao WHERE id = ?", (did,)).fetchone()[0]
            self.assertEqual(val, "REJEITADO")
        finally:
            banco.fechar()


if __name__ == "__main__":
    unittest.main()
