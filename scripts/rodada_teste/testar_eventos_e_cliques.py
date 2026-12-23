"""Teste no navegador (Chromium headless, só localhost) da cópia de teste com os dados REAIS do painel.csv e dos eventos
da base (bastão da Dot de 21/12/2026). Para cada clique pedido, guarda o valor dos cartões e uma imagem:
Confirmadas e Em conferência (seletor de escopo), Visão geral, Progressão Vertical, Progressão Horizontal, Tempo de
Serviço, Refeitos e Sem efeito. Os valores esperados vêm do próprio painel.csv e de painel.meta.json, não de números fixos.

As imagens têm nomes publicados no Diário: ficam só na pasta privada indicada.
Uso: testar_eventos_e_cliques.py <pasta da cópia de teste> <painel.csv> <painel.meta.json> <pasta privada das imagens> <resultado.json>"""
import csv
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

_EXE = next(iter(sorted(Path("/opt/pw-browsers").glob("chromium-*/chrome-linux*/chrome"))), None)   # Chromium já instalado, se houver
NAVEGADOR = {"executable_path": str(_EXE), "args": ["--no-sandbox"]} if _EXE else {}
pasta, csv_painel, meta_caminho, imagens, saida = map(Path, sys.argv[1:6])
imagens.mkdir(parents=True, exist_ok=True)
linhas = list(csv.DictReader(open(csv_painel, encoding="utf-8"), delimiter=";"))
eventos = json.loads(meta_caminho.read_text(encoding="utf-8")).get("events") or []
esperado = {
    "geral": len(linhas),
    "vertical": sum(1 for x in linhas if x["axis"] == "progressao" and x["modality"] == "Vertical"),
    "horizontal": sum(1 for x in linhas if x["axis"] == "progressao" and x["modality"] == "Horizontal"),
    "tempo": sum(1 for x in linhas if x["axis"] == "tempo"),
}
refeitos_pendentes = sum(1 for e in eventos if e["type"] in ("Republicação", "Retificação", "Correção")
                         and e["validation"] == "pendente")
refeitos_confirmados = sum(1 for e in eventos if e["type"] in ("Republicação", "Retificação", "Correção")
                           and e["validation"] == "conferido")
sem_efeito_real = sum(1 for e in eventos if e["type"] == "Tornado sem efeito" and e["validation"] != "rejeitado")
r = {"esperado": {**esperado, "refeitos_em_conferencia": refeitos_pendentes, "refeitos_confirmados": refeitos_confirmados,
                  "sem_efeito": sem_efeito_real}, "cliques": [], "verificacoes": []}


def ok(nome, cond, obs=""):
    r["verificacoes"].append({"teste": nome, "aprovado": bool(cond), "obs": str(obs)[:240]})


