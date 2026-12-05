"""Testes de homologação v5 — hierarquia SEAD -> DEREH -> GEDIV, siglas e subgrupos limpos."""
from __future__ import annotations

from pathlib import Path
import re

from observatorio.gerencias.gediv import catalogo as C
from observatorio.gerencias.gediv import classificador as CL
from observatorio.leitura import lupa, regras_ste100
from observatorio.painel import republicacao


REPO_DIR = Path(__file__).resolve().parents[1]


def test_variantes_cabecalho_gediv_geren_ger_exec_conc():
    variantes = [
        "GERENCIA EXECUTIVA DE CONCESSAO DE DIREITOS E VANTAGENS",
        "GEREN. EXEC. DE CONC. DE DIREITOS E VANTAGENS",
        "GEREN EXEC CONC DIREITOS VANTAGENS",
        "GER. EXEC. CONC. DE DIREITOS E VANTAGENS",
        "GER EXEC CONCESS DIREITOS E VANTAGENS",
        "GEDIV",
    ]
    for texto in variantes:
        norm = C.normalizar(texto)
        assert CL.PAT_GEDIV.search(norm), f"PAT_GEDIV não reconheceu: {texto}"
        assert not CL.PAT_OUTRA_GERENCIA.search(norm), f"PAT_OUTRA_GERENCIA descartou indevidamente: {texto}"
        assert lupa.GEDIV.search(lupa.norm(texto)), f"lupa.GEDIV não reconheceu: {texto}"


def test_sem_vinculo_apenas_por_gs():
    """Ato que cita apenas GS/SEAD (sem DEREH e sem GEDIV) não pode entrar na GEDIV."""
    texto_so_gs = (
        "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
        "RESENHA Nº 999/2026 - GS/SEAD\n"
        "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU o pedido de Progressão Vertical:\n"
        "SAD-PSE-2026/00001 123.456-7 SERVIDOR FICTICIO EXEMPLO CLASSE A B\n"
        "PUBLIQUE-SE"
    )
    res = CL.classificar([(1, texto_so_gs)], "teste-so-gs")
    assert len(res.atos) == 0


def test_hierarquia_sead_dereh_entra_pela_dereh_mesmo_com_sufixo_gs():
    """Na hierarquia SEAD -> DEREH, resenha de Progressão com DEREH entra pela DEREH (não pelo GS)."""
    texto_dereh = (
        "SECRETARIA DE ESTADO DA ADMINISTRACAO\n"
        "RESENHA Nº 008/2026 - DEREH/GS/SEAD\n"
        "O SECRETARIO DE ESTADO DA ADMINISTRACAO DEFERIU o pedido de Progressão Vertical "
        "do Grupo Ocupacional GAJ-1700:\n"
        "SAD-PSE-2026/00002 123.456-8 SERVIDOR FICTICIO DOIS A B\n"
        "PUBLIQUE-SE"
    )
    res = CL.classificar([(1, texto_dereh)], "teste-dereh")
    assert len(res.atos) == 1
    assert res.atos[0].eixo == C.PROGRESSAO
    assert res.atos[0].modalidade == C.VERTICAL
    assert res.atos[0].grupo == "GAJ"


def test_plena_nao_e_mais_rotulada():
    assert C.identificar_condicao("PROGRESSAO FUNCIONAL PLENA DO GRUPO AST") == "NAO_INFORMADA"
    assert C.identificar_condicao("PROGRESSAO FUNCIONAL CONDICIONAL DO GRUPO AST") == "CONDICIONAL"


def test_cabecalho_class_ant_atual_nao_vaza():
    sobra, det = CL._evolucao("CLASS. ANT. / ATUAL PROFESSOR A B", C.PROGRESSAO, C.VERTICAL, None)
    assert "ANT" not in sobra.upper()
    assert "ATUAL" not in sobra.upper()
    assert det.get("classe_anterior") == "A"
    assert det.get("classe_posterior") == "B"


def test_republicacao_deduplicacao_por_processo_e_matricula_com_metadados():
    linhas = [
        {
            "tipo": "RESENHA", "resenha": "010/2026", "sufixo": "", "natureza": "ORIGINAL",
            "data": "2026-01-07", "processo": "SDS-OFI-2026/00100", "matricula": "111.111-1",
            "validacao": "PENDENTE", "pendencias": "[]",
        },
        {
            "tipo": "RESENHA", "resenha": "010/2026", "sufixo": "", "natureza": "ORIGINAL",
            "data": "2026-01-07", "processo": "SDS-OFI-2026/00100", "matricula": "222.222-2",
            "validacao": "PENDENTE", "pendencias": "[]",
        },
        {
            "tipo": "RESENHA", "resenha": "010/2026", "sufixo": "", "natureza": "REPUBLICACAO",
            "data": "2026-01-12", "processo": "SDS-OFI-2026/00100", "matricula": "111.111-1",
            "validacao": "PENDENTE", "pendencias": '["republicado por incorreção (publicação original em 2026-01-07)"]',
        },
    ]
    out = republicacao.consolidar(linhas)
    assert len(out) == 2
    rep = next(x for x in out if x["matricula"] == "111.111-1")
    assert rep["republicada"] is True
    assert rep["data"] == "2026-01-07"
    assert rep["data_original"] == "2026-01-07"
    assert rep["data_republicacao"] == "2026-01-12"
    assert "republicado por incorreção" in rep["detalhe_correcao"]


def test_grupos_pccr_completos_em_regras_ste100():
    esperados = {
        "MAG", "SSA", "GAJ", "FAP", "AST", "ANS", "DPS", "SFT", "OSPB",
        "GPC", "SEI", "SAT", "ACI", "PPGG", "INT", "ATI", "CEHAP", "ESP",
    }
    assert set(regras_ste100.GRUPOS_PCCR.keys()) == esperados


def test_painel_html_limpo_sem_rotulos_indesejados_e_publicacao_retida():
    html = (REPO_DIR / "observatorio/web/unificado/index.html").read_text(encoding="utf-8")
    for proibido in (
        "Polícia Penal", "Polícia Civil", "Apoio Judiciário",
        "PENDENTE:TEC. ADM", "PENDENTE:STF", "TS-01 ·", "TS-01 a TS-07", "ABONO_PERMANENCIA ·",
    ):
        assert proibido not in html, f"Rótulo proibido ainda presente em index.html: {proibido}"

    rodar = (REPO_DIR / "nuvem/producao/rodar.py").read_text(encoding="utf-8")
    assert re.search(r'PUBLICAR_PAINEL\s*=\s*os\.environ\.get\([^)]*,\s*"0"\)', rodar) or 'PUBLICAR_PAINEL = "0"' in rodar
