"""A correção dela na aba Publicada volta para a base e para o painel (base SINTÉTICA, 03/12/2026)."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from observatorio.gerencias.gediv import catalogo as C
from observatorio.operacao import correcao_painel as CP, planilha_painel, previa_sintetica
from observatorio.operacao.revisao_planilha import ler_xlsx
from observatorio.painel.exportacao import xlsx


def _gerar(pasta, ids, versao="v1"):
    retrato = []
    conteudo, _ = planilha_painel.gerar(pasta, {"rows": [{"id": i} for i in ids]}, versao=versao, retrato=retrato)
    CP.guardar_retrato(pasta / "observatorio.sqlite3", versao, retrato, planilha_painel.COLUNAS)
    arq = pasta / f"painel-{versao}.xlsx"
    arq.write_bytes(conteudo)
    return arq


def _editar(arq, mudar):
    """Simula ela mudando células na aba Publicada (as outras abas ficam iguais)."""
    abas = {}
    for aba in ("Leia-me", "Publicada"):
        abas[aba] = ler_xlsx(arq, aba=aba)
    cab = abas["Publicada"][0]
    for l in abas["Publicada"][1:]:
        for (did, coluna), valor in mudar.items():
            if l[13] == did:
                l[cab.index(coluna)] = valor
    arq.write_bytes(xlsx(abas))


class TestCorrecaoPeloPainel(unittest.TestCase):
    def _base(self, tmp):
        pasta = Path(tmp)
        previa_sintetica.criar_base_local_sintetica(pasta, publicar_snapshot=False)
        with sqlite3.connect(pasta / "observatorio.sqlite3") as con:
            ids = [r[0] for r in con.execute(
                "SELECT d.id FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 AND a.eixo = ? "
                "AND a.modalidade = ? ORDER BY d.id", (C.PROGRESSAO, C.VERTICAL))]
        return pasta, pasta / "observatorio.sqlite3", ids

    def test_nome_matricula_classe_e_grupo_voltam_para_a_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta, banco, ids = self._base(tmp)
            alvo = ids[0]
            arq = _gerar(pasta, ids[:3])
            _editar(arq, {(alvo, "Nome"): "MARIA DA SILVA CORRIGIDA", (alvo, "Matrícula"): "123.456-7",
                          (alvo, "Classe ou nível novo"): "Classe C", (alvo, "Grupo"): "MAG · Magistério",
                          (ids[1], "Resultado"): "Talvez"})
            r = CP.registrar(banco, arq)
            a = CP.aplicar(banco)
            with sqlite3.connect(banco) as con:
                s, m, det, g = con.execute("SELECT d.servidor, d.matricula, d.detalhe, a.grupo FROM decisao d "
                                           "JOIN ato a ON a.id = d.ato_id WHERE d.id = ?", (alvo,)).fetchone()
            self.assertEqual(r["situacao"], "LIDA")
            self.assertEqual((r["corrigidas"], r["recusadas"]), (1, 1))      # "Talvez" não é resultado oficial
            self.assertEqual((s, m, json.loads(det)["classe_posterior"], g),
                             ("MARIA DA SILVA CORRIGIDA", "123.456-7", "C", "MAG"))
            self.assertGreaterEqual(a["campos_aplicados"], 3)
            self.assertEqual(CP.corrigidas(banco), {alvo})
            # a releitura lê pior de novo: a correção dela volta na leitura seguinte
            with sqlite3.connect(banco) as con:
                con.execute("UPDATE decisao SET servidor = 'MARIA DA SIL' WHERE id = ?", (alvo,))
            CP.aplicar(banco)
            with sqlite3.connect(banco) as con:
                self.assertEqual(con.execute("SELECT servidor FROM decisao WHERE id = ?", (alvo,)).fetchone()[0],
                                 "MARIA DA SILVA CORRIGIDA")
            # a nova planilha mostra a correção e a recusa na aba Suas correções
            arq2 = _gerar(pasta, ids[:3], versao="v2")
            suas = ler_xlsx(arq2, aba="Suas correções")
            texto = " ".join(" ".join(l) for l in suas)
            self.assertIn("vale no painel", texto)
            self.assertIn("NÃO aplicada", texto)

    def test_sem_mudanca_e_versao_diferente_nao_corrigem_nada(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta, banco, ids = self._base(tmp)
            arq = _gerar(pasta, ids[:3])
            self.assertEqual(CP.registrar(banco, arq)["corrigidas"], 0)       # Excel reabriu, nada mudou
            _editar(arq, {(ids[0], "Nome"): "OUTRO NOME"})
            _gerar(pasta, ids[:3], versao="v2")                               # robô já gravou outra versão
            r = CP.registrar(banco, arq)
            self.assertEqual(r["situacao"], "SEM_RETRATO_DA_MESMA_VERSAO")
            self.assertEqual(CP.corrigidas(banco), set())

    def test_gabarito_passa_a_esperar_o_valor_dela(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta, banco, ids = self._base(tmp)
            arq = _gerar(pasta, ids[:1])
            _editar(arq, {(ids[0], "Nome"): "NOME NOVO DELA", (ids[0], "Classe ou nível anterior"): "B"})
            CP.registrar(banco, arq)
            linhas = CP.ajustar_gabarito(banco, [{"ID_Decisao": ids[0], "Resposta": "SIM",
                                                  "Servidor_Gabarito": "NOME ANTIGO",
                                                  "Nivel_Classe_Gabarito": "A → D"}])
            self.assertEqual(linhas[0]["Servidor_Gabarito"], "NOME NOVO DELA")
            self.assertEqual(linhas[0]["Nivel_Classe_Gabarito"], "B → D")


if __name__ == "__main__":
    unittest.main()
