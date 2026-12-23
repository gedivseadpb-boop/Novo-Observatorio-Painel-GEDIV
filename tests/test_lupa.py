"""Lupa da leitura (03/12/2026): conferência estrutural sem revisão humana. Dados fictícios."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.leitura import lupa as L
from observatorio.operacao import lupa_confirmacao as LC


class TesteCargo(unittest.TestCase):
    def test_letras_comidas_pelo_recorte(self):
        self.assertEqual(L.consertar_cargo("ROFESSO| DUCACAO AsS"), "PROFESSOR DE EDUCACAO BASICA")
        self.assertEqual(L.consertar_cargo("ECNICO DMINISTRATIVO"), "TECNICO ADMINISTRATIVO")
        self.assertEqual(L.consertar_cargo("PROFESSOR DE EDUCACAO BASIII"), "PROFESSOR DE EDUCACAO BASICA")

    def test_nao_inventa_cargo(self):
        self.assertIsNone(L.consertar_cargo("PRESTACAO DE SERVICO"))
        self.assertIsNone(L.consertar_cargo(""))

    def test_separa_cargo_colado_no_nome(self):
        nome, cargo, mexeu = L.separar_nome_e_cargo("FULANA DE TAL SOUSA ROFESSO DUCACAO ASS")
        self.assertEqual((nome, cargo, mexeu), ("FULANA DE TAL SOUSA", "PROFESSOR DE EDUCACAO BASICA", True))

    def test_sobrenome_neto_nao_e_cargo(self):
        self.assertTrue(L.nome_valido("FULANO DE TAL NETO"))


class TesteFormatos(unittest.TestCase):
    def test_processo(self):
        self.assertTrue(L.processo_valido("SAD-PSE-2026/10693", 2026))
        self.assertFalse(L.processo_valido("SAD-PSE-2026/4794", 2026))      # dígito perdido
        self.assertFalse(L.processo_valido("SAD-PSE-2027/10693", 2026))     # ano posterior à publicação

    def test_matricula(self):
        for ok in ("1234567", "123.456-7", "185***-*", "646**-*", "161****"):
            self.assertTrue(L.matricula_valida(ok), ok)
        for ruim in ("", "12", "T464**-*", "1*2*3*4"):
            self.assertFalse(L.matricula_valida(ruim), ruim)

    def test_zero_lido_como_o(self):
        self.assertEqual(L.numero("o"), 0)
        self.assertEqual(L.numero("1.446"), 1446)


class TesteLayouts(unittest.TestCase):
    def test_progressao_vertical_com_classes(self):
        l = L.reler("PROGRESSAO_VERTICAL", "SAD-PSE-2026/05976 163***-* FULANO DE TAL POLICIAL PENAL C D", "2026-07-03")
        self.assertTrue(l.aprovada, l.falhas)
        self.assertEqual((l.campos["cargo"], l.campos["classe_anterior"], l.campos["classe_posterior"]),
                         ("POLICIAL PENAL", "C", "D"))

    def test_cargo_quebrado_na_linha_seguinte(self):
        l = L.reler("PROGRESSAO_HORIZONTAL", "SAD-PSE-2026/03186 174***-* FULANO DE TAL POLICIAL II IV ⏎ PENAL", "2026-05-01")
        self.assertTrue(l.aprovada, l.falhas)
        self.assertEqual((l.campos["servidor"], l.campos["cargo"]), ("FULANO DE TAL", "POLICIAL PENAL"))

    def test_policia_civil_nivel_por_extenso(self):
        l = L.reler("PROGRESSAO_HORIZONTAL",
                    "SDS-OFI-2026/02958 168**** FULANO DE TAL Investigador de Polícia Civil NÍVEL 2 NÍVEL 3", "2026-05-01")
        self.assertTrue(l.aprovada, l.falhas)
        self.assertEqual((l.campos["nivel_anterior"], l.campos["nivel_atual"]), ("II", "III"))

    def test_nivel_para_tras_e_barrado(self):
        l = L.reler("PROGRESSAO_HORIZONTAL", "SAD-PSE-2026/07293 187***-* FULANO DE TAL TECNICO ADMINISTRATIVO II I", "2026-05-01")
        self.assertIn("nível de destino não é posterior ao anterior", l.falhas)

    def test_ts02_conta_os_dias_do_periodo(self):
        ok = L.reler("TS-02", "SEC.EST.SAUDE SAD-PSE-2026/16223 150**** FULANA DE TAL Tempo Publico Estadual "
                              "01/05/1988 31/12/1998 3.896", "2026-08-05")
        self.assertTrue(ok.aprovada, ok.falhas)
        self.assertEqual(ok.campos["servidor"], "FULANA DE TAL")
        ruim = L.reler("TS-02", "SEC.EST.SAUDE SAD-PSE-2026/16223 150**** FULANA DE TAL Tempo Publico Estadual "
                                "01/05/1988 31/12/1998 3.500", "2026-08-05")
        self.assertTrue(any("não bate" in f for f in ruim.falhas))

    def test_ts01_zero_como_letra(self):
        l = L.reler("TS-01", "SEC.EST.SAUDE SAD-PSE-2026/10632 156**** FULANO DE TAL 1.446 o o o", "2026-05-01")
        self.assertTrue(l.aprovada, l.falhas)
        self.assertEqual(l.campos["dias_privada"], 1446)
        self.assertEqual(l.campos["dias_federal"], 0)

    def test_abono_fundac_colunas_trocadas(self):
        t = "01 FULANA DE TAL 662.***-* PARECER Nº 34/2026/GEPAI/DEREH/ SEAD FDC-PRC-2026/00751 DEFERIDO"
        self.assertEqual(L.layout_de("TEMPO_SERVICO", None, "ABONO_PERMANENCIA", t), "ABONO_FUNDAC")
        l = L.reler("ABONO_FUNDAC", t, "2026-05-04")
        self.assertTrue(l.aprovada, l.falhas)
        self.assertEqual((l.campos["servidor"], l.campos["resultado"]), ("FULANA DE TAL", "DEFERIDO"))


class TesteHierarquiaELei(unittest.TestCase):
    CAB = ("SECRETARIA DE ESTADO DA ADMINISTRAÇÃO RESENHA Nº : 356/2026 - DEREH/GS/SEAD DIRETORIA EXECUTIVA DE "
           "RECURSOS HUMANOS GERÊNCIA EXECUTIVA DE CONC. DE DIREITOS E VANTAGENS ")

    def test_variantes_da_gediv(self):
        for v in ("GERÊNCIA EXECUTIVA DE CONCESSÃO DE DIREITOS E VANTAGENS", "GERENCIA EXECUTIVA DE CONC. DE DIREITOS VANTAGENS",
                  "GEDIV"):
            self.assertTrue(L.variantes_gediv(v), v)

    def test_abono_so_com_dereh_e_dado_da_gediv(self):
        texto = "DIRETORIA EXECUTIVA DE RECURSOS HUMANOS RESENHA Nº : 281/2026 ABONO DE PERMANÊNCIA"
        self.assertEqual(L.conferir_hierarquia(texto, "TEMPO_SERVICO", "ABONO_PERMANENCIA"), [])

    def test_sem_cabecalho(self):
        self.assertTrue(L.conferir_hierarquia("TEXTO QUALQUER", "PROGRESSAO", None))

    def test_carimbo(self):
        self.assertTrue(L.ato_completo("... PUBLIQUE-SE"))
        self.assertFalse(L.ato_completo("... tabela cortada"))


class TestePadroesDoGabarito(unittest.TestCase):
    """Padrões de erro da conferência dela (aba "corrigida", 03/12). Nomes fictícios."""

    def test_letras_espacadas_do_cargo(self):
        c = L.reler("PROGRESSAO_VERTICAL", "SAD-PSE-2026/07301 176***-* MARIA DE LIMA SOUZA T E C N IC O A D "
                    "⏎ A D M IN IS TRATIVO").campos
        self.assertEqual((c["servidor"], c["cargo"], c["classe_anterior"], c["classe_posterior"]),
                         ("MARIA DE LIMA SOUZA", "TECNICO ADMINISTRATIVO", "A", "D"))

    def test_conectivo_fica_no_nome(self):
        c = L.reler("PROGRESSAO_VERTICAL", "SAD-PSE-2026/04767 176***-* JOAO RENATO FERREIRA DE TECNICO A E "
                    "⏎ PONTES ADMINISTRATIVO").campos
        self.assertEqual(c["servidor"], "JOAO RENATO FERREIRA DE PONTES")
        self.assertFalse(L.nome_valido("JOAO RENATO FERREIRA DE"))

    def test_carimbo_nao_continua_o_nome(self):
        c = L.reler("PROGRESSAO_VERTICAL", "SAD-PSE-2026/04346 178***-* JOSE PEREIRA DA SILVA TECNICO "
                    "ADMINISTRATIVO A D ⏎ Publicado no D.O.E. edição do dia: 11/04/2026").campos
        self.assertEqual(c["servidor"], "JOSE PEREIRA DA SILVA")

    def test_so_a_classe_de_destino(self):
        c = L.reler("PROGRESSAO_VERTICAL", "SAD-PSE-2026/03956 175***-* ANA BRAGA FERNANDES TECNICO "
                    "ADMINISTRATIVO <l< D").campos
        self.assertEqual((c.get("classe_anterior"), c["classe_posterior"]), (None, "D"))

    def test_nome_colado_e_so_proposta(self):
        voc = {"IGOR": 7, "WESLLEY": 2, "GONZAGA": 5, "JOSE": 30, "MARY": 3, "SILVA": 90}
        self.assertEqual(L.nome_colado("IGORWESLLEY GONZAGA", voc), "IGOR WESLLEY GONZAGA")
        self.assertEqual(L.nome_colado("IGOR GONZAGA", voc), None)
        self.assertEqual(L.nome_colado("PROFESSOR SILVA", voc), None)

    def test_cargo_economista(self):
        self.assertEqual(L.separar_nome_e_cargo("ALCEU AMARO FILHO ECONOMISTA")[:2], ("ALCEU AMARO FILHO", "ECONOMISTA"))


class TesteConfirmacao(unittest.TestCase):
    def test_um_leitor_sozinho_nao_segura(self):
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]
        div = {"servidor": ["ocr_psm6"]}
        self.assertEqual(LC.situacao(None, [], leitores, div), LC.CONFIRMADA)

    def test_uma_familia_inteira_contra_segura(self):
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]
        self.assertEqual(LC.situacao(None, [], leitores, {"processo": ["ocr", "ocr_psm6"]}), LC.RETIDA_LEITORES)

    def test_texto_invalido_exige_os_dois_ocr(self):
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]
        div = {c: ["pypdf", "pdfium", "ocr_psm6"] for c in LC.CAMPOS}
        self.assertEqual(LC.situacao(None, [], leitores, div, {"pypdf", "pdfium"}), LC.RETIDA_LEITORES)
        div = {c: ["pypdf", "pdfium"] for c in LC.CAMPOS}
        self.assertEqual(LC.situacao(None, [], leitores, div, {"pypdf", "pdfium"}), LC.CONFIRMADA)

    def test_regra_do_classificador_e_lupa_seguram(self):
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]
        self.assertEqual(LC.situacao(None, [], leitores, {"regras": ["mesmo processo com outra matrícula"]}), LC.RETIDA_REGRA)
        self.assertEqual(LC.situacao(None, ["processo fora do formato"], leitores, {}), LC.RETIDA_LUPA)

    def test_linha_sem_texto_exige_dois_motores(self):
        # camada de texto presente, mas não achou nada da linha: Tesseract duas vezes não basta
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "ocr_psm6"]
        div = {c: ["pypdf", "pdfium"] for c in LC.CAMPOS}
        self.assertEqual(LC.situacao(None, [], leitores, div), LC.RETIDA_LEITORES)
        self.assertEqual(LC.situacao(None, [], leitores + ["paddle"], div), LC.CONFIRMADA)
        div_p = {c: ["pypdf", "pdfium", "paddle"] for c in LC.CAMPOS}
        self.assertEqual(LC.situacao(None, [], leitores + ["paddle"], div_p), LC.RETIDA_LEITORES)

    def test_texto_achou_um_campo_e_nao_outro_segura(self):
        leitores = ["leitor_principal", "pypdf", "ocr", "ocr_psm6", "paddle"]
        div = {"servidor": ["pypdf"]}
        self.assertEqual(LC.situacao(None, [], leitores, div), LC.RETIDA_LEITORES)

    def test_segundo_motor_completa_a_imagem(self):
        leitores = ["leitor_principal", "pypdf", "ocr", "ocr_psm6", "paddle"]
        div = {"servidor": ["ocr", "ocr_psm6"]}
        self.assertEqual(LC.situacao(None, [], leitores, div), LC.CONFIRMADA)


class TesteSegundoLeitor(unittest.TestCase):
    def test_votos_so_sim_ou_nao(self):
        from observatorio.operacao import segundo_leitor as S
        d = {"processo": "SAD-PSE-2026/10693", "matricula": "161.234-5", "servidor": "MARIA DA SILVA"}
        texto = "1 MARIA DA SILVA\n161.234-5\nSAD-PSE-2026/10693"
        self.assertEqual(S.votos_achados(d, texto), {"processo": True, "matricula": True, "servidor": True})
        self.assertEqual(S.votos_achados(d, "1 MARIADA SILVA 161.234-5")["servidor"], False)
        self.assertEqual(S.votos_achados({"processo": "", "matricula": "1", "servidor": "A B"}, "A B 1"),
                         {"matricula": True, "servidor": True})

    def test_mesma_linha_com_blocos(self):
        from observatorio.operacao import segundo_leitor as S
        # (x, y do centro, altura, texto): duas linhas da tabela, 40 px de distância
        blocos = [(10, 100, 20, "1 MARIA DA SILVA"), (400, 100, 20, "161.234-5"), (600, 100, 20, "SAD-PSE-2026/05810"),
                  (10, 140, 20, "2 JOAO PEREIRA"), (400, 140, 20, "178.111-2"), (600, 140, 20, "SAD-PSE-2026/06810")]
        certo = {"processo": "SAD-PSE-2026/06810", "matricula": "178.111-2", "servidor": "JOAO PEREIRA"}
        self.assertTrue(all(S.votos_achados(certo, blocos).values()))
        # processo que existe na página, mas em OUTRA linha (dígito trocado pela leitura): não confirma
        errado = dict(certo, processo="SAD-PSE-2026/05810")
        self.assertFalse(all(S.votos_achados(errado, blocos).values()))
        LC_ = __import__("observatorio.operacao.lupa_confirmacao", fromlist=["x"])
        leitores = ["leitor_principal", "pypdf", "pdfium", "ocr", "paddle"]
        self.assertEqual(LC_.situacao(None, [], leitores, {"matricula": ["paddle"]}), LC_.RETIDA_LEITORES)


if __name__ == "__main__":
    unittest.main()
