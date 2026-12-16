"""Teste na nuvem: o Diário de um dia, do download até o formato do painel, comparado com o painel (sem publicar).

Roda DEPOIS da leitura de teste (base de teste "teste-nuvem-estado.tar.gz"), no mesmo processo do GitHub:
  1. baixa a base de teste e mostra, só em números, como a edição do dia chegou (estado, bytes, páginas, SHA-256,
     caminho e resposta HTTP do download);
  2. gera as linhas dessa edição no mesmo formato da aba Publicada do painel e grava num CSV PRIVADO já criado
     no Drive dela (o robô não cria arquivos: só regrava um arquivo existente, pelo nome);
  3. compara a releitura de teste com o que o painel mostra (aba Publicada da planilha "PAINEL - dados publicados
     GEDIV", só leitura), nas datas que as duas têm, e grava o detalhe num segundo CSV privado.

Nada é publicado; a planilha do painel, a planilha mãe e a base de produção só são LIDAS. Nenhum PDF vai para o
Drive. O registro público mostra só contagens, datas, páginas e o SHA-256 da edição (dado público do Diário).

    python nuvem/teste/diario_do_dia.py 2026-12-15
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
import urllib.parse
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))

import estado  # noqa: E402
from observatorio.operacao import planilha_painel as P  # noqa: E402

BASE_TESTE = "teste-nuvem-estado.tar.gz"
PLANILHA_DO_PAINEL = "PAINEL - dados publicados GEDIV.xlsx"
CAMPOS = {"Nome": 4, "Grupo": 6, "Eixo": 7, "Tipo": 8, "Resultado": 9, "Classe ou nível anterior": 10,
          "Classe ou nível novo": 11}


def _id_por_nome(nome: str) -> str:
    q = f"name = '{nome}' and trashed = false and mimeType != 'application/vnd.google-apps.folder'"
    url = estado.API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                                     "includeItemsFromAllDrives": "true"})
    with estado._pedir(url) as r:
        achados = json.loads(r.read()).get("files", [])
    if len(achados) != 1:
        raise estado.ErroEstado(f"esperado 1 arquivo com o nome combinado, encontrados {len(achados)}")
    return achados[0]["id"]


def _baixar_base(nome: str, pasta: Path) -> None:
    estado.NOME_NO_DRIVE = nome
    estado.baixar(pasta)


def _regravar_csv(nome: str, linhas: list[list]) -> None:
    texto = io.StringIO()
    csv.writer(texto, delimiter=";").writerows(linhas)
    dados = ("﻿" + texto.getvalue()).encode("utf-8")
    with estado._pedir(f"{estado.UPLOAD}/{_id_por_nome(nome)}?uploadType=media&supportsAllDrives=true",
                       metodo="PATCH", dados=dados, cabecalhos={"Content-Type": "text/csv"}) as r:
        r.read()


def _edicoes(banco: Path, dia: str) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        pubs = [dict(r) for r in con.execute(
            "SELECT id, tipo, ordem, estado, sha256, tentativas FROM publicacao WHERE substr(data_publicacao,1,10) = ? "
            "ORDER BY ordem, id", (dia,))]
        for p in pubs:
            d = con.execute("SELECT transporte, status_http, bytes, paginas, integridade, resultado, iniciado_em "
                            "FROM download WHERE publicacao_id = ? ORDER BY id DESC LIMIT 1", (p["id"],)).fetchone()
            p["download"] = dict(d) if d else None
            p["decisoes"] = con.execute(
                "SELECT COUNT(*) FROM decisao d WHERE d.vigente = 1 AND d.sha256 = ?", (p["sha256"],)).fetchone()[0] \
                if p["sha256"] else 0
    return pubs


def _chave(data, resenha, matricula) -> tuple:
    return (str(data or "")[:10], str(resenha or "").strip(), re.sub(r"\D", "", str(matricula or "")))


def _publicada() -> list[list]:
    import openpyxl
    with estado._pedir(f"{estado.API}/{_id_por_nome(PLANILHA_DO_PAINEL)}?alt=media&supportsAllDrives=true") as r:
        livro = openpyxl.load_workbook(io.BytesIO(r.read()), read_only=True, data_only=True)
    linhas = [list(x) for x in livro["Publicada"].iter_rows(values_only=True)]
    return linhas[1:] if linhas and linhas[0] and linhas[0][0] == "Data" else linhas


def _norm(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip().upper()


def principal(dia: str, nome_csv_dia: str, nome_csv_comparacao: str) -> int:
    with tempfile.TemporaryDirectory() as tmp:
        teste = Path(tmp) / "teste"
        _baixar_base(BASE_TESTE, teste)
        banco = teste / estado.BANCO

        # 1) como a edição do dia chegou (só números e o SHA-256, que é dado público do Diário)
        eds = _edicoes(banco, dia)
        print(f"EDICAO_DO_DIA {dia}: {len(eds)} publicação(ões) listada(s) na base de teste", flush=True)
        for p in eds:
            d = p["download"] or {}
            print("EDICAO " + json.dumps({"tipo": p["tipo"], "ordem": p["ordem"], "estado": p["estado"],
                                          "tentativas": p["tentativas"], "sha256": p["sha256"],
                                          "transporte": d.get("transporte"), "status_http": d.get("status_http"),
                                          "bytes": d.get("bytes"), "paginas": d.get("paginas"),
                                          "integridade": d.get("integridade"), "resultado": d.get("resultado"),
                                          "baixado_em": d.get("iniciado_em"), "decisoes_lidas": p["decisoes"]},
                                         ensure_ascii=True), flush=True)

        # 2) as decisões do dia no formato da aba Publicada (CSV privado no Drive dela)
        todas = [P._linha(r) for r in P._decisoes(banco)]
        do_dia = [r for r in todas if str(r[0])[:10] == dia]
        _regravar_csv(nome_csv_dia, [P.COLUNAS] + do_dia)
        print(f"CSV_DO_DIA: {len(do_dia)} decisão(ões) de {dia} gravadas no CSV privado do Drive", flush=True)
        print("CSV_DO_DIA_POR_EIXO " + json.dumps(dict(Counter(r[7] or "(vazio)" for r in do_dia)), ensure_ascii=True),
              flush=True)

        # 3) releitura de teste x o que o painel mostra, nas datas que as duas têm
        publicada = _publicada()
        datas_teste = {str(r[0])[:10] for r in todas}
        janela = sorted(datas_teste)  # inclui o próprio dia: compara assim que o painel tiver as linhas dele
        por_chave: dict[tuple, list[list]] = {}
        for r in todas:
            por_chave.setdefault(_chave(r[0], r[1], r[5]), []).append(r)
        saida = [["Data", "Resenha", "Página", "Código da decisão no painel", "Situação", "Campos diferentes"]]
        placar: Counter = Counter()
        campos_dif: Counter = Counter()
        for pub in publicada:
            data = str(pub[0] or "")[:10]
            if data not in janela:
                continue
            achados = por_chave.get(_chave(pub[0], pub[1], pub[5]), [])
            if not achados:
                situacao, dif = "não achada na releitura", []
            else:
                melhor = min(achados, key=lambda t: sum(_norm(t[i]) != _norm(pub[i]) for i in CAMPOS.values()))
                dif = [c for c, i in CAMPOS.items() if _norm(melhor[i]) != _norm(pub[i])]
                situacao = "igual" if not dif else "diferente"
            placar[situacao] += 1
            campos_dif.update(dif)
            saida.append([data, pub[1], pub[3], pub[13] if len(pub) > 13 else "", situacao, ", ".join(dif)])
        chaves_pub = {_chave(p[0], p[1], p[5]) for p in publicada if str(p[0] or "")[:10] in janela}
        so_teste = sum(1 for r in todas if str(r[0])[:10] in janela and _chave(r[0], r[1], r[5]) not in chaves_pub)
        _regravar_csv(nome_csv_comparacao, saida)
        print("COMPARACAO_COM_O_PAINEL " + json.dumps({
            "datas_comparadas": len(janela), "primeira": janela[0] if janela else None,
            "ultima": janela[-1] if janela else None, "linhas_do_painel": sum(placar.values()),
            "iguais": placar["igual"], "diferentes": placar["diferente"],
            "nao_achadas_na_releitura": placar["não achada na releitura"],
            "lidas_no_teste_e_fora_do_painel": so_teste,
            "campos_diferentes": dict(campos_dif)}, ensure_ascii=True), flush=True)
        do_dia_painel = [p for p in publicada if str(p[0] or "")[:10] == dia]
        chaves_dia = {_chave(r[0], r[1], r[5]) for r in do_dia}
        iguais_dia = sum(1 for l in saida[1:] if l[0] == dia and l[4] == "igual")
        print("DIA_NO_PAINEL " + json.dumps({"dia": dia, "linhas_no_painel": len(do_dia_painel),
              "linhas_na_releitura": len(do_dia), "iguais": iguais_dia,
              "da_releitura_fora_do_painel": sum(1 for k in chaves_dia if k not in {_chave(p[0], p[1], p[5]) for p in do_dia_painel})},
              ensure_ascii=True), flush=True)
    return 0


if __name__ == "__main__":
    dia = sys.argv[1] if len(sys.argv) > 1 else "2026-12-15"
    sys.exit(principal(dia, f"{dia} - TESTE nuvem - Diário do dia no formato do painel.csv",
                       f"{dia} - TESTE nuvem - releitura comparada com o painel.csv"))
