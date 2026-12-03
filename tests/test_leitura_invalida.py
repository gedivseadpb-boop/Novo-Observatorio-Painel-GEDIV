"""Regra da leitura inválida da página (03/12/2026) na trava do painel. Dados FICTÍCIOS, sem rede.

Um leitor da camada de texto (pypdf, pdfium, pdftotext) que não acha NENHUM valor de NENHUMA decisão da página (pelo
menos 2 decisões) é declarado inválido naquela página; o OCR e o leitor principal nunca são descartados.
"""
from __future__ import annotations

import json
import unittest
from datetime import date
from unittest import mock

from observatorio.nucleo.banco import Banco
from observatorio.operacao import concordancia as K
from observatorio.operacao import diagnostico_painel as D
from tests.test_leitura_multipla import Base

TODOS = ["leitor_principal", "pypdf", "pdfium", "pdftotext", "ocr"]


def falhou_tudo(*leitores) -> dict:
    return {c: list(leitores) for c in K.CAMPOS}


class TesteLeituraInvalida(Base):
    def setUp(self):
        super().setUp()
        self.banco = self.dados / "observatorio.sqlite3"
        self.assertEqual(len(self.ids), 2)
        self.a, self.b = self.ids

    def gravar(self, decisao_id, situacao="DIVERGENTE", div=None, leitores=TODOS, ia=None):
        b = Banco(self.banco)
        try:
            with b.con:
                sha = b.con.execute("SELECT sha256 FROM decisao WHERE id = ?", (decisao_id,)).fetchone()[0]
                b.con.execute(
                    "INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em, "
                    "ia_situacao) VALUES (?,?,?,?,?,?, 'agora', ?) ON CONFLICT (decisao_id) DO UPDATE SET "
                    "situacao = excluded.situacao, leitores = excluded.leitores, divergencias = excluded.divergencias, "
                    "versao = excluded.versao, ia_situacao = excluded.ia_situacao",
                    (decisao_id, sha, situacao, json.dumps(leitores), json.dumps(div or {}), K.VERSAO, ia))
        finally:
            b.fechar()

    def executar(self, sql, *args):
        b = Banco(self.banco)
        try:
            with b.con:
                b.con.execute(sql, args)
        finally:
            b.fechar()

    def os_dois(self, div_a, div_b=None, **kw):
        self.gravar(self.a, div=div_a, **kw)
        self.gravar(self.b, div=div_b if div_b is not None else div_a, **kw)

    # --- solta -----------------------------------------------------------------------------------------------------
    def test_pypdf_falha_tudo_nas_duas_decisoes_e_as_duas_sao_confirmadas(self):
        self.os_dois(falhou_tudo("pypdf"))
        self.assertEqual(K.confirmadas(self.banco), {self.a, self.b})
        r = K.leitura_invalida(self.banco)
        self.assertEqual(r, {"soltas": {self.a, self.b}, "paginas_por_leitor": {"pypdf": 1}})
        self.assertEqual(K.confirmadas_simuladas(self.banco), {self.a, self.b})      # simulação continua coerente

    def test_dois_leitores_de_texto_invalidos_ainda_sobram_tres(self):
        self.os_dois(falhou_tudo("pypdf", "pdftotext"))
        self.assertEqual(K.confirmadas(self.banco), {self.a, self.b})
        self.assertEqual(K.leitura_invalida(self.banco)["paginas_por_leitor"], {"pdftotext": 1, "pypdf": 1})

    def test_com_isencao_do_psm6_no_nome(self):
        leitores = TODOS + ["ocr_psm6"]
        div = falhou_tudo("pypdf")
        div["servidor"] = ["pypdf", "ocr_psm6"]
        self.os_dois(div, leitores=leitores)
        self.assertEqual(K.confirmadas(self.banco), {self.a, self.b})

    # --- não solta -------------------------------------------------------------------------------------------------
    def test_ocr_nunca_e_descartado(self):
        self.os_dois(falhou_tudo("ocr"))
        self.assertEqual(K.confirmadas(self.banco), set())
        self.assertEqual(K.leitura_invalida(self.banco), {"soltas": set(), "paginas_por_leitor": {}})

    def test_psm6_nunca_e_descartado(self):
        self.os_dois(falhou_tudo("ocr_psm6"), leitores=TODOS + ["ocr_psm6"])
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_leitor_principal_nunca_e_descartado(self):
        self.os_dois(falhou_tudo("leitor_principal"))
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_uma_decisao_so_nao_e_prova(self):
        self.gravar(self.a, div=falhou_tudo("pypdf"))
        self.executar("UPDATE decisao SET vigente = 0 WHERE id = ?", self.b)
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_outra_decisao_sem_valores_nao_conta_como_prova(self):
        self.gravar(self.a, div=falhou_tudo("pypdf"))
        self.gravar(self.b, situacao="INCOMPLETA", div={"matricula": ["ausente"]})
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_leitor_que_acha_a_outra_decisao_nao_e_invalido(self):
        self.os_dois(falhou_tudo("pypdf"), {"matricula": ["pypdf"]})
        self.assertEqual(K.confirmadas(self.banco), set())
        self.assertEqual(K.leitura_invalida(self.banco)["paginas_por_leitor"], {})

    def test_outra_decisao_confirmada_impede(self):
        self.gravar(self.a, div=falhou_tudo("pypdf"))
        self.gravar(self.b, situacao="CONFIRMADA")
        self.assertEqual(K.confirmadas(self.banco), {self.b})                  # só a que já era confirmada

    def test_sem_ocr_entre_os_leitores_nao_solta(self):
        self.os_dois(falhou_tudo("pypdf"), leitores=["leitor_principal", "pypdf", "pdfium", "pdftotext"])
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_poucas_leituras_depois_de_tirar_o_invalido(self):
        self.os_dois(falhou_tudo("pypdf", "pdfium"), leitores=["leitor_principal", "pypdf", "pdfium", "ocr"])
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_outro_leitor_tambem_falhando_num_campo_nao_solta(self):
        div = falhou_tudo("pypdf")
        div["matricula"] = ["pypdf", "ocr"]
        self.os_dois(div)
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_regras_na_divergencia_nao_solta(self):
        div = dict(falhou_tudo("pypdf"), regras=["nome contém lotação"])
        self.os_dois(div)
        self.assertEqual(K.confirmadas(self.banco), set())
        self.assertEqual(K.confirmadas_simuladas(self.banco), set())

    def test_campo_ausente_nao_solta(self):
        div = {"processo": ["pypdf"], "servidor": ["pypdf"], "matricula": ["ausente"]}
        self.os_dois(div)
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_reanalise_ja_decidida_nao_e_mexida(self):
        self.os_dois(falhou_tudo("pypdf"), ia="CASO_DIFICIL")
        self.assertEqual(K.confirmadas(self.banco), set())

    def test_trava_da_resenha_continua_barrando(self):
        self.os_dois(falhou_tudo("pypdf"))
        self.executar("UPDATE ato SET numero = '999/2026' WHERE id IN (SELECT ato_id FROM decisao WHERE id IN (?, ?))",
                      self.a, self.b)
        self.assertEqual(K.confirmadas(self.banco), set())
        self.assertEqual(K.leitura_invalida(self.banco)["soltas"], set())

    def test_versao_antiga_nao_conta(self):
        self.os_dois(falhou_tudo("pypdf"))
        self.executar("UPDATE consenso SET versao = '0.9' WHERE decisao_id = ?", self.b)
        self.assertEqual(K.confirmadas(self.banco), set())

    # --- comportamento anterior ------------------------------------------------------------------------------------
    def test_confirmada_e_isencao_do_psm6_iguais_a_antes(self):
        self.gravar(self.a, situacao="CONFIRMADA")
        self.gravar(self.b, div={"servidor": ["ocr_psm6"]}, leitores=TODOS + ["ocr_psm6"])
        self.assertEqual(K.confirmadas(self.banco), {self.a, self.b})
        self.assertEqual(K.leitura_invalida(self.banco)["soltas"], set())
        self.gravar(self.b, div={"processo": ["ocr_psm6"]}, leitores=TODOS + ["ocr_psm6"])
        self.assertEqual(K.confirmadas(self.banco), {self.a})                   # psm6 segue votando no processo
        self.gravar(self.b, div={"servidor": ["ocr_psm6"]}, leitores=["leitor_principal", "ocr_psm6"])
        self.assertEqual(K.confirmadas(self.banco), {self.a})                   # mínimo de leituras, como antes

    def test_reanalise_confirmada_continua_valendo(self):
        self.gravar(self.a, div={"matricula": ["ocr"]}, ia="CONFIRMADA_REANALISE")
        self.gravar(self.b, div={"matricula": ["ocr"]})
        self.assertEqual(K.confirmadas(self.banco), {self.a})

    # --- diagnóstico -----------------------------------------------------------------------------------------------
    def test_diagnostico_conta_sem_dado_pessoal(self):
        self.os_dois(falhou_tudo("pypdf"))
        rel = D.diagnosticar(self.dados, fim=date(2026, 11, 30))
        li = rel["retencao"]["leitura_invalida_da_pagina"]
        self.assertEqual(li["soltas_na_base"], 2)
        self.assertEqual(li["paginas_por_leitor"], {"pypdf": 1})
        texto = D.texto(rel)                                                   # passa pelo _barrar
        self.assertIn("Leitura inválida da página", texto)
        self.assertIn("pypdf em 1 página(s)", texto)
        for proibido in ("PESSOA", "9000305", "9000313", "SAD-PSE", str(self.dados)):
            self.assertNotIn(proibido, texto)


if __name__ == "__main__":
    unittest.main()
