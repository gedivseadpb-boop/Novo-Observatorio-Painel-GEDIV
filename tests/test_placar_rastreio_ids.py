"""Rastreabilidade dos IDs que mudaram (009 de 07/01 p.2, bastão da Dot de 21/12/2026) e texto do evento sem original.
Nada é migrado: o código antigo continua o que é, e a fila diz para onde ele foi."""
import json
import unittest
from pathlib import Path

from scripts.rodada_teste import placar_lacunas as PL

MAPA = Path(__file__).resolve().parents[1] / "observatorio" / "gerencias" / "gediv" / "mapa_ids.json"


class TesteRastreioDeIds(unittest.TestCase):
    def test_mapa_versionado_tem_os_dois_codigos_do_oficial(self):
        mapa = PL.carregar_mapa_ids(MAPA)
        self.assertEqual(mapa["13e4514c7bc468eff246"]["depois"], ["325541a8720e1a602bd8"])
        self.assertEqual(mapa["77e32a3913be9e00477e"]["depois"], ["4e9cd98f7bf888fdbebf"])
        texto = json.dumps(json.load(open(MAPA, encoding="utf-8")), ensure_ascii=False)
        self.assertNotRegex(texto, r"\d{6,}-\d|SAD-PSE")          # só códigos; nenhuma matrícula ou processo

    def test_codigo_antigo_do_oficial_aponta_o_atual_sem_migrar(self):
        mapa = PL.carregar_mapa_ids(MAPA)
        estados = {"325541a8720e1a602bd8": "REPUBLICACAO/POR_INCORRECAO (PENDENTE_VINCULACAO)"}
        m = PL.motivo_do_id_antigo("13e4514c7bc468eff246", mapa, estados)
        self.assertIn("325541a8720e1a602bd8", m)
        self.assertIn("PENDENTE_VINCULACAO", m)
        self.assertIn("não migrar", m)
        self.assertIsNone(PL.motivo_do_id_antigo("ffffffffffffffffffff", mapa, estados))

    def test_evento_sem_original_nao_diz_vinculo_sugerido(self):
        sem = PL.motivo_do_evento({"tipo": "REPUBLICACAO", "subtipo": "POR_INCORRECAO", "estado": "PENDENTE_VINCULACAO",
                                   "ato_sugerido_id": None, "linhas_sem_par": 3})
        com = PL.motivo_do_evento({"tipo": "REPUBLICACAO", "subtipo": None, "estado": "SUGERIDO",
                                   "ato_sugerido_id": "o007", "linhas_sem_par": 0})
        self.assertNotIn("sugerido", sem.lower())
        self.assertIn("original não localizado", sem)
        self.assertIn("3 linhas guardadas sem contar", sem)
        self.assertIn("vínculo sugerido", com)


if __name__ == "__main__":
    unittest.main()


class TesteMotivoDaTrava(unittest.TestCase):
    """A fila dizia "nenhuma camada de texto confirma o nº da resenha" mesmo quando era o OCR que discordava (008 de
    07/01: texto diz 8/2026, OCR diz 7/2026). O motivo agora diz qual fonte discordou e com que número."""

    def test_diz_qual_fonte_discorda(self):
        m = PL.motivo_da_trava({"leitor_principal": "8/2026", "ocr": "7/2026", "pypdf": "8/2026", "pdfium": "8/2026"},
                               "8/2026")
        self.assertIn("ocr=7/2026", m)
        self.assertNotIn("nenhuma camada de texto", m)

    def test_grade_em_imagem_sem_camada_de_texto(self):
        m = PL.motivo_da_trava({"leitor_principal": "62/2026", "ocr": "62/2026"}, "62/2026")
        self.assertIn("a camada de texto do PDF não tem a linha", m)

    def test_continuacao_lida_como_inicio(self):
        m = PL.motivo_da_trava({"leitor_principal": "INICIO", "ocr": "INICIO", "pypdf": "30/2026", "pdfium": "30/2026"},
                               "29/2026")
        self.assertIn("pypdf=30/2026", m)
        self.assertIn("continuação", m)
