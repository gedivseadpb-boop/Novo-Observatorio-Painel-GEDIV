"""Esconde metade de toda matrícula completa que sobrou em QUALQUER texto do banco de teste público (staging).

    python scripts/mascarar_matriculas_staging.py dados-staging/observatorio-staging.sqlite3            (corrige)
    python scripts/mascarar_matriculas_staging.py dados-staging/observatorio-staging.sqlite3 --conferir (só confere)

Regra da dona do projeto: dado do Diário Oficial pode ir ao repositório público com metade da matrícula escondida.
A coluna ``matricula`` já vinha mascarada, mas matrículas completas tinham ficado dentro de trechos, do cargo e do
texto dos atos. Aqui toda sequência de 7 a 9 dígitos (com ou sem ponto e traço) em coluna de texto vira os 3 primeiros
dígitos e o resto em ``*`` (ex.: 1681234 -> 168****), no mesmo estilo da coluna. Ficam de fora só: números de
processo (precedidos de "processo" ou com barra), códigos hexadecimais (hashes) e colunas técnicas (datas, ids,
hashes, endereços). No fim roda VACUUM, para o valor antigo não sobrar em página livre do arquivo.
Sai com código 1 em --conferir se achar alguma matrícula completa.
"""
from __future__ import annotations

import re
import sqlite3
import sys
from contextlib import closing

COLUNA_TECNICA = re.compile(r"(^|_)(sha256|id|chave_logica|url|url_pedida|url_final|caminho|revisao|revisao_leitura|"
                            r"versao\w*|momento|referencia|representada_por|processos?\w*)$|_em$|^data_|_sha256$")
MATRICULA = re.compile(r"(?<![0-9A-Fa-f./*\-])(\d{1,3}\.\d{3}-[\dXx]|\d{6,8}-[\dXx]|\d{7,9})(?![0-9A-Fa-f/*]|[.\-]\d)")
PROCESSO_ANTES = re.compile(r"process\w*\W{0,6}(n[º°o.]*\s*)?$", re.IGNORECASE)


def _ocultar(numero: str) -> str:
    vistos, saida = 0, []
    for ch in numero:
        if ch.isdigit() or ch in "Xx":
            vistos += 1
            saida.append(ch if vistos <= 3 else "*")
        else:
            saida.append(ch)
    return "".join(saida)


def _completas(texto: str):
    for m in MATRICULA.finditer(texto):
        if PROCESSO_ANTES.search(texto[max(0, m.start() - 30):m.start()]):
            continue
        yield m


def mascarar_texto(texto: str) -> str:
    partes, fim = [], 0
    for m in _completas(texto):
        partes += [texto[fim:m.start()], _ocultar(m.group())]
        fim = m.end()
    return "".join(partes) + texto[fim:] if partes else texto


def colunas_de_texto(con):
    for (tabela,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        for linha in con.execute(f'PRAGMA table_info("{tabela}")'):
            if not COLUNA_TECNICA.search(linha[1]):
                yield tabela, linha[1]


def contar(con) -> dict:
    achadas = {}
    for tabela, coluna in colunas_de_texto(con):
        n = sum(sum(1 for _ in _completas(v)) for (v,) in
                con.execute(f'SELECT "{coluna}" FROM "{tabela}" WHERE typeof("{coluna}") = \'text\''))
        if n:
            achadas[f"{tabela}.{coluna}"] = n
    return achadas


def mascarar(caminho: str) -> dict:
    with closing(sqlite3.connect(caminho)) as con:
        antes = contar(con)
        for tabela, coluna in colunas_de_texto(con):
            mudar = [(mascarar_texto(v), rid) for rid, v in
                     con.execute(f'SELECT rowid, "{coluna}" FROM "{tabela}" WHERE typeof("{coluna}") = \'text\'')
                     if mascarar_texto(v) != v]
            con.executemany(f'UPDATE "{tabela}" SET "{coluna}" = ? WHERE rowid = ?', mudar)
        con.commit()
        con.execute("VACUUM")
        return {"antes": antes, "depois": contar(con)}


if __name__ == "__main__":
    banco = sys.argv[1]
    if "--conferir" in sys.argv:
        with closing(sqlite3.connect(f"file:{banco}?mode=ro", uri=True)) as c:
            achadas = contar(c)
        print("Matrículas completas:", sum(achadas.values()), achadas)
        sys.exit(1 if achadas else 0)
    r = mascarar(banco)
    print("Antes:", sum(r["antes"].values()), r["antes"])
    print("Depois:", sum(r["depois"].values()), r["depois"])
    sys.exit(1 if r["depois"] else 0)
