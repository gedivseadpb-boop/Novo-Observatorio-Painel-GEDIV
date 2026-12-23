"""Aprendizado pela planilha de conferência (decisões da responsável, 03/12/2026).

Não há modelo de IA treinado: são regras, contadas a partir das respostas SIM/NAO que ela marca na planilha.

1. Padrão dispensado (ela escolheu 20): um padrão de dúvida (eixo, modalidade, tipo de dúvida e motivos, sem números)
   com 20 ou mais SIM e NENHUM NAO deixa de ir para conferência. As decisões novas desse padrão entram no painel.
   Um único NAO depois disso cancela a dispensa na hora (o padrão volta para a conferência).
2. Correção aprendida: a mesma correção (campo, valor lido -> valor certo) repetida 3 vezes vira regra. A regra só
   vale se não contrariar nenhuma linha marcada SIM (uma linha SIM com o mesmo valor lido = a regra estragaria essa
   linha, então não vale). Campos: Cargo, Nível/Classe, Grupo, Eixo, Modalidade, Resultado, Serviço de tempo e
   "excluir linha". Nome, matrícula, processo, resenha e data são de cada ato e não viram regra. Correção no formato
   da extensão: "Coluna=valor; Coluna=valor" com o nome exato da coluna.
   Enquanto a correção não é aplicada sozinha, a regra de um campo que aparece no painel RETÉM do painel as
   decisões com o valor que ela já corrigiu 3 vezes (nunca põe erro no painel); a de Cargo fica só registrada.
3. Placar por mês de publicação: linhas conferidas, certas (SIM) e erradas (NAO).

Grava <dados>/aprendizado/estado.json (lido por concordancia.confirmadas) e <dados>/aprendizado/regras-aprendidas.xlsx
(sem nomes, matrículas ou processos), regravado no Drive pela rotina.
"""
from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

MINIMO_SIM = 20               # resposta da responsável em 03/12/2026
REPETICOES_REGRA = 3
PASTA = "aprendizado"
ESTADO = "estado.json"
ARQUIVO = "regras-aprendidas.xlsx"
CAMPOS_DE_REGRA = {"Cargo": "Cargo", "Nivel/Classe": "Nivel_ou_Classe_Lido", "Grupo": "Grupo", "Eixo": "Eixo",
                   "Modalidade": "Modalidade", "Resultado": "Resultado", "Servico_Tempo": "Servico_Tempo"}
# campos que aparecem no painel: a regra que vale segura a decisão fora do painel (Cargo só fica registrado)
RETEM = ("Nivel/Classe", "Grupo", "Eixo", "Modalidade", "Resultado", "Servico_Tempo", "Excluir linha")
_ABAS = ("duvidas-para-conferir", "corrigida")
_CONCORDA = ("Concorda (SIM/NAO)", "Concorda", "Resposta")


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"\s+", " ", re.sub(r"[^\w→/ ]", " ", t)).strip()


def padrao(linha: dict) -> str:
    """Chave do padrão de dúvida. Sem dúvida nenhuma = "" (essa linha já vai ao painel pelo consenso)."""
    tipo = (linha.get("Tipo_Duvida") or "").strip()
    if not tipo:
        return ""
    motivos = sorted({re.sub(r"\d+", "#", m.strip().lower()) for m in (linha.get("Motivos_da_Duvida") or "").split(";")
                      if m.strip()})
    return " | ".join([(linha.get("Eixo") or "").strip(), (linha.get("Modalidade") or "").strip(), tipo,
                       "; ".join(motivos)])


def _resposta(v: str) -> str:
    v = _norm(v)
    return "SIM" if v in ("SIM", "S", "CERTO", "OK") else "NAO" if v in ("NAO", "N", "ERRADO") else ""


