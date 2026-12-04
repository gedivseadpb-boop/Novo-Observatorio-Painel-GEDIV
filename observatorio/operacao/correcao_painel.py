"""Correção da responsável feita na planilha "PAINEL - dados publicados GEDIV" volta para o painel (03/12/2026).

Pedido dela: "eu vou dizer sim mesmo sem conferir. Eu quero conferir depois e poder mudar o dado."

Como funciona:
1. Toda vez que o robô grava a planilha, guarda na base um RETRATO da aba Publicada (o que ele escreveu) e põe a
   versão desse retrato na aba Leia-me.
2. Na leitura seguinte, antes de mexer em qualquer coisa, baixa a planilha e compara a aba Publicada com o retrato da
   MESMA versão. O que estiver diferente foi ela quem mudou (o robô não escreve na planilha entre duas leituras).
3. Cada mudança vira uma correção guardada (tabela correcao_painel). Ela vale para sempre: é reaplicada em toda leitura,
   depois da releitura e da restauração do que ela conferiu, e a linha corrigida conta como conferida por ela.

Colunas que ela pode mudar: Nome, Matrícula, Grupo, Tipo, Resultado, Classe ou nível anterior, Classe ou nível novo.
Grupo e Tipo valem para o ato inteiro (no Diário o grupo e o tipo são do ato). Data, Resenha, Órgão, Página, Link e
Código vêm do Diário e não mudam por aqui. Valor fora das listas oficiais não é aplicado e aparece na aba
"Correções" da planilha com o motivo.

Nada aqui vai para o registro público: só contagens.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..gerencias.gediv import catalogo as C

CAMPOS = ("Nome", "Matrícula", "Grupo", "Tipo", "Resultado", "Classe ou nível anterior", "Classe ou nível novo")
MARCA_VERSAO = "Versão desta planilha (não apagar)"
_ROMANOS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS correcao_painel (
    decisao_id TEXT NOT NULL, campo TEXT NOT NULL, valor TEXT NOT NULL, momento TEXT NOT NULL,
    PRIMARY KEY (decisao_id, campo));
CREATE TABLE IF NOT EXISTS painel_retrato (versao TEXT NOT NULL, decisao_id TEXT NOT NULL, linha TEXT NOT NULL,
    PRIMARY KEY (versao, decisao_id));
"""


def _preparar(con) -> None:
    con.executescript(_ESQUEMA)


