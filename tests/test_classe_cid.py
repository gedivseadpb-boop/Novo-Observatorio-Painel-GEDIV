"""Classe de origem em fonte sem mapa de caracteres ("(cid:36)" = A). Dados FICTÍCIOS."""
from __future__ import annotations

import unittest

from observatorio.leitura.leitor import _decodificar_classes


def w(texto, x0, top):
    return {"text": texto, "x0": x0, "x1": x0 + 5, "top": top, "bottom": top + 6}


class TesteDecodificarClasses(unittest.TestCase):
    def test_cid_vira_letra_e_alinha_com_a_classe_de_destino(self):
        palavras = [w("Classe", 640, 302), w("(cid:36)", 650, 415), w("E", 671, 412), w("(cid:37)", 650, 430), w("D", 671, 430)]
        saida = _decodificar_classes(palavras)
        self.assertEqual([p["text"] for p in saida][1:], ["A", "E", "B", "D"])
        self.assertEqual(saida[1]["top"], 412)                      # alinhada com a vizinha da direita

    def test_sem_coluna_classe_nada_muda(self):
        palavras = [w("(cid:36)", 650, 415), w("E", 671, 412)]
        self.assertEqual(_decodificar_classes(palavras), palavras)

    def test_so_decodifica_a_faixa_a_f(self):
        palavras = [w("Classe", 640, 302), w("(cid:99)", 650, 415), w("(cid:36)(cid:37)", 660, 415)]
        self.assertEqual([p["text"] for p in _decodificar_classes(palavras)], ["Classe", "(cid:99)", "(cid:36)(cid:37)"])


if __name__ == "__main__":
    unittest.main()
