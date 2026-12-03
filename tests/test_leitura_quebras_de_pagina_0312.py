"""Regressão das falhas de leitura achadas em 03/12/2026 nos PDFs do DOE (texto quebrado pela largura da coluna,
número de processo partido, agnome em linha própria e tabela desenhada dentro de imagem).

Todos os nomes, matrículas e números de processo abaixo são 100% FICTÍCIOS.
"""
from __future__ import annotations

import unittest

from observatorio.gerencias.gediv.classificador import classificar

CABECALHO = (
    "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
    "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
)


def _resenha(num: str, preambulo: list[str], linhas: list[str], depois: str = "") -> str:
    return (
        CABECALHO
        + f"RESENHA Nº {num} - DEREH/GS/SEAD EXPEDIENTE DO DIA: 10-09-2099\n"
        + "\n".join(preambulo) + "\n"
        + "PROCESSO MATRICULA NOME CARGO LOTACAO\n"
        + "\n".join(linhas)
        + "\nPUBLIQUE-SE\n"
        + depois
    )


class TesteCitacaoDePortariaNoPreambulo(unittest.TestCase):
    def test_portaria_citada_na_quebra_de_linha_nao_corta_a_resenha(self):
        # "...por delegação de competência constante na / Portaria nº 2374/GS, datada de 18/07/88": é citação.
        texto = _resenha("901/2099", [
            "O GERENTE EXECUTIVO, por delegação de competência constante na",
            "Portaria nº 2374/GS, datada de 18/07/88, DEFERIU os Processos de ABONO DE PERMANENCIA abaixo:",
        ], [
            "SAD-PSE-2099/90101 950.901-1 SERVIDOR FICTICIO CITA UM PROFESSOR SEE",
            "SAD-PSE-2099/90102 950.902-2 SERVIDOR FICTICIO CITA DOIS PROFESSOR SEE",
        ])
        r = classificar([(1, texto)], "arq-901")
        self.assertEqual(len(r.atos), 1)
        self.assertEqual(r.atos[0].subcategoria, "ABONO_PERMANENCIA")
        self.assertEqual(len(r.decisoes), 2)

    def test_portaria_vizinha_de_verdade_continua_encerrando_a_resenha(self):
        texto = _resenha("902/2099", [
            "O SECRETARIO DEFERIU os Processos de ABONO DE PERMANENCIA abaixo:",
        ], [
            "SAD-PSE-2099/90201 950.921-1 SERVIDOR FICTICIO VIZ UM PROFESSOR SEE",
        ], depois="PORTARIA Nº 777/2099/GS O SECRETARIO resolve nomear PESSOA FICTICIA FORA para cargo em comissao\n")
        r = classificar([(1, texto)], "arq-902")
        self.assertEqual(len(r.decisoes), 1)
        self.assertNotIn("FORA", " ".join(d.servidor or "" for d in r.decisoes))


class TesteNumeroDoProcessoPartido(unittest.TestCase):
    def test_numero_do_processo_na_linha_de_baixo_volta_para_a_decisao(self):
        # Resenha real 437/2026: "SAD-PSE- SEC.EST.FAZENDA 1473891 NOME" e, embaixo, "2026/17550".
        texto = _resenha("903/2099", [
            "O SECRETARIO DEFERIU os Processos de ABONO DE PERMANENCIA abaixo:",
        ], [
            "SAD-PSE- 950.931-1 SERVIDOR FICTICIO PARTIDO PROFESSOR SEE",
            "2099/90301",
            "SAD-PSE-2099/90302 950.932-2 SERVIDOR FICTICIO INTEIRO PROFESSOR SEE",
        ])
        r = classificar([(1, texto)], "arq-903")
        self.assertEqual(len(r.decisoes), 2)
        self.assertEqual(r.decisoes[0].processo, "SAD-PSE-2099/90301")
        self.assertEqual(r.decisoes[1].processo, "SAD-PSE-2099/90302")


class TesteAgnomeEmLinhaPropria(unittest.TestCase):
    def test_agnome_sozinho_na_linha_de_baixo_completa_o_nome(self):
        texto = _resenha("904/2099", [
            "O SECRETARIO DEFERIU os Processos de ABONO DE PERMANENCIA abaixo:",
        ], [
            "SAD-PSE-2099/90401 950.941-1 SERVIDOR FICTICIO AGNOME PROFESSOR SEE",
            "NETO",
            "SAD-PSE-2099/90402 950.942-2 SERVIDOR FICTICIO SEGUINTE PROFESSOR SEE",
        ])
        r = classificar([(1, texto)], "arq-904")
        self.assertEqual(len(r.decisoes), 2)
        self.assertIn("NETO", r.decisoes[0].servidor or "")


