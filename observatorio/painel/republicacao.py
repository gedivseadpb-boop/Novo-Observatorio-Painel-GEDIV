"""Uma decisão conta UMA vez, mesmo republicada (D-19, 29/11/2026).

Se um ato foi republicado "por incorreção" ou "para correção", ele foi publicado antes. Por isso:
- a DATA é a da primeira publicação (a do original, ou a do carimbo da republicação quando o original não está no acervo);
- o CONTEÚDO é o da versão corrigida (republicação), exceto se a versão original já foi conferida pela gerência (a
  conferência humana prevalece);
- a decisão só no original continua vigente; a só na republicação é um acréscimo legítimo e conta;
- nada é apagado do banco: a consolidação acontece na projeção (painel, planilhas), nunca duplicando.

`consolidar` recebe as linhas de decisão (dicionários) e devolve a lista final, sem duplicidade. Os nomes dos campos
mudam entre o painel e as planilhas; por isso vêm num mapa.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

ORIGINAL, REPUBLICACAO = "ORIGINAL", "REPUBLICACAO"
CAMPOS_PAINEL = {"numero": "resenha", "data": "data"}
CAMPOS_PLANILHA = {"numero": "numero", "data": "data_publicacao"}
_ORIGINAL_EM = re.compile(r"publicação original em (\d{4}-\d{2}-\d{2})")


def _norm(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _pendencias(linha) -> list[str]:
    bruto = linha.get("pendencias")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto or "[]")
        except ValueError:
            bruto = []
    return [str(x) for x in (bruto or [])]


def data_original(linha) -> str | None:
    for p in _pendencias(linha):
        m = _ORIGINAL_EM.search(p)
        if m:
            return m.group(1)
    return None


def _eh_republicacao_de_correcao(linha) -> bool:
    return any(p.startswith(("republicado por incorreção", "republicado para correção", "republicação")) for p in _pendencias(linha))


def _chave_decisao(linha) -> str:
    proc = _norm(linha.get("processo"))
    mat = _norm(linha.get("matricula"))
    if proc and mat:
        return f"{proc}|M{mat}"
    return proc or (f"M{mat}" if mat else "")


def consolidar(linhas: list[dict], campos: dict | None = None) -> list[dict]:
    campos = campos or CAMPOS_PAINEL
    c_num, c_data = campos["numero"], campos["data"]
    grupos: dict[tuple, list[dict]] = defaultdict(list)
    for l in linhas:
        grupos[(_norm(l.get("tipo")), _norm(l.get(c_num)), _norm(l.get("sufixo")))].append(l)
    saida: list[dict] = []
    for chave, itens in grupos.items():
        reps = [l for l in itens if l.get("natureza") == REPUBLICACAO and _eh_republicacao_de_correcao(l)]
        if not reps or not chave[1]:
            saida.extend(itens)
            continue
        originais = [l for l in itens if l.get("natureza") == ORIGINAL]
        outras = [l for l in itens if l not in reps and l not in originais]
        por_chave = {_chave_decisao(o): o for o in originais if _chave_decisao(o) not in ("", "M")}
        data_orig = min((o.get(c_data) for o in originais if o.get(c_data)), default=None) or next(
            (d for d in (data_original(r) for r in reps) if d), None)
        usados: set[str] = set()
        for r in reps:
            k = _chave_decisao(r)
            o = por_chave.get(k) if k not in ("", "M") else None
            conferida = bool(o) and o.get("validacao") not in (None, "PENDENTE")
            escolhida = dict(o if conferida else r)
            if o is not None:
                usados.add(k)
            escolhida["natureza"] = ORIGINAL                 # conta como a decisão original
            escolhida["republicada"] = True
            escolhida["original_no_acervo"] = o is not None
            escolhida["data_republicacao"] = r.get(c_data) or ""
            detalhes_rep = [
                p for p in _pendencias(r)
                if p.startswith(("republicado por incorreção", "republicado para correção", "republicação"))
            ]
            escolhida["detalhe_correcao"] = "; ".join(detalhes_rep) if detalhes_rep else "Republicado por incorreção"
            if data_orig:
                escolhida[c_data] = data_orig
                escolhida["data_original"] = data_orig
            else:
                escolhida["data_original"] = "N/A"
            saida.append(escolhida)
        for k, o in por_chave.items():                       # só no original: segue vigente
            if k not in usados:
                saida.append({**o, "republicada": False})
        saida.extend(o for o in originais if _chave_decisao(o) in ("", "M"))
        saida.extend(outras)
    return saida
