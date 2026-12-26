"""Estabilidade (C33, 26/12/2026): o que o robô já leu continua igual no dia seguinte?

A base junta os dias, parte dela é refeita todo dia do texto guardado e o PDF sai depois de lido. Um defeito nessa repetição não aparece no dia da
leitura: aparece depois, calado (a linha de licença de saúde separada pela imagem voltava como maternidade no dia seguinte, 094/2026). Por
isso o robô guarda uma marca de cada linha já lida e, no dia seguinte, avisa a de Diário antigo que mudou, sumiu, apareceu ou voltou a ficar
segurada. Não procura um defeito conhecido: serve para o que ainda não aconteceu.

Não é aviso o que tem motivo na própria base: Diário novo, linha que ficou representada por outra, republicação que corrigiu a original e conferência
da responsável. A mudança em Diário lido de novo é dita à parte.

É só aviso: abre a base sem escrever, não libera nem segura decisão. A marca é um resumo que não mostra nome, matrícula nem processo.
"""
from __future__ import annotations

from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from ..gerencias.gediv.republicacao_pares import _como_impressa
from ..nucleo.banco import agora

VERSAO = "estabilidade-1"
ARQUIVO = "estabilidade.json"
MEMORIA = "estabilidade-memoria.json"
HISTORICO = 500                                                    # quantas mudanças antigas ficam no relatório
LIBERADA, SEGURADA, FORA = "L", "S", "F"
_DO_DETALHE = ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior", "dias", "dias_privada", "dias_federal", "dias_estadual",
               "dias_municipal", "periodo_inicial", "periodo_final", "numero_documento_impresso", "processo_impresso")


def _liberadas(pasta: Path) -> set[str]:
    from . import concordancia
    return concordancia.confirmadas(pasta / "observatorio.sqlite3", aplicar_gabarito=False) or set()


def _marca(*valores) -> str:
    return hashlib.sha256(json.dumps(valores, ensure_ascii=False, default=str).encode()).hexdigest()[:12]


def _retrato(pasta: Path) -> tuple[dict, set[str]]:
    """{Diário: {data, quando foi lido, tipo: {resenha: {linha: marca + situação}}}} e as linhas fora da conta que têm a que ficou no lugar."""
    livres, diarios, representadas = _liberadas(pasta), {}, set()
    with closing(sqlite3.connect(f"file:{(pasta / 'observatorio.sqlite3').as_posix()}?mode=ro", uri=True)) as con:
        for sha, lido in con.execute("SELECT sha256, concluida_em FROM classificacao WHERE gerencia = 'GEDIV'"):
            diarios[sha] = {"data": None, "lido": lido, "DECISAO": {}, "LICENCA": {}}

        def guardar(sha, data, tipo, resenha, linha, marca, situacao):
            d = diarios.setdefault(sha, {"data": None, "lido": None, "DECISAO": {}, "LICENCA": {}})
            d["data"] = data
            d[tipo].setdefault(resenha or "sem número", {})[linha] = marca + situacao
        for i, sha, data, resenha, natureza, vigente, representada, detalhe, *valores in con.execute(
                "SELECT d.id, d.sha256, substr(a.data_publicacao, 1, 10), a.numero, a.natureza, d.vigente, d.representada_por, d.detalhe, d.processo, d.servidor, "
                "d.matricula, d.lotacao, d.cargo, d.resultado FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV'"):
            det = _como_impressa(json.loads(detalhe or "{}") or {})
            na_conta = vigente and natureza == "ORIGINAL"
            if representada:
                representadas.add(i)
            guardar(sha, data, "DECISAO", resenha, i, _marca(*valores, *(det.get(c) for c in _DO_DETALHE)),
                    (LIBERADA if i in livres else SEGURADA) if na_conta else FORA)
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'outra_licenca'").fetchone():
            for i, sha, data, resenha, *valores in con.execute(
                    "SELECT id, sha256, substr(data_publicacao, 1, 10), resenha, subtipo, situacao, regime, dias, inicio, termino, matricula FROM outra_licenca"):
                guardar(sha, data, "LICENCA", resenha, i, _marca(*valores), LIBERADA)
    return diarios, representadas


