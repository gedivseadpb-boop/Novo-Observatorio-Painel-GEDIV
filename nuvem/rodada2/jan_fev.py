"""Rodada 2 (teste na nuvem, sem publicar): janeiro e fevereiro de 2026 inteiros, base do Diário de 15/12 + CSV v1.

Roda DEPOIS de coletar e ler as edições numa pasta de dados NOVA (nada da base real nem da base de teste):
  1. inventário de cada edição baixada (data, tipo, ordem, estado, bytes, páginas, SHA-256, resposta HTTP);
  2. versão A: as decisões lidas no formato da aba Publicada (o caminho de hoje);
  3. versão B: o mesmo banco escreve o pacote CSV v1 (decisões, atos, eventos, evidências, manifesto), o pacote é
     carregado de volta (tudo ou nada) e a tela de teste é montada SÓ a partir do CSV (nada é enviado);
  4. compara A com o que o painel mostra (aba Publicada da planilha do painel, só leitura): por código da decisão
     e campo a campo, com a chave data + resenha + matrícula como segunda chance;
  5. grava o detalhe (com nomes) em CSVs PRIVADOS já criados no Drive dela (o robô só regrava, não cria).

O registro do GitHub é público: este script imprime só contagens, datas e SHA-256 das edições (dado público).

    python nuvem/rodada2/jan_fev.py PASTA_DE_DADOS
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
sys.path.insert(0, str(RAIZ / "nuvem" / "teste"))

from observatorio.operacao import planilha_painel as P  # noqa: E402

MESES = ("2026-01", "2026-02")
PREFIXO = "2026-01 e 02 - RODADA 2 - "
NOMES = {
    "inventario": PREFIXO + "inventário das edições.csv",
    "releitura": PREFIXO + "releitura no formato do painel.csv",
    "comparacao": PREFIXO + "comparação por código e campo com o painel.csv",
    "placar": PREFIXO + "placar por mês.csv",
    "csv_decisoes": PREFIXO + "CSV v1 - decisoes.csv",
    "csv_atos": PREFIXO + "CSV v1 - atos.csv",
    "csv_eventos": PREFIXO + "CSV v1 - eventos.csv",
    "csv_evidencias": PREFIXO + "CSV v1 - evidencias.csv",
    "csv_manifesto": PREFIXO + "CSV v1 - manifesto.csv",
}
PLANILHA_DO_PAINEL = "PAINEL - dados publicados GEDIV.xlsx"
# colunas da aba Publicada comparadas campo a campo (0 Data ... 12 Link do Diário; 13 = código da decisão)
CAMPOS = {nome: i for i, nome in enumerate(P.COLUNAS[:13])}


def _norm(v) -> str:
    s = "" if v is None else str(v)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}([ T].*)?", s):
        s = s[:10]
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    return re.sub(r"\s+", " ", s).strip().upper()


def _chave(r) -> tuple:
    return (str(r[0] or "")[:10], str(r[1] or "").strip(), re.sub(r"\D", "", str(r[5] or "")))


def _mes(v) -> str:
    return str(v or "")[:7]


def inventario(banco: Path) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        pubs = [dict(r) for r in con.execute(
            "SELECT id, substr(data_publicacao,1,10) AS data, tipo, ordem, estado, sha256, tentativas FROM publicacao "
            "WHERE substr(data_publicacao,1,7) IN (?, ?) ORDER BY data_publicacao, ordem, id", MESES)]
        for p in pubs:
            d = con.execute("SELECT transporte, status_http, bytes, paginas, integridade, resultado FROM download "
                            "WHERE publicacao_id = ? ORDER BY id DESC LIMIT 1", (p["id"],)).fetchone()
            p.update({k: (d[k] if d else None) for k in ("transporte", "status_http", "bytes", "paginas",
                                                         "integridade", "resultado")})
            p["decisoes_lidas"] = con.execute("SELECT COUNT(*) FROM decisao WHERE vigente = 1 AND sha256 = ?",
                                              (p["sha256"],)).fetchone()[0] if p["sha256"] else 0
            p.pop("id")
    return pubs


def comparar(lidas: list[list], publicada: list[list]) -> tuple[list[list], dict]:
    """Por código da decisão; o que não casar pelo código tenta a chave data + resenha + matrícula."""
    por_id = {str(r[13]): r for r in lidas}
    por_chave: dict[tuple, list[list]] = {}
    for r in lidas:
        por_chave.setdefault(_chave(r), []).append(r)
    usados: set[str] = set()
    saida = [["Mês", "Data", "Resenha", "Página", "Código no painel", "Código na releitura", "Como casou", "Situação",
              "Campos diferentes"]]
    placar = {m: Counter() for m in MESES}
    campos = {m: Counter() for m in MESES}
    for pub in publicada:
        m = _mes(pub[0])
        cod = str(pub[13] if len(pub) > 13 and pub[13] is not None else "")
        lida, como = por_id.get(cod), "código"
        if lida is None:
            cand = [r for r in por_chave.get(_chave(pub), []) if str(r[13]) not in usados]
            lida, como = (min(cand, key=lambda t: sum(_norm(t[i]) != _norm(pub[i]) for i in CAMPOS.values())), "chave") \
                if cand else (None, "")
        if lida is None:
            situacao, dif = "só no painel", []
        else:
            usados.add(str(lida[13]))
            dif = [c for c, i in CAMPOS.items() if _norm(lida[i]) != _norm(pub[i] if i < len(pub) else "")]
            situacao = "igual" if not dif else "diferente"
        placar[m][situacao] += 1
        placar[m]["casou por " + como] += 1 if como and lida is not None else 0
        campos[m].update(dif)
        saida.append([m, str(pub[0] or "")[:10], pub[1], pub[3], cod, "" if lida is None else lida[13], como, situacao,
                      ", ".join(dif)])
    for r in lidas:
        if str(r[13]) not in usados:
            m = _mes(r[0])
            placar[m]["só na releitura"] += 1
            saida.append([m, str(r[0])[:10], r[1], r[3], "", r[13], "", "só na releitura", ""])
    resumo = {m: {"linhas_no_painel": sum(placar[m][k] for k in ("igual", "diferente", "só no painel")),
                  "linhas_na_releitura": sum(1 for r in lidas if _mes(r[0]) == m),
                  "iguais": placar[m]["igual"], "diferentes": placar[m]["diferente"],
                  "so_no_painel": placar[m]["só no painel"], "so_na_releitura": placar[m]["só na releitura"],
                  "casou_por_codigo": placar[m]["casou por código"], "casou_por_chave": placar[m]["casou por chave"],
                  "campos_diferentes": dict(campos[m])} for m in MESES}
    return saida, resumo


def pacote_csv(dados: Path, pasta_csv: Path) -> dict:
    """Versão B: banco -> pacote -> CSV v1 -> carga de volta -> tela de teste (montada aqui, nunca enviada)."""
    from observatorio.nuvem import cloudflare as CF
    from observatorio.operacao import pacote_csv as PCSV
    pacote = CF.gerar_completo(dados)
    retidas = pacote.get("retidas_sem_consenso")
    exp = PCSV.exportar(pacote, pasta_csv)
    volta = PCSV.carregar(pasta_csv)
    ida = {r["id"]: r for r in pacote["rows"]}
    vinda = {r["id"]: r for r in volta["rows"]}
    campos_perdidos: Counter = Counter()
    for i in set(ida) & set(vinda):
        for k in set(ida[i]) | set(vinda[i]):
            if json.dumps(ida[i].get(k), sort_keys=True, ensure_ascii=False) != \
                    json.dumps(vinda[i].get(k), sort_keys=True, ensure_ascii=False):
                campos_perdidos[k] += 1
    try:                                            # a tela de teste é montada aqui e nunca sai do GitHub
        html, _ = CF.montar_painel(volta)
        tela = "montada" if html else "vazia"
    except Exception as e:
        tela = "recusada: " + type(e).__name__
    eventos = Counter(e.get("tipo_evento") or e.get("type") or e.get("label") or "?" for e in volta.get("events") or [])
    return {"exportado": {k: v for k, v in exp.items() if k != "pasta"}, "retidas_sem_consenso": retidas,
            "ids_do_csv": sorted(vinda),
            "decisoes_no_banco": len(ida), "decisoes_no_csv": len(vinda),
            "so_no_banco": len(set(ida) - set(vinda)), "so_no_csv": len(set(vinda) - set(ida)),
            "campos_que_mudaram_na_ida_e_volta": dict(campos_perdidos),
            "tela_de_teste_a_partir_do_csv": tela, "tela_registros": len(volta["rows"]),
            "eventos_carregados": len(volta.get("events") or []), "eventos_por_tipo": dict(eventos),
            "por_mes_no_csv": dict(Counter(_mes(r.get("date")) for r in volta["rows"]))}


def principal(dados: Path) -> int:
    banco = dados / "observatorio.sqlite3"
    gravar = os.environ.get("GOOGLE_TOKEN") is not None
    if gravar:
        import diario_do_dia as D  # helpers de leitura/regravação no Drive (nuvem/teste)
        regravar = D._regravar_csv
    else:
        regravar = None
    relatorio: dict = {}

    inv = inventario(banco)
    relatorio["inventario"] = {m: {"edicoes": sum(1 for p in inv if p["data"][:7] == m),
                                   "por_tipo": dict(Counter(p["tipo"] for p in inv if p["data"][:7] == m)),
                                   "por_estado": dict(Counter(p["estado"] for p in inv if p["data"][:7] == m)),
                                   "paginas": sum(p["paginas"] or 0 for p in inv if p["data"][:7] == m),
                                   "bytes": sum(p["bytes"] or 0 for p in inv if p["data"][:7] == m),
                                   "datas": len({p["data"] for p in inv if p["data"][:7] == m}),
                                   "decisoes_lidas": sum(p["decisoes_lidas"] for p in inv if p["data"][:7] == m)}
                               for m in MESES}
    for p in inv:   # SHA-256 e números da edição são dado público do Diário
        print("EDICAO " + json.dumps({k: p[k] for k in ("data", "tipo", "ordem", "estado", "sha256", "status_http",
                                                         "bytes", "paginas", "integridade", "decisoes_lidas")},
                                     ensure_ascii=True), flush=True)

    lidas = [P._linha(r) for r in P._decisoes(banco)]
    lidas = [r for r in lidas if _mes(r[0]) in MESES]
    relatorio["releitura_A"] = {m: dict(Counter(r[7] or "(vazio)" for r in lidas if _mes(r[0]) == m)) for m in MESES}

    with tempfile.TemporaryDirectory() as t:
        pasta = Path(t) / "painel-csv"
        try:
            relatorio["versao_B_csv"] = pacote_csv(dados, pasta)
            ids_b = set(relatorio["versao_B_csv"].pop("ids_do_csv"))
            ids_a = {str(r[13]) for r in lidas}
            relatorio["A_x_B"] = {"ids_em_A_e_no_csv": len(ids_a & ids_b), "ids_so_em_A": len(ids_a - ids_b),
                                  "ids_so_no_csv": len(ids_b - ids_a)}
            arquivos = {a: (pasta / a).read_text(encoding="utf-8-sig") for a in os.listdir(pasta)}
        except Exception as e:      # o tipo do erro vai para o registro; a mensagem pode conter dados
            relatorio["versao_B_csv"] = {"falhou": type(e).__name__}
            arquivos = {}

        if regravar:
            regravar(NOMES["inventario"], [list(inv[0].keys())] + [list(p.values()) for p in inv] if inv else [["vazio"]])
            regravar(NOMES["releitura"], [P.COLUNAS] + lidas)
            for chave, arq in (("csv_decisoes", "decisoes.csv"), ("csv_atos", "atos.csv"), ("csv_eventos", "eventos.csv"),
                               ("csv_evidencias", "evidencias.csv"), ("csv_manifesto", "manifesto.csv")):
                if arq in arquivos:
                    linhas = list(csv.reader(io.StringIO(arquivos[arq]), delimiter=";"))
                    regravar(NOMES[chave], linhas)
            publicada = D._publicada()
            publicada = [p for p in publicada if _mes(p[0]) in MESES]
            saida, resumo = comparar(lidas, publicada)
            regravar(NOMES["comparacao"], saida)
            relatorio["comparacao_A_com_o_painel"] = resumo
            placar = [["Mês", "Medida", "Valor"]]
            for parte, conteudo in relatorio.items():
                for m, v in (conteudo.items() if isinstance(conteudo, dict) else []):
                    placar.append([m, parte, json.dumps(v, ensure_ascii=False)])
            regravar(NOMES["placar"], placar)
    print("RELATORIO " + json.dumps(relatorio, ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal(Path(sys.argv[1])))
