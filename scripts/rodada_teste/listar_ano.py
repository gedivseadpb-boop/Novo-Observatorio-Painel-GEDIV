"""Lista do site, sem baixar nada: que Diários existem em cada mês. Só dia, tipo e nome da edição, que já são públicos.

    python scripts/rodada_teste/listar_ano.py --saida PASTA"""
import argparse, calendar, contextlib, sqlite3, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.operacao.__main__ import main as cli

p = argparse.ArgumentParser(); p.add_argument("--saida", type=Path, required=True); a = p.parse_args()
a.saida.mkdir(parents=True)
for ano, mes in [(2026, m) for m in range(1, 13)] + [(2027, 1)]:
    fim = date(ano, mes, calendar.monthrange(ano, mes)[1])
    with open(a.saida / "registro.txt", "a", encoding="utf-8") as f, contextlib.redirect_stdout(f):
        try:
            c = cli(["coletar-intervalo", "--fonte", "auniao", "--inicio", f"{ano}-{mes:02d}-01", "--fim", fim.isoformat(), "--dry-run", "--dados", str(a.saida / "dados")])
        except SystemExit as e:
            c = e.code
    print("MES", ano, mes, "CODIGO", c)
con = sqlite3.connect(a.saida / "dados" / "observatorio.sqlite3")
for r in con.execute("SELECT data_publicacao, tipo, ordem, rotulo, url FROM publicacao ORDER BY 1, 3"):
    print("DIARIO", *r, sep="|")
for (t,) in con.execute("SELECT name FROM sqlite_master WHERE name LIKE 'varredura%'").fetchall():
    for r in con.execute(f"SELECT * FROM {t}"):
        print("VARREDURA", *r, sep="|")