def _linhas(diarios: dict) -> dict[str, tuple]:
    return {i: (sha, d["data"], tipo, resenha, v[:-1], v[-1]) for sha, d in diarios.items() for tipo in ("DECISAO", "LICENCA")
            for resenha, linhas in d[tipo].items() for i, v in linhas.items()}


def _com_motivo(pasta: Path, desde: str) -> tuple[set[str], set[str]]:
    """O que a responsável mudou na linha desde a última vez, e as linhas a que ela respondeu "Não"."""
    from .concordancia import rejeitadas_na_conferencia
    with closing(sqlite3.connect(f"file:{(pasta / 'observatorio.sqlite3').as_posix()}?mode=ro", uri=True)) as con:
        dela = {r[0] for r in con.execute("SELECT alvo_id FROM auditoria WHERE alvo_tipo = 'decisao' AND momento >= ?", (desde,))}
    return dela, rejeitadas_na_conferencia(pasta)


def _comparar(antes: dict, hoje: dict, representadas: set[str], dela: set[str], negadas: set[str]) -> list[dict]:
    velhas, novas, casos = _linhas(antes), _linhas(hoje), Counter()
    for i in velhas.keys() | novas.keys():
        velha, nova = velhas.get(i), novas.get(i)
        sha, data, tipo, resenha = (nova or velha)[:4]
        if sha not in antes or i in dela:
            continue
        if velha is None:
            o_que = "APARECEU" if nova[5] != FORA else None
        elif velha[5] == FORA:
            o_que = None
        elif nova is None or nova[5] == FORA:
            o_que = None if i in representadas else "SUMIU"
        elif velha[5] == LIBERADA and nova[5] == SEGURADA and i not in negadas:
            o_que = "VOLTOU_A_FICAR_SEGURADA"
        else:
            o_que = "MUDOU" if velha[4] != nova[4] else None
        if o_que:
            casos[(data, resenha, tipo, o_que, (hoje.get(sha) or {}).get("lido") != antes[sha]["lido"])] += 1
    return [dict(zip(("data", "resenha", "tipo", "o_que", "lido_de_novo"), caso), quantidade=n)
            for caso, n in sorted(casos.items(), key=lambda x: tuple(map(str, x[0])))]


def _gravar(caminho: Path, conteudo: dict) -> None:
    temp = caminho.with_suffix(".tmp")
    temp.write_text(json.dumps(conteudo, ensure_ascii=False, indent=1 if caminho.name == ARQUIVO else None), encoding="utf-8")
    temp.replace(caminho)                                          # troca de uma vez: queda no meio não deixa arquivo cortado


def _abrir(caminho: Path, avisos: list[str]) -> dict:
    try:
        lido = json.loads(caminho.read_text(encoding="utf-8"))
        return lido if isinstance(lido, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError:
        avisos.append(f"{caminho.name} não abria: a comparação com o dia anterior recomeçou hoje")
        return {}


def conferir(dados) -> dict:
    pasta, avisos, quando = Path(dados), [], agora()
    memoria, anterior = _abrir(pasta / MEMORIA, avisos), _abrir(pasta / ARQUIVO, avisos)
    hoje, representadas = _retrato(pasta)
    mudancas = []
    if memoria.get("versao") == VERSAO:
        mudancas = _comparar(memoria["diarios"], hoje, representadas, *_com_motivo(pasta, memoria["quando"]))
    r = {"versao": VERSAO, "quando": quando, "primeira_vez": memoria.get("versao") != VERSAO, "diarios": len(hoje), "linhas": len(_linhas(hoje)),
         "mudancas": mudancas, "avisos": avisos, "historico": [*(anterior.get("historico") or []), *({"visto_em": quando[:10], **m} for m in mudancas)][-HISTORICO:]}
    _gravar(pasta / ARQUIVO, r)
    _gravar(pasta / MEMORIA, {"versao": VERSAO, "quando": quando, "diarios": hoje})
    return r


def motivos(r: dict) -> list[str]:
    soltas, relidas = (sum(m["quantidade"] for m in r["mudancas"] if m["lido_de_novo"] is x) for x in (False, True))
    return [f"{n} linha(s) {texto} ({ARQUIVO})" for n, texto in (
        (soltas, "de Diário já lido mudaram, sumiram, apareceram ou voltaram a ficar seguradas sem motivo conhecido"),
        (relidas, "mudaram em Diário lido de novo")) if n] + r["avisos"]
