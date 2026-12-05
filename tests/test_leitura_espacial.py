"""Testes da leitura espacial, detecção geométrica de grades e continuidade entre páginas.

Cobre integralmente:
- As 5 verificações do Caso 001 (Resenha 023/2026 e Resenha 029/2026 nas páginas 6–7 de 13/01/2026).
- Bloqueio obrigatório de atribuição quando falta a página anterior.
- Regressão em PDFs reais (13/01/2026 p. 6–7 e 09/01/2026 p. 24) quando disponíveis no ambiente.
"""
from __future__ import annotations

from pathlib import Path
import unittest

from observatorio.leitura.espacial import (
    BlocoColuna,
    analisar_paginas_espacial,
    maquina_estados_resenha,
)


def _blocos_caso_001() -> list[BlocoColuna]:
    """Reprodução fiel da disposição visual das páginas 6 e 7 de 13/01/2026."""
    sig_padrao = (0.0, 0.18, 0.34, 0.68, 0.85, 0.99)
    return [
        # Página 6 — Coluna Esquerda (atos fora da GEDIV)
        BlocoColuna(pagina=6, coluna="ESQ", ordem=1, tipo="NOVO_ATO", texto="Leis e atos governamentais"),
        BlocoColuna(pagina=6, coluna="ESQ", ordem=2, tipo="NOVO_ATO", texto="Portaria 018/2026"),
        # Página 6 — Coluna Direita
        BlocoColuna(pagina=6, coluna="DIR", ordem=1, tipo="CABECALHO_RESENHA", resenha="023/2026", assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=6, coluna="DIR", ordem=2, tipo="TABELA", registros=8, sem_cabecalho=False, assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=6, coluna="DIR", ordem=3, tipo="PUBLIQUE_SE"),
        BlocoColuna(pagina=6, coluna="DIR", ordem=4, tipo="CABECALHO_RESENHA", resenha="029/2026", assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=6, coluna="DIR", ordem=5, tipo="TABELA", registros=14, sem_cabecalho=False, assinatura_colunas=sig_padrao),
        # Página 7 — Coluna Esquerda (continuação sem cabeçalho da 029/2026 + PUBLIQUE-SE + 024 + 025)
        BlocoColuna(pagina=7, coluna="ESQ", ordem=1, tipo="TABELA", registros=4, sem_cabecalho=True, assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=2, tipo="PUBLIQUE_SE"),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=3, tipo="CABECALHO_RESENHA", resenha="024/2026", assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=4, tipo="TABELA", registros=5, sem_cabecalho=False, assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=5, tipo="PUBLIQUE_SE"),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=6, tipo="CABECALHO_RESENHA", resenha="025/2026", assinatura_colunas=sig_padrao),
        BlocoColuna(pagina=7, coluna="ESQ", ordem=7, tipo="TABELA", registros=1, sem_cabecalho=False, assinatura_colunas=sig_padrao),
    ]


