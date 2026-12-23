"""Excel mestre de auditoria → CSVs versionados → paridade por ID e campo (rodada de teste, 18/12/2026).

Fluxo (uma única direção, sem atalhos):
  base da rodada (observatorio.sqlite3)  →  mestre.xlsx  →  REABERTO  →  CSVs (um por aba) + manifesto.json
  e, separado, o pacote do painel (publico.json, só decisões confirmadas)  →  painel.csv  (única entrada da réplica).

O Excel é para conferência; os CSVs saem do Excel REABERTO (não da base), e a paridade compara base × Excel × CSV
campo a campo pelo ID. Contém dados nominais publicados no DOE: a pasta de saída é PRIVADA e não vai ao pacote/ZIP.

Uso:  python -m observatorio.operacao.mestre --dados <pasta da base> --saida <pasta privada>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sqlite3
from pathlib import Path


VERSAO = "mestre-2026.12.21-1"   # literal × normalizado, caderno, evidências, indicadores, metadados, dicionário

ABAS = {
    "inventario": """SELECT p.sha256 AS id, substr(p.data_publicacao,1,10) AS data_publicacao, p.tipo AS tipo_publicacao,
        p.url AS url_oficial, l.situacao AS leitura, l.paginas, l.paginas_sem_texto, l.paginas_com_pendencia,
        l.numero_edicao, l.versao_leitor FROM publicacao p LEFT JOIN leitura l ON l.sha256 = p.sha256
        ORDER BY 2, 3, 1""",
    "atos": """SELECT a.id, substr(a.data_publicacao,1,10) AS data_publicacao, a.tipo, a.numero, a.sufixo, a.pagina,
        a.pagina_final, a.data_expediente, a.natureza, a.eixo, a.modalidade, a.condicao, a.grupo, a.grupo_expressao,
        a.subcategoria, a.resultado, a.vinculo, a.pendencias, a.versao_regras, a.sha256
        FROM ato a WHERE a.gerencia = 'GEDIV' ORDER BY 2, a.pagina, a.numero""",
    "decisoes": """SELECT d.id, d.ato_id, substr(a.data_publicacao,1,10) AS data_publicacao, a.numero AS resenha,
        a.sufixo, d.pagina, a.natureza, a.eixo, a.modalidade, a.subcategoria, a.grupo, d.processo, d.servidor,
        d.matricula, d.cargo, d.lotacao, d.resultado, d.detalhe, d.validacao, d.vigente,
        (SELECT c.situacao FROM consenso c WHERE c.decisao_id = d.id) AS conferencia_leituras,
        a.natureza AS natureza_do_ato, d.representada_por,
        CASE WHEN a.natureza = 'ORIGINAL' AND d.vigente = 1 THEN 'SIM' ELSE 'NAO' END AS conta_como_decisao,
        COALESCE(json_extract(d.detalhe,'$.nivel_anterior'), json_extract(d.detalhe,'$.classe_anterior')) AS nivel_ou_classe_de,
        COALESCE(json_extract(d.detalhe,'$.nivel_atual'), json_extract(d.detalhe,'$.classe_posterior')) AS nivel_ou_classe_para,
        COALESCE(json_extract(d.detalhe,'$.nivel_anterior_estado'), json_extract(d.detalhe,'$.classe_anterior_estado'),
                 CASE WHEN a.eixo = 'PROGRESSAO' AND COALESCE(json_extract(d.detalhe,'$.nivel_anterior'), json_extract(d.detalhe,'$.classe_anterior')) IS NOT NULL THEN 'LIDO' END,
                 CASE WHEN a.eixo <> 'PROGRESSAO' THEN 'NAO_SE_APLICA' END) AS estado_de,
        COALESCE(json_extract(d.detalhe,'$.nivel_atual_estado'), json_extract(d.detalhe,'$.classe_posterior_estado'),
                 CASE WHEN a.eixo = 'PROGRESSAO' AND COALESCE(json_extract(d.detalhe,'$.nivel_atual'), json_extract(d.detalhe,'$.classe_posterior')) IS NOT NULL THEN 'LIDO' END,
                 CASE WHEN a.eixo <> 'PROGRESSAO' THEN 'NAO_SE_APLICA' END) AS estado_para,
        p.url || '#page=' || d.pagina AS link_pagina_oficial, d.sha256,
        substr(d.sha256,1,16) AS caderno_id,
        COALESCE(d.processo, CASE WHEN json_type(d.detalhe,'$.processo_impresso') = 'object' THEN json_extract(d.detalhe,'$.processo_impresso.texto') ELSE json_extract(d.detalhe,'$.processo_impresso') END) AS processo_literal,
        CASE WHEN d.processo GLOB '[A-Z]*-[A-Z]*-[0-9][0-9][0-9][0-9]/[0-9]*' THEN d.processo END AS processo_normalizado,
        json_extract(d.detalhe,'$.numero_documento_impresso') AS documento_literal,
        CASE WHEN d.processo IS NOT NULL AND d.processo <> '' THEN 'LIDO'
             WHEN json_extract(d.detalhe,'$.numero_documento_impresso') IS NOT NULL THEN 'NAO_PUBLICADO'
             ELSE 'PENDENTE_DE_LEITURA' END AS estado_processo,
        json_extract(d.detalhe,'$.nivel_publicado') AS nivel_literal_publicado
        FROM decisao d JOIN ato a ON a.id = d.ato_id LEFT JOIN publicacao p ON p.sha256 = d.sha256
        WHERE a.gerencia = 'GEDIV' ORDER BY 3, d.pagina, a.numero, d.rowid""",
    "evidencias": """SELECT d.id AS decisao_id, d.ato_id, substr(d.sha256,1,16) AS caderno_id, d.sha256,
        d.pagina, p.url || '#page=' || d.pagina AS link_pagina_oficial, p.url AS link_contingencia,
        'recortes/' || d.id || '.jpg' AS referencia_imagem_temporaria, 'cópia de teste privada; não é arquivo do CSV' AS validade
        FROM decisao d JOIN ato a ON a.id = d.ato_id LEFT JOIN publicacao p ON p.sha256 = d.sha256
        WHERE a.gerencia = 'GEDIV' ORDER BY d.sha256, d.pagina, d.rowid""",
    # 20/12/2026 (caso 022 → 007): o vínculo provado por pares vive na base de forma estruturada (decisões da
    # republicação com vigente = 0 e representada_por = decisão do ato original sugerido). A aba antes só mostrava
    # o estado de VALIDAÇÃO HUMANA (SUGERIDO, regra REG-606) e escondia a prova. Agora as duas coisas aparecem
    # separadas, calculadas da base; nenhum estado é trocado.
    "eventos": """SELECT x.*, CASE WHEN x.tipo <> 'REPUBLICACAO' THEN 'NAO_SE_APLICA'
            WHEN x.ato_sugerido_id IS NOT NULL AND x.linhas_republicadas > 0
                 AND x.pares_comprovados = x.linhas_republicadas AND x.linhas_sem_par = 0 THEN 'COMPROVADO_POR_PARES'
            ELSE 'SEM_PROVA' END AS vinculo_por_pares,
        CASE WHEN x.ato_sugerido_id IS NOT NULL AND x.pares_comprovados = x.linhas_republicadas
             AND x.linhas_republicadas > 0 THEN x.ato_sugerido_id END AS ato_original_comprovado
        FROM (SELECT e.id, substr(e.data_publicacao,1,10) AS data_publicacao, e.tipo, e.subtipo, e.pagina,
        e.modificador, e.resenhas_citadas, e.processos_citados, e.vinculo, e.ato_original_id,
        e.estado AS estado, e.ato_sugerido_id, e.fundamento, e.sha256,
        (SELECT COUNT(*) FROM decisao r WHERE r.ato_id = e.ato_id) AS linhas_republicadas,
        (SELECT COUNT(*) FROM decisao r JOIN decisao o ON o.id = r.representada_por
          WHERE r.ato_id = e.ato_id AND r.vigente = 0 AND o.ato_id = e.ato_sugerido_id) AS pares_comprovados,
        -- 21/12/2026 (009 de 07/01): uma regra só com a aba de decisões. decisoes_novas = linhas do ato do evento que
        -- contam como decisão (mesma regra de conta_como_decisao: ato ORIGINAL e vigente); numa republicação é sempre 0.
        -- linhas_sem_par = linhas da republicação ainda sem par com o original (PENDENTE_VINCULACAO): guardadas, não contam.
        (SELECT COUNT(*) FROM decisao r JOIN ato ra ON ra.id = r.ato_id
          WHERE r.ato_id = e.ato_id AND ra.natureza = 'ORIGINAL' AND r.vigente = 1) AS decisoes_novas,
        (SELECT COUNT(*) FROM decisao r WHERE r.ato_id = e.ato_id AND r.vigente = 1) AS linhas_sem_par
        FROM evento e) x ORDER BY 2, x.pagina""",
    "exclusoes": """SELECT f.id, substr(f.data_publicacao,1,10) AS data_publicacao, f.tipo, f.numero, f.pagina,
        f.titulo, f.motivo, f.vinculo, f.sha256 FROM fora_escopo f ORDER BY 2, f.pagina""",
    "outras_licencas": """SELECT o.id, o.data_publicacao, o.resenha, o.pagina, o.subtipo, o.rotulo_publicado,
        o.situacao, o.regime, o.dias, o.inicio, o.termino, o.matricula, o.registro, o.coluna_regime, o.pendencias, o.sha256
        FROM outra_licenca o ORDER BY 2, 4, 1""",
}


def _ler_base(banco: Path) -> dict[str, tuple[list[str], list[list]]]:
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    tabelas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    saida = {}
    try:
        for aba, sql in ABAS.items():
            if aba == "outras_licencas" and "outra_licenca" not in tabelas:
                saida[aba] = (["id"], [])
                continue
            cur = con.execute(sql)
            cols = [c[0] for c in cur.description]
            saida[aba] = (cols, [["" if v is None else v for v in r] for r in cur.fetchall()])
        # retenções: decisões que não saem como certas (pendência do leitor ou conferência entre leituras não confirmada)
        cols, linhas = saida["decisoes"]
        i_det, i_conf = cols.index("detalhe"), cols.index("conferencia_leituras")
        ret = []
        for l in linhas:
            pend = (json.loads(l[i_det] or "{}") or {}).get("pendencias") or []
            if pend or l[i_conf] != "CONFIRMADA":
                ret.append([l[0], l[cols.index("data_publicacao")], l[cols.index("pagina")], l[i_conf] or "SEM_CONFERENCIA",
                            "; ".join(pend)])
        saida["retencoes"] = (["id", "data_publicacao", "pagina", "conferencia_leituras", "pendencias_do_leitor"], ret)
        saida["indicadores"] = _indicadores(cols, linhas)
        saida["metadados"] = (["id", "valor"], [
            ["versao_mestre", VERSAO],
            ["versao_regras", ";".join(sorted({r[0] for r in con.execute("SELECT DISTINCT versao_regras FROM ato") if r[0]}))],
            ["base_sha256", hashlib.sha256(Path(banco).read_bytes()).hexdigest()],
            ["periodo", "{} a {}".format(*con.execute("SELECT MIN(substr(data_publicacao,1,10)), MAX(substr(data_publicacao,1,10)) FROM publicacao").fetchone())],
            ["filtro", "gerencia = GEDIV; todas as naturezas; conta_como_decisao separa originais vigentes"],
            ["fonte", "Diário Oficial da Paraíba (A União); sem CGE"],
            ["regra_conferencia_leituras", _versao_conferencia()],
        ])
        saida["dicionario"] = _dicionario(con, saida)
    finally:
        con.close()
    return saida


_CHAVES = {("inventario", "id"): "PK (SHA-256 do caderno)", ("atos", "id"): "PK", ("decisoes", "id"): "PK (Código da decisão)",
           ("decisoes", "ato_id"): "FK atos.id", ("evidencias", "decisao_id"): "PK/FK decisoes.id", ("evidencias", "ato_id"): "FK atos.id",
           ("eventos", "id"): "PK", ("eventos", "ato_original_id"): "FK atos.id (só com validação humana)",
           ("eventos", "ato_sugerido_id"): "FK atos.id", ("eventos", "ato_original_comprovado"): "FK atos.id (prova por pares)", ("exclusoes", "id"): "PK",
           ("outras_licencas", "id"): "PK", ("retencoes", "id"): "PK/FK decisoes.id", ("indicadores", "id"): "PK",
           ("metadados", "id"): "PK", ("decisoes", "caderno_id"): "FK inventario.id (16 primeiros)", ("decisoes", "representada_por"): "FK decisoes.id"}
_ORIGEM_TAB = {"inventario": ("publicacao", "leitura"), "atos": ("ato",), "decisoes": ("decisao", "ato", "publicacao"),
               "evidencias": ("decisao", "publicacao"), "eventos": ("evento",), "exclusoes": ("fora_escopo",),
               "outras_licencas": ("outra_licenca",)}


def _versao_conferencia() -> str:
    from . import concordancia as K
    return f"{K.VERSAO}+{getattr(K, 'VERSAO_REGIAO_IMAGEM', '')}"


def _indicadores(cols, linhas):
    """Indicadores calculados das LINHAS da aba decisoes (nada digitado)."""
    i = {c: cols.index(c) for c in ("conta_como_decisao", "eixo", "resultado", "conferencia_leituras", "modalidade")}
    from collections import Counter
    conta = [l for l in linhas if l[i["conta_como_decisao"]] == "SIM"]
    out = [["linhas_aba_decisoes", str(len(linhas))], ["conta_como_decisao", str(len(conta))]]
    for chave, n in sorted(Counter((l[i["eixo"]], l[i["resultado"]]) for l in conta).items()):
        out.append([f"conta_como_decisao|{chave[0]}|{chave[1]}", str(n)])
    for chave, n in sorted(Counter(l[i["conferencia_leituras"]] or "SEM_CONFERENCIA" for l in conta).items()):
        out.append([f"conferencia_leituras|{chave}", str(n)])
    return ["id", "valor"], out


def _dicionario(con, saida):
    """Dicionário explícito: aba, campo, tipo observado, origem (coluna real do esquema ou DERIVADO), nulável, chave."""
    esquema = {t: {r[1]: r[2] for r in con.execute(f"PRAGMA table_info({t})")}
               for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    linhas = []
    for aba, (cols, dados) in saida.items():
        for j, c in enumerate(cols):
            vals = [l[j] for l in dados]
            vazios = sum(1 for v in vals if v in ("", None))
            tipos = {type(v).__name__ for v in vals if v not in ("", None)}
            tipo = "inteiro" if tipos == {"int"} else "decimal" if tipos <= {"int", "float"} and tipos else "texto"
            origem = next((f"{tb}.{c}" for tb in _ORIGEM_TAB.get(aba, ()) if c in esquema.get(tb, {})), "DERIVADO")
            linhas.append([f"{aba}.{c}", aba, c, tipo + " (gravado como texto)", origem, "SIM" if vazios else "NAO",
                           str(vazios), _CHAVES.get((aba, c), "")])
    return ["id", "aba", "campo", "tipo", "origem", "nulavel", "vazios", "chave"], linhas


def _texto(v) -> str:
    return "" if v is None else str(v)


def gerar(dados: Path, saida: Path) -> dict:
    from openpyxl import Workbook, load_workbook
    saida.mkdir(parents=True, exist_ok=True)
    modelo = _ler_base(Path(dados) / "observatorio.sqlite3")
    wb = Workbook()
    wb.remove(wb.active)
    for aba, (cols, linhas) in modelo.items():
        ws = wb.create_sheet(aba)
        ws.append(cols)
        for l in linhas:
            ws.append([_texto(v) for v in l])                 # tudo como texto: zero à esquerda e datas preservados
    xlsx = saida / "mestre.xlsx"
    wb.save(xlsx)

    reaberto = load_workbook(xlsx, read_only=True, data_only=True)
    manifesto = {"versao": VERSAO, "excel": {"arquivo": xlsx.name, "sha256": hashlib.sha256(xlsx.read_bytes()).hexdigest()},
                 "csv": {}, "paridade": {}}
    for aba, (cols, linhas) in modelo.items():
        ws = reaberto[aba]
        excel = [[_texto(c) for c in r] for r in ws.iter_rows(values_only=True)]
        cab, corpo = excel[0], excel[1:]
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";", lineterminator="\n")
        w.writerow(cab)
        w.writerows(corpo)
        dados_csv = buf.getvalue().encode("utf-8")
        (saida / f"{aba}.csv").write_bytes(dados_csv)
        relido = list(csv.reader(io.StringIO(dados_csv.decode("utf-8")), delimiter=";"))
        # paridade campo a campo pelo ID: base (modelo) × Excel reaberto × CSV relido
        base = {_texto(l[0]): [_texto(v) for v in l] for l in linhas}
        exc = {r[0]: r for r in corpo}
        csvd = {r[0]: r for r in relido[1:]}
        dif = sum(1 for k in base for j in range(len(cols))
                  if not (base[k][j] == (exc.get(k) or [None] * len(cols))[j] == (csvd.get(k) or [None] * len(cols))[j]))
        manifesto["csv"][aba] = {"arquivo": f"{aba}.csv", "colunas": cab, "linhas": len(corpo),
                                 "sha256": hashlib.sha256(dados_csv).hexdigest()}
        manifesto["paridade"][aba] = {"ids_base": len(base), "ids_excel": len(exc), "ids_csv": len(csvd),
                                      "ids_unicos": len(base) == len(linhas), "cabecalho_igual": cab == cols and relido[0] == cols,
                                      "campos_divergentes": dif}
    reaberto.close()
    (saida / "manifesto.json").write_text(json.dumps(manifesto, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifesto


def painel_csv(pacote: dict, destino: Path) -> dict:
    """Pacote do painel (publico.json) → painel.csv, a ÚNICA entrada da réplica. Campos aninhados em JSON."""
    rows = pacote.get("rows") or []
    cols = sorted({k for r in rows for k in r}) or ["id"]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\n")
    w.writerow(cols)
    for r in rows:
        w.writerow([json.dumps(r[c], ensure_ascii=False) if isinstance(r.get(c), (dict, list)) else
                    ("" if r.get(c) is None else ("true" if r.get(c) is True else "false" if r.get(c) is False else r.get(c)))
                    for c in cols])
    destino.write_bytes(buf.getvalue().encode("utf-8"))
    meta = {k: v for k, v in pacote.items() if k != "rows"}
    destino.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return {"linhas": len(rows), "colunas": cols, "sha256": hashlib.sha256(destino.read_bytes()).hexdigest()}


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dados", required=True)
    ap.add_argument("--saida", required=True)
    a = ap.parse_args(argv)
    m = gerar(Path(a.dados), Path(a.saida))
    print(json.dumps({"paridade": m["paridade"], "linhas": {k: v["linhas"] for k, v in m["csv"].items()}}, ensure_ascii=False, indent=1))
    iguais = all(p["ids_unicos"] and p["cabecalho_igual"] and not p["campos_divergentes"] for p in m["paridade"].values())
    return 0 if iguais else 1       # CC-20: a diferença era contada, mas o comando terminava como certo


if __name__ == "__main__":
    raise SystemExit(principal())
