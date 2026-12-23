"""Réplica privada mostra evento em conferência; o pacote público continua recusando (PILOTO-10D, D)."""
import unittest
from unittest import mock

from observatorio.replica import estatico_csv as E


class EventosDaReplica(unittest.TestCase):
    def test_evento_entra_so_depois_da_validacao_publica(self):
        visto = {}

        def montar(p):
            visto.update(p)
            return "<script>d.events=[];</script>", "{}"
        with mock.patch.object(E.CF, "montar_painel", side_effect=montar):
            html, _ = E.montar_com_eventos({"rows": [], "events": [{"id": "e1", "validation": "pendente", "description": "</script>"}]})
        self.assertEqual([], visto["events"])
        self.assertIn('"id":"e1"', html)
        self.assertEqual(1, html.count("</script>"))                       # texto do evento não fecha o script

    def test_pacote_publico_recusa_evento_pendente(self):
        from observatorio.operacao import publico as P
        from observatorio.operacao.preliminar import Recusado
        pacote = {"estado": P.ESTADO, "periodo": {"inicio": "2026-01-01", "fim": "2026-01-31"}, "rows": [],
                  "events": [{"id": "e1", "type": "Republicação", "validation": "pendente", "date": "2026-01-10", "act": "a"}]}
        with self.assertRaises(Recusado):
            P.validar(pacote)


if __name__ == "__main__":
    unittest.main()
