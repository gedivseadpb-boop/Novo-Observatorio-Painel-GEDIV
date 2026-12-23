"""Portão sem regressão da VERSÃO ÚNICA.

Roda a suíte inteira e compara com a linha de base guardada em
docs/versao-unica/linha-de-base-testes.json. Reprova (código 1) se qualquer
teste que passava antes agora falha, dá erro, é pulado ou sumiu.

Uso:
    python3 scripts/portao_sem_regressao.py            # compara com a linha de base
    python3 scripts/portao_sem_regressao.py --gravar   # grava nova linha de base (só depois de aprovar)
"""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
BASE = RAIZ / "docs" / "versao-unica" / "linha-de-base-testes.json"


class _Coletor(unittest.TextTestResult):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.situacao: dict[str, str] = {}

    def addSuccess(self, test):
        super().addSuccess(test); self.situacao[test.id()] = "passou"

    def addFailure(self, test, err):
        super().addFailure(test, err); self.situacao[test.id()] = "falhou"

    def addError(self, test, err):
        super().addError(test, err); self.situacao[test.id()] = "erro"

    def addSkip(self, test, reason):
        super().addSkip(test, reason); self.situacao[test.id()] = "pulado"

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err); self.situacao[test.id()] = "passou"

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test); self.situacao[test.id()] = "falhou"


def rodar() -> dict[str, str]:
    sys.path.insert(0, str(RAIZ))
    suite = unittest.defaultTestLoader.discover(str(RAIZ / "tests"), top_level_dir=str(RAIZ))
    runner = unittest.TextTestRunner(resultclass=_Coletor, verbosity=0, stream=open("/dev/null", "w") if sys.platform != "win32" else sys.stderr)
    return runner.run(suite).situacao


def resumo(sit: dict[str, str]) -> dict[str, int]:
    r = {"total": len(sit)}
    for v in ("passou", "falhou", "erro", "pulado"):
        r[v] = sum(1 for x in sit.values() if x == v)
    return r


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gravar", action="store_true")
    args = ap.parse_args()
    atual = rodar()
    r = resumo(atual)
    print(f"Rodados {r['total']}: {r['passou']} passaram, {r['falhou']} falharam, {r['erro']} com erro, {r['pulado']} pulados.")
    if args.gravar:
        if r["falhou"] or r["erro"]:
            print("NÃO GRAVADO: há falhas ou erros. A linha de base só aceita suíte sem falha.")
            return 1
        BASE.parent.mkdir(parents=True, exist_ok=True)
        BASE.write_text(json.dumps({"gravado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                    "resumo": r, "testes": dict(sorted(atual.items()))},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Linha de base gravada em {BASE.relative_to(RAIZ)}.")
        return 0
    if not BASE.exists():
        print("Sem linha de base. Rode com --gravar primeiro.")
        return 1
    base = json.loads(BASE.read_text(encoding="utf-8"))["testes"]
    piorou = [(t, atual.get(t, "sumiu")) for t, v in base.items() if v == "passou" and atual.get(t) != "passou"]
    novos_ruins = [t for t, v in atual.items() if t not in base and v in ("falhou", "erro")]
    if piorou or novos_ruins:
        print("REPROVADO: regressão.")
        for t, v in piorou:
            print(f"  passava e agora {v}: {t}")
        for t in novos_ruins:
            print(f"  teste novo com problema: {t}")
        return 1
    print(f"APROVADO: nenhum dos {sum(1 for v in base.values() if v == 'passou')} testes que passavam piorou.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
