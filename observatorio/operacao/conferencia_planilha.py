"""Conferência automática do robô contra a planilha de controle da equipe GEDIV (02/12/2026).

A planilha "2026_GEDIV_Progressões_2026" (aba Base_BI) é preenchida pelos analistas: Nº Processo, Matrícula,
Progressão, Situação, Nº da Resenha e Data de Publicação. Ela vira o gabarito: para cada processo que a equipe marcou
como publicado, o robô precisa ter achado a mesma decisão no DOE com o mesmo processo, a mesma matrícula, a mesma
resenha, a mesma data, a mesma modalidade (vertical/horizontal) e o mesmo resultado.

Roda no computador da responsável, com a planilha baixada do Drive em .xlsx. O relatório impresso só tem contagens,
porcentagens e padrões de troca de algarismo (por exemplo "5→6"), nunca o processo, a matrícula ou o nome. A lista
completa das divergências fica num arquivo PRIVADO em <dados>/treino/, que não sai do computador.

    python -m observatorio.operacao conferir-planilha --dados C:\\GEDIV\\dados --arquivo "C:\\Users\\...\\Progressoes.xlsx"
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from ..painel.exportacao import csv as _csv
from .revisao_planilha import ler_xlsx

ABA = "Base_BI"
CAMPOS = {"processo": ("N PROCESSO", "NO PROCESSO", "PROCESSO", "NUMERO DO PROCESSO"),
          "matricula": ("MATRICULA",), "progressao": ("PROGRESSAO",), "situacao": ("SITUACAO",),
          "resenha": ("N DA RESENHA", "NO DA RESENHA", "RESENHA", "N RESENHA"),
          "data": ("DATA DE PUBLICACAO", "DATA PUBLICACAO", "PUBLICACAO")}


def _limpo(v) -> str:
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 ]", " ", t)).strip()


def _digitos(v) -> str:
    return re.sub(r"\D", "", str(v or ""))


def chave_processo(v) -> str:
    """Ano + número sequencial, que é o que identifica o processo independentemente do prefixo (SAD-PSE etc.)."""
    t = str(v or "").upper()
    m = re.search(r"(20\d{2})\s*[/.\-]\s*0*(\d{1,7})\b", t) or re.search(r"\b0*(\d{1,7})\s*[/.\-]\s*(20\d{2})\b", t)
    if not m:
        return _digitos(t)
    a, b = m.groups()
    return f"{a}/{int(b)}" if a.startswith("20") and len(a) == 4 else f"{b}/{int(a)}"


def _resenha(v) -> str:
    d = re.match(r"\D*0*(\d{1,5})", str(v or ""))
    return d.group(1) if d else ""


def _data(v) -> str:
    t = str(v or "").strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", t):                         # número de série do Excel
        return (date(1899, 12, 30) + timedelta(days=int(float(t)))).isoformat()
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", t)
    if m:
        d, mm, a = (int(x) for x in m.groups())
        return date(a + 2000 if a < 100 else a, mm, d).isoformat()
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", t)
    return m.group(0) if m else ""


def _resultado(v) -> str:
    t = _limpo(v)
    if "INDEFER" in t:
        return "INDEFERIDO"
    if "DEFER" in t:
        return "DEFERIDO"
    return ""


def _modalidade(v) -> str:
    t = _limpo(v)
    return "VERTICAL" if "VERTICAL" in t else "HORIZONTAL" if "HORIZONTAL" in t else ""


def _trocas(a: str, b: str) -> list[str]:
    """Algarismos trocados entre o gabarito (a) e o robô (b), só quando os dois têm o mesmo tamanho."""
    if len(a) != len(b):
        return [f"tamanho {len(a)}→{len(b)}"]
    return [f"{x}→{y}" for x, y in zip(a, b) if x != y]


def ler_gabarito(arquivo: str | Path) -> list[dict]:
    linhas = ler_xlsx(Path(arquivo), aba=ABA)
    for i, linha in enumerate(linhas[:20]):                        # o cabeçalho pode não estar na primeira linha
        cab = [_limpo(c) for c in linha]
        ix = {campo: next((j for j, c in enumerate(cab) if c in nomes), None) for campo, nomes in CAMPOS.items()}
        if ix["processo"] is not None and ix["resenha"] is not None:
            break
    else:
        raise ValueError(f"cabeçalho com 'Nº Processo' e 'Nº da Resenha' não encontrado na aba {ABA}")
    pegar = lambda l, c: (l[ix[c]] if ix[c] is not None and ix[c] < len(l) else "").strip()  # noqa: E731
    saida = []
    for l in linhas[i + 1:]:
        if not pegar(l, "processo"):
            continue
        saida.append({c: pegar(l, c) for c in CAMPOS})
    return saida


def _robo(banco: Path) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.resolve().as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(
            "SELECT d.id, d.processo, d.matricula, d.resultado, a.numero, a.data_publicacao, a.modalidade, a.eixo, "
            "a.natureza FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.gerencia = 'GEDIV' AND d.vigente = 1")]


def conferir(dados: str | Path, arquivo: str | Path) -> dict:
    pasta = Path(dados)
    gabarito = ler_gabarito(arquivo)
    robo = _robo(pasta / "observatorio.sqlite3")
    por_proc: dict[str, list[dict]] = {}
    por_mat_res: dict[tuple, list[dict]] = {}
    for r in robo:
        por_proc.setdefault(chave_processo(r["processo"]), []).append(r)
        por_mat_res.setdefault((_digitos(r["matricula"]), _resenha(r["numero"])), []).append(r)
    cont = {"linhas_na_planilha": len(gabarito), "publicadas_segundo_a_planilha": 0, "achadas_pelo_robo": 0,
            "nao_achadas": 0, "achadas_com_processo_diferente": 0}
    campos = {c: {"comparados": 0, "iguais": 0} for c in ("matricula", "resenha", "data", "modalidade", "resultado")}
    trocas: dict[str, dict[str, int]] = {"processo": {}, "matricula": {}, "resenha": {}}
    por_resenha: dict[str, dict[str, int]] = {}             # número da resenha e data são públicos (DOE)
    por_modalidade: dict[str, dict[str, int]] = {}

    def marca(g, motivo):
        chave = f"{_resenha(g['resenha'])} de {_data(g['data']) or '?'}"
        por_resenha.setdefault(chave, {})
        por_resenha[chave][motivo] = por_resenha[chave].get(motivo, 0) + 1

    privadas = [["Processo_planilha", "Matricula_planilha", "Resenha_planilha", "Data_planilha", "Campo", "Valor_planilha",
                 "Valor_robo", "ID_Decisao"]]

    def troca(campo, a, b):
        for t in _trocas(a, b):
            trocas[campo][t] = trocas[campo].get(t, 0) + 1

    for g in gabarito:
        res_g = _resenha(g["resenha"])
        if not res_g:
            continue                                                # ainda não publicado, segundo a equipe
        cont["publicadas_segundo_a_planilha"] += 1
        mod = por_modalidade.setdefault(_modalidade(g["progressao"]) or "NAO_INFORMADA", {"publicadas": 0, "achadas": 0,
                                                                                          "com_divergencia": 0})
        mod["publicadas"] += 1
        candidatos = [r for r in por_proc.get(chave_processo(g["processo"]), []) if r["eixo"] == "PROGRESSAO"] or \
                     por_proc.get(chave_processo(g["processo"]), [])
        base = [g["processo"], g["matricula"], g["resenha"], g["data"]]
        if not candidatos:
            alt = por_mat_res.get((_digitos(g["matricula"]), res_g), [])
            if len(alt) == 1:
                cont["achadas_com_processo_diferente"] += 1
                troca("processo", _digitos(chave_processo(g["processo"])), _digitos(chave_processo(alt[0]["processo"])))
                privadas.append(base + ["processo", g["processo"], alt[0]["processo"] or "", alt[0]["id"]])
                marca(g, "processo")
            else:
                cont["nao_achadas"] += 1
                privadas.append(base + ["não achada", "", "", ""])
                marca(g, "não achada")
            continue
        cont["achadas_pelo_robo"] += 1
        mod["achadas"] += 1
        divergiu = False
        r = next((c for c in candidatos if _resenha(c["numero"]) == res_g), candidatos[0])
        pares = {"matricula": (_digitos(g["matricula"]), _digitos(r["matricula"])),
                 "resenha": (res_g, _resenha(r["numero"])),
                 "data": (_data(g["data"]), (r["data_publicacao"] or "")[:10]),
                 "modalidade": (_modalidade(g["progressao"]), r["modalidade"] or ""),
                 "resultado": (_resultado(g["situacao"]), r["resultado"] or "")}
        for campo, (a, b) in pares.items():
            if not a:
                continue                                            # planilha sem o dado: não dá para comparar
            campos[campo]["comparados"] += 1
            if a == b:
                campos[campo]["iguais"] += 1
                continue
            if campo in trocas:
                troca(campo, a, b)
            privadas.append(base + [campo, a, b, r["id"]])
            marca(g, campo)
            divergiu = True
        mod["com_divergencia"] += divergiu
    for c in campos.values():
        c["acerto_%"] = round(100 * c["iguais"] / c["comparados"], 2) if c["comparados"] else None
    destino = pasta / "treino"
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "divergencias-planilha-PRIVADO.csv").write_bytes(_csv(privadas))
    publicadas = cont["publicadas_segundo_a_planilha"]
    cont["cobertura_%"] = round(100 * cont["achadas_pelo_robo"] / publicadas, 2) if publicadas else None
    return {"situacao": "CONFERIDO", "contagens": cont, "acerto_por_campo": campos,
            "trocas_de_algarismo": {k: dict(sorted(v.items(), key=lambda kv: -kv[1])[:15]) for k, v in trocas.items()},
            "por_modalidade": por_modalidade,
            "resenhas_com_divergencia": dict(sorted(por_resenha.items(), key=lambda kv: -sum(kv[1].values()))[:30]),
            "divergencias_no_arquivo_privado": len(privadas) - 1}
