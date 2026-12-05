"""Testes do motor controlado ASD-STE100 (Eixos, Subeixos, Classes, Níveis, Grupos e Exclusões)."""
from __future__ import annotations

from pathlib import Path
import unittest

from observatorio.leitura.espacial import analisar_paginas_espacial
from observatorio.leitura.regras_ste100 import (
    DecisaoEntrada,
    GRUPOS_PCCR,
    SUBEIXOS_TEMPO_SERVICO,
    validar_decisao_ste100,
)


class TestRegrasSTE100(unittest.TestCase):
    def test_progressao_vertical_valida_com_salto_nao_consecutivo(self):
        r = validar_decisao_ste100(
            DecisaoEntrada(
                eixo="Progressão",
                subeixo="Progressão vertical",
                resultado="Deferido",
                grupo="MAG · Magistério",
                valor_anterior="Classe A",
                valor_novo="Classe C",
            )
        )
        self.assertEqual(r.status, "APROVADO")
        self.assertEqual(r.eixo, "Progressão Funcional")
        self.assertEqual(r.subeixo, "Progressão Vertical")
        self.assertEqual(r.grupo, "MAG")
        self.assertEqual((r.anterior, r.novo), ("A", "C"))

    def test_progressao_horizontal_indeferida_sem_nivel_novo_aprovada(self):
        r = validar_decisao_ste100(
            DecisaoEntrada(
                eixo="Progressão Funcional",
                subeixo="Progressão Horizontal",
                resultado="Indeferido",
                grupo="GAJ · Polícia Penal",
                valor_anterior=None,
                valor_novo=None,
            )
        )
        self.assertEqual(r.status, "APROVADO")
        self.assertEqual(r.grupo, "GAJ")

    def test_bloqueia_troca_classe_por_nivel_e_vice_versa(self):
        r1 = validar_decisao_ste100(
            DecisaoEntrada(
                eixo="Progressão",
                subeixo="Progressão vertical",
                resultado="Deferido",
                grupo="MAG",
                valor_anterior="Nível II",
                valor_novo="Nível III",
            )
        )
        self.assertEqual(r1.status, "RETER")
        self.assertIn("TROCA_CLASSE_POR_NIVEL_ANTERIOR", r1.motivos)

        r2 = validar_decisao_ste100(
            DecisaoEntrada(
                eixo="Progressão",
                subeixo="Progressão horizontal",
                resultado="Deferido",
                grupo="AST",
                valor_anterior="Classe A",
                valor_novo="Classe B",
            )
        )
        self.assertEqual(r2.status, "RETER")
        self.assertIn("TROCA_NIVEL_POR_CLASSE_ANTERIOR", r2.motivos)

    def test_tempo_de_servico_todos_os_8_subeixos_com_grupo_e_classe_em_branco(self):
        """No Tempo de Serviço, Grupo/Classe/Nível ficam legitimamente em branco (NÃO é erro)."""
        self.assertEqual(len(SUBEIXOS_TEMPO_SERVICO), 8)
        for modalidade in SUBEIXOS_TEMPO_SERVICO:
            r = validar_decisao_ste100(
                DecisaoEntrada(
                    eixo="Tempo de serviço",
                    subeixo=modalidade,
                    resultado="Deferido",
                    grupo=None,
                    valor_anterior=None,
                    valor_novo=None,
                )
            )
            self.assertEqual(r.status, "APROVADO", f"Falhou para modalidade: {modalidade} ({r.motivos})")
            self.assertIsNone(r.grupo)
            self.assertIsNone(r.anterior)
            self.assertIsNone(r.novo)

    def test_rejeita_nao_informado_e_outros(self):
        for proibido in ("não informado", "Outros", "(deixar em branco)"):
            r = validar_decisao_ste100(
                DecisaoEntrada(
                    eixo="Progressão",
                    subeixo="Progressão vertical",
                    resultado="Deferido",
                    grupo=proibido,
                    valor_anterior="A",
                    valor_novo="B",
                )
            )
            self.assertEqual(r.status, "RETER")
            self.assertIn("GRUPO_PCCR_AUSENTE_OU_NAO_HOMOLOGADO", r.motivos)

    def test_exclusoes_obrigatorias_vacancia_saude_pecunia(self):
        for caso in (
            "Vacância por posse em outro cargo",
            "Licença para Tratamento de Saúde",
            "Conversão em pecúnia de licença especial",
        ):
            r = validar_decisao_ste100(
                DecisaoEntrada(
                    eixo="Tempo de serviço",
                    subeixo="Licença Especial",
                    resultado="Deferido",
                    texto_ato=caso,
                )
            )
            self.assertEqual(r.status, "EXCLUIR")

    def test_retem_quando_vinculo_gediv_nao_comprovado(self):
        r = validar_decisao_ste100(
            DecisaoEntrada(
                eixo="Tempo de serviço",
                subeixo="Abono de Permanência",
                resultado="Deferido",
                orgao_emissor="DEREH",
                vinculo_gediv_comprovado=False,
            )
        )
        self.assertEqual(r.status, "RETER")
        self.assertTrue(any("VINCULO_GEDIV" in m for m in r.motivos))

    def test_catalogo_16_grupos_pccr(self):
        self.assertEqual(len(GRUPOS_PCCR), 16)
        for sigla in GRUPOS_PCCR:
            r = validar_decisao_ste100(
                DecisaoEntrada(
                    eixo="Progressão",
                    subeixo="Progressão Horizontal",
                    resultado="Deferido",
                    grupo=sigla,
                    valor_anterior="I",
                    valor_novo="II",
                )
            )
            self.assertEqual(r.status, "APROVADO")

    def test_doe_07_01_pagina_2_isolamento_carimbo_republicado(self):
        pdf07 = Path("/working_dir/c_080951e23e519900/downloads/doe_2026-01-07.pdf")
        if not pdf07.is_file():
            self.skipTest("PDF real de 07/01/2026 não presente no ambiente")
        res = analisar_paginas_espacial(pdf07, paginas=[2])
        self.assertFalse(res[2].colunas["ESQ"].tem_republicado)
        self.assertTrue(res[2].colunas["DIR"].tem_republicado)
        self.assertEqual([g.total_linhas for g in res[2].colunas["ESQ"].grades], [5, 19, 7, 2])




