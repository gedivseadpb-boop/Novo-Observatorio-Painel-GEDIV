"""Planilha do painel na pasta do Google Drive institucional (decisão de 02/12/2026).

A coleta roda no computador da responsável. A cada execução, este passo regrava, numa pasta sincronizada pelo
"Google Drive para computador" da conta institucional, dois arquivos SEM NENHUM DADO INDIVIDUAL:

- ``painel-observatorio.csv``: uma linha por decisão (chave ``id``), com data, resenha, eixo, modalidade, grupo,
  resultado, página, link oficial do DOE, processo trocado por código ("P-0001") e o resultado da conferência
  automática (ALTA/BAIXA + motivo);
- ``preliminar.json``: o mesmo conteúdo no formato que o painel aprovado (29/10) já lê (D-16).

Cada execução substitui os arquivos inteiros (troca atômica), então nada se duplica: rodar 2x ao dia só confere.
Antes de gravar, o conteúdo passa pela verificação fechada do preliminar e pela busca de CPF, matrícula e número de
processo; se algo aparecer, nada é gravado.

    python -m observatorio.operacao exportar-painel --dados C:\\GEDIV\\dados --saida "G:\\Meu Drive\\...\\painel"
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ..painel.exportacao import csv as _csv
from . import concordancia, csv_diario, preliminar

ARQUIVO_CSV = "painel-observatorio.csv"
ARQUIVO_JSON = "preliminar.json"
COLUNAS = ("id", "date", "resenha", "orgao", "actType", "axis", "modality", "condition", "groupLabel", "category",
           "merit", "page", "url", "process", "levelFrom", "levelTo", "nivelDe", "nivelPara", "levelLabel",
           "conferencia_automatica",
           "motivo_conferencia")


ARQUIVO_SITUACAO = "situacao-leituras.csv"
# Uma linha por decisão dos 2 eixos (com ou sem consenso), para a planilha acompanhar a confirmação das leituras.
COLUNAS_SITUACAO = ("id", "date", "resenha", "axis", "modality", "merit", "page", "process", "situacao_leituras",
                    "no_painel")
_SITUACAO_SEM_CONFERENCIA = "AGUARDANDO_CONFERENCIA"


class Duplicidade(ValueError):
    pass


def _conferencia(dados: Path) -> dict[str, tuple[str, str]]:
    banco = dados / "observatorio.sqlite3"
    linhas = csv_diario._linhas(banco)
    dup = csv_diario._duplicadas(linhas)
    saida = {}
    for r in linhas:
        motivos = [m for m in csv_diario.alertas(r, dup) if m not in csv_diario._INFORMATIVOS]
        saida[r["id"]] = (csv_diario.confianca(r, dup), "; ".join(motivos))
    return saida


def _texto(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def _trocar(origem_bytes: bytes, destino: Path) -> None:
    temporario = destino.with_name(destino.name + ".tmp")
    temporario.write_bytes(origem_bytes)
    temporario.replace(destino)                     # quem abre o arquivo (ou o Drive) nunca vê meio arquivo


def situacao_leituras(dados: str | Path, pacote: dict | None = None) -> list[list[str]]:
    """Linhas (com cabeçalho) da situação de cada decisão na conferência das leituras. Sem nome, matrícula ou número de
    processo (processo trocado por código, como no preliminar). ``no_painel`` = SIM só para as confirmadas."""
    import sqlite3
    import tempfile
    from contextlib import closing
    pasta = Path(dados)
    if pacote is None:
        with tempfile.TemporaryDirectory() as t:
            preliminar.exportar(pasta, None, None, Path(t) / ARQUIVO_JSON)
            pacote = json.loads((Path(t) / ARQUIVO_JSON).read_text(encoding="utf-8"))
    banco = pasta / "observatorio.sqlite3"
    confirmadas = concordancia.confirmadas(banco) or set()
    situacao: dict[str, str] = {}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            situacao = dict(con.execute("SELECT decisao_id, situacao FROM consenso"))
    linhas = [list(COLUNAS_SITUACAO)]
    for r in sorted(pacote["rows"], key=lambda r: (r.get("date") or "", str(r.get("id")))):
        ok = r["id"] in confirmadas
        sit = "CONFIRMADA" if ok else situacao.get(r["id"], _SITUACAO_SEM_CONFERENCIA)
        if not ok and sit in concordancia.CONFIRMADAS:      # leituras concordam, mas uma trava (página/resenha) segura
            sit = "RETIDA_PELA_TRAVA"
        linhas.append([_texto(r.get(c)) for c in COLUNAS_SITUACAO[:-2]] + [sit, "SIM" if ok else "NAO"])
    return linhas


def exportar(dados: str | Path, saida: str | Path, inicio: date | None = None, fim: date | None = None) -> dict:
    pasta = Path(dados)
    destino = Path(saida)
    destino.mkdir(parents=True, exist_ok=True)
    local = pasta / "exportacao"
    local.mkdir(parents=True, exist_ok=True)
    resumo = preliminar.exportar(pasta, inicio, fim, local / ARQUIVO_JSON)          # já validado (D-16)
    pacote = json.loads((local / ARQUIVO_JSON).read_text(encoding="utf-8"))
    # Trava do painel (02/12/2026): só entra decisão confirmada por todas as leituras (ou pela reanálise automática).
    # O que não tem consenso fica fora até ter; nunca aparece no painel com dúvida.
    confirmadas = concordancia.confirmadas(pasta / "observatorio.sqlite3") or set()
    situacao = situacao_leituras(pasta, pacote)          # antes do filtro: todas as decisões, com a situação de cada
    antes = len(pacote["rows"])
    pacote["rows"] = [r for r in pacote["rows"] if r["id"] in confirmadas]
    retidas = antes - len(pacote["rows"])
    preliminar.validar(pacote)
    (local / ARQUIVO_JSON).write_text(json.dumps(pacote, ensure_ascii=False, indent=0) + "\n", encoding="utf-8",
                                      newline="\n")
    ids = [r["id"] for r in pacote["rows"]]
    repetidos = sorted({i for i in ids if ids.count(i) > 1}) if len(ids) != len(set(ids)) else []
    if repetidos:
        raise Duplicidade(f"{len(repetidos)} decisão(ões) repetida(s) no pacote; nada foi gravado")
    conf = _conferencia(pasta)
    linhas = [list(COLUNAS)]
    altas = 0
    for r in sorted(pacote["rows"], key=lambda r: (r.get("date") or "", str(r.get("id")))):
        nivel, motivo = conf.get(r["id"], ("BAIXA", "decisão sem conferência automática"))
        altas += nivel == "ALTA"
        det = r.get("detalhe") if isinstance(r.get("detalhe"), dict) else {}
        linha = dict(r, nivelDe=det.get("nivel_anterior") or "", nivelPara=det.get("nivel_atual") or "")
        linhas.append([_texto(linha.get(c)) for c in COLUNAS[:-2]] + [nivel, motivo])
    conteudo = _csv(linhas)
    texto = conteudo.decode("utf-8")
    for padrao, motivo in preliminar.PROIBIDOS:
        if padrao.search(texto):
            raise preliminar.Recusado(f"dado proibido encontrado na planilha do painel ({motivo}); nada foi gravado")
    conteudo_sit = _csv(situacao)
    for padrao, motivo in preliminar.PROIBIDOS:
        if padrao.search(conteudo_sit.decode("utf-8")):
            raise preliminar.Recusado(f"dado proibido encontrado na planilha de situação ({motivo}); nada foi gravado")
    _trocar(conteudo_sit, local / ARQUIVO_SITUACAO)
    _trocar(conteudo_sit, destino / ARQUIVO_SITUACAO)
    _trocar(conteudo, local / ARQUIVO_CSV)
    _trocar(conteudo, destino / ARQUIVO_CSV)
    _trocar((local / ARQUIVO_JSON).read_bytes(), destino / ARQUIVO_JSON)
    return {"situacao": "GERADO", "decisoes": len(ids), "retidas_sem_consenso": retidas, "conferencia_alta": altas, "conferencia_baixa": len(ids) - altas,
            "periodo": resumo["periodo"], "deferidos": sum(r.get("merit") == "deferido" for r in pacote["rows"]),
            "indeferidos": sum(r.get("merit") == "indeferido" for r in pacote["rows"]),
            "aguardando_confirmacao": len(situacao) - 1 - len(ids),
            "arquivos": [ARQUIVO_CSV, ARQUIVO_JSON, ARQUIVO_SITUACAO]}
