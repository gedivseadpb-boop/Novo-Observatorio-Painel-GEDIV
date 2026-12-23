"""PILOTO-10D: um comando só, da edição oficial até a tela, com código de saída verdadeiro (0 = tudo aprovado).

Lê as oito edições do piloto (PDFs da pasta indicada, conferidos por SHA-256; nada é baixado), grava uma base nova, exporta
Excel e CSV, monta o painel de teste e confere os controles B, C, D e E do bastão. Não publica, não usa a internet e não
toca em base existente. A saída tem nomes publicados no Diário: guarde em pasta privada.

Uso: python scripts/piloto_10d/provar.py --acervo <pasta dos PDFs> --saida <pasta nova> [--prova-foto <json>]
     [--sem-navegador] [--sem-suite]"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
AQUI = Path(__file__).resolve().parent
EDICOES = json.loads((AQUI / "edicoes.json").read_text(encoding="utf-8"))
RESULTADO = {"verificacoes": [], "edicoes": []}


def ok(caso, nome, esperado, observado):
    bom = esperado == observado
    RESULTADO["verificacoes"].append({"caso": caso, "teste": nome, "esperado": esperado, "observado": observado, "aprovado": bom})
    print(("OK    " if bom else "FALHA ") + f"[{caso}] {nome}" + ("" if bom else f": esperado {esperado!r}, observado {observado!r}"), flush=True)


def rodar(*args, saida=None):
    amb = {**os.environ, "OMP_THREAD_LIMIT": "1", "TZ": "America/Sao_Paulo", "PYTHONPATH": str(RAIZ), "PYTHONWARNINGS": "ignore"}
    r = subprocess.run([sys.executable, *map(str, args)], cwd=RAIZ, env=amb, capture_output=True, text=True)
    if saida:
        Path(saida).write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"FALHA no passo {args[0:3]} (código {r.returncode}):\n{r.stderr[-1500:]}\n{r.stdout[-800:]}")
    return r.stdout


def tabela(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def dependencias(a):
    """Diz de uma vez o que falta, antes de começar (na r1 a falta de pypdf só aparecia no meio, como PYPDF_INDISPONIVEL)."""
    import importlib
    essenciais = ["pdfplumber", "pytesseract", "pypdf", "openpyxl", "PIL"]
    extras = ([] if a.sem_navegador else ["playwright"]) + ([] if a.sem_suite else ["cryptography", "reportlab", "fontTools"])
    faltam = []
    for m in essenciais + extras:
        try:
            importlib.import_module(m)
        except ImportError:
            faltam.append(m)
    if shutil.which("tesseract") is None:
        faltam.append("programa tesseract")
    elif "por" not in subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout.split():
        faltam.append("idioma português do tesseract (tesseract-ocr-por)")
    if shutil.which("pdftotext") is None:
        faltam.append("poppler-utils (pdftotext)")
    if faltam:
        print("NÃO INICIADO. Falta instalar: " + ", ".join(faltam) + ". Veja scripts/piloto_10d/README.md.")
        raise SystemExit(3)


def preparar(a):
    if a.saida.exists() and any(a.saida.iterdir()):
        raise SystemExit("A pasta de saída precisa estar vazia (nada é sobrescrito).")
    dados, logs = a.saida / "dados", a.saida / "logs"
    for p in (dados, logs):
        p.mkdir(parents=True, exist_ok=True)
    achados = {hashlib.sha256(p.read_bytes()).hexdigest(): p for p in a.acervo.rglob("*.pdf")}
    faltam = [e["arquivo"] for e in EDICOES if e["sha256"] not in achados]
    if faltam:
        raise SystemExit("Faltam PDFs (pelo SHA-256) na pasta do acervo: " + ", ".join(faltam))
    acervo = a.saida / "acervo"
    acervo.mkdir()
    for e in EDICOES:
        pdf = acervo / e["arquivo"]
        shutil.copyfile(achados[e["sha256"]], pdf)
        rodar("scripts/rodada_teste/ler_uma.py", pdf, dados, "--data", e["data"], "--url", e["url"], saida=logs / f"ler-{e['data']}.txt")
        print("lida", e["data"], flush=True)
    rodar("-m", "observatorio.gerencias.gediv.republicacao_pares", "--dados", dados, saida=logs / "republicacao.txt")
    rodar("-m", "observatorio.leitura.releitura_celula", "--dados", dados, "--acervo", acervo, "--cache", a.saida / "cache.json", saida=logs / "celula.txt")
    rodar("-m", "observatorio.gerencias.gediv.outras_licencas", "--dados", dados, "--acervo", acervo, saida=logs / "outras.txt")
    if a.prova_foto:
        (dados / "revisao").mkdir(exist_ok=True)
        shutil.copyfile(a.prova_foto, dados / "revisao" / "prova-foto.json")
    rodar("-m", "observatorio.operacao", "conferir-leituras", "--dados", dados, saida=logs / "leituras.txt")
    rodar("-m", "observatorio.operacao.mestre", "--dados", dados, "--saida", a.saida / "excel-csv", saida=logs / "mestre.json")
    rodar("scripts/rodada_teste/painel_da_base.py", dados, a.saida / "painel", saida=logs / "painel.txt")
    rodar("scripts/rodada_teste/paridade_tela.py", a.saida / "painel" / "painel.csv", a.saida / "excel-csv" / "decisoes.csv", saida=logs / "paridade.txt")
    return dados


def conferir(a, dados):
    con = sqlite3.connect(f"file:{(dados / 'observatorio.sqlite3').as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    banco = {r["id"]: dict(r) for r in con.execute("SELECT d.*, a.numero, substr(a.data_publicacao,1,10) AS data FROM decisao d JOIN ato a ON a.id=d.ato_id")}
    csv_ = {r["id"]: r for r in tabela(a.saida / "excel-csv" / "decisoes.csv")}
    from openpyxl import load_workbook
    aba = load_workbook(a.saida / "excel-csv" / "mestre.xlsx", read_only=True, data_only=True)["decisoes"].iter_rows(values_only=True)
    cab = next(aba)
    while "id" not in cab:                                                    # linha de título acima do cabeçalho, se houver
        cab = next(aba)
    excel = {r[cab.index("id")]: {c: "" if v is None else str(v) for c, v in zip(cab, r)} for r in aba if r[cab.index("id")]}
    painel = {r["id"]: r for r in tabela(a.saida / "painel" / "painel.csv")}

    def do(numero, data):
        return [r for r in csv_.values() if r["resenha"].split("/")[0].lstrip("0") == numero and r["data_publicacao"][:10] == data]

    difs = [(k, c) for k, r in csv_.items() for c, v in r.items() if (excel.get(k) or {}).get(c, "") != v]
    ok("E", "Excel reaberto = CSV, por ID e por nome de coluna", (sorted(csv_), []), (sorted(excel), difs[:5])) if difs or set(csv_) != set(excel) \
        else ok("E", f"Excel reaberto = CSV, por ID e por nome de coluna ({len(csv_)} linhas x {len(cab)} colunas)", 0, len(difs))
    ok("E", "Banco = CSV (IDs)", 0, len(set(banco) ^ set(csv_)))
    ok("E", "Painel tem 49 chaves, conferidas por nome", 49, len(next(iter(painel.values()))))
    ok("E", "Nenhuma linha do painel fora do Excel", 0, len(set(painel) - set(csv_)))

    # B — níveis
    h = [r for r in painel.values() if r["modality"] == "Horizontal" and r["merit"] == "deferido"]
    ok("B", f"Horizontal deferida com De, Para e transição na tela ({len(h)} linhas)", len(h),
       sum(1 for r in h if r["levelFrom"] and r["levelTo"] and r["levelTransition"] == f"{r['levelFrom']} → {r['levelTo']}"))
    ok("B", "Nível da tela = nível do Excel (horizontal e vertical)", 0,
       sum(1 for r in painel.values() if r["axis"] == "progressao" and (r["levelFrom"], r["levelTo"]) != (csv_[r["id"]]["nivel_ou_classe_de"], csv_[r["id"]]["nivel_ou_classe_para"])))
    from observatorio.painel import adaptador as A
    volta = 0
    for r in h:
        d = A.frontend_para_backend_linha({**r, "detalhe": None})["detalhe"]
        volta += (d.get("nivel_anterior"), d.get("nivel_atual")) == (r["levelFrom"], r["levelTo"])
    ok("B", "Retorno da tela preserva os níveis", len(h), volta)
    ok("B", "Todo nível vazio de progressão tem motivo", 0, sum(1 for r in csv_.values() if r["eixo"].upper().startswith("PROGRESS")
       for v, e in ((r["nivel_ou_classe_de"], r["estado_de"]), (r["nivel_ou_classe_para"], r["estado_para"])) if not v and e not in ("NAO_SE_APLICA", "NAO_PUBLICADO", "PENDENTE_DE_LEITURA")))
    r45, r49 = do("45", "2026-02-06"), do("49", "2026-02-06")
    ok("B", "045 (06/02, p. 7): 20 linhas com De e Para", (20, 20), (len(r45), sum(1 for r in r45 if r["nivel_ou_classe_de"] and r["nivel_ou_classe_para"])))
    ok("B", "045: pares impressos", {"II→IV": 5, "III→IV": 12, "V→VI": 1, "V→VII": 2}, contar(r45))
    ok("B", "049 (06/02, p. 7): vertical C→D", {"C→D": 1}, contar(r49))

    # C — documento não é processo
    r76, r21 = do("76", "2026-02-11"), do("21", "2026-01-09")
    for nome, rs, n in (("076 (11/02, p. 10)", r76, 7), ("021/2025 (09/01, p. 24)", r21, 9)):
        ok("C", f"{nome}: documentos no Excel/CSV; processos indevidos; estado", (n, 0, {"NAO_PUBLICADO"}),
           (sum(1 for r in rs if r["documento_literal"]), sum(1 for r in rs if r["processo"]), {r["estado_processo"] for r in rs}))
        ok("C", f"{nome}: processo vazio no banco", n, sum(1 for r in rs if not banco[r["id"]]["processo"]))
        t = [painel[r["id"]] for r in rs if r["id"] in painel]
        ok("C", f"{nome}: documento na tela, igual ao do Excel, e processo vazio", n,
           sum(1 for x in t if x["document"] == csv_[x["id"]]["documento_literal"] and x["document"] and not x["process"] and x["processState"] == "NAO_PUBLICADO"))
    ok("C", "076: número do documento e níveis impressos", ({"SDS-OFI-2026/00535"}, {"II→III": 5, "I→II": 2}), ({r["documento_literal"] for r in r76}, contar(r76)))
    ok("C", "Na tela, documento nunca aparece junto de processo", 0, sum(1 for r in painel.values() if r["document"] and r["process"]))

    # D — eventos
    ev = [dict(e) for e in con.execute("SELECT e.*, (SELECT numero FROM ato WHERE id=e.ato_id) n, (SELECT numero FROM ato WHERE id=COALESCE(e.ato_original_id,e.ato_sugerido_id)) o FROM evento e WHERE gerencia='GEDIV'")]
    e22 = [e for e in ev if e["n"] == "22/2026" and e["data_publicacao"][:10] == "2026-01-10"]
    r22 = do("22", "2026-01-10")
    ok("D", "022 (10/01) aponta para a 007 e continua SUGERIDO", [("7/2026", "SUGERIDO")], [(e["o"], e["estado"]) for e in e22])
    sete = {r["id"] for r in do("7", "2026-01-07")}
    ok("D", "022: três vínculos com as decisões da 007, nenhuma decisão nova contada", (3, 3, 0),
       (len(r22), sum(1 for r in r22 if r["representada_por"] in sete), sum(1 for r in r22 if r["conta_como_decisao"] == "SIM")))
    ok("D", "072 (11/02, p. 9): não vira decisão nem evento da GEDIV", (0, 0),
       (len(do("72", "2026-02-11")), sum(1 for e in ev if e["n"] == "72/2026" and e["data_publicacao"][:10] == "2026-02-11")))
    e72 = [e for e in ev if e["n"] == "72/2026" and e["data_publicacao"][:10] == "2026-02-05"]
    rep, ori = do("72", "2026-02-05"), do("72", "2026-02-04")
    ok("D", "072 (05/02, p. 3) republica a 072 de 04/02: SUGERIDO, não conta e fica fora do painel; a original conta",
       ([("72/2026", "SUGERIDO")], [("NAO", False)], ["SIM"]),
       ([(e["o"], e["estado"]) for e in e72], [(r["conta_como_decisao"], r["id"] in painel) for r in rep], [r["conta_como_decisao"] for r in ori]))
    ok("D", "009 (07/01): pendente, sem original inventado", [("PENDENTE_VINCULACAO", None)], [(e["estado"], e["o"]) for e in ev if e["n"] == "9/2026"])
    # Em 07/01 há DUAS resenhas de número 009: a republicada (3 linhas, pendente) e uma original de outra série (1 linha, que conta).
    r9 = do("9", "2026-01-07")
    ok("D", "009 de 07/01: 3 linhas republicadas fora da contagem e do painel; a 009 original conta", ([("NAO", False)] * 3, 1),
       ([(r["conta_como_decisao"], r["id"] in painel) for r in r9 if r["natureza"] == "REPUBLICACAO"], sum(1 for r in r9 if r["natureza"] == "ORIGINAL" and r["conta_como_decisao"] == "SIM")))
    ok("D", "022 de 10/01 fora do painel", 0, sum(1 for r in r22 if r["id"] in painel))

    # Leitura visual independente da Dot (22/12/2026): 47 linhas, comparadas com a base sem copiar nada dela
    if (AQUI / "conferencia-dot.csv").is_file():
        import unicodedata
        lim = lambda t: "".join(c for c in unicodedata.normalize("NFKD", t or "") if not unicodedata.combining(c)).upper().strip()
        rom = {"NIVEL 1": "I", "NIVEL 2": "II", "NIVEL 3": "III", "NAO TEM": ""}
        with open(AQUI / "conferencia-dot.csv", encoding="utf-8-sig", newline="") as f:
            dot = [x for x in csv.reader(f)][3:50]
        difere = []
        for x in dot:
            c = [r for r in do(x[4][3:].split("/")[0].lstrip("0"), "-".join(reversed(x[1].split("/")))) if lim(r["servidor"]) == lim(x[9])]
            det = json.loads(c[0]["detalhe"] or "{}") if len(c) == 1 else {}
            tempo = len(c) == 1 and c[0]["eixo"].upper().startswith("TEMPO")
            base = len(c) == 1 and (c[0]["processo"] or c[0]["documento_literal"], c[0]["matricula"], lim(c[0]["lotacao"] if tempo else c[0]["cargo"]),
                                    (det.get("parecer") or det.get("ato_abono")) if tempo else c[0]["nivel_ou_classe_de"], c[0]["nivel_ou_classe_para"])
            if base != (x[7], x[8], lim(x[10]), rom.get(lim(x[11]), x[11]), rom.get(lim(x[12]), x[12])):
                difere.append(int(x[0]))
        ok("Dot", "47 linhas lidas pela Dot na foto = base (processo ou documento, matrícula com traço, nome, cargo, De, Para)", (47, []), (len(dot), difere))

    # E — células e escopo
    r70 = do("70", "2026-02-10")
    cel = sum(1 for r in r70 for c in (r["processo"], r["lotacao"], r["matricula"], r["servidor"], json.loads(r["detalhe"] or "{}").get("parecer") or json.loads(r["detalhe"] or "{}").get("ato_abono")) if c)
    ok("E", "070 (10/02, p. 5): 7 linhas, 35 células preenchidas", (7, 35), (len(r70), cel))
    ok("E", "089 (10/02, p. 5): nome lido e lotação pendente, sem palpite", [(4, "")], [(len(r["servidor"].split()), r["lotacao"]) for r in do("89", "2026-02-10")])
    ok("E", "Nenhuma decisão sem nome", 0, sum(1 for r in csv_.values() if not r["servidor"]))
    r57, r87 = do("57", "2026-02-11"), do("87", "2026-02-11")
    ok("E", "057 e 087 (11/02, p. 10), que o leitor perdia", ({"III→IV": 8}, 4, {"INDEFERIDO"}), (contar(r57), len(r87), {r["resultado"] for r in r87}))
    ok("E", "Nenhuma licença médica ou maternidade entre as decisões", 0, sum(1 for r in csv_.values() if re.search("MATERNIDADE|PATERNIDADE|TRATAMENTO DE SA", (r["subcategoria"] or "").upper())))
    ok("E", "Matrícula do Excel idêntica à do banco (zero inicial incluído)", 0, sum(1 for k, r in csv_.items() if (banco[k]["matricula"] or "") != r["matricula"]))
    ok("E", "Matrícula mascarada na tela", 0, sum(1 for r in painel.values() if r["registration"] and not r["registration"].startswith("*")))
    ok("E", "Decisões únicas por ID", len(csv_), len(set(csv_)))
    con.close()
    return painel


def contar(rs):
    s = {}
    for r in rs:
        k = f"{r['nivel_ou_classe_de']}→{r['nivel_ou_classe_para']}"
        s[k] = s.get(k, 0) + 1
    return s


def navegador(a, dados):
    from playwright.sync_api import sync_playwright
    from observatorio.nuvem import cloudflare as CF
    from observatorio.operacao import publico as P
    pasta = a.saida / "tela"
    pasta.mkdir()
    for mes in ("2026-01", "2026-02"):
        P.exportar(dados, None, None, pasta / f"{mes}.json", {mes})
        (pasta / f"{mes}.html").write_text(CF.montar_painel(json.loads((pasta / f"{mes}.json").read_text(encoding="utf-8")))[0], encoding="utf-8")
    linhas = json.loads((pasta / "2026-02.json").read_text(encoding="utf-8"))["rows"]
    exe = next(iter(sorted(Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome"))), None)
    with sync_playwright() as p:
        b = p.chromium.launch(**({"executable_path": str(exe)} if exe else {}), args=["--no-sandbox"])
        g = b.new_page(viewport={"width": 1300, "height": 1500})
        erros, fora = [], []
        g.on("pageerror", lambda e: erros.append(str(e)))
        g.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:", "data:", "blob:")) else (fora.append(r.request.url), r.abort()))
        g.goto((pasta / "2026-02.html").as_uri())
        g.wait_for_timeout(2000)
        cartao = lambda c: int(re.sub(r"\D", "", re.search(r"\d[\d.]*", g.locator(f"[data-card={c}]").first.inner_text())[0]))
        ok("Tela", "cards Decisões, Deferidos e Indeferidos (fevereiro)", (len(linhas), sum(x["merit"] == "deferido" for x in linhas), sum(x["merit"] == "indeferido" for x in linhas)),
           (cartao("decisions"), cartao("deferidos"), cartao("indeferidos")))
        sub = g.locator("[data-card=processes]").first.inner_text()
        ok("Tela", "card Processos: um documento soma como um, e a legenda avisa (DEC-38)", (len({x["process"] or x["document"] for x in linhas}), True),
           (cartao("processes"), "inclui 1 documento" in sub))
        g.screenshot(path=pasta / "1-visao-geral.png")
        for v, m in (("vertical", "Vertical"), ("horizontal", "Horizontal")):
            g.locator(f"[data-view={v}]").first.click()
            g.wait_for_timeout(500)
            ok("Tela", f"filtro {m}", sum(x["modality"] == m for x in linhas), cartao("decisions"))
        g.locator("[data-view=geral]").first.click()
        g.fill("#search", "SDS-OFI-2026/00535")
        g.wait_for_timeout(900)
        ok("Tela", "busca pelo Nº do Documento acha as sete pessoas da 076", 7, cartao("decisions"))
        ok("Tela", "076 sozinha: 7 decisões e 1 em Processos", (7, 1), (cartao("decisions"), cartao("processes")))
        g.locator("[data-card=processes]").first.click()
        g.wait_for_timeout(700)
        ok("Tela", "clique em Processos: as sete da 076 num grupo só", (7, 1), (cartao("decisions"), g.locator("[data-select]").count()))
        g.locator("[data-card=processes]").first.click()
        g.wait_for_timeout(700)
        g.wait_for_timeout(900)
        g.locator("[data-select]").first.click()
        g.wait_for_timeout(700)
        corpo = g.inner_text("body")
        ok("Tela", "lateral da 076 mostra o número do documento, com nome próprio", (True, False), ("DOCUMENTO SDS-OFI-2026/00535" in corpo.upper(), "Processo SDS-OFI" in corpo))
        elos = [x for x in g.evaluate("[...document.querySelectorAll('a[href*=\"auniao.pb.gov.br\"]')].map(e=>e.href)")]
        ok("Tela", "link da 076 abre o Diário de 11/02 na página 10", True, any(x.endswith("diario-oficial-11-02-2026-portal.pdf#page=10") for x in elos))
        g.screenshot(path=pasta / "2-resenha-076.png")
        g.goto((pasta / "2026-01.html").as_uri())
        g.wait_for_timeout(1500)
        g.fill("#search", "21/2025")
        g.wait_for_timeout(900)
        g.locator("[data-select]").first.click()
        g.wait_for_timeout(700)
        ok("Tela", "021/2025 mostra documento", True, "Documento SDS-OFI" in g.inner_text("body"))
        g.screenshot(path=pasta / "3-resenha-021-2025.png")
        ok("Tela", "sem erro de página e sem chamada à internet", ([], []), (erros, fora))
        b.close()
    # Réplica privada: eventos em conferência (Refeitos), Sem efeito e a foto limpa do ato na lateral.
    painel, rep = a.saida / "painel", a.saida / "replica"
    rodar("-m", "observatorio.replica.estatico_csv", "--pasta", painel, "--saida", rep / "base", saida=a.saida / "logs" / "replica.txt")
    rodar("scripts/rodada_teste/recortes_atos.py", painel / "painel.csv", a.saida / "acervo", rep / "recortes", saida=a.saida / "logs" / "recortes.txt")
    rodar("scripts/rodada_teste/copia_teste_interface.py", rep / "base" / "index.html", rep / "recortes", a.saida / "excel-csv" / "outras_licencas.csv", rep / "copia")
    rodar("scripts/rodada_teste/testar_eventos_e_cliques.py", rep / "copia", painel / "painel.csv", painel / "painel.meta.json", pasta / "cliques", pasta / "cliques.json")
    c = json.loads((pasta / "cliques.json").read_text(encoding="utf-8"))
    ok("Tela", "réplica: cards Refeitos e Sem efeito, eixos e filtros", c["total"], c["aprovadas"])
    man = json.loads((rep / "recortes" / "recortes.json").read_text(encoding="utf-8"))
    docs = [v for v in man.values() if v["referencia_tipo"] == "Nº do Documento"]
    ok("Tela", "foto limpa das 16 linhas com Nº do Documento", (16, 16), (len(docs), sum(1 for v in docs if v["arquivo"])))
    sem = [v for v in man.values() if not v["arquivo"]]
    RESULTADO["linhas_sem_foto"] = [{"pagina": v["pagina"], "resenha": v["resenha"], "motivo": v["como"]} for v in sem]
    ok("Tela", "foto de todos os atos do painel de teste", len(man), len(man) - len(sem))


def suite(a):
    """Testes automáticos do projeto (dados fictícios)."""
    amb = {**os.environ, "TZ": "America/Sao_Paulo", "PYTHONWARNINGS": "ignore"}
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=RAIZ, env=amb, capture_output=True, text=True)
    (a.saida / "logs" / "suite.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
    m = re.search(r"Ran (\d+) tests", r.stderr)
    p = re.search(r"skipped=(\d+)", r.stderr)
    RESULTADO["suite"] = {"testes": int(m[1]) if m else 0, "pulados": int(p[1]) if p else 0, "codigo": r.returncode}
    ok("Suíte", f"testes automáticos ({RESULTADO['suite']['testes']} executados, {RESULTADO['suite']['pulados']} pulados)", 0, r.returncode)


def principal():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--acervo", type=Path, required=True)
    ap.add_argument("--saida", type=Path, required=True)
    ap.add_argument("--prova-foto", type=Path, default=AQUI / "prova-foto.json")
    ap.add_argument("--sem-navegador", action="store_true")
    ap.add_argument("--sem-suite", action="store_true")
    a = ap.parse_args()
    a.acervo, a.saida = a.acervo.resolve(), a.saida.resolve()
    a.prova_foto = a.prova_foto.resolve() if a.prova_foto and a.prova_foto.is_file() else None
    dependencias(a)
    dados = preparar(a)
    conferir(a, dados)
    if a.sem_navegador:
        RESULTADO["navegador"] = "NÃO EXECUTADO (--sem-navegador)"
        print("AVISO: teste de navegador NÃO executado")
    else:
        navegador(a, dados)
    if a.sem_suite:
        RESULTADO["suite"] = "NÃO EXECUTADA (--sem-suite)"
        print("AVISO: suíte NÃO executada")
    else:
        suite(a)
    v = RESULTADO["verificacoes"]
    RESULTADO.update(edicoes=EDICOES, aprovadas=sum(x["aprovado"] for x in v), falhas=sum(not x["aprovado"] for x in v))
    (a.saida / "resultado.json").write_text(json.dumps(RESULTADO, ensure_ascii=False, indent=1, default=lambda o: sorted(o, key=str)), encoding="utf-8")
    print(f"\n{RESULTADO['aprovadas']} aprovadas, {RESULTADO['falhas']} falhas -> {a.saida / 'resultado.json'}")
    return 1 if RESULTADO["falhas"] else 0


if __name__ == "__main__":
    sys.exit(principal())