class Silencioso(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def numero(pg, card):
    t = (pg.locator(f'[data-card="{card}"] .val').first.text_content() or "").strip().replace(".", "")
    return int(t) if t.isdigit() else (0 if t in ("—", "-", "") else t)


def foto(pg, nome, rotulo):
    pg.wait_for_timeout(500)
    arq = imagens / f"{len(r['cliques']) + 1:02d}-{nome}.png"
    pg.screenshot(path=str(arq), full_page=False)
    valores = {c: numero(pg, c) for c in ("decisions", "deferidos", "indeferidos", "refeitos", "semEfeito")}
    r["cliques"].append({"clique": rotulo, "imagem": arq.name, "cartoes": valores})
    return valores


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Silencioso, directory=str(pasta)))
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}/index.html"
with sync_playwright() as p:
    nav = p.chromium.launch(**NAVEGADOR)
    pg = nav.new_page(viewport={"width": 1440, "height": 1000}); erros = []
    pg.on("pageerror", lambda e: erros.append(str(e)))
    pg.goto(url); pg.wait_for_load_state("networkidle")
    escopo = pg.locator("#validationScope")
    if escopo.count() and escopo.is_visible():
        escopo.select_option("conferido")
    v = foto(pg, "confirmadas-visao-geral", "Confirmadas · Visão geral")
    ok("Confirmadas: Decisões = linhas do painel.csv", v["decisions"] == esperado["geral"], f"tela {v['decisions']} × csv {esperado['geral']}")
    ok("Confirmadas: Refeitos = eventos validados", v["refeitos"] == refeitos_confirmados,
       f"tela {v['refeitos']} × validados {refeitos_confirmados} (022 e 009 aguardam validação humana)")
    ok("Confirmadas: Sem efeito = 0 (nenhum comprovado em janeiro)", v["semEfeito"] == sem_efeito_real, f"tela {v['semEfeito']}")
    for vista, rotulo in (("vertical", "Progressão Vertical"), ("horizontal", "Progressão Horizontal"), ("tempo", "Tempo de Serviço")):
        pg.locator(f'button[data-view="{vista}"]').first.click()
        v = foto(pg, f"confirmadas-{vista}", f"Confirmadas · {rotulo}")
        ok(f"{rotulo}: Decisões = linhas do painel.csv", v["decisions"] == esperado[vista], f"tela {v['decisions']} × csv {esperado[vista]}")
    pg.locator('button[data-view="geral"]').first.click()
    if escopo.count():
        # No layout de consulta o seletor fica oculto (a barra dele não aparece); o teste aciona o MESMO controle pela
        # página, como faria o clique, e registra isso no resultado.
        oculto = not escopo.is_visible()
        r["seletor_em_conferencia"] = "oculto no layout; acionado por script" if oculto else "visível; clicado"
        if oculto:
            escopo.evaluate("(s)=>{s.value='pendente';s.dispatchEvent(new Event('change',{bubbles:true}));}")
        else:
            escopo.select_option("pendente")
        v = foto(pg, "em-conferencia-visao-geral", "Em conferência · Visão geral")
        ok("Em conferência: Refeitos = republicações aguardando validação (022 e 009)", v["refeitos"] == refeitos_pendentes,
           f"tela {v['refeitos']} × eventos em conferência {refeitos_pendentes}")
        ok("Em conferência: Sem efeito = 0", v["semEfeito"] == sem_efeito_real, f"tela {v['semEfeito']}")
        se = pg.locator('[data-card="semEfeito"]').first
        if se.is_visible() and se.is_enabled():
            se.click()
            estado_se = "clicado"
        else:
            estado_se = "sem evento: cartão desabilitado (nada a filtrar)"
        foto(pg, "em-conferencia-sem-efeito", f"Em conferência · Sem efeito ({estado_se})")
        ok("Sem efeito: estado vazio sem erro", not erros, estado_se + ("; " + "; ".join(erros) if erros else ""))
        if se.is_visible() and se.is_enabled() and estado_se == "clicado":
            se.click()                                  # tira o filtro antes do próximo clique
        cartao = pg.locator('[data-card="refeitos"]').first
        if cartao.is_visible() and cartao.is_enabled():
            cartao.click()
            foto(pg, "em-conferencia-refeitos", "Em conferência · clique em Refeitos")
            ok("clique em Refeitos aplica o filtro", "Atos refeitos" in (pg.content() or ""), "chip 'Atos refeitos / retificados'")
        else:
            ok("clique em Refeitos", False, "cartão desabilitado ou oculto com eventos em conferência")
    else:
        ok("seletor de escopo existe na página", False, "#validationScope não encontrado")
    ok("sem erro de script na página", not erros, "; ".join(erros))
    nav.close()
srv.shutdown()
r["aprovadas"] = sum(x["aprovado"] for x in r["verificacoes"]); r["total"] = len(r["verificacoes"])
r["nota"] = "as imagens têm nomes publicados no Diário e ficam só na pasta privada"
saida.parent.mkdir(parents=True, exist_ok=True)
saida.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps({"aprovadas": r["aprovadas"], "total": r["total"]}))
sys.exit(0 if r["aprovadas"] == r["total"] else 1)