# Nomes e matrículas nos exemplos desta classe são fictícios.
class TestRegrasComplementares(unittest.TestCase):
    def test_separar_nome_matricula_e_cargo_opcional(self):
        from observatorio.leitura.regras_ste100 import separar_nome_matricula_cargo

        # Matrícula pontuada sem cargo (caso mais comum)
        r1 = separar_nome_matricula_cargo("PESSOA EXEMPLO UM 000.000-0")
        self.assertEqual(r1.nome, "PESSOA EXEMPLO UM")
        self.assertEqual(r1.matricula, "000.000-0")
        self.assertIsNone(r1.cargo)

        # Matrícula somente com dígitos após o nome
        r2 = separar_nome_matricula_cargo("PESSOA EXEMPLO DOIS 0000010")
        self.assertEqual(r2.nome, "PESSOA EXEMPLO DOIS")
        self.assertEqual(r2.matricula, "0000010")
        self.assertIsNone(r2.cargo)

        # Nome + matrícula + cargo opcional (TEC ADM)
        r3 = separar_nome_matricula_cargo("PESSOA EXEMPLO TRES 000002-0 - TEC ADM")
        self.assertEqual(r3.nome, "PESSOA EXEMPLO TRES")
        self.assertEqual(r3.matricula, "000002-0")
        self.assertEqual(r3.cargo, "TEC ADM")

    def test_carimbo_republicado_logo_abaixo_publique_se_mesma_coluna(self):
        from observatorio.leitura.espacial import BlocoColuna, maquina_estados_resenha

        blocos = [
            BlocoColuna(pagina=6, coluna="DIR", ordem=1, tipo="CABECALHO_RESENHA", resenha="023/2026"),
            BlocoColuna(pagina=6, coluna="DIR", ordem=2, tipo="TABELA", registros=8, sem_cabecalho=False),
            BlocoColuna(pagina=6, coluna="DIR", ordem=3, tipo="PUBLIQUE_SE"),
            BlocoColuna(pagina=6, coluna="DIR", ordem=4, tipo="REPUBLICADO"),
            # Carimbo na coluna vizinha (ESQ) não contamina outra resenha
            BlocoColuna(pagina=7, coluna="ESQ", ordem=1, tipo="CABECALHO_RESENHA", resenha="006/2026"),
            BlocoColuna(pagina=7, coluna="ESQ", ordem=2, tipo="TABELA", registros=5, sem_cabecalho=False),
            BlocoColuna(pagina=7, coluna="ESQ", ordem=3, tipo="PUBLIQUE_SE"),
            BlocoColuna(pagina=7, coluna="DIR", ordem=1, tipo="REPUBLICADO"),
        ]
        res = maquina_estados_resenha(blocos, paginas_lidas=[6, 7])
        self.assertIn("023/2026", res.resenhas_republicadas)
        self.assertNotIn("006/2026", res.resenhas_republicadas)


    def test_travas_painel_nome_matricula_e_duplicata_exata(self):
        from observatorio.leitura.regras_ste100 import validar_lote_painel_ste100

        lote = [
            # Válida
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SERVIDOR UM", matricula="000000-0", data="2026-01-09", resenha="6/2026"),
            # Duplicata exata na mesma resenha
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SERVIDOR UM", matricula="000.000-0", data="2026-01-09", resenha="6/2026"),
            # Sem nome
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="", matricula="000001-0", data="2026-01-09", resenha="6/2026"),
            # Sem matrícula
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SERVIDOR DOIS", matricula=None, data="2026-01-09", resenha="6/2026"),
        ]
        aprov, ret = validar_lote_painel_ste100(lote)
        self.assertEqual(len(aprov), 1)
        self.assertEqual(len(ret), 3)
        motivos = {m for _, r in ret for m in r.motivos}
        self.assertEqual(motivos, {"DUPLICATA_EXATA_MESMA_RESENHA", "NOME_AUSENTE", "MATRICULA_AUSENTE"})

        # Trava matrícula colada no campo Nome (pontuada, com hífen ou só dígitos)
        lote_colado = [
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SERVIDOR TRES 000.000-0", matricula="000000-0", data="2026-01-09", resenha="6/2026"),
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SERVIDOR QUATRO 0000010", matricula="000001-0", data="2026-01-09", resenha="6/2026"),
        ]
        aprov2, ret2 = validar_lote_painel_ste100(lote_colado)
        self.assertEqual(len(aprov2), 0)
        self.assertEqual(len(ret2), 2)
        self.assertTrue(all("MATRICULA_COLADA_NO_NOME" in r.motivos for _, r in ret2))


    def test_bloqueia_secretaria_ou_orgao_no_campo_nome(self):
        from observatorio.leitura.regras_ste100 import validar_lote_painel_ste100

        lote = [
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="SSA", valor_anterior="A", valor_novo="B", nome="SEC. EST. SAUDE", matricula="000000-0", data="2026-01-09", resenha="6/2026"),
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="MAG", valor_anterior="A", valor_novo="B", nome="SECRETARIA DE ESTADO DA EDUCACAO", matricula="000001-0", data="2026-01-09", resenha="6/2026"),
            DecisaoEntrada(eixo="Progressão", subeixo="Progressão Vertical", resultado="Deferido", grupo="AST", valor_anterior="A", valor_novo="B", nome="SEAD", matricula="000002-0", data="2026-01-09", resenha="6/2026"),
        ]
        aprov, ret = validar_lote_painel_ste100(lote)
        self.assertEqual(len(aprov), 0)
        self.assertEqual(len(ret), 3)
        self.assertTrue(all("ORGAO_OU_SECRETARIA_NO_NOME" in r.motivos for _, r in ret))

if __name__ == "__main__":
    unittest.main()