class TestLeituraEspacialCaso001(unittest.TestCase):
    def test_1_preservacao_resenha_na_quebra_de_pagina(self):
        res = maquina_estados_resenha(_blocos_caso_001(), paginas_lidas=[6, 7])
        self.assertEqual(res.totais_por_resenha["029/2026"], 18)
        self.assertEqual(len(res.bloqueios), 0)

    def test_2_vinculacao_quatro_registros_a_resenha_029(self):
        res = maquina_estados_resenha(_blocos_caso_001(), paginas_lidas=[6, 7])
        cont = [a for a in res.atribuicoes if a.pagina == 7 and a.coluna == "ESQ" and a.status == "CONTINUACAO_ATRIBUIDA"]
        self.assertEqual(len(cont), 1)
        self.assertEqual(cont[0].resenha, "029/2026")
        self.assertEqual(cont[0].registros, 4)

    def test_3_contagem_oito_registros_resenha_023(self):
        res = maquina_estados_resenha(_blocos_caso_001(), paginas_lidas=[6, 7])
        self.assertEqual(res.totais_por_resenha["023/2026"], 8)

    def test_4_encerramento_pelo_surgimento_de_novo_cabecalho(self):
        res = maquina_estados_resenha(_blocos_caso_001(), paginas_lidas=[6, 7])
        self.assertEqual(res.totais_por_resenha["024/2026"], 5)
        self.assertEqual(res.totais_por_resenha["025/2026"], 1)

    def test_5_bloqueio_quando_falta_pagina_anterior(self):
        # Somente página 7 fornecida (sem página 6): tabela sem cabeçalho NÃO pode ser atribuída
        somente_p7 = [b for b in _blocos_caso_001() if b.pagina == 7]
        res = maquina_estados_resenha(somente_p7, paginas_lidas=[7])
        self.assertEqual(len(res.bloqueios), 1)
        self.assertEqual(res.bloqueios[0].status, "BLOQUEADO_PAGINA_ANTERIOR_AUSENTE")
        self.assertIsNone(res.bloqueios[0].resenha)
        self.assertNotIn("029/2026", res.totais_por_resenha)
        # As resenhas com cabeçalho próprio na página 7 continuam válidas
        self.assertEqual(res.totais_por_resenha["024/2026"], 5)
        self.assertEqual(res.totais_por_resenha["025/2026"], 1)

    def test_bloqueio_quando_assinatura_de_grade_diverge(self):
        blocos = [
            BlocoColuna(pagina=6, coluna="DIR", ordem=1, tipo="CABECALHO_RESENHA", resenha="029/2026", assinatura_colunas=(0.0, 0.2, 0.5, 0.8, 1.0)),
            BlocoColuna(pagina=6, coluna="DIR", ordem=2, tipo="TABELA", registros=14, sem_cabecalho=False, assinatura_colunas=(0.0, 0.2, 0.5, 0.8, 1.0)),
            BlocoColuna(pagina=7, coluna="ESQ", ordem=1, tipo="TABELA", registros=4, sem_cabecalho=True, assinatura_colunas=(0.0, 0.5, 1.0)),
        ]
        res = maquina_estados_resenha(blocos, paginas_lidas=[6, 7])
        self.assertEqual(len(res.bloqueios), 1)
        self.assertEqual(res.bloqueios[0].status, "PENDENTE_ASSINATURA_DIVERGENTE")
        self.assertEqual(res.totais_por_resenha["029/2026"], 14)


class TestLeituraEspacialPDFsReais(unittest.TestCase):
    PDF_13_01 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-01-13.pdf")
    PDF_09_01 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-01-09.pdf")

    def test_doe_13_01_paginas_6_e_7_geometria_e_fontes(self):
        if not self.PDF_13_01.is_file():
            self.skipTest("PDF real de 13/01/2026 não presente no ambiente")
        res = analisar_paginas_espacial(self.PDF_13_01, paginas=[6, 7])
        # Página 6 Coluna Direita: 5 grades (031, 020, 022, 023[9 linhas], 029[15 linhas])
        grades_p6_dir = [g.total_linhas for g in res[6].colunas["DIR"].grades]
        self.assertEqual(grades_p6_dir, [3, 6, 3, 9, 15])
        # Página 7 Coluna Esquerda: 6 grades começando por 4 linhas (029), 6 linhas (024), 2 linhas (025)
        grades_p7_esq = [g.total_linhas for g in res[7].colunas["ESQ"].grades]
        self.assertEqual(grades_p7_esq[:3], [4, 6, 2])
        # Detecção obrigatória de fontes Type 3 / Type 0 sem /ToUnicode (Caso 002)
        subtipos_p6 = {f.subtipo for f in res[6].fontes_sem_tounicode}
        subtipos_p7 = {f.subtipo for f in res[7].fontes_sem_tounicode}
        self.assertIn("/Type3", subtipos_p6)
        self.assertIn("/Type3", subtipos_p7)
        self.assertIn("/Type0", subtipos_p7)

    def test_doe_09_01_pagina_24_isolamento_carimbo_republicado(self):
        if not self.PDF_09_01.is_file():
            self.skipTest("PDF real de 09/01/2026 não presente no ambiente")
        res = analisar_paginas_espacial(self.PDF_09_01, paginas=[24])
        # Carimbo REPUBLICADO está SOMENTE na coluna direita e não contamina a esquerda (Resenha 006)
        self.assertFalse(res[24].colunas["ESQ"].tem_republicado)
        self.assertTrue(res[24].colunas["DIR"].tem_republicado)



    def test_doe_11_04_pagina_5_ocr_dupla_resolucao_erro_zero(self):
        pdf11 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-04-11.pdf")
        if not pdf11.is_file():
            self.skipTest("PDF real de 11/04/2026 não presente no ambiente")
        from observatorio.leitura.espacial import recuperar_classes_dupla_resolucao

        pares = recuperar_classes_dupla_resolucao(pdf11, pagina=5, coluna="ESQ", indice_tabela=1)
        self.assertEqual(len(pares), 14)
        for ant, nova in pares:
            self.assertIsNotNone(ant.confirmado)
            self.assertIsNotNone(nova.confirmado)

if __name__ == "__main__":
    unittest.main()
