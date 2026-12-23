"""Seleção das edições de TREINO (D-13): as mais difíceis de ler e com mais dúvida, para a responsável conferir.

    python -m observatorio.operacao selecionar-treino --dados C:\\GEDIV\\dados [--quantidade 20]

Pontua cada edição por dificuldade (páginas por OCR, alertas de consistência, conflitos abertos, campos faltando) e
escolhe as N piores, no máximo 3 por mês para variar os casos. Grava <dados>/treino/selecao-treino.json (PRIVADO) e
imprime uma tabela só com contagens, número e data da edição: nenhum nome, matrícula ou processo.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import csv_diario as X

PESOS = {"ocr": 2.0, "alerta": 1.5, "conflito": 3.0, "faltando": 2.5}
MINIMO_DECISOES = 5
MAXIMO_POR_MES = 3


def pontuar(banco: Path) -> list[dict]:
    linhas = [r for r in X._linhas(banco) if r["natureza"] == "ORIGINAL"]
    dup = X._duplicadas(linhas)
    por: dict[str, dict] = defaultdict(lambda: {"decisoes": 0, "ocr": 0, "alertas": 0, "conflitos": 0, "faltando": 0,
                                                "motivos": Counter()})
    meta: dict[str, dict] = {}
    for r in linhas:
        e = por[r["sha256"]]
        meta[r["sha256"]] = {"edicao": r["numero_edicao"], "data": r["data_publicacao"], "url": r["url"]}
        motivos = X.alertas(r, dup)
        e["decisoes"] += 1
        e["ocr"] += "página lida por OCR" in motivos
        e["conflitos"] += "conflito aberto" in motivos
        e["faltando"] += any(m.endswith("ausente") or m.endswith("pendente") or m == "resultado não informado" for m in motivos)
        e["alertas"] += bool(motivos)
        e["motivos"].update(motivos)
    saida = []
    for sha, e in por.items():
        n = e["decisoes"]
        if n < MINIMO_DECISOES:
            continue
        pct = {k: e[k] / n for k in ("ocr", "alertas", "conflitos", "faltando")}
        pontos = (PESOS["ocr"] * pct["ocr"] + PESOS["alerta"] * pct["alertas"] + PESOS["conflito"] * pct["conflitos"]
                  + PESOS["faltando"] * pct["faltando"]) * min(n, 40) ** 0.5
        saida.append({"sha256": sha, **meta[sha], "decisoes": n, "pontos": round(pontos, 2),
                      "decisoes_com_ocr": e["ocr"], "decisoes_com_alerta": e["alertas"], "conflitos": e["conflitos"],
                      "com_campo_faltando": e["faltando"], "principais_motivos": dict(e["motivos"].most_common(4))})
    return sorted(saida, key=lambda x: -x["pontos"])


def selecionar(dados, quantidade: int = 20) -> dict:
    banco = Path(dados) / "observatorio.sqlite3"
    if not banco.is_file():
        return {"situacao": "SEM_BANCO", "edicoes": []}
    escolhidas, por_mes = [], Counter()
    for e in pontuar(banco):
        mes = (e["data"] or "")[:7]
        if por_mes[mes] >= MAXIMO_POR_MES:
            continue
        por_mes[mes] += 1
        escolhidas.append(e)
        if len(escolhidas) == quantidade:
            break
    for i, e in enumerate(escolhidas, 1):
        e["ordem"] = i
    pasta = Path(dados) / "treino"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "selecao-treino.json").write_text(json.dumps(
        {"gerado_em": datetime.now().isoformat(timespec="seconds"), "criterio": PESOS, "edicoes": escolhidas},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return {"situacao": "GERADO", "arquivo": str(pasta / "selecao-treino.json"), "edicoes": escolhidas}


def tabela(res: dict) -> str:
    cab = f"{'#':>2}  {'Data':10}  {'Edição':>7}  {'Decisões':>8}  {'OCR':>4}  {'Alerta':>6}  {'Confl.':>6}  {'Falta':>5}  Principais motivos"
    linhas = [cab]
    for e in res["edicoes"]:
        linhas.append(f"{e['ordem']:>2}  {e['data']:10}  {str(e['edicao'] or ''):>7}  {e['decisoes']:>8}  {e['decisoes_com_ocr']:>4}  "
                      f"{e['decisoes_com_alerta']:>6}  {e['conflitos']:>6}  {e['com_campo_faltando']:>5}  "
                      + "; ".join(f"{m} ({n})" for m, n in e["principais_motivos"].items()))
    return "\n".join(linhas)


def ficha(dados, ordem: int, gravar: bool = True) -> str:
    """Ficha COMPLETA de uma edição da seleção (com nomes, matrículas e processos), só para o PC da responsável.
    Mostra primeiro as decisões com alerta. Também grava <dados>/treino/ficha-NN.txt (pasta privada, fora do Git)."""
    pasta = Path(dados) / "treino"
    sel = json.loads((pasta / "selecao-treino.json").read_text(encoding="utf-8"))["edicoes"]
    ed = next((e for e in sel if e["ordem"] == ordem), None)
    if ed is None:
        return f"Edição {ordem} não está na seleção (há {len(sel)})."
    linhas = [r for r in X._linhas(Path(dados) / "observatorio.sqlite3")
              if r["sha256"] == ed["sha256"] and r["natureza"] == "ORIGINAL"]
    dup = X._duplicadas(linhas)
    itens = sorted(((X.alertas(r, dup), r) for r in linhas), key=lambda t: (not t[0], t[1]["pagina"], t[1]["numero"] or 0))
    out = [f"=== EDIÇÃO {ordem} de {len(sel)} · {ed['data']} · nº {ed['edicao']} · {ed['decisoes']} decisões ===",
           f"PDF oficial: {ed['url']}", ""]
    for i, (motivos, r) in enumerate(itens, 1):
        out += [f"[{i}] pág. {r['pagina']} · Resenha {r['numero']}{r['sufixo'] or ''} · {C_EIXO.get(r['eixo'], r['eixo'])}"
                f" · {r['modalidade'] or '-'} · grupo {r['grupo'] or '-'} · serviço {r['subcategoria'] or '-'}",
                f"    Processo: {r['processo'] or '(vazio)'}   Matrícula: {r['matricula'] or '(vazio)'}   Resultado: {r['resultado']}",
                f"    Servidor: {r['servidor'] or '(vazio)'}",
                f"    ALERTA: {'; '.join(motivos) if motivos else 'nenhum'}",
                f"    Trecho lido: {' '.join((r['trecho'] or '').split())[:300]}", ""]
    texto = "\n".join(out)
    if gravar:
        _gravar_seguro(pasta / f"ficha-{ordem:02d}.txt", texto.encode("utf-8"))
    return texto


def _gravar_seguro(destino: Path, conteudo: bytes) -> Path:
    """Grava o arquivo; se ele estiver aberto em outro programa (Windows bloqueia), usa um nome com a hora."""
    try:
        destino.write_bytes(conteudo)
        return destino
    except PermissionError:
        alt = destino.with_name(f"{destino.stem}-{datetime.now():%H%M%S}{destino.suffix}")
        alt.write_bytes(conteudo)
        return alt


C_EIXO = {"PROGRESSAO": "Progressão", "TEMPO_SERVICO": "Tempo de Serviço"}


def abrir(dados, ordem: int) -> dict:
    """Abre, no PC da responsável, a ficha completa (Bloco de Notas) e o PDF da edição na página da 1ª decisão com alerta.
    Copia o PDF do acervo para <dados>/treino/edicao-NN-AAAA-MM-DD.pdf (pasta privada, fora do Git)."""
    import os
    import webbrowser
    from ..nucleo.acervo import Acervo
    texto = ficha(dados, ordem, gravar=False)
    pasta = Path(dados) / "treino"
    if texto.startswith("Edição"):
        return {"situacao": "FORA_DA_SELECAO", "mensagem": texto}
    sel = json.loads((pasta / "selecao-treino.json").read_text(encoding="utf-8"))["edicoes"]
    ed = next(e for e in sel if e["ordem"] == ordem)
    origem = Acervo(Path(dados) / "acervo").caminho(ed["sha256"])
    destino = _gravar_seguro(pasta / f"edicao-{ordem:02d}-{ed['data']}.pdf", Path(origem).read_bytes())
    import re
    m = re.search(r"\] pág\. (\d+)", texto)
    pagina = int(m.group(1)) if m else 1
    ficha_txt = _gravar_seguro(pasta / f"ficha-{ordem:02d}.txt", texto.encode("utf-8"))
    if hasattr(os, "startfile"):
        os.startfile(str(ficha_txt))                                  # Bloco de Notas
    webbrowser.open(destino.resolve().as_uri() + f"#page={pagina}")  # PDF na página da 1ª decisão com alerta
    return {"situacao": "ABERTO", "pdf": str(destino), "pagina": pagina, "ficha": str(ficha_txt)}
