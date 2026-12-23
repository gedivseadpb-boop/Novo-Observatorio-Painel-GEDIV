"""Placar por edição e lista de lacunas para a conferência pela foto (sem nomes, matrículas nem processos).

Uso: placar_lacunas.py <dados> <acervo> <painel.csv> <fila-por-causa.csv> <saida> [--oficial planilha.xlsx] [--matriz matriz-31-datas.csv]

A referência externa é a planilha que alimenta o painel oficial (robô de produção). Ela NÃO é gabarito do Diário:
concordar com ela não prova acerto, e divergir não prova erro. Por isso o placar fala em "concorda com o oficial",
e toda divergência vai para a lista de lacunas, para conferência pela foto da página.

Saídas:
  placar-por-edicao.csv: uma linha por caderno, com decisões lidas, no painel de teste, retidas, campos lidos por OCR
    local, concordância com o oficial e o que só aparece de um lado.
  lacunas.csv: edição, página, metade da página (coluna), resenha, ID, campo, motivo e quem confere.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import re
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

CAMPOS_NIVEL = (("nivel_anterior", "classe_anterior"), ("nivel_atual", "classe_posterior"))


def _num(resenha) -> str:
    m = re.match(r"\s*0*(\d+)", str(resenha or ""))
    return m.group(1) if m else str(resenha or "")


def _so_digitos(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def _valor_oficial(v) -> str:
    return re.sub(r"^(N[ÍI]VEL|CLASSE)\s+", "", str(v or "").strip().upper())


def _oficial(caminho: Path) -> list[dict]:
    import openpyxl
    wb = openpyxl.load_workbook(caminho, read_only=True)
    it = wb["Entrada"].iter_rows(values_only=True)
    cab = next(it)
    linhas = [dict(zip(cab, r)) for r in it if r and r[0]]
    dt = lambda v: v.date().isoformat() if isinstance(v, datetime.datetime) else str(v)[:10]
    return [{**r, "Data": dt(r["Data"])} for r in linhas if dt(r["Data"]).startswith("2026-01")]


def _coluna(acervo_por_sha: dict, sha: str, pagina: int, processo: str, cache: dict) -> str:
    """Metade da página onde está a linha: pela camada de texto; sem ela, pelo OCR local da página."""
    caminho = acervo_por_sha.get(sha)
    alvo = _so_digitos(processo)
    if not caminho or len(alvo) < 5:
        return "não localizada"
    import pdfplumber
    from observatorio.leitura import ocr
    from observatorio.leitura import releitura_celula as R
    with pdfplumber.open(caminho) as pdf:
        pg = pdf.pages[pagina - 1]
        for w in pg.extract_words():
            if _so_digitos(w["text"]) == alvo:
                return "esquerda" if (w["x0"] + w["x1"]) / 2 < pg.width / 2 else "direita"
        im, d = R._pagina_ocr(pg, cache, f"{sha}|{pagina}")
        for i, t in enumerate(d["text"]):
            if _so_digitos(ocr.corrigir_serie_processo(t or "")) == alvo:
                return "esquerda" if d["left"][i] + d["width"][i] / 2 < im.width / 2 else "direita"
    return "não localizada"


def _coluna_do_numero(acervo_por_sha: dict, sha: str, pagina: int, numero: str) -> str:
    """Metade da página onde está impresso o nº do ato no CABEÇALHO (ex.: "RESENHA Nº 002/2026/GOCESP"): o número não
    pode estar colado a outro dígito ou barra (não casa dentro de "02/02/2026" nem de "015/2026"); entre as ocorrências,
    vale a que está na mesma linha da palavra RESENHA. Camada de texto primeiro; sem ela, OCR local."""
    caminho = acervo_por_sha.get(sha)
    n, a = (numero or "/").split("/")[:2]
    alvo = re.compile(rf"(?<![\d/]){'0*' + str(int(n)) if n.isdigit() else re.escape(n)}/{a}(?!\d)")
    if not caminho:
        return "não localizada"
    import pdfplumber
    from observatorio.leitura import releitura_celula as R

    def lado(x_centro, largura):
        return "esquerda" if x_centro < largura / 2 else "direita"

    with pdfplumber.open(caminho) as pdf:
        pg = pdf.pages[pagina - 1]
        ws = pg.extract_words()
        achados = [w for w in ws if alvo.search(w["text"])]
        if achados:
            no_cabecalho = [w for w in achados if any("RESENHA" in o["text"].upper() and abs(o["top"] - w["top"]) < 4
                                                       and o["x0"] < w["x0"] for o in ws)]
            w = (no_cabecalho or achados)[0]
            return lado((w["x0"] + w["x1"]) / 2, pg.width)
        im, d = R._pagina_ocr(pg, {}, f"{sha}|{pagina}")
        idx = [i for i, t in enumerate(d["text"]) if alvo.search(t or "")]
        if idx:
            cab = [i for i in idx if any("RESENHA" in (d["text"][o] or "").upper() and abs(d["top"][o] - d["top"][i]) < 12
                                         and d["left"][o] < d["left"][i] for o in range(len(d["text"])))]
            i = (cab or idx)[0]
            return lado(d["left"][i] + d["width"][i] / 2, im.width)
    return "não localizada"


def etapa_de_retencao(banco: Path) -> dict[str, str]:
    """Para cada decisão vigente fora de `confirmadas`, a 1ª etapa da MESMA cadeia de concordancia.confirmadas que a
    retirou (chama as funções do código, não reescreve regra). Confere no fim que a cadeia reproduz `confirmadas`."""
    from contextlib import closing
    from observatorio.operacao import checagem_painel, concordancia as K, duplicidade, gabarito_completo
    pasta = banco.parent
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        vigentes = {r[0] for r in con.execute("SELECT id FROM decisao WHERE vigente = 1")}
        ids, _, _ = K._avaliar(con)
        aprovadas = set(K.aprovadas_na_conferencia(pasta) or ())
        etapa = {i: "sem consenso das leituras" for i in vigentes - ids - aprovadas}
        ids = (ids | aprovadas) & vigentes
        passos = [("rejeitada na conferência", lambda s: K.rejeitadas_na_conferencia(pasta)),
                  ("diverge do gabarito conferido", lambda s: gabarito_completo.divergentes(pasta)),
                  ("checagem pelas listas oficiais (grupo/tipo/classe/nível)",
                   lambda s: set(checagem_painel.barradas(banco)) - aprovadas),
                  ("classificação incompleta", lambda s: set(checagem_painel.sem_classificacao(banco))),
                  ("trava da resenha: as fontes não confirmam o nº da resenha da linha",
                   lambda s: K._barradas_pela_resenha(con, s)),
                  ("duplicidade (mesma pessoa, ato mais novo)", lambda s: set(duplicidade.analisar(banco, s)["repetidas"]))]
        for nome, f in passos:
            fora = ids & set(f(ids) or ())
            for i in fora:
                etapa[i] = nome
            ids -= fora
    oficial = K.confirmadas(banco)
    if oficial is not None and ids != oficial:
        for i in (ids ^ oficial):
            etapa[i] = "etapa não identificada (cadeia não reproduziu confirmadas)"
    return etapa


def motivo_da_trava(vistas: dict, numero_ato: str) -> str:
    """Por que a trava da resenha segurou a linha: qual fonte atribuiu a linha a outro número (ou não a viu)."""
    from observatorio.operacao import concordancia as K
    alvo = K._num_resenha(numero_ato)
    fontes = {k: (vistas or {}).get(k, "") for k in ("leitor_principal", "ocr", "pypdf", "pdfium")}
    discordam = [f"{k}={v}" for k, v in fontes.items() if v and v != alvo and v != "INICIO"]
    inicio = [k for k, v in fontes.items() if v == "INICIO"]
    sem_texto = not fontes["pypdf"] and not fontes["pdfium"]
    partes = []
    if discordam:
        partes.append("a linha foi atribuída a outra resenha por " + ", ".join(discordam))
    if inicio and discordam:
        partes.append("para " + ", ".join(inicio) + " ela é continuação do ato da página anterior")
    if sem_texto:
        partes.append("a camada de texto do PDF não tem a linha (grade em imagem); só a foto confirma o nº")
    return "trava da resenha: " + ("; ".join(partes) or "as fontes não confirmam o nº da resenha")


MAPA_IDS = Path(__file__).resolve().parents[2] / "observatorio" / "gerencias" / "gediv" / "mapa_ids.json"


def carregar_mapa_ids(caminho: Path = MAPA_IDS) -> dict:
    """Código antigo → mudança registrada (só códigos). Arquivo ausente: mapa vazio."""
    if not Path(caminho).exists():
        return {}
    return {m["antes"]: m for m in json.load(open(caminho, encoding="utf-8"))["mudancas"]}


def motivo_do_id_antigo(codigo: str, mapa: dict, estados: dict) -> str | None:
    """Código do painel oficial que é um ID antigo nosso: diz para onde foi e em que estado está, sem migrar nada."""
    m = mapa.get(codigo)
    if not m:
        return None
    atuais = ", ".join(f"{x} ({estados.get(x, 'sem linha vigente')})" for x in m["depois"])
    return (f"só no painel oficial com ID antigo: hoje é {atuais}; mudou em {m['motivo']}; não migrar o código "
            "oficial; conferir pela foto se a linha deve contar")


def motivo_do_evento(ev: dict) -> str:
    base = f"{ev['tipo']}/{ev.get('subtipo')} em estado {ev['estado']}"
    if ev.get("ato_sugerido_id"):
        return f"{base}: vínculo sugerido, falta validação humana"
    return (f"{base}: original não localizado; {ev.get('linhas_sem_par') or 0} linhas guardadas sem contar como "
            "decisão nova, até achar o ato original ou decisão humana")


def principal(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("dados"); p.add_argument("acervo"); p.add_argument("painel"); p.add_argument("fila"); p.add_argument("saida")
    p.add_argument("--oficial"); p.add_argument("--matriz")
    a = p.parse_args(argv)
    saida = Path(a.saida); saida.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{Path(a.dados) / 'observatorio.sqlite3'}?mode=ro", uri=True); con.row_factory = sqlite3.Row
    acervo = {hashlib.sha256(x.read_bytes()).hexdigest(): x for x in Path(a.acervo).glob("*.pdf")}
    arquivo_de = {sha: p.name for sha, p in acervo.items()}
    painel = {r["id"] for r in csv.DictReader(open(a.painel, encoding="utf-8"), delimiter=";")}
    etapa = etapa_de_retencao(Path(a.dados) / "observatorio.sqlite3")
    fila = {r["decisao_id"]: r for r in csv.DictReader(open(a.fila, encoding="utf-8"), delimiter=";")}
    decs = [dict(r) for r in con.execute(
        "SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.resultado, d.detalhe, a.numero, a.data_publicacao, "
        "a.natureza, a.eixo, a.grupo, a.modalidade, a.subcategoria, c.situacao FROM decisao d JOIN ato a ON a.id = d.ato_id "
        "LEFT JOIN consenso c ON c.decisao_id = d.id WHERE a.natureza = 'ORIGINAL' AND coalesce(d.vigente, 1) = 1")]
    ofi = _oficial(Path(a.oficial)) if a.oficial else []
    of_cod = {r["Código da decisão"]: r for r in ofi}
    of_chave = {(r["Data"], _num(r["Resenha"]), _so_digitos(r["Matrícula"])): r for r in ofi}
    usados_of = set()
    lac, cache = [], {}
    mapa_ids = carregar_mapa_ids()
    from observatorio.operacao import concordancia as K
    vistas_resenha = K._vistas(con)
    estados_atuais = {}
    for x in con.execute("SELECT d.id, a.natureza, e.subtipo, e.estado FROM decisao d JOIN ato a ON a.id = d.ato_id "
                         "LEFT JOIN evento e ON e.ato_id = a.id"):
        estados_atuais[x[0]] = f"{x[1]}/{x[2]} ({x[3]})" if x[3] else x[1]

    def lacuna(d, campo, motivo, quem="Dot, pela foto da página"):
        lac.append({"edicao": d["data_publicacao"][:10], "caderno": arquivo_de.get(d["sha256"], d["sha256"][:16]),
                    "pagina": d["pagina"], "coluna": _coluna(acervo, d["sha256"], int(d["pagina"]), d["processo"], cache),
                    "resenha": d["numero"], "decisao_id": d["id"], "campo": campo, "motivo": motivo, "quem_confere": quem})

    placar = defaultdict(lambda: defaultdict(int))
    for d in decs:
        e = (d["data_publicacao"][:10], arquivo_de.get(d["sha256"], d["sha256"][:16]))
        P = placar[e]; P["decisoes_lidas"] += 1
        det = json.loads(d["detalhe"] or "{}")
        no_painel = d["id"] in painel
        P["no_painel_de_teste" if no_painel else "retidas"] += 1
        if not no_painel:
            f = fila.get(d["id"], {})
            motivo = etapa.get(d["id"]) or "fora do escopo do painel (2 eixos; progressão com modalidade identificada)"
            if motivo == "sem consenso das leituras" and f.get("causa"):
                motivo += " — " + f["causa"].split(" (")[0]
            P["retida: " + motivo.split(" —")[0].split(":")[0]] += 1
            if motivo.startswith("trava da resenha"):
                motivo = motivo_da_trava(vistas_resenha.get(d["id"], {}), d["numero"])
            lacuna(d, f.get("campos") or "decisão", "retida fora do painel de teste: " + motivo)
        for campo, v in (det.get("releitura_celula") or {}).items():
            if isinstance(v, dict) and v.get("estado") == "LIDO_POR_OCR_LOCAL":
                P["campos_lidos_por_ocr"] += 1
                lacuna(d, campo, f"lido por OCR local ({det.get(campo)}); confirmar na foto")
        if not ofi:
            continue
        o = of_cod.get(d["id"]) or of_chave.get((d["data_publicacao"][:10], _num(d["numero"]), _so_digitos(d["matricula"])))
        if o is None:
            P["so_na_nossa"] += 1
            lacuna(d, "decisão", "só na nossa (não está na planilha do painel oficial): conferir se o ato é da GEDIV e se a linha existe")
            continue
        usados_of.add(id(o)); P["concordam_com_oficial"] += 1
        difs = []
        if str(o["Resultado"] or "").upper()[:6] != str(d["resultado"] or "").upper()[:6]:
            difs.append(("resultado", f"nossa {d['resultado']} × oficial {o['Resultado']}"))
        for (cn, cc), col in zip(CAMPOS_NIVEL, ("Classe ou nível anterior", "Classe ou nível novo")):
            nossa = det.get(cn) or det.get(cc) or ""
            oficial = _valor_oficial(o[col])
            if nossa != oficial:
                difs.append((cn if det.get(cn) or "NIVEL" in str(o[col]).upper() else cc,
                             f"nossa '{nossa or 'vazio'}' × oficial '{oficial or 'vazio'}'"))
        if difs:
            P["campo_diverge_do_oficial"] += 1
            for campo, motivo in difs:
                lacuna(d, campo, "diverge do painel oficial: " + motivo)
    excluidos = defaultdict(list)                     # o que o nosso robô viu e deixou de fora, por data e nº
    paginas_excluidas = defaultdict(set)
    for x in con.execute("SELECT data_publicacao, numero, pagina, motivo FROM fora_escopo"):
        excluidos[(x[0][:10], _num(x[1]))].append(f"p.{x[2]} {x[3]}")
        paginas_excluidas[(x[0][:10], _num(x[1]))].add(int(x[2]))
    republicacoes = defaultdict(list)
    for x in con.execute("SELECT data_publicacao, modificador, tipo, subtipo, estado FROM evento"):
        m = re.search(r"(\d+)\s*/", x[1] or "")
        republicacoes[(x[0][:10], _num(m.group(1) if m else ""))].append(f"{x[2]}/{x[3]} ({x[4]})")
    for o in ofi:
        if id(o) in usados_of:
            continue
        cad = next((nome for nome in arquivo_de.values() if "-".join(reversed(o["Data"].split("-"))) in nome), "—")
        e = next((k for k in placar if k[0] == o["Data"]), (o["Data"], cad))
        placar[e]["so_no_oficial"] += 1
        chave = (o["Data"], _num(o["Resenha"]))
        antigo = motivo_do_id_antigo(o["Código da decisão"], mapa_ids, estados_atuais)
        if antigo:
            motivo = antigo
        elif republicacoes.get(chave):
            motivo = ("só no painel oficial: para nós é " + "; ".join(republicacoes[chave]) +
                      ", que não conta como decisão nova; conferir se o oficial conta em dobro")
        elif excluidos.get(chave) and str(o["Página"]).isdigit() and int(o["Página"]) not in paginas_excluidas[chave]:
            motivo = (f"só no painel oficial, com página incompatível: o oficial aponta p.{o['Página']}, mas o ato está "
                      f"impresso em {'; '.join(excluidos[chave])}; rastrear a origem deste ID no oficial (não é outra linha impressa)")
        elif excluidos.get(chave):
            motivo = ("só no painel oficial: nosso robô viu o ato e o excluiu (" + "; ".join(excluidos[chave]) +
                      "); conferir pela foto quem está certo")
        else:
            motivo = "só no painel oficial (omissão nossa?): conferir se a linha existe no Diário"
        lac.append({"edicao": o["Data"], "caderno": e[1], "pagina": o["Página"], "coluna": "—", "resenha": o["Resenha"],
                    "decisao_id": o["Código da decisão"], "campo": "decisão", "motivo": motivo,
                    "quem_confere": "Dot, pela foto da página"})
    for ev in con.execute("SELECT e.id, e.tipo, e.subtipo, e.pagina, e.data_publicacao, e.modificador, e.estado, e.sha256, "
                          "e.ato_sugerido_id, (SELECT COUNT(*) FROM decisao r WHERE r.ato_id = e.ato_id AND r.vigente = 1) "
                          "AS linhas_sem_par FROM evento e"):
        lac.append({"edicao": ev["data_publicacao"], "caderno": arquivo_de.get(ev["sha256"], ""), "pagina": ev["pagina"],
                    "coluna": "—", "resenha": ev["modificador"], "decisao_id": ev["id"], "campo": "evento",
                    "motivo": motivo_do_evento(dict(ev)),
                    "quem_confere": "Ylena (validação humana)"})
    # Exclusões que dependem do cabeçalho (outra gerência, outro órgão, gerência incerta): vão para revisão, com motivo.
    revisao = []
    for x in con.execute("SELECT sha256, numero, pagina, data_publicacao, motivo, expressao FROM fora_escopo "
                         "WHERE motivo IN ('OUTRA_GERENCIA', 'OUTRO_ORGAO', 'GERENCIA_INCERTA') ORDER BY data_publicacao, pagina"):
        item = {"edicao": x["data_publicacao"][:10], "caderno": arquivo_de.get(x["sha256"], x["sha256"][:16]),
                "pagina": x["pagina"], "coluna": _coluna_do_numero(acervo, x["sha256"], int(x["pagina"]), x["numero"]),
                "resenha": x["numero"], "motivo": x["motivo"], "expressao_que_decidiu": x["expressao"]}
        revisao.append(item)
        if x["motivo"] == "GERENCIA_INCERTA":
            lac.append({"edicao": item["edicao"], "caderno": item["caderno"], "pagina": item["pagina"],
                        "coluna": item["coluna"], "resenha": item["resenha"], "decisao_id": "—", "campo": "ato",
                        "motivo": "gerência ilegível no cabeçalho: ato fora do painel até a revisão (" + x["expressao"] + ")",
                        "quem_confere": "Dot, pela foto da página"})
    with open(saida / "exclusoes-para-revisao.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["edicao", "caderno", "pagina", "coluna", "resenha", "motivo", "expressao_que_decidiu"],
                           delimiter=";"); w.writeheader(); w.writerows(revisao)
    # Contagem por resenha (decisões que contam, linhas de Outras licenças e exclusão), para comparar versões.
    por_resenha = defaultdict(lambda: {"decisoes": 0, "outras_licencas_fisicas": 0, "outras_licencas_unicas": set(),
                                       "outras_licencas_sem_identificacao": 0, "exclusao": ""})
    for d in decs:
        por_resenha[(d["data_publicacao"][:10], int(d["pagina"]), d["numero"])]["decisoes"] += 1
    for x in con.execute("SELECT data_publicacao, pagina, resenha, subtipo, matricula, inicio, termino FROM outra_licenca"):
        n, ano = (x["resenha"] or "0/0").split("/")
        k = (x["data_publicacao"][:10], int(x["pagina"]), f"{int(n)}/{ano}")
        por_resenha[k]["outras_licencas_fisicas"] += 1
        if x["matricula"] and x["inicio"] and x["termino"]:     # repetição só é afirmada com a linha identificada
            por_resenha[k]["outras_licencas_unicas"].add((x["subtipo"], x["matricula"], x["inicio"], x["termino"]))
        else:
            por_resenha[k]["outras_licencas_sem_identificacao"] += 1
    for x in con.execute("SELECT data_publicacao, pagina, numero, motivo FROM fora_escopo"):
        por_resenha[(x["data_publicacao"][:10], int(x["pagina"]), x["numero"])]["exclusao"] = x["motivo"]
    # Contagem por edição × eixo × grupo × subeixo (horizontal/vertical na progressão; TS-01…TS-07 e abono no tempo),
    # com quantas estão no painel de teste e quantas retidas: calculada das linhas, nada digitado.
    grade_cont = defaultdict(lambda: [0, 0, 0])
    for d in decs:
        sub = d["modalidade"] or d["subcategoria"] or "SEM_SUBEIXO"
        k = (d["data_publicacao"][:10], d["eixo"] or "SEM_EIXO", d["grupo"] or "SEM_GRUPO", sub)
        grade_cont[k][0] += 1
        grade_cont[k][1 if d["id"] in painel else 2] += 1
    with open(saida / "contagem-edicao-eixo-grupo-subeixo.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["edicao", "eixo", "grupo", "subeixo", "decisoes", "no_painel_de_teste", "retidas"])
        for k in sorted(grade_cont):
            w.writerow([*k, *grade_cont[k]])
    with open(saida / "contagem-por-resenha.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["edicao", "pagina", "resenha", "decisoes", "outras_licencas_linhas", "outras_licencas_unicas_identificadas",
                    "outras_licencas_sem_identificacao", "exclusao"])
        for k in sorted(por_resenha):
            v = por_resenha[k]
            w.writerow([*k, v["decisoes"], v["outras_licencas_fisicas"], len(v["outras_licencas_unicas"]),
                        v["outras_licencas_sem_identificacao"], v["exclusao"]])
    if a.matriz:
        for r in csv.DictReader(open(a.matriz, encoding="utf-8"), delimiter=";"):
            if r["listagem_a_uniao"] != "PUBLICADA" and r["cadernos"] in ("", "sem edição listada", "0"):
                lac.append({"edicao": r["data"], "caderno": "—", "pagina": "—", "coluna": "—", "resenha": "—",
                            "decisao_id": "—", "campo": "edição",
                            "motivo": f"cobertura: nenhuma edição no índice consultado de A União ({r['dia']}); "
                                      "não prova ausência de publicação",
                            "quem_confere": "Dot, pelo índice oficial de A União"})
    chaves = ["decisoes_lidas", "no_painel_de_teste", "retidas", "campos_lidos_por_ocr", "concordam_com_oficial",
              "campo_diverge_do_oficial", "so_na_nossa", "so_no_oficial"]
    with open(saida / "placar-por-edicao.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(["edicao", "caderno", *chaves])
        for (data, cad) in sorted(placar):
            w.writerow([data, cad, *[placar[(data, cad)][k] for k in chaves]])
        w.writerow(["TOTAL", "", *[sum(v[k] for v in placar.values()) for k in chaves]])
    motivos = sorted({k for v in placar.values() for k in v if k.startswith("retida: ")})
    with open(saida / "retencoes-por-edicao.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";"); w.writerow(["edicao", "caderno", *motivos])
        for (data, cad) in sorted(placar):
            w.writerow([data, cad, *[placar[(data, cad)][k] for k in motivos]])
    por_id = defaultdict(int)                          # lacunas sobrepostas: mais de um apontamento para o mesmo ID
    for x in lac:
        if x["decisao_id"] not in ("—", ""):
            por_id[x["decisao_id"]] += 1
    for x in lac:
        x["outras_lacunas_do_mesmo_id"] = max(0, por_id.get(x["decisao_id"], 1) - 1)
    campos = ["edicao", "caderno", "pagina", "coluna", "resenha", "decisao_id", "campo", "motivo", "quem_confere",
              "outras_lacunas_do_mesmo_id"]
    lac.sort(key=lambda x: (str(x["edicao"]), str(x["pagina"]), str(x["resenha"]), x["decisao_id"], x["campo"]))
    with open(saida / "lacunas.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";"); w.writeheader(); w.writerows(lac)
    sem_etapa = sum("etapa não identificada" in x["motivo"] for x in lac)
    resumo = {"decisoes": len(decs), "lacunas": len(lac), "exclusoes_para_revisao": len(revisao), "retencoes_sem_etapa_identificada": sem_etapa, "referencia": "planilha do painel oficial (não é gabarito)" if ofi else None,
              "totais": {k: sum(v[k] for v in placar.values()) for k in chaves}}
    print(json.dumps(resumo, ensure_ascii=False))
    return 1 if sem_etapa else 0                     # a cadeia precisa reproduzir `confirmadas` do código


if __name__ == "__main__":
    sys.exit(principal())