def _espacos(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _sem_acento(v: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", v) if unicodedata.category(c) != "Mn")


def _chave(v) -> str:
    return _sem_acento(_espacos(v)).upper()


def _digitos(v) -> str:
    return re.sub(r"[^0-9X]", "", _chave(v))


def _igual(campo: str, a, b) -> bool:
    if campo == "Matrícula":
        return _digitos(a) == _digitos(b)
    return _chave(a) == _chave(b)


# ---------------------------------------------------------------- retrato (o que o robô escreveu na planilha)
def nova_versao() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def guardar_retrato(banco: str | Path, versao: str, publicadas: list[list], colunas: list[str]) -> int:
    """Guarda as linhas da aba Publicada que foram para o Drive. Só o último retrato fica."""
    idx = {c: i for i, c in enumerate(colunas)}
    with closing(sqlite3.connect(banco)) as con:
        _preparar(con)
        con.execute("DELETE FROM painel_retrato")
        for l in publicadas:
            did = str(l[idx["Código da decisão"]])
            con.execute("INSERT OR REPLACE INTO painel_retrato VALUES (?, ?, ?)",
                        (versao, did, json.dumps({c: str(l[idx[c]] if l[idx[c]] is not None else "") for c in CAMPOS},
                                                 ensure_ascii=False)))
        con.commit()
    return len(publicadas)


def _retrato(con) -> tuple[str | None, dict[str, dict]]:
    linhas = con.execute("SELECT versao, decisao_id, linha FROM painel_retrato").fetchall()
    if not linhas:
        return None, {}
    return linhas[0][0], {d: json.loads(t) for _, d, t in linhas}


# ---------------------------------------------------------------- leitura da planilha que ela editou
def ler_planilha(caminho: Path) -> tuple[str | None, list[dict]]:
    """(versão escrita na aba Leia-me, linhas da aba Publicada como dicionários)."""
    from .revisao_planilha import ler_xlsx
    versao = None
    for l in ler_xlsx(caminho, "Leia-me"):
        if l and _espacos(l[0]) == MARCA_VERSAO and len(l) > 1:
            versao = _espacos(l[1])
    tabela = ler_xlsx(caminho, "Publicada")
    if not tabela:
        return versao, []
    cab = [_espacos(h) for h in tabela[0]]
    return versao, [dict(zip(cab, l + [""] * (len(cab) - len(l)))) for l in tabela[1:] if any(_espacos(x) for x in l)]


def _validar(campo: str, valor: str) -> tuple[str | None, str]:
    """(valor como fica guardado, motivo se recusado)."""
    v = _espacos(valor)
    k = _chave(v)
    if campo == "Nome":
        return (v, "") if len(v) >= 3 else (None, "nome vazio ou curto demais")
    if campo == "Matrícula":
        return (v, "") if 5 <= len(_digitos(v)) <= 12 else (None, "matrícula precisa ter de 5 a 12 dígitos")
    if campo == "Grupo":
        cod = k.split("·")[0].strip().split(" ")[0] if k else ""
        if cod in C.GRUPO_POR_CODIGO:
            return cod, ""
        for g, info in C.GRUPO_POR_CODIGO.items():
            if _chave(info.nome) == k:
                return g, ""
        return None, "grupo fora da lista oficial (aba Listas oficiais)"
    if campo == "Tipo":
        if k in ("PROGRESSAO VERTICAL", "VERTICAL"):
            return "V", ""
        if k in ("PROGRESSAO HORIZONTAL", "HORIZONTAL"):
            return "H", ""
        for s in C.SUBCATEGORIAS:
            if _chave(s.nome) == k or _chave(s.codigo) == k:
                return "T:" + s.codigo, ""
        return None, "tipo fora da lista oficial (aba Listas oficiais)"
    if campo == "Resultado":
        if k in ("DEFERIDO", "INDEFERIDO"):
            return k, ""
        return None, "resultado precisa ser Deferido ou Indeferido"
    # classe ou nível
    m = re.fullmatch(r"(?:CLASSE\s*)?([A-F])", k)
    if m:
        return "C:" + m.group(1), ""
    m = re.fullmatch(r"(?:NIVEL\s*)?(X|IX|IV|V?I{0,3}|10|[1-9])", k)
    if m and m.group(1):
        n = m.group(1)
        return "N:" + (_ROMANOS[int(n) - 1] if n.isdigit() else n), ""
    return None, "classe precisa ser de A a F, ou nível de I a X"


def registrar(banco: str | Path, caminho_planilha: Path) -> dict:
    """Compara a planilha baixada do Drive com o retrato da mesma versão e guarda o que ela mudou."""
    r = {"situacao": "", "linhas_lidas": 0, "corrigidas": 0, "campos": 0, "recusadas": 0}
    versao_planilha, linhas = ler_planilha(Path(caminho_planilha))
    r["linhas_lidas"] = len(linhas)
    agora = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(banco)) as con:
        _preparar(con)
        versao, retrato = _retrato(con)
        if not versao or versao_planilha != versao:
            r["situacao"] = "SEM_RETRATO_DA_MESMA_VERSAO"
            return r
        recusas = []
        for l in linhas:
            did = _espacos(l.get("Código da decisão"))
            antes = retrato.get(did)
            if not antes:
                continue
            mudou = False
            for campo in CAMPOS:
                novo = l.get(campo, "")
                if _igual(campo, novo, antes.get(campo, "")):
                    continue
                valor, motivo = _validar(campo, novo)
                if valor is None:
                    recusas.append([did, campo, _espacos(novo), motivo])
                    continue
                con.execute("INSERT OR REPLACE INTO correcao_painel VALUES (?, ?, ?, ?)", (did, campo, valor, agora))
                con.execute("INSERT INTO auditoria (momento, autor, acao, alvo_tipo, alvo_id, anterior, posterior, "
                            "justificativa) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (agora, "planilha-do-painel", "CORRECAO_PAINEL", "decisao", did, antes.get(campo, ""),
                             valor, f"{campo}: mudado por ela na aba Publicada"))
                r["campos"] += 1
                mudou = True
            r["corrigidas"] += mudou
        con.execute("CREATE TABLE IF NOT EXISTS correcao_painel_recusada (decisao_id TEXT, campo TEXT, valor TEXT, "
                    "motivo TEXT, momento TEXT)")
        for did, campo, valor, motivo in recusas:
            con.execute("INSERT INTO correcao_painel_recusada VALUES (?, ?, ?, ?, ?)", (did, campo, valor, motivo, agora))
        r["recusadas"] = len(recusas)
        con.commit()
    r["situacao"] = "LIDA"
    return r