def respostas(dados) -> list[dict]:
    """Linhas conferidas de todas as planilhas de revisão (a cópia do Drive inclusive), uma por decisão.
    Basta um NAO em qualquer planilha para a decisão contar como NAO (igual ao painel)."""
    from .revisao_planilha import ler_xlsx
    from . import avisos
    from .gabarito import _nomes_das_abas
    pasta = Path(dados) / "revisao"
    por_id: dict[str, dict] = {}
    for arq in sorted(pasta.glob("*.xlsx")) if pasta.is_dir() else []:
        try:
            abas = _nomes_das_abas(arq)
        except Exception as erro:
            avisos.planilha_nao_lida(arq, erro)
            continue
        for aba in _ABAS:
            if aba not in abas:
                continue
            linhas = ler_xlsx(arq, aba=aba)
            if not linhas:
                continue
            cab = [h.strip() for h in linhas[0]]
            col = next((c for c in _CONCORDA if c in cab), None)
            if not col or "ID_Decisao" not in cab:
                continue
            for l in linhas[1:]:
                d = {c: (l[i].strip() if i < len(l) else "") for i, c in enumerate(cab) if c}
                resp = _resposta(d.get(col, ""))
                if not resp or not d.get("ID_Decisao"):
                    continue
                d["_resposta"] = resp
                antes = por_id.get(d["ID_Decisao"])
                if antes is None or (resp == "NAO" and antes["_resposta"] != "NAO"):
                    if antes:                                   # mantém os campos de dúvida da versão mais completa
                        for k, v in antes.items():
                            d.setdefault(k, v) if not d.get(k) else None
                    por_id[d["ID_Decisao"]] = d
                elif antes is not None:
                    for k, v in d.items():
                        if not antes.get(k):
                            antes[k] = v
    return list(por_id.values())


def padroes(conferidas: list[dict]) -> list[dict]:
    cont: dict[str, Counter] = defaultdict(Counter)
    for l in conferidas:
        p = padrao(l)
        if p:
            cont[p][l["_resposta"]] += 1
    saida = []
    for p, c in cont.items():
        dispensado = c["NAO"] == 0 and c["SIM"] >= MINIMO_SIM
        saida.append({"padrao": p, "sim": c["SIM"], "nao": c["NAO"],
                      "situacao": "DISPENSADO" if dispensado else "VOLTOU (tem NAO)" if c["NAO"] else
                      f"EM OBSERVAÇÃO ({c['SIM']} de {MINIMO_SIM})"})
    return sorted(saida, key=lambda x: (x["situacao"] != "DISPENSADO", -x["sim"]))


def correcoes(conferidas: list[dict]) -> list[dict]:
    from .precisao import corrigidos
    vezes: Counter = Counter()
    for l in conferidas:
        if l["_resposta"] != "NAO":
            continue
        texto = l.get("Correcao_se_NAO", "")
        corr = corrigidos(texto)
        for campo, coluna in CAMPOS_DE_REGRA.items():
            lido, certo = l.get(coluna, ""), corr.get(campo, "")
            if certo and _norm(lido) != _norm(certo):
                vezes[(campo, _norm(lido), _norm(certo))] += 1
        if not corr and _norm(texto).startswith("EXCLUIR LINHA"):
            vezes[("Excluir linha", _norm(l.get("Cargo", "")), _norm(texto))] += 1
    sim_por_campo: dict[str, Counter] = defaultdict(Counter)
    for l in conferidas:
        if l["_resposta"] == "SIM":
            for campo, coluna in CAMPOS_DE_REGRA.items():
                sim_por_campo[campo][_norm(l.get(coluna, ""))] += 1
            sim_por_campo["Excluir linha"][_norm(l.get("Cargo", ""))] += 1
    saida = []
    for (campo, lido, certo), n in vezes.items():
        quebraria = sim_por_campo[campo][lido] if lido else 0
        situacao = (f"AGUARDANDO ({n} de {REPETICOES_REGRA})" if n < REPETICOES_REGRA
                    else "NÃO VALE (o robô não leu valor nenhum para reconhecer)" if not lido
                    else f"NÃO VALE (contraria {quebraria} linha(s) SIM)" if quebraria else "VALE")
        saida.append({"campo": campo, "lido": lido, "certo": certo, "vezes": n, "linhas_sim_contrariadas": quebraria,
                      "situacao": situacao})
    return sorted(saida, key=lambda x: (x["situacao"] != "VALE", -x["vezes"]))


def _mes(d: str) -> str:
    d = (d or "").strip()
    if re.fullmatch(r"\d{5}(\.0+)?", d):                 # data guardada como número do Excel (dias desde 1899-12-30)
        from datetime import date, timedelta
        x = date(1899, 12, 30) + timedelta(days=int(float(d)))
        return f"{x.year}-{x.month:02d}"
    m = re.match(r"(\d{4})-(\d{2})", d)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    m = re.match(r"\d{1,2}/(\d{1,2})/(\d{4})", d)
    return f"{m.group(2)}-{int(m.group(1)):02d}" if m else "sem data"


def placar(conferidas: list[dict]) -> list[dict]:
    meses: dict[str, Counter] = defaultdict(Counter)
    for l in conferidas:
        mes = _mes(l.get("Data_Publicacao", ""))
        meses[mes][l["_resposta"]] += 1
    return [{"mes": k, "conferidas": c["SIM"] + c["NAO"], "certas": c["SIM"], "erradas": c["NAO"],
             "percentual_certas": round(100 * c["SIM"] / (c["SIM"] + c["NAO"]), 1)} for k, c in sorted(meses.items())]


