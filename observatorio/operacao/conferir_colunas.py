"""Confere as decisões da GEDIV pela coluna (PLA-48): a mesma linha lida pelo ID do título e pela grade (`leitura/colunas_id`).

- campo vazio ou cortado é completado só com o texto do próprio PDF; o valor de antes fica em ``detalhe["colunas_id"]``;
- o que a figura mostra diferente, e todo valor diferente, vira aviso no relatório ``colunas-id.json``: nada é trocado sozinho;
- valor completado fica também em ``colunas-id-memoria.json``: reclassificar recria a decisão, e o PDF já pode ter sido descartado;
- linha impressa sem decisão e decisão sem linha também saem no relatório;
- C31: aviso de dúvida que a releitura já resolveu sai de ``pendencias`` e vai, com a prova, para ``detalhe["avisos_resolvidos"]``.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from ..leitura import colunas_id
from ..leitura.lupa import CARGOS

VERSAO = "colunas-id-1"
MEMORIA = "colunas-id-memoria.json"
PROVAS = "avisos provados"      # na memória, ao lado dos campos completados
CAMPOS = {"nome": "servidor", "matricula": "matricula", "processo": "processo", "documento": "processo", "cargo": "cargo", "orgao_lotacao": "lotacao"}
DO_DETALHE = {"nivel_anterior": "nivel_anterior", "nivel_novo": "nivel_atual", "classe_anterior": "classe_anterior", "classe_nova": "classe_posterior",
              "parecer": "parecer", "dias": "dias", "total_dias": "dias", "periodo_inicial": "periodo_inicial", "periodo_final": "periodo_final",
              "tempo_inicio": "periodo_inicial", "tempo_final": "periodo_final", "origem_tempo": "origem_tempo", "dias_privada": "dias_privada",
              "dias_federal": "dias_federal", "dias_estadual": "dias_estadual", "dias_municipal": "dias_municipal"}
COMPLETA = {"servidor", "cargo", "lotacao"}          # texto que quebra em duas linhas na célula
_NIVEIS = (("nivel_anterior", "nivel_atual"), ("classe_anterior", "classe_posterior"))
# O aviso que a coluna pode resolver, os campos que precisam ser iguais nela (um dos conjuntos) e de onde a coluna pode ter sido lida.
RESOLVE = ((re.compile("leitura sem sentido depois do cargo"), _NIVEIS, ("TEXTO", "IMAGEM")),
           (re.compile("cargo reconhecido com a primeira letra faltando"), (("servidor", "cargo"),), ("TEXTO",)))
_MESMO_DESENHO = str.maketrans("0158", "OISB")
_ROMANOS = {r: str(i) for i, r in enumerate("I II III IV V VI VII VIII IX X".split(), 1)}


def _chave(valor, campo: str = "") -> str:
    """O valor sem espaço, acento e sinal, para comparar. As letras que o Diário ou a figura trocam por outra de mesmo desenho contam como iguais."""
    t = colunas_id.limpo("" if valor is None else str(valor))
    if campo in ("servidor", "cargo"):
        t = re.sub(r"\S*[A-Z]{2}\S*", lambda m: m.group().translate(_MESMO_DESENHO), t)          # "AMAZONA5"
        t = re.sub(r"\bL(?=[BCDFGJKMNPQRSTVXZ])", "I", t)                                        # "lnvestigador" (DOE de 09/07/2026, p. 4)
    if campo == "cargo":
        t = re.sub(r"(?<= )[|I]{1,3}$", lambda m: "I" * len(m.group()), t)                      # "BASICA |"
    if campo == "parecer":
        t = re.sub(r"^N[RO]?\W+", "", t)
    t = re.sub(r"[^A-Z0-9]", "", t)
    if campo.startswith("nivel"):
        if re.fullmatch(r"[Il|1 ]{1,3}", str(valor or "")):          # o I sai como "l" ou "|" na figura
            return str(len(str(valor).replace(" ", ""))) if valor != "1" else "1"
        t = re.sub(r"^NIVEL", "", t)
        return _ROMANOS.get(t, t)
    return t


def comparar(decisoes: list[dict], linhas: list[dict]) -> dict:
    """decisoes: id, pagina, os campos da decisão e detalhe (dict). A linha certa é a que repete o processo ou a matrícula, junto do nome."""
    r = {"achadas": 0, "completar": [], "divergencias": [], "decisoes_sem_linha": [], "linhas_sem_decisao": [], "provados": []}

    def pontos(d, l):
        v, processo = l["valores"], d["processo"] or d["detalhe"].get("numero_documento_impresso")
        return sum(any(_chave(v.get(k)) and _chave(v.get(k)) == _chave(valor) for k in ks) for ks, valor in
                   ((("processo", "documento"), processo), (("matricula",), d["matricula"]), (("nome",), d["servidor"])))
    # As ligações mais certas primeiro: a mesma pessoa pode estar em duas resenhas da página (276/2026, DOE de 10/06/2026).
    notas = sorted((-pontos(d, l), abs(l["pagina"] - d["pagina"]), i, n) for n, d in enumerate(decisoes) for i, l in enumerate(linhas)
                   if 0 <= l["pagina"] - d["pagina"] <= 1)
    linha_da, usadas = {}, set()
    for minimo in (3, 2, 1):
        for nota, _, i, n in notas:
            if -nota == minimo and n not in linha_da and i not in usadas:
                if minimo == 1 and sum(x[0] == nota and x[3] == n and x[2] not in usadas for x in notas) > 1:
                    continue
                linha_da[n] = i
                usadas.add(i)
    for n, d in enumerate(decisoes):
        if n not in linha_da:
            r["decisoes_sem_linha"].append(d["id"])
            continue
        linha = linhas[linha_da[n]]
        r["achadas"] += 1
        iguais: dict[str, tuple] = {}
        for campo, valor in linha["valores"].items():
            destino = CAMPOS.get(campo) or DO_DETALHE.get(campo)
            if not destino or not valor:
                continue
            atual = d[destino] if campo in CAMPOS else d["detalhe"].get(destino)
            if destino == "processo" and not atual:
                atual = d["detalhe"].get("numero_documento_impresso") or (d["detalhe"].get("processo_impresso") or {}).get("texto")
            a, b = _chave(atual, destino), _chave(valor, destino)
            if a != b and destino == "cargo" and linha["origem"] == "IMAGEM" and colunas_id.limpo(atual or "") in CARGOS and a.replace("L", "I") == b.replace("L", "I"):
                continue                                             # "Pollcia": o í lido como l na figura (DOE de 11/06/2026)
            if a and a == b:
                iguais[destino] = (atual, linha["ids"][campo], valor)
            if destino == "cargo" and a and a == b and " " not in atual.strip() and colunas_id.limpo(valor) in CARGOS:
                r["completar"].append({"id": d["id"], "pagina": linha["pagina"], "coluna": linha["ids"][campo], "campo": destino, "antes": atual,
                                       "valor": colunas_id.limpo(valor), "origem": linha["origem"]})      # "TECNICOADMINISTRATIVO"
                continue
            if a == b or campo not in CAMPOS and not a and destino not in d["detalhe"]:
                continue
            item = {"id": d["id"], "pagina": linha["pagina"], "coluna": linha["ids"][campo], "campo": destino, "antes": atual, "valor": valor, "origem": linha["origem"]}
            if destino in COMPLETA and linha["origem"] == "TEXTO" and a.startswith(b):
                continue                                             # o traço passou no meio da célula; o robô já tem o valor inteiro
            if destino == "processo" and a and (a.startswith(b) and not re.search(r"\d", b) or b.startswith(a) and b[len(a):].isalpha()):
                continue                                             # idem: "SAD-PSE-" numa célula, ou o começo da lotação junto do número
            cortado = destino in COMPLETA and (not a or b.startswith(a) and len(b) > len(a))
            r["completar" if cortado and linha["origem"] == "TEXTO" else "divergencias"].append(item)
            if r["completar"] and r["completar"][-1] is item:
                iguais[destino] = (valor, linha["ids"][campo], valor)      # passa a ser o texto do próprio PDF
        if pontos(d, linha) >= 2:                                    # só pelo nome não prova que é a mesma linha
            r["provados"] += _provados(d, iguais, linha["origem"])
    r["linhas_sem_decisao"] = [i for i in range(len(linhas)) if i not in usadas]
    return r


def _provados(d: dict, iguais: dict, origem: str) -> list[dict]:
    """Os avisos da decisão que a coluna, lida em separado, resolve: todos os campos do aviso estão nela, iguais aos da decisão."""
    saida = []
    for aviso in d["detalhe"].get("pendencias") or []:
        campos = next((c for padrao, conjuntos, origens in RESOLVE if padrao.search(aviso) and origem in origens
                       for c in conjuntos if all(x in iguais for x in c)), None)
        if campos:
            saida.append({"id": d["id"], "aviso": aviso, "campos": {c: iguais[c][0] for c in campos},
                          "prova": {iguais[c][1]: iguais[c][2] for c in campos}, "origem": origem})
    return saida


def gravar(con, r: dict) -> int:
    """Completa os campos da comparação e guarda o valor de antes. Repetir não muda nada."""
    n = 0
    for c in r["completar"]:
        achado = con.execute(f"SELECT {c['campo']}, detalhe FROM decisao WHERE id = ?", (c["id"],)).fetchone()
        if achado is None or achado[0] != c["antes"]:
            continue
        detalhe = json.loads(achado[1] or "{}") or {}
        marca = detalhe.setdefault("colunas_id", {"versao": VERSAO, "completado": {}})
        marca["completado"][c["campo"]] = c["antes"]
        con.execute(f"UPDATE decisao SET {c['campo']} = ?, detalhe = ? WHERE id = ?", (c["valor"], json.dumps(detalhe, ensure_ascii=False), c["id"]))
        n += 1
    return n


def _resolver_aviso(con, p: dict) -> bool:
    """Tira da decisão o aviso provado, só se os campos ainda forem os da prova. O aviso não some: fica guardado com a prova."""
    achado = con.execute("SELECT servidor, cargo, detalhe FROM decisao WHERE id = ?", (p["id"],)).fetchone()
    if not achado:
        return False
    detalhe = json.loads(achado[2] or "{}") or {}
    atuais, feito = {**detalhe, "servidor": achado[0], "cargo": achado[1]}, {k: p[k] for k in ("aviso", "prova", "origem")}
    if any(_chave(atuais.get(c), c) != _chave(v, c) for c, v in p["campos"].items()):
        return False
    if p["aviso"] in (detalhe.get("pendencias") or []):
        detalhe["pendencias"].remove(p["aviso"])
        if not detalhe["pendencias"]:
            del detalhe["pendencias"]
        detalhe["avisos_resolvidos"] = [x for x in detalhe.get("avisos_resolvidos") or [] if x["aviso"] != p["aviso"]] + [feito]
        con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(detalhe, ensure_ascii=False), p["id"]))
    return any(x["aviso"] == p["aviso"] for x in detalhe.get("avisos_resolvidos") or [])


def rever_avisos(dados) -> dict:
    """Depois da leitura múltipla, que ainda usa os avisos para escolher o que reler: tira do relatório a diferença que ela já resolveu e
    da decisão o aviso que a coluna provou. Só fica aviso do que ainda não bate."""
    arquivo = Path(dados) / "colunas-id.json"
    if not arquivo.is_file():
        return {"divergencias": [], "avisos": ["a conferência por coluna não rodou"], "resolvidas_na_releitura": 0, "avisos_resolvidos": 0}
    r = json.loads(arquivo.read_text(encoding="utf-8"))
    ficam = []
    with closing(sqlite3.connect(Path(dados) / "observatorio.sqlite3")) as con:
        for aviso in r["divergencias"]:
            campo = aviso["campo"]
            achado = con.execute("SELECT processo, servidor, matricula, lotacao, cargo, detalhe FROM decisao WHERE id = ?", (aviso["id"],)).fetchone()
            atual = None
            if achado:
                valores, detalhe = dict(zip(("processo", "servidor", "matricula", "lotacao", "cargo"), achado)), json.loads(achado[5] or "{}") or {}
                atual = valores[campo] if campo in valores else detalhe.get(campo)
                if campo == "processo" and not atual:
                    atual = detalhe.get("numero_documento_impresso")
            if not achado or _chave(atual, campo) != _chave(aviso["valor"], campo):
                ficam.append({**aviso, "antes": atual})
        with con:
            r["avisos_resolvidos"] = sum(_resolver_aviso(con, p) for p in r.get("provados", []))
    r["resolvidas_na_releitura"] = r.get("resolvidas_na_releitura", 0) + len(r["divergencias"]) - len(ficam)
    r["divergencias"] = ficam
    arquivo.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return r


def conferir(dados, ler=colunas_id.ler_paginas) -> dict:
    import hashlib
    pasta = Path(dados)
    pdfs = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in (pasta / "acervo").rglob("*.pdf")}
    guardado = pasta / MEMORIA
    total = {"versao": VERSAO, "decisoes": 0, "achadas": 0, "completados": 0, "divergencias": [], "decisoes_sem_linha": [], "linhas_sem_decisao": 0,
             "edicoes_sem_pdf": 0, "avisos": [], "provados": []}
    memoria, estragada = {}, False
    if guardado.is_file():
        try:
            memoria = json.loads(guardado.read_text(encoding="utf-8"))
        except ValueError:
            estragada = True                                         # fica como está, para ser recuperada da cópia de segurança
            total["avisos"].append(f"{MEMORIA} não abre: conferir a cópia de segurança")
    with closing(sqlite3.connect(pasta / "observatorio.sqlite3")) as con:
        edicoes: dict[str, list] = {}
        for ident, sha, pagina, fim, *campos, detalhe in con.execute(
                "SELECT d.id, d.sha256, d.pagina, coalesce(a.pagina_final, a.pagina), d.processo, d.servidor, d.matricula, d.lotacao, d.cargo, d.detalhe "
                "FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1 AND a.gerencia = 'GEDIV' ORDER BY d.sha256, d.pagina, d.id"):
            edicoes.setdefault(sha, []).append({"id": ident, "pagina": pagina, "fim": fim, "detalhe": json.loads(detalhe or "{}") or {},
                                                **dict(zip(("processo", "servidor", "matricula", "lotacao", "cargo"), campos))})
        for sha, decisoes in edicoes.items():
            total["decisoes"] += len(decisoes)
            if sha not in pdfs:
                total["edicoes_sem_pdf"] += 1
                with con:
                    total["completados"] += gravar(con, {"completar": [{"id": d["id"], "campo": c, "antes": v[0], "valor": v[1]} for d in decisoes
                                                                       for c, v in memoria.get(d["id"], {}).items() if c != PROVAS]})
                total["provados"] += [{"id": d["id"], **p} for d in decisoes for p in memoria.get(d["id"], {}).get(PROVAS, [])]
                continue
            try:
                linhas, avisos = ler(pdfs[sha], {n for d in decisoes for n in range(d["pagina"], max(d["pagina"], d["fim"]) + 1)})
            except Exception as erro:  # noqa: BLE001  um Diário com defeito não pode parar a conferência dos outros
                total["avisos"].append(f"{pdfs[sha].name}: não foi conferido por coluna ({type(erro).__name__}: {erro})")
                total["decisoes_sem_linha"] += [d["id"] for d in decisoes]
                continue
            r = comparar(decisoes, linhas)
            with con:
                total["completados"] += gravar(con, r)
            for c in r["completar"]:
                memoria.setdefault(c["id"], {})[c["campo"]] = [c["antes"], c["valor"]]
            for d in decisoes:                                       # vale a prova da leitura mais nova
                guardadas = memoria.get(d["id"], {}).pop(PROVAS, [])
                provas = [p for p in guardadas if p["aviso"] not in (d["detalhe"].get("pendencias") or [])] \
                    + [{k: v for k, v in p.items() if k != "id"} for p in r["provados"] if p["id"] == d["id"]]
                if provas:
                    memoria.setdefault(d["id"], {})[PROVAS] = provas
            total["provados"] += r["provados"]
            total["achadas"] += r["achadas"]
            total["divergencias"] += r["divergencias"]
            total["decisoes_sem_linha"] += r["decisoes_sem_linha"]
            total["linhas_sem_decisao"] += len(r["linhas_sem_decisao"])
            total["avisos"] += avisos
    if memoria and not estragada:
        temp = guardado.with_suffix(".tmp")
        temp.write_text(json.dumps(memoria, ensure_ascii=False), encoding="utf-8")
        temp.replace(guardado)                                       # troca de uma vez: queda no meio não deixa arquivo cortado
    (pasta / "colunas-id.json").write_text(json.dumps(total, ensure_ascii=False, indent=1), encoding="utf-8")
    return total
