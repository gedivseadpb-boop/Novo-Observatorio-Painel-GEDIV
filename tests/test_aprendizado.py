"""Aprendizado pela planilha (20 SIM sem NAO dispensam o padrão; correção 3x vira regra; placar). Dados FICTÍCIOS."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observatorio.operacao import aprendizado as A
from observatorio.operacao import drive_base as D
from observatorio.painel.exportacao import xlsx

CAB = ["ID_Decisao", "Data_Publicacao", "Tipo_Duvida", "Motivos_da_Duvida", "Eixo", "Modalidade", "Cargo",
       "Nivel_ou_Classe_Lido", "Concorda (SIM/NAO)", "Correcao_se_NAO", "OBSERVAÇÃO"]


def _linha(i, resp, motivo="grupo pendente; ato continua até a página 7", cargo="AGENTE", corr="", data="07/04/2026"):
    return [f"id{i}", data, "Grupo/TEC. ADM", motivo, "Progressão Funcional", "Vertical", cargo, "A → B", resp, corr, ""]


class TesteAprendizado(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        self.dados = Path(t.name); (self.dados / "revisao").mkdir()

    def gravar(self, linhas, nome="mae.xlsx", aba="duvidas-para-conferir"):
        (self.dados / "revisao" / nome).write_bytes(xlsx({aba: [CAB] + linhas}))

    def test_20_sim_sem_nao_dispensa_e_numeros_nao_separam_o_padrao(self):
        self.gravar([_linha(i, "SIM", motivo=f"grupo pendente; ato continua até a página {i}") for i in range(20)])
        p = A.padroes(A.respostas(self.dados))
        self.assertEqual([x["situacao"] for x in p], ["DISPENSADO"])

    def test_19_sim_ainda_nao_e_um_nao_cancela(self):
        self.gravar([_linha(i, "SIM") for i in range(19)])
        self.assertEqual(A.padroes(A.respostas(self.dados))[0]["situacao"], "EM OBSERVAÇÃO (19 de 20)")
        self.gravar([_linha(i, "SIM") for i in range(30)] + [_linha(99, "NAO")])
        self.assertEqual(A.padroes(A.respostas(self.dados))[0]["situacao"], "VOLTOU (tem NAO)")

    def test_nao_em_outra_planilha_vence(self):
        self.gravar([_linha(i, "SIM") for i in range(20)])
        self.gravar([_linha(0, "NAO")], nome="outra.xlsx", aba="corrigida")
        self.assertEqual(A.padroes(A.respostas(self.dados))[0]["nao"], 1)

    def test_correcao_3_vezes_vale_so_se_nao_contrariar_sim(self):
        nao = [_linha(i, "NAO", cargo="TEC ADM", corr="Cargo=TECNICO ADMINISTRATIVO") for i in range(3)]
        self.gravar(nao)
        r = A.correcoes(A.respostas(self.dados))
        self.assertEqual((r[0]["campo"], r[0]["vezes"], r[0]["situacao"]), ("Cargo", 3, "VALE"))
        self.gravar(nao + [_linha(9, "SIM", cargo="TEC ADM")])
        self.assertTrue(A.correcoes(A.respostas(self.dados))[0]["situacao"].startswith("NÃO VALE"))
        self.gravar(nao[:2])
        self.assertEqual(A.correcoes(A.respostas(self.dados))[0]["situacao"], "AGUARDANDO (2 de 3)")

    def test_nome_e_matricula_nunca_viram_regra(self):
        self.gravar([_linha(i, "NAO", corr="Servidor=FULANO; Matricula=123") for i in range(5)])
        self.assertEqual(A.correcoes(A.respostas(self.dados)), [])

    def test_placar_por_mes(self):
        self.gravar([_linha(1, "SIM"), _linha(2, "NAO"), _linha(3, "SIM", data="2026-05-02")])
        self.assertEqual(A.placar(A.respostas(self.dados)),
                         [{"mes": "2026-04", "conferidas": 2, "certas": 1, "erradas": 1, "percentual_certas": 50.0},
                          {"mes": "2026-05", "conferidas": 1, "certas": 1, "erradas": 0, "percentual_certas": 100.0}])

    def test_aprender_grava_arquivo_sem_nomes_e_estado_vazio_sem_base(self):
        self.gravar([_linha(i, "NAO", cargo="X", corr="Cargo=Y; Servidor=FULANO DE TAL") for i in range(3)])
        r = A.aprender(self.dados)
        self.assertEqual(r["regras_que_valem"], 1)
        from observatorio.operacao.revisao_planilha import ler_xlsx
        texto = json.dumps([ler_xlsx(Path(r["arquivo"]), aba=a) for a in ("Padroes", "Correcoes", "Placar")])
        self.assertNotIn("FULANO", texto)
        self.assertEqual(A.estado(self.dados)["dispensadas"], [])


class TesteDriveSemToken(unittest.TestCase):
    def test_sem_token_nada_acontece(self):
        with mock.patch.dict("os.environ", {"GOOGLE_TOKEN": ""}):
            self.assertEqual(D.baixar("/nao/existe")["situacao"], "SEM_TOKEN")
            self.assertEqual(D.subir("/nao/existe")["situacao"], "SEM_TOKEN")

    def test_nao_regrava_se_ela_mexeu_no_drive_durante_a_coleta(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.dict("os.environ", {"GOOGLE_TOKEN": "x"}):
            local = D.copia_local(t); local.parent.mkdir(parents=True)
            local.write_bytes(b"antes")
            (local.parent / D._CONTROLE).write_text(json.dumps({"versao": "5", "sha": D._sha(local)}))
            self.assertEqual(D.subir(t)["situacao"], "SEM_NOVIDADE")
            local.write_bytes(b"depois")
            with mock.patch.object(D, "_info", return_value={"id": "f", "version": "6"}), \
                    mock.patch.object(D, "_pedir") as pedir:
                self.assertEqual(D.subir(t)["situacao"], "MUDOU_NO_DRIVE")
                pedir.assert_not_called()


class TesteFormatoDaExtensao(unittest.TestCase):
    """Formato combinado para a conferência pela extensão (03/12/2026): Coluna=valor com o nome exato da coluna."""

    def test_nomes_exatos_das_colunas_viram_campos(self):
        from observatorio.operacao.precisao import corrigidos
        c = corrigidos("Grupo=Técnicos Administrativos; Nivel_ou_Classe_Lido=A → E; Matricula=176635-0; "
                       "Modalidade=Horizontal; Resultado=Indeferido; Servico_Tempo=Averbação")
        self.assertEqual(c, {"Grupo": "Técnicos Administrativos", "Nivel/Classe": "A → E", "Matricula": "176635-0",
                             "Modalidade": "Horizontal", "Resultado": "Indeferido", "Servico_Tempo": "Averbação"})
        self.assertEqual(corrigidos("NAO_ENCONTRADO_NO_DIARIO"), {})
        self.assertEqual(corrigidos("DUPLICADA DA LINHA nº 40"), {})

    def test_regra_de_grupo_e_nao_com_marcador_tira_do_painel(self):
        with tempfile.TemporaryDirectory() as t:
            dados = Path(t); (dados / "revisao").mkdir()
            cab = CAB + ["Grupo"]
            linhas = [_linha(i, "NAO", corr="Grupo=Técnicos Administrativos") + ["Serviços de Saúde"] for i in range(3)]
            linhas.append(_linha(7, "NÃO", corr="NAO_ENCONTRADO_NO_DIARIO") + [""])
            (dados / "revisao" / "mae.xlsx").write_bytes(xlsx({"duvidas-para-conferir": [cab] + linhas}))
            r = A.correcoes(A.respostas(dados))
            self.assertEqual((r[0]["campo"], r[0]["situacao"]), ("Grupo", "VALE"))
            from observatorio.operacao import concordancia as K
            self.assertIn("id7", K.rejeitadas_na_conferencia(dados))

    def test_planilha_editada_ha_pouco_nao_e_regravada(self):
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as t, mock.patch.dict("os.environ", {"GOOGLE_TOKEN": "x"}):
            local = D.copia_local(t); local.parent.mkdir(parents=True)
            local.write_bytes(b"antes")
            (local.parent / D._CONTROLE).write_text(json.dumps({"versao": "5", "sha": D._sha(local)}))
            local.write_bytes(b"depois")
            agora = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            with mock.patch.object(D, "_info", return_value={"id": "f", "version": "5", "modifiedTime": agora}), \
                    mock.patch.object(D, "_pedir") as pedir:
                self.assertEqual(D.subir(t)["situacao"], "EM_USO")
                pedir.assert_not_called()
