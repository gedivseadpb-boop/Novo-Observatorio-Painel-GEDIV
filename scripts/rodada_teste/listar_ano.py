"""Lista do site, sem baixar nada: edições que aparecem na pasta de um mês com data de outro mês. Só nomes e endereços públicos.

    python scripts/rodada_teste/listar_ano.py --saida PASTA"""
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.coleta import coletor as C, fontes as F
from observatorio.nucleo import banco as B

p = argparse.ArgumentParser(); p.add_argument("--saida", type=Path, required=True); a = p.parse_args()
a.saida.mkdir(parents=True)
banco, fonte = B.Banco(a.saida / "observatorio.sqlite3"), F.FONTES["auniao"]()
politica = C.politica_da(fonte, None)
itens, parcial = C._ler_listagem(fonte, politica, C.Guarda(banco, fonte.sigla), fonte.url_mes(2026, 2))
print("TOTAL", len(itens), "PARCIAL", parcial)
for i in itens.values():
    if i.data is None or i.data.month != 2:
        print("DIARIO", i.data, i.tipo, i.ordem, i.rotulo, i.url, sep="|")
