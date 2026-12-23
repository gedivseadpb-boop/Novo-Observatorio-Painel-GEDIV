"""CC-14 (23/12/2026): o código e os testes só trazem dados fictícios. A regra do projeto é visível no próprio número:
processo fictício usa o ano 2099 e matrícula fictícia começa com 9. (A comparação com a base real é feita fora do Git.)"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MATRICULA = re.compile(r"(?<![\w/.,-])(\d{3}\.?\d{3}-?\d)(?![\w/.*-])")
ESPACADA = re.compile(r"(?<![\d/] )(?<!\d)(\d(?: \d){6})(?! ?\d)")
EXEMPLO_DE_FORMATO = {"1234567", "9999999"}         # "123.456-7" explica o formato, não é de ninguém


def _suspeitas(texto: str) -> list[str]:
    achados = [re.sub(r"\D", "", m) for padrao in (MATRICULA, ESPACADA) for m in padrao.findall(texto)]
    return sorted({n for n in achados if not n.startswith("9") and n not in EXEMPLO_DE_FORMATO})


class SoDadosFicticios(unittest.TestCase):
    def test_o_detector_pega_matricula_junta_pontuada_e_letra_a_letra(self):
        self.assertEqual(["1000001", "1000002", "1000003"], _suspeitas("A 1000001 B 100.000-2 C 1 0 0 0 0 0 3 D"))
        self.assertEqual([], _suspeitas("A 9000001 B 123.456-7 C 9 0 0 0 0 0 3 D"))

    def test_casos_das_fotos_usam_matricula_e_processo_ficticios(self):
        t = (RAIZ / "tests" / "test_colunas_e_sobras.py").read_text(encoding="utf-8")
        self.assertEqual([], _suspeitas(t))
        self.assertEqual({"2099"}, set(re.findall(r"SAD-PSE-(20\d\d)/", t)))
        self.assertEqual({"2 0 9 9"}, set(re.findall(r"S A D - P S E - (\d \d \d \d)", t)))

    def test_nenhuma_matricula_nos_comentarios_do_programa(self):
        for pasta in ("observatorio/gerencias", "observatorio/leitura"):
            for arq in sorted((RAIZ / pasta).rglob("*.py")):
                with self.subTest(arquivo=arq.name):
                    self.assertEqual([], _suspeitas(arq.read_text(encoding="utf-8")))

    def test_exemplo_de_pessoa_nos_comentarios_diz_que_e_ficticio(self):
        for arq, funcao in (("gerencias/gediv/classificador.py", "_devolver_inicial_do_cargo"),
                            ("leitura/tabela_raster.py", "_na_ordem_de_leitura")):
            corpo = (RAIZ / "observatorio" / arq).read_text(encoding="utf-8").split(f"def {funcao}(", 1)[1]
            self.assertIn("FICTICI", corpo.split('"""')[1], funcao)


if __name__ == "__main__":
    unittest.main()
