"""Checagem automática antes do painel (proposta aceita por ela em 03/12/2026).

Toda decisão dos 2 eixos entra primeiro na aba "Entrada". Só passa para a aba "Publicada" (e só ela pode ir ao painel)
a que, além de confirmada pelas leituras, tiver cada campo dentro da lista oficial:

- Eixo: Progressão ou Tempo de serviço.
- Progressão: grupo da lista dos grupos GEDIV; tipo Vertical ou Horizontal.
- Vertical deferida: classe anterior e nova lidas, de A a F e diferentes (qualquer classe para outra vale).
- Horizontal deferida: nível anterior e novo lidos (I a X) e subindo; pulo para cima pede que outra leitura da página
  concorde nos dois níveis (D-58; na GAJ continua sem essa exigência).
- Tempo de serviço: tipo da lista oficial (TS-01 a TS-07 e Abono de Permanência).

A linha que não passa fica na Entrada com o motivo em português, sem travar as outras. A conferência dela (SIM na
planilha mãe) vale mais que a checagem: linha com SIM dela não é barrada aqui.

REGRA PERMANENTE (palavra dela, 04/12/2026 00:23): "eu não quero outros gráficos na planilha do dashboard com
informações assim, não informado. Outros. ... isso não existe." Por isso o painel nunca tem categoria "não informado",
"outros", "sem modalidade" ou "pendente": decisão sem classificação completa (grupo e tipo da progressão, tipo do
tempo de serviço, resultado Deferido ou Indeferido, classe ou nível da progressão deferida) NÃO vai ao painel, nem com
SIM dela, até a classificação ser lida ou corrigida por ela na planilha. Ela fica na Entrada com o motivo. Um painel de
observação para correção dos diários pode existir depois, só quando ela pedir.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from . import regra_niveis

CLASSES = ("A", "B", "C", "D", "E", "F")
NIVEIS = tuple(regra_niveis.ROMANOS)


def _det(texto) -> dict:
    try:
        d = json.loads(texto or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


RESULTADOS = ("DEFERIDO", "INDEFERIDO")


def falta_classificacao(eixo, modalidade, resultado, grupo, grupo_expressao, subcategoria, detalhe: dict) -> str | None:
    """Motivo quando falta algum campo de classificação (regra permanente: nada de "não informado" no painel).
    Vale mesmo com SIM dela. None = classificação completa."""
    if eixo not in (C.PROGRESSAO, C.TEMPO):
        return "fora dos 2 eixos"
    if eixo == C.PROGRESSAO:
        g = C.grupo_efetivo(grupo, grupo_expressao or "") or ""
        if g not in C.GRUPO_POR_CODIGO:
            return "grupo fora da lista oficial dos grupos GEDIV"
        if modalidade not in (C.VERTICAL, C.HORIZONTAL):
            return "não se sabe se a progressão é vertical ou horizontal"
    elif subcategoria not in C.SUBCATEGORIA_POR_CODIGO:
        return "tipo de tempo de serviço fora da lista oficial"
    if resultado not in RESULTADOS:
        return "resultado não lido (nem deferido nem indeferido)"
    if eixo == C.PROGRESSAO and resultado == "DEFERIDO":
        if modalidade == C.VERTICAL:
            de = str(detalhe.get("classe_anterior") or "").strip().upper()
            para = str(detalhe.get("classe_posterior") or "").strip().upper()
            if para not in CLASSES:
                return "classe nova não lida ou fora de A a F"
            if de not in CLASSES:
                return "classe anterior não lida ou fora de A a F"
        else:
            de = str(detalhe.get("nivel_anterior") or "").strip().upper()
            para = str(detalhe.get("nivel_atual") or "").strip().upper()
            if de not in NIVEIS or para not in NIVEIS:
                return "nível anterior ou novo não lido (I a X)"
    return None


def motivo(eixo, modalidade, resultado, grupo, grupo_expressao, subcategoria, detalhe: dict,
           niveis_vistos: dict | None = None) -> str | None:
    """Por que a decisão não pode ir ao painel (None = passa). `niveis_vistos`: o que as outras leituras da página viram."""
    falta = falta_classificacao(eixo, modalidade, resultado, grupo, grupo_expressao, subcategoria, detalhe)
    if falta:
        return falta
    if eixo == C.PROGRESSAO:
        g = C.grupo_efetivo(grupo, grupo_expressao or "") or ""
        if resultado != "DEFERIDO":
            return None
        if modalidade == C.VERTICAL:
            de = str(detalhe.get("classe_anterior") or "").strip().upper()
            para = str(detalhe.get("classe_posterior") or "").strip().upper()
            if de == para:
                return f"classe anterior igual à nova ({de})"
            return None
        de = str(detalhe.get("nivel_anterior") or "").strip().upper()
        para = str(detalhe.get("nivel_atual") or "").strip().upper()
        if regra_niveis.salto_irregular(de, para):
            return regra_niveis.MOTIVO.format(de=de, para=para)
        if (g not in regra_niveis.GRUPOS_SEM_SEGUNDA_LEITURA and regra_niveis.pulo_para_cima(de, para)
                and not regra_niveis.leituras_concordam(de, para, niveis_vistos)):
            return regra_niveis.MOTIVO_PULO.format(de=de, para=para)
        return None
    return None


def _avaliar(banco_caminho: str | Path, funcao, vistos: dict | None = None) -> dict[str, str]:
    banco = Path(banco_caminho)
    if not banco.is_file():
        return {}
    saida: dict[str, str] = {}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for did, eixo, mod, res, grupo, gexp, sub, det in con.execute(
                "SELECT d.id, a.eixo, a.modalidade, d.resultado, a.grupo, a.grupo_expressao, a.subcategoria, d.detalhe "
                "FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 AND a.gerencia = 'GEDIV'"):
            extra = () if vistos is None else (vistos.get(did),)
            m = funcao(eixo, mod, res, grupo, gexp, sub, _det(det), *extra)
            if m:
                saida[did] = m
    return saida


def barradas(banco_caminho: str | Path) -> dict[str, str]:
    """{id: motivo} das decisões vigentes da GEDIV que a checagem não deixa ir ao painel."""
    vistos = _niveis_vistos(banco_caminho)
    return _avaliar(banco_caminho, motivo, vistos)


def _niveis_vistos(banco_caminho: str | Path) -> dict[str, dict]:
    """{id: {leitor: [de, para]}} guardado pela conferência. Base sem a conferência: vazio, e o pulo espera."""
    if not Path(banco_caminho).is_file():
        return {}
    saida = {}
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        if "resenhas" not in {r[1] for r in con.execute("PRAGMA table_info(consenso)")}:
            return {}
        for did, bruto in con.execute("SELECT decisao_id, resenhas FROM consenso WHERE resenhas LIKE '%niveis_vistos%'"):
            saida[did] = _det(bruto).get("niveis_vistos")
    return saida


def sem_classificacao(banco_caminho: str | Path) -> dict[str, str]:
    """{id: motivo} das decisões com classificação incompleta: ficam fora do painel mesmo com SIM dela."""
    return _avaliar(banco_caminho, falta_classificacao)
