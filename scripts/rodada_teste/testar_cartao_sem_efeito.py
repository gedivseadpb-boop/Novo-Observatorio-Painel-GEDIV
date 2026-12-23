"""Teste no navegador (Chromium headless, só localhost) do cartão "Sem efeito" da cópia de teste do painel.
1) Cópia real de janeiro: estado vazio (nenhum ato GEDIV tornado sem efeito comprovado em janeiro).
2) Cópia SINTÉTICA, só para este teste e nunca publicada: um evento "Tornado sem efeito" identificado como sintético,
   em 15/01/2026, ligado a um ato da cópia; o cartão mostra 1 no mês, 0 num período sem a data e 1 só no dia 15.
Uso: testar_cartao_sem_efeito.py <pasta da cópia de teste> <resultado.json>"""
import functools, http.server, json, re, shutil, sys, tempfile, threading
from pathlib import Path
from playwright.sync_api import sync_playwright

pasta, saida = Path(sys.argv[1]), Path(sys.argv[2])
r = {"verificacoes": []}


def ok(nome, cond, obs=""):
    r["verificacoes"].append({"teste": nome, "aprovado": bool(cond), "obs": str(obs)[:200]})


class Silencioso(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def servir(dir_):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Silencioso, directory=str(dir_)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/index.html"


def valor(pg):
    return (pg.locator('[data-card="semEfeito"] .val').first.text_content() or "").strip()


def periodo(pg, de, ate):
    pg.fill("#from", de); pg.fill("#to", ate)
    if pg.locator("#applyDates").is_visible():
        pg.click("#applyDates")
    pg.wait_for_timeout(500)


sintetica = Path(tempfile.mkdtemp())
shutil.copytree(pasta, sintetica, dirs_exist_ok=True)
html = (sintetica / "index.html").read_text(encoding="utf-8")
# 21/12/2026: a réplica agora carrega os eventos REAIS da base (d.events=[...]). O evento sintético é ACRESCENTADO
# depois dessa carga, logo antes de a página receber os dados (window.GEDIV_DATA=d), sem apagar os reais; fica no mesmo
# escopo das linhas, ligado ao ato de uma linha da cópia.
assert html.count("window.GEDIV_DATA=d;") == 1, "ponto de entrega dos dados não encontrado"
m = re.search(r'"act":"([^"]+)"', html)
ato = m.group(1)
decisao = re.search(r'"id":"([0-9a-f]{20})"', html[m.end():m.end() + 4000]).group(1)   # id da mesma linha
evento = {"id": "SINTETICO-TESTE-SEM-EFEITO", "type": "Tornado sem efeito", "date": "2026-01-15", "act": ato,
          "suggestedAct": ato, "decisoesVinculadas": [decisao], "sintetico": True,
          "title": "CASO SINTÉTICO — NÃO É EVENTO REAL", "detalhe": "caso sintético de teste; não publicar"}
carga = ("d.events=(d.events||[]).concat(" + json.dumps([evento], ensure_ascii=False) +
         ".map(e=>Object.assign(e,{validation:(d.dashboard&&d.dashboard.defaultScope)||'pendente'})));window.GEDIV_DATA=d;")
(sintetica / "index.html").write_text(html.replace("window.GEDIV_DATA=d;", carga), encoding="utf-8")

with sync_playwright() as p:
    nav = p.chromium.launch()
    srv, url = servir(pasta)
    pg = nav.new_page(viewport={"width": 1440, "height": 1000}); erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.goto(url); pg.wait_for_load_state("networkidle")
    v = valor(pg)
    ok("cópia real: cartão Sem efeito em estado vazio", v in ("0", "—"), f"valor exibido: {v!r}")
    ok("cópia real: sem erro de script", not erros, "; ".join(erros))
    srv.shutdown()

    srv, url = servir(sintetica)
    pg = nav.new_page(viewport={"width": 1440, "height": 1000}); erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.goto(url); pg.wait_for_load_state("networkidle")
    periodo(pg, "2026-01-01", "2026-01-31")
    ok("sintética: 1 no mês de janeiro", valor(pg) == "1", f"valor: {valor(pg)!r}")
    periodo(pg, "2026-01-16", "2026-01-31")
    ok("sintética: 0 num período sem 15/01", valor(pg) in ("0", "—"), f"valor: {valor(pg)!r}")
    periodo(pg, "2026-01-15", "2026-01-15")
    ok("sintética: 1 só em 15/01", valor(pg) == "1", f"valor: {valor(pg)!r}")
    ok("sintética: sem erro de script", not erros, "; ".join(erros))
    srv.shutdown()
    nav.close()
shutil.rmtree(sintetica)
r["observacao"] = "a cópia sintética foi criada numa pasta temporária, usada só neste teste e apagada; nada foi publicado"
r["aprovadas"] = sum(x["aprovado"] for x in r["verificacoes"]); r["total"] = len(r["verificacoes"])
saida.parent.mkdir(parents=True, exist_ok=True)
saida.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"aprovadas": r["aprovadas"], "total": r["total"]}))
sys.exit(0 if r["aprovadas"] == r["total"] else 1)
