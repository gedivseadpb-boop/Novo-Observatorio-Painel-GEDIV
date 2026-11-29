"""Regressão dos 7 erros do leitor identificados na conferência documental (29/11/2026).

Todos os nomes, matrículas e números de processo abaixo são 100% FICTÍCIOS.
"""
from __future__ import annotations

import unittest

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv.classificador import _evolucao, classificar
from observatorio.leitura import ocr
from observatorio.operacao import csv_diario as X


def _resenha_vertical(num: str, grupo: str, linhas: list[str], *, fechar: str = "PUBLIQUE-SE") -> str:
    rodape = f"\n{fechar}" if fechar else ""
    return (
        "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
        "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
        f"RESENHA Nº {num} - DEREH/GS/SEAD EXPEDIENTE DO DIA: 10-05-2026\n"
        f"O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo {grupo}:\n"
        "Processo Matricula Nome Cargo Classe P/Classe\n"
        + "\n".join(linhas)
        + rodape
    )


class TesteErrosLeitorConferencia(unittest.TestCase):
    def test_01_lotacao_no_lugar_do_nome_e_matricula_colada_ou_borda_grade(self):
        texto = _resenha_vertical("901/2026", "MAG", [
            "SAD-PSE-2099/90101 SEC.EST.EDUCACAO900101-1 PESSOA FICTICIA ALFA PROFESSOR DE EDUCACAO BAS III A B",
            "SAD-PSE-2099/90102 900102-2PESSOA FICTICIA BETA PROFESSOR DE EDUCACAO BAS III B C",
            "SAD-PSE-2099/90103 900103-3 |PESSOA FICTICIA GAMA |PROFESSOR DE EDUCACAO BAS III | B | D |",
        ])
        decs = classificar([(1, texto)], "arq-01").decisoes
        self.assertEqual(len(decs), 3)
        self.assertEqual(
            (decs[0].lotacao, decs[0].matricula, decs[0].servidor, decs[0].cargo),
            ("SEC.EST.EDUCACAO", "900101-1", "PESSOA FICTICIA ALFA", "PROFESSOR DE EDUCACAO BAS III"),
        )
        self.assertEqual(
            (decs[1].matricula, decs[1].servidor, decs[1].cargo),
            ("900102-2", "PESSOA FICTICIA BETA", "PROFESSOR DE EDUCACAO BAS III"),
        )
        self.assertEqual(
            (decs[2].matricula, decs[2].servidor, decs[2].cargo, decs[2].detalhe.get("classe_anterior"), decs[2].detalhe.get("classe_posterior")),
            ("900103-3", "PESSOA FICTICIA GAMA", "PROFESSOR DE EDUCACAO BAS III", "B", "D"),
        )

    def test_02_cargo_cortado_colado_ou_com_lixo_de_ocr(self):
        # 2a: cargos Grupo Especial colados ao nome (PRESTACAO DE SERVICO e ASSESSOR)
        texto_esp = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 902/2026 - DEREH/GS/SEAD\n"
            "O SECRETARIO INDEFERIU os processos de PROGRESSAO FUNCIONAL VERTICAL do Grupo ESPECIAL:\n"
            "Processo Matricula Nome Cargo\n"
            "SAD-PSE-2099/90201 900201-1 PESSOA FICTICIA DELTA PRESTACAO DE SERVICO\n"
            "SAD-PSE-2099/90202 900202-2 PESSOA FICTICIA EPSILON ASSESSOR P ASS ADM GERAL\n"
            "PUBLIQUE-SE"
        )
        decs_esp = classificar([(1, texto_esp)], "arq-02a").decisoes
        self.assertEqual(
            [(d.servidor, d.cargo) for d in decs_esp],
            [
                ("PESSOA FICTICIA DELTA", "PRESTACAO DE SERVICO"),
                ("PESSOA FICTICIA EPSILON", "ASSESSOR P ASS ADM GERAL"),
            ],
        )

        # 2b: cargo com lixo de OCR no fim (vertical com dois tokens de ruído e horizontal Saúde com lixo de coluna de nível)
        texto_v = _resenha_vertical("903/2026", "AST", [
            "SAD-PSE-2099/90203 900203-3 PESSOA FICTICIA ZETA TECNICO ADMINISTRATIVO </ | D",
            "SAD-PSE-2099/90204 900204-4 PESSOA FICTICIA ETA TECNICO ADMINISTRATIVO <L< « E",
            "SAD-PSE-2099/90205 900205-5 PESSOA FICTICIA DA SILVA TECNICO\nOLIVEIRA ADMINISTRAT | A | D |",
        ])
        decs_v = classificar([(1, texto_v)], "arq-02b").decisoes
        self.assertEqual((decs_v[0].cargo, decs_v[0].detalhe.get("classe_posterior")), ("TECNICO ADMINISTRATIVO", "D"))
        self.assertEqual((decs_v[1].cargo, decs_v[1].detalhe.get("classe_posterior")), ("TECNICO ADMINISTRATIVO", "E"))
        self.assertEqual(
            (decs_v[2].servidor, decs_v[2].cargo, decs_v[2].detalhe.get("classe_anterior"), decs_v[2].detalhe.get("classe_posterior")),
            ("PESSOA FICTICIA DA SILVA OLIVEIRA", "TECNICO ADMINISTRAT", "A", "D"),
        )

        texto_h = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 904/2026 - DEREH/GS/SEAD\n"
            "O SECRETARIO DEFERIU os processos de PROGRESSAO FUNCIONAL HORIZONTAL do Grupo da SAUDE:\n"
            "Processo Matricula Nome Cargo Nivel\n"
            "SAD-PSE-2099/90206 900206-6 PESSOA FICTICIA TETA  XITX ENFERMEIRO NENEENNTE\n"
            "SAD-PSE-2099/90207 900207-7 PESSOA FICTICIA IOTA TECNICO DE ENFERMAGEM [ N P\n"
            "SAD-PSE-2099/90208 900208-8 PESSOA FICTICIA KAPA FONOAUDIOLOGO ENEN\n"
            "PUBLIQUE-SE"
        )
        decs_h = classificar([(1, texto_h)], "arq-02c").decisoes
        self.assertEqual(
            [(d.servidor, d.cargo) for d in decs_h],
            [
                ("PESSOA FICTICIA TETA", "ENFERMEIRO"),
                ("PESSOA FICTICIA IOTA", "TECNICO DE ENFERMAGEM"),
                ("PESSOA FICTICIA KAPA", "FONOAUDIOLOGO"),
            ],
        )

    def test_03_so_classe_nova_lida_por_grade_e_rejeicao_de_pares_fora_de_escala(self):
        for cauda, esp_ant, esp_post in (
            ("TECNICO ADMINISTRATIVO A| D", "A", "D"),
            ("TECNICO ADMINISTRATIVO | A | E |", "A", "E"),
            ("PROFESSOR DE EDUCACAO BAS III [B [C", "B", "C"),
        ):
            resto, det = _evolucao(cauda, C.PROGRESSAO, C.VERTICAL, None)
            self.assertEqual((det.get("classe_anterior"), det.get("classe_posterior")), (esp_ant, esp_post))
            self.assertNotIn("|", resto)
            self.assertNotIn("[", resto)

        # Ruído puro fora de A-F ("L L", "T O") não vira evolução de classe
        for ruido in ("PROFESSOR DE EDUCACAO BAS III L L", "PROFESSOR DE EDUCACAO BAS III T O"):
            _, det_ruido = _evolucao(ruido, C.PROGRESSAO, C.VERTICAL, None)
            self.assertNotIn("classe_anterior", det_ruido)
            self.assertNotIn("classe_posterior", det_ruido)

    def test_04_nomes_colados_separados_sem_quebrar_prenomes_unicos(self):
        texto = _resenha_vertical("905/2026", "AST", [
            "SAD-PSE-2099/90401 900401-1 JOAOPAULO FICTICIO UM TECNICO ADMINISTRATIVO A E",
            "SAD-PSE-2099/90402 900402-2 ANAPAULA FICTICIA DOIS TECNICO ADMINISTRATIVO A D",
            "SAD-PSE-2099/90403 900403-3 MARIACAROLINA FICTICIA TRES TECNICO ADMINISTRATIVO A E",
            "SAD-PSE-2099/90404 900404-4 PEDROHENRIQUE FICTICIO QUATRO TECNICO ADMINISTRATIVO A D",
            "SAD-PSE-2099/90405 900405-5 JOSECARLOS FICTICIO CINCO TECNICO ADMINISTRATIVO A C",
            "SAD-PSE-2099/90406 900406-6 CARLOSALBERTO FICTICIO SEIS TECNICO ADMINISTRATIVO A D",
            "SAD-PSE-2099/90407 900407-7 MARIVALDO FICTICIO SETE TECNICO ADMINISTRATIVO A E",
            "SAD-PSE-2099/90408 900408-8 ELISANGELA FICTICIA OITO TECNICO ADMINISTRATIVO A E",
            "SAD-PSE-2099/90409 900409-9 ROSELANGE FICTICIA NOVE TECNICO ADMINISTRATIVO A D",
            "SAD-PSE-2099/90410 900410-1 FRANCIMARIA FICTICIA DEZ TECNICO ADMINISTRATIVO A D",
            "SAD-PSE-2099/90411 900411-2 ALBEMARIA FICTICIA ONZE TECNICO ADMINISTRATIVO A E",
            "SAD-PSE-2099/90412 900412-3 JOSELIO FICTICIO DOZE TECNICO ADMINISTRATIVO A D",
        ])
        servidores = [d.servidor for d in classificar([(1, texto)], "arq-04").decisoes]
        self.assertEqual(servidores, [
            "JOAO PAULO FICTICIO UM",
            "ANA PAULA FICTICIA DOIS",
            "MARIA CAROLINA FICTICIA TRES",
            "PEDRO HENRIQUE FICTICIO QUATRO",
            "JOSE CARLOS FICTICIO CINCO",
            "CARLOS ALBERTO FICTICIO SEIS",
            "MARIVALDO FICTICIO SETE",
            "ELISANGELA FICTICIA OITO",
            "ROSELANGE FICTICIA NOVE",
            "FRANCIMARIA FICTICIA DEZ",
            "ALBEMARIA FICTICIA ONZE",
            "JOSELIO FICTICIO DOZE",
        ])

    def test_05_zero_lido_como_letra_o_em_matricula_dias_e_ocr_de_processo(self):
        self.assertEqual(ocr.corrigir_serie_processo("SAD-PSE-2O99/O9001"), "SAD-PSE-2099/09001")
        self.assertEqual(ocr.corrigir_serie_processo("SDS-OF1-2O99-9O801"), "SDS-OFI-2099-90801")

        texto_ts = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 906/2026 - SEAD/GEDIV\n"
            "O SECRETARIO DEFERIU os processos de ANOTACAO DE TEMPO DE SERVICO:\n"
            "Lotacao Processo Matricula Nome Privada Federal Estadual Municipal\n"
            "SEC.EST.SAUDE SAD-PSE-2099/90501 900519-O PESSOA FICTICIA LAMBDA O O O 451\n"
            "SEC.EST.SAUDE SAD-PSE-2099/90502 90O520-0 PESSOA FICTICIA MI 0 O 0 365\n"
            "PUBLIQUE-SE"
        )
        decs = classificar([(1, texto_ts)], "arq-05").decisoes
        self.assertEqual(len(decs), 2)
        self.assertEqual((decs[0].matricula, decs[0].servidor), ("900519-0", "PESSOA FICTICIA LAMBDA"))
        self.assertEqual(
            (decs[0].detalhe.get("dias_privada"), decs[0].detalhe.get("dias_municipal")),
            (0, 451),
        )
        self.assertEqual((decs[1].matricula, decs[1].servidor), ("900520-0", "PESSOA FICTICIA MI"))

    def test_06_fim_da_tabela_e_portarias_vizinhas_nao_viram_linha_de_decisao(self):
        # Caso A: Resenha sem PUBLIQUE-SE seguida por Portarias da Casa Civil e da Educação (sem "/2026" no número)
        p9 = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 907/2026/DEREH/GS EXPEDIENTE DO DIA: 04-05-2026\n"
            "O DIRETOR INDEFERIU os processos de PROGRESSAO FUNCIONAL HORIZONTAL do Grupo GAJ-1700:\n"
            "Processo Matricula Nome Cargo\n"
            "SAD-PSE-2099/90601 900601-1 PESSOA FICTICIA NI POLICIAL PENAL\n"
            "SAD-PSE-2099/90602 900602-2 PESSOA FICTICIA XI POLICIAL PENAL\n"
            "TOTAL DE PROCESSOS: 2\n"
            "DIRETOR EXECUTIVO DE RECURSOS HUMANOS\n"
            "CASA CIVIL DO GOVERNADOR\n"
            "PORTARIA Nº 112 JOAO PESSOA, 04 DE MAIO DE 2026\n"
            "Designa servidor nos autos do processo CCG-PRC-2099/90699, que tramita na Casa Civil.\n"
        )
        p10 = (
            "ESTA PORTARIA ENTRA EM VIGOR NA DATA DE SUA PUBLICACAO. PORTARIA Nº 273 JOAO PESSOA, 29 DE ABRIL DE 2026 "
            "O SECRETARIO DE ESTADO DA EDUCACAO, NO USO DAS ATRIBUICOES LEGAIS, referente ao processo SEE-PRC-2099/90700, "
            "e os conexos que emergirem no curso do trabalho."
        )
        res_a = classificar([(9, p9), (10, p10)], "arq-06a")
        self.assertEqual([d.processo for d in res_a.decisoes], ["SAD-PSE-2099/90601", "SAD-PSE-2099/90602"])
        self.assertEqual(res_a.atos[0].pagina_final, 9)

        # Caso B: Resenha encerrada por carimbo de republicação (sem PUBLIQUE-SE) seguida na mesma página por Portaria da Educação
        p4 = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 908/2026 EXPEDIENTE DO DIA: 08-05-2026\n"
            "O SECRETARIO INDEFERIU os processos de PROGRESSAO FUNCIONAL HORIZONTAL do Grupo FAP-1300:\n"
            "Processo Matricula Nome Cargo\n"
            "SAD-PSE-2099/90603 900603-3 PESSOA FICTICIA OMICRON FISCAL AGROPECUARIO\n"
            "Publicado no D.O.E. Edição do dia: 09/05/2026\n"
            "Republicado por Incorreção\n"
            "PORTARIA Nº 306\n"
            "O SECRETARIO DE ESTADO DA EDUCACAO, no uso das atribuições, processo SEE-PRC-2099/90701."
        )
        res_b = classificar([(4, p4)], "arq-06b")
        self.assertEqual([d.processo for d in res_b.decisoes], ["SAD-PSE-2099/90603"])
        self.assertEqual(res_b.atos[0].natureza, C.REPUBLICACAO)

    def test_07_abono_com_orgao_antes_da_matricula_sem_falso_alerta_matricula_ausente(self):
        texto = (
            "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
            "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS\n"
            "RESENHA Nº 909/2026 EXPEDIENTE DO DIA: 08-05-2026\n"
            "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU os processos de ABONO DE PERMANENCIA:\n"
            "Processo Lotacao Matricula Nome Portaria\n"
            "SAD-PSE-2099/90701 SEC.EST.EDUCACAO 9007010 PESSOA FICTICIA ABONO UM 901/2099\n"
            "SAD-PSE-2099/90702 SEC.EST.SEGUR E DEFESA SOCIAL 9007020 PESSOA FICTICIA ABONO DOIS 902/2099\n"
            "SAD-PSE-2099/90703 SEC.EST.FAZENDA 900703 PESSOA FICTICIA ABONO TRES 903/2099\n"
            "PUBLIQUE-SE"
        )
        res = classificar([(2, texto)], "arq-07")
        self.assertEqual(len(res.decisoes), 3)
        self.assertEqual(
            [(d.lotacao, d.matricula, d.servidor, d.cargo, d.detalhe.get("ato_abono")) for d in res.decisoes],
            [
                ("SEC.EST.EDUCACAO", "9007010", "PESSOA FICTICIA ABONO UM", None, "901/2099"),
                ("SEC.EST.SEGUR E DEFESA SOCIAL", "9007020", "PESSOA FICTICIA ABONO DOIS", None, "902/2099"),
                ("SEC.EST.FAZENDA", "900703", "PESSOA FICTICIA ABONO TRES", None, "903/2099"),
            ],
        )
        for d in res.decisoes:
            motivos = X.alertas(
                {
                    "id": d.id,
                    "processo": d.processo,
                    "matricula": d.matricula,
                    "servidor": d.servidor,
                    "resultado": d.resultado,
                    "eixo": C.TEMPO,
                    "modalidade": None,
                    "grupo": None,
                    "subcategoria": "ABONO_PERMANENCIA",
                    "metodo": "TEXTO",
                    "conflito": 0,
                    "pendencias": "[]",
                },
                set(),
            )
            self.assertNotIn("matrícula ausente", motivos)
            self.assertNotIn("matrícula fora do padrão", motivos)


if __name__ == "__main__":
    unittest.main()
