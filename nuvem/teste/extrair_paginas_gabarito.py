"""TESTE (04/12/2026, pedido dela: testar 3 melhorias de leitura sem tocar no robô).

Só LÊ a base real (nunca regrava). Separa, das edições que têm linhas que ela conferiu (SIM ou NÃO), o texto das
páginas já guardado na base e as decisões que o robô tirou delas, e grava esse pacote no arquivo
"teste-3-melhorias-paginas.json.gz", que já existe na pasta dela no Drive (só o conteúdo é trocado).
Com esse pacote, as melhorias são medidas fora do GitHub, sem baixar nenhum Diário e sem chamar a porta.

O registro do GitHub é público: aqui só saem contagens.
"""
from __future__ import annotations

import gzip
import json
import sqlite3
import sys
import tempfile
import urllib.parse
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
sys.path.insert(0, str(RAIZ / "nuvem" / "teste"))
import estado  # noqa: E402
import comparar_leitura as CL  # noqa: E402

ARQUIVO = "teste-3-melhorias-paginas.json.gz"


def _id_no_drive(nome: str) -> str | None:
    q = f"name = '{nome}' and trashed = false"
    url = estado.API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                                     "includeItemsFromAllDrives": "true"})
    with estado._pedir(url) as r:
        achados = json.loads(r.read()).get("files", [])
    return achados[0]["id"] if len(achados) == 1 else None


def principal() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        dados = Path(tmp) / "dados"
        estado.baixar(dados)                       # só leitura: esta base NUNCA é regravada por este teste
        gab = CL._gabarito(dados)
        ids = {l.get("ID_Decisao", "") for l, _ in gab}
        pacote = {"gabarito": [], "decisoes": [], "edicoes": {}}
        for l, certos in gab:
            pacote["gabarito"].append({"id": l.get("ID_Decisao", ""), "resposta": l.get("Resposta"),
                                       "certos": certos, "linha": {k: str(v) for k, v in l.items() if v is not None}})
        with closing(sqlite3.connect(dados / estado.BANCO)) as con:
            con.row_factory = sqlite3.Row
            colunas_ato = {r[1] for r in con.execute("PRAGMA table_info(ato)")}
            extra = ", ".join(f"a.{c} AS ato_{c}" for c in ("numero", "eixo", "modalidade", "subcategoria", "grupo",
                                                           "data_publicacao", "pagina", "pagina_final", "tipo")
                              if c in colunas_ato)
            shas = set()
            for i in sorted(ids):
                r = con.execute(f"SELECT d.*, {extra} FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.id = ?",
                                (i,)).fetchone()
                if r is not None:
                    shas.add(r["sha256"])
            for sha in sorted(shas):
                pags = con.execute("SELECT numero, texto, metodo, colunas FROM pagina WHERE sha256 = ? ORDER BY numero",
                                   (sha,)).fetchall()
                ed = con.execute("SELECT data_edicao, numero_edicao FROM leitura WHERE sha256 = ?", (sha,)).fetchone()
                pacote["edicoes"][sha] = {"data": ed["data_edicao"] if ed else None,
                                          "paginas": [[p["numero"], p["texto"], p["metodo"], p["colunas"]] for p in pags]}
                for r in con.execute(f"SELECT d.*, {extra} FROM decisao d JOIN ato a ON a.id = d.ato_id "
                                     "WHERE d.sha256 = ?", (sha,)):
                    pacote["decisoes"].append({k: r[k] for k in r.keys()})
        print(f"TESTE: {len(gab)} linhas conferidas com valor; {len(shas)} edições; "
              f"{sum(len(e['paginas']) for e in pacote['edicoes'].values())} páginas com texto; "
              f"{len(pacote['decisoes'])} decisões dessas edições", flush=True)
        saida = Path(tmp) / ARQUIVO
        saida.write_bytes(gzip.compress(json.dumps(pacote, ensure_ascii=False, default=str).encode("utf-8"), 9))
        print(f"TESTE: pacote com {saida.stat().st_size / 1_048_576:.1f} MB", flush=True)
        alvo = _id_no_drive(ARQUIVO)
        if not alvo:
            print("TESTE: arquivo do pacote não achado (ou repetido) no Drive; nada gravado", flush=True)
            return 3
        estado.gravar_conteudo(alvo, saida)
        print("TESTE: pacote gravado no Drive", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
