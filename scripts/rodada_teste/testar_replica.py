"""Teste da réplica no navegador (Chromium headless). Saídas: JSON de resultado (sem dados pessoais) e telas PRIVADAS."""
import csv, io, json, os, re, sys, urllib.request, urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = sys.argv[1]; PASTA = Path(sys.argv[2]); TELAS = Path(sys.argv[3]); SAIDA = Path(sys.argv[4])
SENHA = os.environ["GEDIV_REPLICA_SENHA"]
linhas = list(csv.DictReader(io.StringIO((PASTA / "painel.csv").read_text(encoding="utf-8")), delimiter=";"))
esperado = {"total": len(linhas), "progressao": sum(l["axis"] == "progressao" for l in linhas),
            "tempo": sum(l["axis"] == "tempo" for l in linhas)}
r = {"esperado_do_csv": esperado, "verificacoes": []}

def ok(nome, cond, obs=""):
    r["verificacoes"].append({"teste": nome, "aprovado": bool(cond), "obs": obs})

class SemRedir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
op = urllib.request.build_opener(SemRedir)
for rota in ("/", "/painel.csv", "/estado-publicacao.json", "/index.html"):
    try:
        resp = op.open(BASE + rota); st, loc, corpo = resp.status, resp.headers.get("Location"), resp.read()
    except urllib.error.HTTPError as e:
        st, loc, corpo = e.code, e.headers.get("Location"), e.read()
    ok(f"anônimo {rota} não expõe dados", st == 303 and loc == "/login" and len(corpo) == 0, f"HTTP {st} → {loc}")

with sync_playwright() as p:
    nav = p.chromium.launch(); ctx = nav.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    pg = ctx.new_page()
    pg.goto(BASE + "/"); ok("sem sessão leva à tela de login", pg.url.endswith("/login") and pg.locator("input[name=senha]").count() == 1, pg.url)
    pg.fill("input[name=usuario]", "teste"); pg.fill("input[name=senha]", "senha-errada")
    with pg.expect_navigation(): pg.click("button[type=submit]")
    pg.wait_for_load_state("domcontentloaded")
    ok("senha errada recusada", "incorretos" in pg.content() and pg.locator("#kpis").count() == 0)
    pg.fill("input[name=usuario]", "teste"); pg.fill("input[name=senha]", SENHA)
    with pg.expect_navigation(): pg.click("button[type=submit]")
    pg.wait_for_selector("#kpis", timeout=30000); pg.wait_for_timeout(2500)
    ok("login correto abre o painel aprovado", pg.url.rstrip("/") == BASE and pg.locator("#kpis").count() == 1, pg.url)
    pg.screenshot(path=str(TELAS / "01-painel-apos-login.png"), full_page=False)
    kpi = pg.locator("#kpis").inner_text()
    r["kpis_texto_geral"] = re.sub(r"\s+", " ", kpi)[:600]
    nums = [int(x.replace(".", "")) for x in re.findall(r"\b\d{1,3}(?:\.\d{3})*\b", kpi)]
    ok("cartões mostram o total de decisões do CSV", esperado["total"] in nums, f"esperado {esperado['total']}; números nos cartões: {nums[:12]}")
    for eixo in ("progressao", "tempo"):
        pg.select_option("#axis", eixo); pg.wait_for_timeout(1500)
        t = pg.locator("#kpis").inner_text(); ns = [int(x.replace(".", "")) for x in re.findall(r"\b\d{1,3}(?:\.\d{3})*\b", t)]
        r[f"kpis_texto_{eixo}"] = re.sub(r"\s+", " ", t)[:400]
        ok(f"filtro de eixo '{eixo}' bate com o CSV", esperado[eixo] in ns, f"esperado {esperado[eixo]}; cartões: {ns[:10]}")
        pg.screenshot(path=str(TELAS / f"02-filtro-{eixo}.png"))
    pg.select_option("#axis", index=0); pg.wait_for_timeout(1200)
    # lateral direita: primeira resenha da lista "por resenha"
    itens = pg.locator("button.record[data-select]")
    r["itens_por_resenha"] = itens.count()
    if itens.count():
        itens.first.click(); pg.wait_for_timeout(1500)
        lat = pg.locator("#resenhaProcessesCard, #selectedProcCard, #docModal")
        hrefs = [a.get_attribute("href") or "" for a in pg.locator("a").all()]
        oficiais = [h for h in hrefs if "auniao.pb.gov.br" in h]
        r["lateral_links_oficiais_exemplo"] = [re.sub(r"#page=\d+", "#page=N", h) for h in oficiais[:3]]
        urls_csv = {l["url"] for l in linhas} | {f'{l["url"].split("#")[0]}#page={l["page"]}' for l in linhas}
        ok("lateral traz link para a página oficial que está no CSV", bool(oficiais) and all(h in urls_csv for h in oficiais),
           f"{len(oficiais)} link(s) oficiais na lateral")
        ok("lateral mostra processo/resenha", lat.count() > 0 and bool(re.search(r"\d{1,4}/20\d{2}", " ".join(x.inner_text() for x in lat.all()))))
        pg.screenshot(path=str(TELAS / "03-lateral.png"))
    else:
        ok("lateral: lista por resenha encontrada", False, "nenhum item clicável em #byResenha")
    # download autenticado do CSV
    resp = ctx.request.get(BASE + "/painel.csv")
    ok("download autenticado do painel.csv", resp.status == 200 and resp.body() == (PASTA / "painel.csv").read_bytes(), f"HTTP {resp.status}")
    # botão Sair
    pg.goto(BASE + "/sair"); pg.goto(BASE + "/")
    ok("após sair, volta ao login", pg.url.endswith("/login"))
    nav.close()
r["aprovados"] = sum(v["aprovado"] for v in r["verificacoes"]); r["total"] = len(r["verificacoes"])
SAIDA.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(json.dumps({k: r[k] for k in ("aprovados", "total")}), *[f"{'OK ' if v['aprovado'] else 'FALHA'} {v['teste']} | {v['obs']}" for v in r["verificacoes"]], sep="\n")
