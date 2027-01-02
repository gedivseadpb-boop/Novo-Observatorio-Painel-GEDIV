"""Lista do site, sem baixar nada: as edições das pastas de dezembro e janeiro e as de "Edições recentes". Só nomes e endereços públicos.

    python scripts/rodada_teste/listar_ano.py --saida PASTA"""
import argparse, sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.coleta import coletor as C, fontes as F
from observatorio.nucleo import banco as B

p = argparse.ArgumentParser(); p.add_argument("--saida", type=Path, required=True); a = p.parse_args()
a.saida.mkdir(parents=True)
banco, fonte = B.Banco(a.saida / "observatorio.sqlite3"), F.FONTES["auniao"]()
politica = C.politica_da(fonte, None)
for onde, endereco in (("dezembro", fonte.url_mes(2026, 12)), ("janeiro", fonte.url_mes(2027, 1)), ("recentes", fonte.url_recentes())):
    try:
        itens, parcial = C._ler_listagem(fonte, politica, C.Guarda(banco, fonte.sigla), endereco)
    except Exception as erro:       # a pasta do ano novo pode ainda não existir
        print("LISTA", onde, "sem resposta:", type(erro).__name__); continue
    print("LISTA", onde, len(itens), "PARCIAL", parcial)
    for i in sorted(itens.values(), key=lambda i: str(i.data)):
        if i.data is None or i.data >= date(2026, 12, 28):
            print("DIARIO", onde, i.data, i.tipo, i.ordem, i.rotulo, i.url, sep="|")