# ---------------------------------------------------------------- aplicação (toda leitura)
def correcoes(banco: str | Path) -> dict[str, dict[str, str]]:
    if not Path(banco).is_file():
        return {}
    with closing(sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'correcao_painel'").fetchone():
            return {}
        saida: dict[str, dict[str, str]] = {}
        for did, campo, valor in con.execute("SELECT decisao_id, campo, valor FROM correcao_painel ORDER BY momento"):
            saida.setdefault(did, {})[campo] = valor
        return saida


def corrigidas(banco: str | Path) -> set[str]:
    """Decisões que ela mudou na planilha do painel: contam como conferidas por ela."""
    return set(correcoes(banco))


def recusadas(banco: str | Path) -> list[list[str]]:
    if not Path(banco).is_file():
        return []
    with closing(sqlite3.connect(f"file:{Path(banco).as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'correcao_painel_recusada'").fetchone():
            return []
        return [list(x) for x in con.execute(
            "SELECT momento, decisao_id, campo, valor, motivo FROM correcao_painel_recusada ORDER BY momento DESC")]


def aplicar(banco: str | Path) -> dict:
    """Põe na base o valor que ela escreveu. Roda em toda leitura, depois da releitura (que pode ler pior)."""
    todas = correcoes(banco)
    r = {"decisoes_com_correcao": len(todas), "campos_aplicados": 0, "sem_decisao_na_base": 0}
    if not todas:
        return r
    agora = datetime.now().isoformat(timespec="seconds")
    with closing(sqlite3.connect(banco)) as con:
        con.row_factory = sqlite3.Row
        for did, campos in todas.items():
            d = con.execute("SELECT d.id, d.ato_id, d.servidor, d.matricula, d.resultado, d.detalhe, a.eixo, "
                            "a.modalidade, a.grupo, a.subcategoria FROM decisao d JOIN ato a ON a.id = d.ato_id "
                            "WHERE d.id = ?", (did,)).fetchone()
            if d is None:
                r["sem_decisao_na_base"] += 1
                continue
            trocas: list[tuple[str, str, str, str]] = []      # (tabela, coluna, valor, id)
            if "Nome" in campos and campos["Nome"] != (d["servidor"] or ""):
                trocas.append(("decisao", "servidor", campos["Nome"], did))
            if "Matrícula" in campos and _digitos(campos["Matrícula"]) != _digitos(d["matricula"]):
                trocas.append(("decisao", "matricula", campos["Matrícula"], did))
            if "Resultado" in campos and campos["Resultado"] != (d["resultado"] or ""):
                trocas.append(("decisao", "resultado", campos["Resultado"], did))
            if "Grupo" in campos and campos["Grupo"] != (d["grupo"] or ""):
                trocas.append(("ato", "grupo", campos["Grupo"], d["ato_id"]))
            eixo, modalidade = d["eixo"], d["modalidade"]
            if "Tipo" in campos:
                t = campos["Tipo"]
                if t in ("V", "H"):
                    novo_mod = C.VERTICAL if t == "V" else C.HORIZONTAL
                    for col, val in (("eixo", C.PROGRESSAO), ("modalidade", novo_mod)):
                        if d[col] != val:
                            trocas.append(("ato", col, val, d["ato_id"]))
                    eixo, modalidade = C.PROGRESSAO, novo_mod
                else:
                    sub = t.split(":", 1)[1]
                    for col, val in (("eixo", C.TEMPO), ("subcategoria", sub)):
                        if d[col] != val:
                            trocas.append(("ato", col, val, d["ato_id"]))
                    eixo = C.TEMPO
            try:
                det = json.loads(d["detalhe"] or "{}")
            except ValueError:
                det = {}
            det = det if isinstance(det, dict) else {}
            det_antes = json.dumps(det, ensure_ascii=False, sort_keys=True)
            for campo, posicao in (("Classe ou nível anterior", 0), ("Classe ou nível novo", 1)):
                if campo not in campos:
                    continue
                tipo, valor = campos[campo].split(":", 1)
                if tipo == "C":
                    det[("classe_anterior", "classe_posterior")[posicao]] = valor
                else:
                    det[("nivel_anterior", "nivel_atual")[posicao]] = valor
            det_depois = json.dumps(det, ensure_ascii=False, sort_keys=True)
            if det_depois != det_antes:
                trocas.append(("decisao", "detalhe", json.dumps(det, ensure_ascii=False), did))
            for tabela, coluna, valor, alvo in trocas:
                anterior = con.execute(f"SELECT {coluna} FROM {tabela} WHERE id = ?", (alvo,)).fetchone()[0]
                con.execute(f"UPDATE {tabela} SET {coluna} = ? WHERE id = ?", (valor, alvo))
                con.execute("INSERT INTO auditoria (momento, autor, acao, alvo_tipo, alvo_id, anterior, posterior, "
                            "justificativa) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (agora, "planilha-do-painel", "APLICAR_CORRECAO_PAINEL", tabela, alvo, anterior, valor,
                             f"{coluna}: valor que ela escreveu na planilha do painel"))
                r["campos_aplicados"] += 1
        con.commit()
    return r


# ---------------------------------------------------------------- o gabarito passa a ter o valor novo dela
_GAB = {"Nome": "Servidor_Gabarito", "Matrícula": "Matricula_Gabarito"}
_CORR = {"Nome": "Servidor", "Matrícula": "Matricula"}


def ajustar_gabarito(banco: str | Path, linhas: list[dict]) -> list[dict]:
    """A correção dela na planilha do painel é mais nova que a conferência: o gabarito passa a esperar o valor novo,
    senão a linha corrigida cairia fora do painel como "a base mudou depois que você conferiu"."""
    todas = correcoes(banco)
    if not todas:
        return linhas
    for l in linhas:
        campos = todas.get(l.get("ID_Decisao", ""))
        if not campos:
            continue
        novos = {k: v for k, v in campos.items() if k in _GAB}
        ant, nov = campos.get("Classe ou nível anterior"), campos.get("Classe ou nível novo")
        if ant or nov:
            atual = [p.strip() for p in re.split(r"→|->", l.get("Nivel_Classe_Gabarito", "") or "")] + ["", ""]
            de = ant.split(":", 1)[1] if ant else atual[0]
            para = nov.split(":", 1)[1] if nov else atual[1]
            nivel = " → ".join(x for x in (de, para) if x)
        else:
            nivel = None
        if l.get("Resposta") == "NAO":
            from .precisao import corrigidos
            corr = corrigidos(l.get("Correcao", ""))
            for k, v in novos.items():
                corr[_CORR[k]] = v
            if nivel:
                corr["Nivel/Classe"] = nivel
            l["Correcao"] = "; ".join(f"{k}={v}" for k, v in corr.items())
        else:
            for k, v in novos.items():
                l[_GAB[k]] = v
            if nivel:
                l["Nivel_Classe_Gabarito"] = nivel
    return linhas
