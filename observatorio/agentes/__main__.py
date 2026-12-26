"""python -m observatorio.agentes --dados PASTA

Audita a base SÓ LENDO. Na tela, só contagens; os casos ficam em PASTA/conferencia/agentes.json.
ALERTA é aviso para conferência, não falha: o código de saída continua 0.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .consolidador import executar


def principal(argv=None, classificar=None) -> int:
    p = argparse.ArgumentParser(prog="python -m observatorio.agentes")
    p.add_argument("--dados", required=True, type=Path)
    dados = p.parse_args(argv).dados
    r = executar(dados / "observatorio.sqlite3", classificar)
    destino = dados / "conferencia" / "agentes.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("AGENTES " + json.dumps({"veredito": r["veredito"], "alertas": r["alertas"], **r["publico"]},
                                  ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
