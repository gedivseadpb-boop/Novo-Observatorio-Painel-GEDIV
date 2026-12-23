"""Teste no navegador (Chromium headless, só localhost) da CÓPIA DE TESTE do painel: carrega sem erro de script, mostra o
cartão de Outras licenças com os totais do CSV, abre o detalhe de um registro e exibe o recorte do ato.
Uso: testar_copia_teste.py <pasta da cópia> <outras_licencas.csv> <resultado.json> [<tela privada.png>]
O resultado não tem dados pessoais. A tela, se pedida, é PRIVADA (tem nomes do Diário): não vai para pacote nenhum."""
import csv, functools, http.server, json, sys, threading
from collections import Counter
from pathlib import Path
from playwright.sync_api import sync_playwright

pasta, outras, saida = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
tela = Path(sys.argv[4]) if len(sys.argv) > 4 else None
ol = list(csv.DictReader(open(outras, encoding="utf-8"), delimiter=";"))
cont = Counter(o.get("subtipo") or o.get("tipo") for o in ol)
r = {"verificacoes": []}


def ok(nome, cond, obs=""):
    r["verificacoes"].append({"teste": nome, "aprovado": bool(cond), "obs": str(obs)[:200]})


class Silencioso(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Silencioso,
                                                                            directory=str(pasta)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"
with sync_playwright() as p:
    nav = p.chromium.launch(); pg = nav.new_page(viewport={"width": 1440, "height": 1000})
    erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.goto(base + "/index.html"); pg.wait_for_load_state("networkidle")
    card = pg.locator(".gediv-ol")
    ok("cartão de Outras licenças aparece", card.count() == 1)
    if card.count():
        nums = [int(x) for x in card.locator(".nums b").all_inner_texts()]
        ok("totais do cartão = CSV de outras licenças", nums == [len(ol), cont.get("MATERNIDADE", 0), cont.get("PATERNIDADE", 0)],
           f"tela {nums} × csv {[len(ol), cont.get('MATERNIDADE', 0), cont.get('PATERNIDADE', 0)]}")
    # caminho de quem usa: clica no 1º registro da lista (lateral) e depois em "ampliar" (janela de detalhe)
    aberto = []
    if pg.locator("button.record").count():
        pg.locator("button.record").first.click(); aberto.append("registro"); pg.wait_for_timeout(600)
    lateral = pg.locator('#details img[src^="recortes/"]').count()
    if pg.locator("#expandDocBtn").count():
        pg.locator("#expandDocBtn").first.click(); aberto.append("ampliar"); pg.wait_for_timeout(600)
    ok("recorte aparece na lateral do registro", lateral > 0, f"{lateral} imagem(ns)")
    leg = pg.locator('#details .gediv-recorte p').first
    texto = leg.inner_text() if leg.count() else ""
    href = pg.locator('#details a.gediv-original').first.get_attribute("href") if pg.locator('#details a.gediv-original').count() else ""
    ok("lateral: recorte sem grifo, com resenha e processo/documento", "Resenha" in texto and ("Processo" in texto or "Documento" in texto)
       and "amarelo" not in texto and "destacad" not in texto, texto[:160])
    ok("lateral: link para a página original do Diário", bool(href) and "#page=" in href and href.startswith("https://"), href)
    img = pg.locator('#docModal img[src^="recortes/"]').first
    if img.count():
        img.scroll_into_view_if_needed()
        pg.wait_for_function("i => i.complete", arg=img.element_handle(), timeout=5000)
        largura = img.evaluate("i => i.naturalWidth")
        ok("recorte do ato abre na janela de detalhe", largura > 0, f"{aberto}; largura {largura}px")
    else:
        ok("recorte do ato abre na janela de detalhe", False, f"nenhuma imagem de recorte após {aberto}")
    recortes = sorted((pasta / "recortes").glob("*.jpg"))
    falhas = [x.name for x in recortes if pg.request.get(f"{base}/recortes/{x.name}").status != 200]
    ok("todos os recortes são servidos", recortes and not falhas, f"{len(recortes)} arquivos; falhas {len(falhas)}")
    ok("sem erro de script na página", not erros, "; ".join(erros)[:200])
    if tela:
        pg.screenshot(path=str(tela), full_page=False)
    nav.close()
srv.shutdown()
r["aprovadas"] = sum(v["aprovado"] for v in r["verificacoes"]); r["total"] = len(r["verificacoes"])
saida.parent.mkdir(parents=True, exist_ok=True)
saida.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"aprovadas": r["aprovadas"], "total": r["total"]}))
sys.exit(0 if r["aprovadas"] == r["total"] else 1)
