"""Retrato do Observatório (só leitura): o que está no painel, quais diários já foram baixados e lidos, e o que
ainda está em conferência e por quê. Não publica nada, não muda o banco e não usa a internet.

Gera, na Área de Trabalho:
  - "Retrato do Observatorio <data>.png": uma imagem com o resumo (abre sozinha);
  - "Decisoes em conferencia <data>.csv": uma linha por decisão fora do painel, com o motivo (abre no Excel).
Nenhum dos dois tem nome, matrícula ou número de processo.

    python scripts/retrato_gediv.py --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
EIXOS = {"progressao": "Progressão Funcional", "tempo": "Tempo de Serviço"}
SITUACOES = {
    "DIVERGENTE": "As leituras da página não concordam",
    "ALERTA": "As leituras concordam, mas uma checagem acusou problema",
    "INCOMPLETA": "Falta um dado na decisão (nome, matrícula ou processo)",
    "POUCAS_LEITURAS": "A página teve poucas leituras",
    "SEM_PDF": "O PDF do diário não está no computador",
    "AGUARDANDO_CONFERENCIA": "Ainda não passou pela conferência",
    "RETIDA_PELA_TRAVA": "As leituras concordam, mas a resenha ou a página não fechou",
}
CAMPOS = {"servidor": "nome", "matricula": "matrícula", "processo": "processo", "regras": "checagem",
          "resenha": "resenha", "pagina": "página"}


def _ro(banco: Path):
    con = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _br(d: str | None) -> str:
    if not d:
        return "—"
    try:
        x = date.fromisoformat(d[:10])
    except ValueError:
        return d
    return f"{x.day:02d}/{x.month:02d}/{x.year}"


def _mil(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def coletar(dados: Path) -> dict:
    """Tudo de que o retrato precisa, lido do banco sem alterar nada."""
    from observatorio.operacao import painel_drive, publico
    banco = dados / "observatorio.sqlite3"
    with tempfile.TemporaryDirectory() as t:                       # nada é gravado na pasta de dados
        publico.exportar(dados, None, None, Path(t) / "publico.json")
        pacote = json.loads((Path(t) / "publico.json").read_text(encoding="utf-8"))
        situacao = painel_drive.situacao_leituras(dados)
    cab, linhas = situacao[0], [dict(zip(situacao[0], l)) for l in situacao[1:]]
    with closing(_ro(banco)) as con:
        tem = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        diverg, leitores = {}, {}
        if "consenso" in tem:
            for r in con.execute("SELECT decisao_id, divergencias, leitores FROM consenso"):
                try:
                    diverg[r[0]] = json.loads(r[1] or "{}")
                    leitores[r[0]] = len(json.loads(r[2] or "[]"))
                except ValueError:
                    diverg[r[0]] = {}
        leitura = {r["sha256"]: r["situacao"] for r in con.execute("SELECT sha256, situacao FROM leitura")} \
            if "leitura" in tem else {}
        diarios = [dict(r) for r in con.execute(
            "SELECT data_publicacao, tipo, estado, sha256, ultimo_erro FROM publicacao "
            "ORDER BY data_publicacao, tipo, ordem")]
        urls = {r[0]: r[1] for r in con.execute(
            "SELECT d.id, p.url FROM decisao d JOIN publicacao p ON p.sha256 = d.sha256")} \
            if "decisao" in tem else {}
    for d in diarios:
        d["lido"] = leitura.get(d["sha256"] or "", "")
    return {"pacote": pacote, "linhas": linhas, "diverg": diverg, "leitores": leitores, "diarios": diarios,
            "urls": urls}


def discordaram(c: dict, decisao_id: str) -> tuple[int, int]:
    """Quantas leituras discordaram (das que leram a página). As regras de checagem não contam como leitura."""
    nomes = set()
    for campo, v in (c["diverg"].get(decisao_id) or {}).items():
        if campo != "regras" and isinstance(v, list) and v != ["ausente"]:
            nomes.update(v)
    return len(nomes), c["leitores"].get(decisao_id, 0)


def _faixa(n: int, total: int) -> str:
    if not total:
        return "sem conferência das leituras"
    if n == 0:
        return "nenhuma leitura discordou (outro motivo)"
    return "só 1 leitura discordou" if n == 1 else f"{n} leituras discordaram"


def _motivo(linha: dict, diverg: dict) -> str:
    sit = linha["situacao_leituras"]
    texto = SITUACOES.get(sit, sit)
    d = diverg.get(linha["id"]) or {}
    campos = [CAMPOS.get(c, c) for c, v in d.items() if v and v != ["ausente"]]
    ausentes = [CAMPOS.get(c, c) for c, v in d.items() if v == ["ausente"]]
    extra = []
    if campos:
        extra.append("não bateu: " + ", ".join(dict.fromkeys(campos)))
    if ausentes:
        extra.append("faltou: " + ", ".join(dict.fromkeys(ausentes)))
    return texto + (" (" + "; ".join(extra) + ")" if extra else "")


def _ordem_faixa(item) -> tuple:
    k = item[0]
    if k.startswith("só"):
        return (0, 1)
    if k[0].isdigit():
        return (0, int(k.split()[0]))
    return (1, k)


def resumir(c: dict) -> dict:
    rows = c["pacote"]["rows"]
    no_ar = Counter()
    for r in rows:
        chave = EIXOS.get(r.get("axis"), r.get("axis"))
        if r.get("axis") == "progressao":
            chave += f" {r.get('modality') or ''}".rstrip()
        no_ar[chave] += 1
    fora = [l for l in c["linhas"] if l["no_painel"] != "SIM"]
    por_motivo = Counter(SITUACOES.get(l["situacao_leituras"], l["situacao_leituras"]) for l in fora)
    por_campo = Counter()
    por_faixa = Counter(_faixa(*discordaram(c, l["id"])) for l in fora)
    for l in fora:
        for campo, v in (c["diverg"].get(l["id"]) or {}).items():
            if v and v != ["ausente"]:
                por_campo[CAMPOS.get(campo, campo)] += 1
    por_mes = defaultdict(lambda: {"diarios": 0, "baixados": 0, "lidos": 0, "com_pendencia": 0, "no_ar": 0,
                                   "em_conferencia": 0})
    for d in c["diarios"]:
        m = (d["data_publicacao"] or "")[:7]
        por_mes[m]["diarios"] += 1
        por_mes[m]["baixados"] += d["estado"] == "BAIXADA"
        por_mes[m]["lidos"] += d["lido"].startswith("LIDA")
        por_mes[m]["com_pendencia"] += d["lido"] == "LIDA_COM_PENDENCIAS"
    for r in rows:
        por_mes[(r.get("date") or "")[:7]]["no_ar"] += 1
    for l in fora:
        por_mes[(l["date"] or "")[:7]]["em_conferencia"] += 1
    por_dia = defaultdict(lambda: {"no_ar": 0, "em_conferencia": 0})
    for r in rows:
        por_dia[r.get("date") or ""]["no_ar"] += 1
    for l in fora:
        por_dia[l["date"] or ""]["em_conferencia"] += 1
    ultimos = c["diarios"][-15:]
    for d in ultimos:
        d.update(por_dia.get(d["data_publicacao"], {"no_ar": 0, "em_conferencia": 0}))
    problemas = [d for d in c["diarios"] if d["estado"] != "BAIXADA" or not d["lido"].startswith("LIDA")]
    return {
        "periodo": c["pacote"].get("periodo") or {},
        "no_ar_total": len(rows), "no_ar": no_ar,
        "deferidos": sum(r.get("merit") == "deferido" and not r.get("semEfeito") for r in rows),
        "indeferidos": sum(r.get("merit") == "indeferido" and not r.get("semEfeito") for r in rows),
        "fora": fora, "fora_total": len(fora), "por_motivo": por_motivo, "por_campo": por_campo,
        "por_faixa": por_faixa,
        "por_mes": dict(sorted(por_mes.items())), "ultimos": ultimos, "problemas": problemas,
        "diarios_total": len(c["diarios"]),
        "baixados_total": sum(d["estado"] == "BAIXADA" for d in c["diarios"]),
        "lidos_total": sum(d["lido"].startswith("LIDA") for d in c["diarios"]),
        "primeiro": c["diarios"][0]["data_publicacao"] if c["diarios"] else None,
        "ultimo": c["diarios"][-1]["data_publicacao"] if c["diarios"] else None,
    }


def _tabela(cab: list[str], linhas: list[list], dir_a_partir: int = 1) -> str:
    th = "".join(f"<th{' class=n' if i >= dir_a_partir else ''}>{html.escape(c)}</th>" for i, c in enumerate(cab))
    tr = "".join("<tr>" + "".join(f"<td{' class=n' if i >= dir_a_partir else ''}>{html.escape(str(v))}</td>"
                                  for i, v in enumerate(l)) + "</tr>" for l in linhas)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def montar_html(s: dict, agora: datetime) -> str:
    per = s["periodo"]
    cards = [("No painel agora", _mil(s["no_ar_total"]), f"{_mil(s['deferidos'])} deferidas · "
              f"{_mil(s['indeferidos'])} indeferidas"),
             ("Em conferência (fora do painel)", _mil(s["fora_total"]), "aparecem quando as leituras concordarem"),
             ("Diários baixados e lidos", f"{_mil(s['lidos_total'])} de {_mil(s['diarios_total'])}",
              f"de {_br(s['primeiro'])} a {_br(s['ultimo'])}")]
    cards_html = "".join(f"<div class=card><div class=r>{html.escape(a)}</div><div class=v>{html.escape(b)}</div>"
                         f"<div class=s>{html.escape(c)}</div></div>" for a, b, c in cards)
    eixos = _tabela(["Eixo", "Decisões no painel"], [[k, _mil(v)] for k, v in sorted(s["no_ar"].items())])
    motivos = _tabela(["Por que está em conferência", "Decisões"],
                      [[k, _mil(v)] for k, v in s["por_motivo"].most_common()])
    campos = _tabela(["O que não bateu entre as leituras", "Decisões"],
                     [[k, _mil(v)] for k, v in s["por_campo"].most_common()]) if s["por_campo"] else ""
    faixas = _tabela(["Quantas leituras discordaram", "Decisões"],
                     [[k, _mil(v)] for k, v in sorted(s["por_faixa"].items(), key=_ordem_faixa)]) \
        if s["por_faixa"] else ""
    meses = _tabela(["Mês", "Diários", "Baixados", "Lidos", "Lidos com aviso", "No painel", "Em conferência"],
                    [[f"{MESES[int(m[5:7]) - 1]}/{m[:4]}" if len(m) == 7 else (m or "sem data"), v["diarios"],
                      v["baixados"], v["lidos"], v["com_pendencia"], _mil(v["no_ar"]), _mil(v["em_conferencia"])]
                     for m, v in s["por_mes"].items()])
    lido = {"LIDA": "sim", "LIDA_COM_PENDENCIAS": "sim, com aviso", "": "não"}
    ultimos = _tabela(["Diário", "Tipo", "Baixado", "Lido", "No painel", "Em conferência"],
                      [[_br(d["data_publicacao"]), d["tipo"], "sim" if d["estado"] == "BAIXADA" else "não",
                        lido.get(d["lido"], d["lido"]), d["no_ar"], d["em_conferencia"]] for d in s["ultimos"]], 4)
    prob = ""
    if s["problemas"]:
        prob = "<h2>Diários com problema</h2>" + _tabela(
            ["Diário", "Tipo", "Situação"],
            [[_br(d["data_publicacao"]), d["tipo"], ("não baixado" if d["estado"] != "BAIXADA" else "não lido")]
             for d in s["problemas"][:20]], 9)
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><style>
body{{font-family:Segoe UI,system-ui,sans-serif;margin:28px;color:#1d2b36;background:#fff;width:1180px}}
h1{{font-size:24px;margin:0 0 4px}} .sub{{color:#5b6b78;margin-bottom:18px}}
h2{{font-size:17px;margin:22px 0 8px}}
.cards{{display:flex;gap:14px}} .card{{flex:1;border:1px solid #dce8f1;border-radius:10px;padding:14px 16px}}
.r{{color:#5b6b78;font-size:13px}} .v{{font-size:30px;font-weight:700;margin:4px 0}} .s{{color:#5b6b78;font-size:13px}}
.dois{{display:flex;gap:18px;align-items:flex-start}} .dois>div{{flex:1}}
table{{border-collapse:collapse;width:100%;font-size:14px}} th,td{{border-bottom:1px solid #e6eef4;padding:6px 8px;text-align:left}}
th{{background:#f3f7fa}} .n{{text-align:right}}
.nota{{color:#5b6b78;font-size:13px;margin-top:16px}}
</style></head><body>
<h1>Observatório de Dados da GEDIV: retrato da base</h1>
<div class=sub>Gerado em {agora:%d/%m/%Y às %H:%M} neste computador. Painel de {_br(per.get('inicio'))} a {_br(per.get('fim'))}, só os 2 eixos e só decisões confirmadas.</div>
<div class=cards>{cards_html}</div>
<div class=dois><div><h2>O que está no painel</h2>{eixos}</div><div><h2>O que está em conferência</h2>{motivos}{campos}{faixas}</div></div>
<h2>Últimos diários</h2>{ultimos}
<h2>Mês a mês</h2>{meses}
{prob}
<div class=nota>A lista completa das decisões em conferência, com o motivo de cada uma, está na planilha "Decisoes em conferencia" na Área de Trabalho. Sem nomes, matrículas ou processos.</div>
</body></html>"""


