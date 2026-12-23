"""PILOTO-10D (bastão da Dot, 22/12/2026): níveis da horizontal na ida e na volta e Documento ≠ Processo. Dados fictícios."""
import unittest

from observatorio.operacao import publico as P
from observatorio.painel import adaptador as A

BASE = {"id": "d1", "ato_id": "a1", "data": "2026-02-11", "resenha": "76/2026", "natureza": "ORIGINAL", "eixo": "PROGRESSAO",
        "modalidade": "HORIZONTAL", "resultado": "DEFERIDO", "validacao": "PENDENTE", "servidor": "FULANA DE TESTE",
        "matricula": "0123456", "cargo": "AGENTE", "processo": "SAD-PSE-2026/00001", "pagina": 10, "grupo": "GPC", "detalhe": {}}
PARES = [("I", "II"), ("II", "III"), ("III", "IV"), ("IV", "V"), ("V", "VI"), ("VI", "VII"), ("I", "IV"), ("III", "VII")]


def ida(**k):
    return A.backend_para_frontend_linha({**BASE, **k})


class NiveisDaHorizontal(unittest.TestCase):
    def test_ida_e_volta_preserva_os_oito_pares(self):
        for de, para in PARES:
            f = ida(detalhe={"nivel_anterior": de, "nivel_atual": para})
            self.assertEqual((de, para, f"{de} → {para}"), (f["levelFrom"], f["levelTo"], f["levelTransition"]))
            volta = A.frontend_para_backend_linha(f)["detalhe"]
            self.assertEqual((de, para), (volta["nivel_anterior"], volta["nivel_atual"]))
            self.assertNotIn("classe_posterior", volta)

    def test_volta_sem_o_detalhe_usa_as_colunas(self):
        f = {**ida(detalhe={"nivel_anterior": "II", "nivel_atual": "III"}), "detalhe": None}
        self.assertEqual("III", A.frontend_para_backend_linha(f)["detalhe"]["nivel_atual"])

    def test_controles_negativos(self):
        vazio = ida(resultado="INDEFERIDO")                                    # indeferida: sem nível é legítimo
        self.assertEqual(("", "", ""), (vazio["levelFrom"], vazio["levelTo"], vazio["levelTransition"]))
        self.assertNotIn("nivel_atual", A.frontend_para_backend_linha(vazio)["detalhe"])
        parcial = ida(detalhe={"nivel_atual": "IV"})                           # só um lado lido: o outro não é completado
        self.assertEqual(("", "IV", ""), (parcial["levelFrom"], parcial["levelTo"], parcial["levelTransition"]))
        vertical = ida(modalidade="VERTICAL", detalhe={"classe_anterior": "B", "classe_posterior": "C"})
        self.assertEqual(("B", "C"), (vertical["levelFrom"], vertical["levelTo"]))
        self.assertNotIn("nivel_atual", A.frontend_para_backend_linha(vertical)["detalhe"])
        tempo = ida(eixo="TEMPO_SERVICO", modalidade=None, detalhe={"nivel_atual": "IV"})
        self.assertEqual("", tempo["levelTo"])


class DocumentoNaoEProcesso(unittest.TestCase):
    def test_documento_ida_e_volta_sem_preencher_processo(self):
        f = ida(processo=None, detalhe={"numero_documento_impresso": "SDS-OFI-2026/00053"})
        self.assertEqual(("", "SDS-OFI-2026/00053", "NAO_PUBLICADO"), (f["process"], f["document"], f["processState"]))
        b = A.frontend_para_backend_linha(f)
        self.assertIsNone(b["processo"])
        self.assertEqual("SDS-OFI-2026/00053", b["detalhe"]["numero_documento_impresso"])

    def test_processo_impresso_sem_a_barra_nao_e_documento(self):
        f = ida(processo=None, detalhe={"processo_impresso": {"texto": "SAD-PSE-202600189"}})
        self.assertEqual(("", "SAD-PSE-202600189", "PENDENTE_DE_LEITURA"), (f["process"], f["document"], f["processState"]))
        b = A.frontend_para_backend_linha(f)
        self.assertIsNone(b["processo"])
        self.assertNotIn("numero_documento_impresso", b["detalhe"])

    def test_negativos(self):
        self.assertEqual(("", "LIDO"), (ida()["document"], ida()["processState"]))
        nada = ida(processo=None)
        self.assertEqual(("", "PENDENTE_DE_LEITURA"), (nada["document"], nada["processState"]))
        os_dois = ida(detalhe={"numero_documento_impresso": "SDS-OFI-2026/00053"})
        self.assertEqual(("SAD-PSE-2026/00001", "LIDO"), (os_dois["process"], os_dois["processState"]))

    def test_pacote_publico_leva_o_documento_e_recusa_outro_formato(self):
        linha = {**BASE, "processo": None, "detalhe": {"numero_documento_impresso": "SDS-OFI-2026/00053",
                                                       "nivel_anterior": "I", "nivel_atual": "II"}}
        pacote = P.montar([linha], {"d1"}, None, None)
        self.assertEqual(("", "SDS-OFI-2026/00053"), (pacote["rows"][0]["process"], pacote["rows"][0]["document"]))
        P.validar(pacote)
        for ruim in ("12345678901", "FULANA", "SDS-OFI-2026/0005312345"):
            pacote["rows"][0]["document"] = ruim
            self.assertRaises(P.Recusado, P.validar, pacote)


if __name__ == "__main__":
    unittest.main()
