"""D-19. Preserve as duas publicações na revisão. Só o original é decisão.
O painel associa o efeito ao ato por evento validado e pela data do evento.
"""
from __future__ import annotations

import json
import re

ORIGINAL, REPUBLICACAO = "ORIGINAL", "REPUBLICACAO"
CAMPOS_PAINEL = {"numero": "resenha", "data": "data"}
CAMPOS_PLANILHA = {"numero": "numero", "data": "data_publicacao"}
_ORIGINAL_EM = re.compile(r"publicação original em (\d{4}-\d{2}-\d{2})")


def _norm(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _pendencias(linha) -> list[str]:
    bruto = linha.get("pendencias")
    if isinstance(bruto, str):
        try:
            bruto = json.loads(bruto or "[]")
        except ValueError:
            bruto = []
    return [str(x) for x in (bruto or [])]


def data_original(linha) -> str | None:
    for p in _pendencias(linha):
        m = _ORIGINAL_EM.search(p)
        if m:
            return m.group(1)
    return None


def _eh_republicacao_de_correcao(linha) -> bool:
    return any(p.startswith(("republicado por incorreção", "republicado para correção", "republicação")) for p in _pendencias(linha))


def _chave_decisao(linha) -> str:
    return _norm(linha.get("processo")) or ("M" + _norm(linha.get("matricula")))


def consolidar(linhas: list[dict], campos: dict | None = None) -> list[dict]:
    # A data citada no carimbo é documental. Não promove linha nem comprova vínculo.
    return [
        {**linha, "data_original": data_original(linha) or "N/A"}
        if linha.get("natureza") == REPUBLICACAO else linha
        for linha in linhas
    ]