def linhas_csv(c: dict, s: dict) -> list[list[str]]:
    cab = ["Data do diário", "Resenha", "Eixo", "Modalidade", "Resultado lido", "Página", "Motivo", "Leituras que discordaram",
           "Link do diário"]
    saida = [cab]
    for l in sorted(s["fora"], key=lambda l: (l["date"] or "", l["resenha"] or "")):
        saida.append([_br(l["date"]), l["resenha"], EIXOS.get(l["axis"], l["axis"]), l["modality"], l["merit"],
                      l["page"], _motivo(l, c["diverg"]), "{} de {}".format(*discordaram(c, l["id"])),
                      c["urls"].get(l["id"], "")])
    return saida


def gravar_csv(linhas: list[list[str]], destino: Path) -> None:
    def cel(v) -> str:
        v = "" if v is None else str(v)
        return '"' + v.replace('"', '""') + '"' if any(x in v for x in ';"\n') else v
    destino.write_text("\n".join(";".join(cel(v) for v in l) for l in linhas) + "\n", encoding="utf-8-sig")


def _foto(html_arq: Path, png: Path, altura: int) -> bool:
    from scripts.manha_gediv import navegador
    exe = navegador()
    if not exe:
        return False
    perfil = Path(tempfile.mkdtemp(prefix="retrato-"))
    extra = os.environ.get("GEDIV_NAVEGADOR_ARGS", "").split()
    try:
        subprocess.run([exe, *extra, "--headless", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                        f"--user-data-dir={perfil}", f"--window-size=1240,{altura}", f"--screenshot={png}",
                        html_arq.resolve().as_uri()], check=False, capture_output=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        pass
    shutil.rmtree(perfil, ignore_errors=True)
    return png.is_file() and png.stat().st_size > 5_000


def _area_de_trabalho() -> Path:
    for p in (Path.home() / "Desktop", Path.home() / "Área de Trabalho", Path.home() / "OneDrive" / "Desktop"):
        if p.is_dir():
            return p
    return Path.home()


def gerar(dados: Path, destino: Path | None = None, agora: datetime | None = None, foto: bool = True) -> dict:
    from observatorio.operacao import preliminar
    agora = agora or datetime.now()
    c = coletar(dados)
    s = resumir(c)
    destino = destino or _area_de_trabalho()
    destino.mkdir(parents=True, exist_ok=True)
    linhas = linhas_csv(c, s)
    texto_csv = "\n".join(";".join(map(str, l)) for l in linhas)
    pagina = montar_html(s, agora)
    for padrao, motivo in preliminar.PROIBIDOS:                    # nada de CPF, matrícula ou processo
        for nome, t in (("planilha", texto_csv), ("imagem", pagina)):
            if padrao.search(t):
                raise RuntimeError(f"dado proibido encontrado no retrato ({nome}: {motivo}); nada foi gravado")
    sufixo = f"{agora:%Y-%m-%d %Hh%M}"
    arq_csv = destino / f"Decisoes em conferencia {sufixo}.csv"
    gravar_csv(linhas, arq_csv)
    arq_html = Path(tempfile.mkdtemp(prefix="retrato-html-")) / "retrato.html"
    arq_html.write_text(pagina, encoding="utf-8")
    altura = 900 + 34 * (len(s["ultimos"]) + len(s["por_mes"]) + max(len(s["no_ar"]), len(s["por_motivo"]) +
                                                                    len(s["por_campo"]) + len(s["por_faixa"])) + min(len(s["problemas"]), 20))
    arq_png = destino / f"Retrato do Observatorio {sufixo}.png"
    tirou = foto and _foto(arq_html, arq_png, altura)
    if not tirou:
        alt = destino / f"Retrato do Observatorio {sufixo}.html"
        shutil.copyfile(arq_html, alt)
        arq_png = alt
    return {"imagem": str(arq_png), "planilha": str(arq_csv), "no_painel": s["no_ar_total"],
            "em_conferencia": s["fora_total"], "diarios": s["diarios_total"], "lidos": s["lidos_total"],
            "ultimo_diario": s["ultimo"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", default=r"C:\GEDIV\dados")
    ap.add_argument("--saida")
    a = ap.parse_args(argv)
    dados = Path(a.dados)
    if not (dados / "observatorio.sqlite3").is_file():
        print(f"Não achei o banco em {dados}. Nada foi feito.")
        return 2
    print("Lendo a base (só leitura, nada é publicado)...")
    try:
        r = gerar(dados, Path(a.saida) if a.saida else None)
    except Exception as erro:
        print(f"PAROU: {type(erro).__name__}: {erro}")
        print("Nada foi alterado. Tire uma foto desta tela e mande para o Claude.")
        return 1
    print("")
    print(f"   No painel: {r['no_painel']} decisões")
    print(f"   Em conferência: {r['em_conferencia']} decisões")
    print(f"   Diários lidos: {r['lidos']} de {r['diarios']} (último: {_br(r['ultimo_diario'])})")
    print(f"   Imagem: {r['imagem']}")
    print(f"   Planilha: {r['planilha']}")
    for arq in (r["imagem"], r["planilha"]):
        try:
            if os.name == "nt":
                os.startfile(arq)
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
