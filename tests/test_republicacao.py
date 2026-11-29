"""D-19: republicação conta UMA vez (data do original, conteúdo corrigido), carimbo tolerante ao OCR e classe lida como
letra. Dados FICTÍCIOS."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv import classificador as K
from observatorio.gerencias.gediv import processo as PROC
from observatorio.nucleo.banco import Banco
from observatorio.painel import indicadores, republicacao

CAB174 = ("RESENHA Nº : 174/2026 - DEREH/GS/SEAD EXPEDIENTE DO DIA : 13-04-2026 O SECRETARIO DE ESTADO DA ADMINISTRACAO "
          "DEFERIU os Processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo TEC. ADM. Processo Matricula Nome Cargo Classe P/Classe\n")
ORIGINAL = (CAB174 + "SAD-PSE-2026/90001 900001-1 PESSOA FICTICIA UM TECNICO ADMINISTRATIVO A E\n"
            "SAD-PSE-2026/90002 900002-2 PESSOA FICTICIA DOIS TECNICO ADMINISTRATIVO A D\nPUBLIQUE-SE")
CARIMBO = "Publicado no D.O.E edição do dia: 11/04/2026\nRepublicado por incorreção\n"
CARIMBO_OCR = "Eubliç?do no D.OV.E ediçãq do dia: 11/04/2026\nRepublIcado por lncorreçao\n"
# A republicação traz a classe com ruído de OCR ("<") e um acréscimo (processo 90003).
REPUBLICADO = (CAB174 + "SAD-PSE-2026/90001 900001-1 PESSOA FICTICIA UM TECNICO ADMINISTRATIVO < E\n"
               "SAD-PSE-2026/90002 900002-2 PESSOA FICTICIA DOIS TECNICO ADMINISTRATIVO </ D\n"
               "SAD-PSE-2026/90003 900003-3 PESSOA FICTICIA TRES TECNICO ADMINISTRATIVO « B\n" + CARIMBO_OCR + "PUBLIQUE-SE")


def banco_com(edicoes):
    tmp = tempfile.TemporaryDirectory()
    caminho = Path(tmp.name) / "observatorio.sqlite3"
    banco = Banco(caminho)
    for i, (texto, data) in enumerate(edicoes, 1):
        sha = str(i) * 64
        banco.con.execute("INSERT INTO arquivo VALUES (?, 10, 'x', ?)", (sha, f"2026-04-{10 + i:02d}"))
        banco.registrar_leitura(sha, "LIDA", "t", [{"numero": 1, "metodo": "TEXTO", "colunas": 2, "texto": texto,
                                                    "palavras": 80, "qualidade": "OK"}], str(18600 + i), data, None)
    PROC.classificar_pendentes(banco)
    return tmp, banco


def originais(banco):
    return [l for l in indicadores._linhas(banco) if l["natureza"] == "ORIGINAL" and l["resenha"].startswith("174")]


class TesteDeteccao(unittest.TestCase):
    def test_expediente_do_cabecalho_nao_e_confundido_com_o_carimbo(self):
        norm = C.normalizar(REPUBLICADO)
        self.assertEqual(K._data_original(norm), "2026-04-11")          # e não 13-04 ("EXPEDIENTE DO DIA : 13-04-2026")

    def test_carimbo_tolerante_ao_ocr_e_data_original(self):
        for texto in (CARIMBO, CARIMBO_OCR):
            norm = C.normalizar(texto)
            self.assertEqual(K._natureza(norm), (C.REPUBLICACAO, "POR_INCORRECAO"))
            self.assertEqual(K._data_original(norm), "2026-04-11")

    def test_republicado_para_correcao_com_data_por_extenso(self):
        norm = C.normalizar("Publicado no D.O.E de 09 de janeiro de 2026. Republicado para correção do Artigo 4º.")
        self.assertEqual(K._natureza(norm), (C.REPUBLICACAO, "PARA_CORRECAO"))
        self.assertEqual(K._data_original(norm), "2026-01-09")

    def test_texto_comum_nao_vira_republicacao(self):
        self.assertEqual(K._natureza(C.normalizar("REPUBLICA FEDERATIVA DO BRASIL")), (C.ORIGINAL, None))

    def test_classe_e_letra_destino_lida_e_anterior_nunca_presumida(self):
        for cauda, destino in (("TECNICO ADMINISTRATIVO < E", "E"), ("TECNICO ADMINISTRATIVO </ D", "D"),
                               ("TECNICO ADMINISTRATIVO ee E", "E"), ("TECNICO ADMINISTRATIVO D", "D")):
            resto, det = K._evolucao(C.normalizar(cauda), C.PROGRESSAO, C.VERTICAL, None)
            self.assertEqual(det["classe_posterior"], destino)
            self.assertNotIn("classe_anterior", det)
            self.assertTrue(det["classe_anterior_nao_lida"])
            self.assertEqual(resto, "TECNICO ADMINISTRATIVO")
        _, det = K._evolucao("TECNICO ADMINISTRATIVO A E", C.PROGRESSAO, C.VERTICAL, None)
        self.assertEqual((det["classe_anterior"], det["classe_posterior"]), ("A", "E"))
        self.assertEqual(K._evolucao("POLICIAL PENAL", C.PROGRESSAO, C.VERTICAL, None)[1], {})


class TesteHorizontalEmRomanos(unittest.TestCase):
    def test_nivel_numerado_vira_romano_e_guarda_o_publicado(self):
        _, det = K._evolucao(C.normalizar("TECNICO ADMINISTRATIVO NIVEL 3 NIVEL 4"), C.PROGRESSAO, C.HORIZONTAL, None)
        self.assertEqual((det["nivel_anterior"], det["nivel_atual"]), ("III", "IV"))
        self.assertEqual(det["nivel_publicado"], "NIVEL 3 → NIVEL 4")
        self.assertNotIn("observacoes", det)                              # avanço de uma posição, sem alerta

    def test_nivel_ja_romano_nao_muda_e_sem_equivalente_fica_como_lido(self):
        _, det = K._evolucao(C.normalizar("AGENTE II III"), C.PROGRESSAO, C.HORIZONTAL, None)
        self.assertEqual((det["nivel_anterior"], det["nivel_atual"]), ("II", "III"))
        self.assertNotIn("nivel_publicado", det)
        self.assertEqual(K._nivel_em_romano("NIVEL 11"), "NIVEL 11")


class TesteContaUmaVez(unittest.TestCase):
    def test_original_e_republicacao_contam_uma_vez_com_data_do_original(self):
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11"), (REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        linhas = originais(banco)
        processos = sorted(l["processo"] for l in linhas)
        self.assertEqual(processos, ["SAD-PSE-2026/90001", "SAD-PSE-2026/90002", "SAD-PSE-2026/90003"])   # 2 + 1 acréscimo
        self.assertEqual(len(set(processos)), len(processos))                                            # sem duplicidade
        self.assertTrue(all(l["data"] == "2026-04-11" for l in linhas))
        self.assertTrue(all(l["republicada"] for l in linhas))
        por_proc = {l["processo"]: l for l in linhas}
        self.assertTrue(por_proc["SAD-PSE-2026/90001"]["original_no_acervo"])
        self.assertFalse(por_proc["SAD-PSE-2026/90003"]["original_no_acervo"])                           # acréscimo
        banco.fechar()

    def test_so_a_republicacao_no_acervo_conta_com_a_data_do_carimbo(self):
        tmp, banco = banco_com([(REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        linhas = originais(banco)
        self.assertEqual(len(linhas), 3)
        self.assertTrue(all(l["data"] == "2026-04-11" and not l["original_no_acervo"] for l in linhas))
        banco.fechar()

    def test_classe_de_destino_aparece_no_painel(self):
        tmp, banco = banco_com([(REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        destinos = sorted(l["nivel_info"]["classe_posterior"] for l in originais(banco))
        self.assertEqual(destinos, ["B", "D", "E"])
        banco.fechar()

    def test_original_conferido_prevalece_mas_nao_duplica(self):
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11"), (REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        alvo = banco.con.execute("SELECT d.id FROM decisao d JOIN ato a ON a.id = d.ato_id "
                                 "WHERE a.natureza = 'ORIGINAL' AND d.processo = 'SAD-PSE-2026/90001'").fetchone()[0]
        banco.con.execute("UPDATE decisao SET validacao = 'CONFERIDO', revisor = 'revisora' WHERE id = ?", (alvo,))
        banco.con.commit()
        linhas = {l["processo"]: l for l in originais(banco)}
        self.assertEqual(len(linhas), 3)
        self.assertEqual(linhas["SAD-PSE-2026/90001"]["validacao"], "CONFERIDO")
        banco.fechar()


class TesteRelatorio(unittest.TestCase):
    def test_relatorio_so_com_contagens_e_sem_duplicidade(self):
        from observatorio.operacao import republicacao_relatorio as R
        tmp, banco = banco_com([(ORIGINAL, "2026-04-11"), (REPUBLICADO, "2026-04-15")])
        self.addCleanup(tmp.cleanup)
        banco.fechar()
        r = R.gerar(tmp.name)
        self.assertEqual((r["atos_republicados"], r["decisoes_duplicadas_apos_consolidar"]), (1, 0))
        self.assertEqual(r["decisoes_contadas_apos_consolidar"], 3)
        self.assertEqual(r["republicadas_com_original_no_acervo"], 2)
        self.assertTrue(all(isinstance(v, (int, str)) for v in r.values()))


class TesteConsolidarSintetico(unittest.TestCase):
    def test_invariantes_sem_duplicidade_e_atos_sem_republicacao_intactos(self):
        base = {"tipo": "RESENHA", "sufixo": "DEREH", "validacao": "PENDENTE", "matricula": "1", "pendencias": "[]"}
        linhas = [
            {**base, "id": "a", "resenha": "10", "processo": "P1", "natureza": "ORIGINAL", "data": "2026-03-02"},
            {**base, "id": "b", "resenha": "10", "processo": "P1", "natureza": "REPUBLICACAO", "data": "2026-03-05",
             "pendencias": '["republicado por incorreção; publicação original em 2026-03-02"]'},
            {**base, "id": "c", "resenha": "11", "processo": "P9", "natureza": "ORIGINAL", "data": "2026-03-03"},
        ]
        r = republicacao.consolidar(linhas)
        self.assertEqual(sorted(x["resenha"] for x in r), ["10", "11"])
        self.assertEqual(next(x for x in r if x["resenha"] == "10")["data"], "2026-03-02")
        self.assertNotIn("republicada", next(x for x in r if x["resenha"] == "11"))


if __name__ == "__main__":
    unittest.main()