def _aplicar(dados, pads: list[dict], regras: list[dict]) -> dict:
    from .base_conferencia import linhas_da_base
    dispensados = {p["padrao"] for p in pads if p["situacao"] == "DISPENSADO"}
    # Cargo não aparece no painel (o grupo já segue a D-53): a regra de Cargo fica registrada e não retém nada.
    valem = [r for r in regras if r["situacao"] == "VALE" and r["campo"] in RETEM]
    dispensadas, retidas = set(), set()
    for l in linhas_da_base(dados):
        for r in valem:
            coluna = CAMPOS_DE_REGRA.get(r["campo"], "Cargo")
            if _norm(l.get(coluna, "")) == r["lido"]:
                retidas.add(l["ID_Decisao"])
        if padrao(l) in dispensados and l["ID_Decisao"] not in retidas:
            dispensadas.add(l["ID_Decisao"])
    return {"dispensadas": sorted(dispensadas - retidas), "retidas_por_regra": sorted(retidas)}


def aprender(dados) -> dict:
    from ..painel.exportacao import xlsx
    pasta = Path(dados) / PASTA
    pasta.mkdir(parents=True, exist_ok=True)
    conferidas = respostas(dados)
    pads, regras, plac = padroes(conferidas), correcoes(conferidas), placar(conferidas)
    try:
        efeito = _aplicar(dados, pads, regras) if (Path(dados) / "observatorio.sqlite3").is_file() else \
            {"dispensadas": [], "retidas_por_regra": []}
    except Exception:                                     # sem base legível: nada é dispensado (lado seguro)
        efeito = {"dispensadas": [], "retidas_por_regra": []}
    agora = datetime.now().strftime("%d/%m/%Y %H:%M")
    estado = {"gerado_em": agora, "minimo_sim": MINIMO_SIM, "repeticoes_regra": REPETICOES_REGRA, **efeito}
    (pasta / ESTADO).write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    leia = [["Regras aprendidas com a sua conferência (atualizado em " + agora + ")"], [""],
            [f"Padrão dispensado: {MINIMO_SIM} SIM ou mais e nenhum NAO. As decisões novas desse padrão entram no "
             "painel sem conferência. Um NAO depois disso traz o padrão de volta para a conferência."],
            [f"Correção aprendida: a mesma correção {REPETICOES_REGRA} vezes. Só vale se não contrariar nenhuma "
             "linha SIM. A regra de um campo que aparece no painel (grupo, nível/classe, modalidade, resultado) "
             "segura fora do painel as decisões com o valor errado. A de Cargo fica só registrada."],
            ["Placar: linhas conferidas por mês de publicação no Diário."], [""],
            ["Este arquivo é gerado pelo robô a cada coleta. Não precisa preencher nada aqui."]]
    aba_p = [["Padrão (eixo | modalidade | tipo de dúvida | motivos)", "SIM", "NAO", "Situação"]] + \
        [[p["padrao"], p["sim"], p["nao"], p["situacao"]] for p in pads]
    aba_c = [["Campo", "Valor lido", "Valor certo", "Vezes", "Linhas SIM contrariadas", "Situação"]] + \
        [[r["campo"], r["lido"], r["certo"], r["vezes"], r["linhas_sim_contrariadas"], r["situacao"]] for r in regras]
    aba_pl = [["Mês de publicação", "Conferidas", "Certas (SIM)", "Erradas (NAO)", "% certas"]] + \
        [[m["mes"], m["conferidas"], m["certas"], m["erradas"], m["percentual_certas"]] for m in plac]
    (pasta / ARQUIVO).write_bytes(xlsx({"Leia-me": leia, "Padroes": aba_p, "Correcoes": aba_c, "Placar": aba_pl}))
    return {"situacao": "GERADO", "conferidas": len(conferidas),
            "padroes_dispensados": sum(p["situacao"] == "DISPENSADO" for p in pads),
            "regras_que_valem": sum(r["situacao"] == "VALE" for r in regras),
            "decisoes_dispensadas": len(efeito["dispensadas"]), "decisoes_retidas_por_regra": len(efeito["retidas_por_regra"]),
            "placar": plac, "arquivo": str(pasta / ARQUIVO)}


def estado(pasta_dados) -> dict:
    caminho = Path(pasta_dados) / PASTA / ESTADO
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"dispensadas": [], "retidas_por_regra": []}
