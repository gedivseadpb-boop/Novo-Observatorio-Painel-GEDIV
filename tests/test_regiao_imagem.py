"""Regra da região-imagem (20/12/2026): em página mista, leitor de texto que não tinha o que ler se abstém para AQUELA
decisão, só com OCR duplo + leitor principal concordando. Casos positivo, negativos e vizinhos. Dados fictícios."""
import unittest
from observatorio.operacao import concordancia as K

T = ["pypdf", "pdfium", "pdftotext"]
NOMES = ["leitor_principal"] + T + ["ocr", "ocr_psm4"]


def cego():
    return {c: list(T) for c in K.CAMPOS}


class TesteRegiaoImagem(unittest.TestCase):
    def test_positivo_coluna_imagem(self):
        self.assertTrue(K.abstem_na_regiao_imagem(cego(), NOMES, "TEXTO+OCR"))

    def test_negativo_pagina_so_texto(self):
        self.assertFalse(K.abstem_na_regiao_imagem(cego(), NOMES, "TEXTO"))

    def test_negativo_ocr_tambem_falhou(self):
        d = cego(); d["matricula"] = T + ["ocr_psm4"]
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))

    def test_negativo_texto_viu_parte_da_linha(self):
        d = cego(); del d["servidor"]                 # o nome está na camada de texto: não é região-imagem
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))

    def test_negativo_um_leitor_de_texto_achou_um_campo(self):
        d = cego(); d["processo"] = ["pypdf", "pdfium"]
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))

    def test_negativo_regra_pendente_nivel(self):
        d = cego(); d["regras"] = ["nível/classe não lido"]
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))

    def test_negativo_campo_ausente(self):
        d = cego(); d["matricula"] = ["ausente"]
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))

    def test_negativo_sem_segundo_ocr(self):
        self.assertFalse(K.abstem_na_regiao_imagem(cego(), ["leitor_principal"] + T + ["ocr"], "TEXTO+OCR"))

    def test_negativo_principal_falhou(self):
        d = {c: ["leitor_principal"] + T for c in K.CAMPOS}
        self.assertFalse(K.abstem_na_regiao_imagem(d, NOMES, "TEXTO+OCR"))


if __name__ == "__main__":
    unittest.main()