class TesteNivelLidoComFalha(unittest.TestCase):
    def test_escolaridade_do_cargo_nao_e_nivel_ilegivel(self):
        from observatorio.gerencias.gediv.classificador import PAT_NIVEL_LIDO_COM_FALHA as P
        self.assertIsNone(P.search("TECNICO DE NIVEL MEDIO"))
        self.assertIsNone(P.search("ANALISTA DE NIVEL SUPERIOR"))
        self.assertEqual(P.search("PROFESSOR NIVELI NIVELZ").group(0).strip(), "NIVELI")
        self.assertEqual(P.search("ESCRIVAO NIVEL? NIVEL3").group(0).strip(), "NIVEL?")


class TesteGradeDeTabelaNaImagem(unittest.TestCase):
    def test_linhas_longas_somem_e_letras_ficam(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("numpy/PIL ausentes")
        from observatorio.leitura.ocr import sem_grade
        img = np.full((200, 400), 255, np.uint8)
        img[50, 10:390] = 0          # linha horizontal da grade (380 px)
        img[20:190, 300] = 0         # linha vertical da grade (170 px)
        img[100:130, 50:70] = 0      # "letra": bloco de 30 x 20 px
        limpa = np.asarray(sem_grade(Image.fromarray(img)))
        self.assertTrue((limpa[50, 10:290] == 255).all())
        self.assertTrue((limpa[20:190, 300] == 255).all())
        self.assertTrue((limpa[100:130, 50:70] == 0).all())

    def test_imagem_sem_grade_volta_igual(self):
        try:
            import numpy as np
            from PIL import Image
        except ImportError:
            self.skipTest("numpy/PIL ausentes")
        from observatorio.leitura.ocr import sem_grade
        img = Image.fromarray(np.full((50, 50), 255, np.uint8))
        self.assertIs(sem_grade(img), img)


if __name__ == "__main__":
    unittest.main()


def _horizontal_gpc(num: str, linhas: list[str]) -> str:
    return (
        CABECALHO
        + f"RESENHA Nº {num} - DEREH/GS/SEAD EXPEDIENTE DO DIA: 05-09-2099\n"
        "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os Processos de PROGRESSAO FUNCIONAL HORIZONTAL do Grupo GPC\n"
        "Processo Matricula Nome Cargo Nivel Anterior Nivel Atual\n"
        + "\n".join(linhas)
        + "\nPUBLIQUE-SE\n"
    )


class TesteNivelDaPoliciaCivilLidoPeloOcr(unittest.TestCase):
    """Progressão HORIZONTAL muda o NÍVEL (na Polícia Civil, I a V, um por vez; Lei 12.455/2022)."""

    def _decisoes(self, linhas):
        return classificar([(1, _horizontal_gpc("950/2099", linhas))], "arq-950").decisoes

    def test_letra_no_lugar_do_algarismo_e_aceita_quando_e_o_nivel_seguinte(self):
        d = self._decisoes(["SSP-OFI-2099-90501 950.951-1 PESSOA FICTICIA OCR Investigador de Policia Civil NIVELI NIVELZ"])[0]
        self.assertEqual((d.detalhe["nivel_anterior"], d.detalhe["nivel_atual"]), ("I", "II"))
        self.assertEqual(d.detalhe["nivel_publicado"], "NIVEL 1 → NIVEL 2")
        self.assertFalse(d.detalhe.get("pendencias"))

    def test_leitura_que_pula_nivel_continua_para_conferir(self):
        d = self._decisoes(["SSP-OFI-2099-90502 950.952-2 PESSOA FICTICIA PULO Investigador de Policia Civil NIVEL3 NIVELS"])[0]
        self.assertNotIn("nivel_atual", d.detalhe)
        self.assertIn("lido com falha", " ".join(d.detalhe["pendencias"]))

    def test_nivel_acima_do_ultimo_da_policia_civil_vai_para_conferir(self):
        d = self._decisoes(["SSP-OFI-2099-90503 950.953-3 PESSOA FICTICIA ALTO Investigador de Policia Civil NIVEL 5 NIVEL 6"])[0]
        self.assertIn("último do PCCR do grupo GPC", " ".join(d.detalhe["pendencias"]))


class TesteClasseAcimaDaMatriz(unittest.TestCase):
    def test_classe_alem_da_ultima_do_grupo_vai_para_conferir(self):
        texto = (
            CABECALHO
            + "RESENHA Nº 960/2099 - DEREH/GS/SEAD EXPEDIENTE DO DIA: 05-09-2099\n"
            "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os Processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo SEI\n"
            "Processo Matricula Nome Cargo Classe Anterior Classe Atual\n"
            "SAD-PSE-2099/96001 950.961-1 PESSOA FICTICIA SEI ANALISTA DE SISTEMAS B C\n"
            "SAD-PSE-2099/96002 950.962-2 PESSOA FICTICIA ALEM ANALISTA DE SISTEMAS C D\n"
            "PUBLIQUE-SE\n"
        )
        decs = classificar([(1, texto)], "arq-960").decisoes
        self.assertEqual(len(decs), 2)
        self.assertFalse(decs[0].detalhe.get("pendencias"))
        self.assertIn("última do PCCR do grupo SEI (C)", " ".join(decs[1].detalhe["pendencias"]))
