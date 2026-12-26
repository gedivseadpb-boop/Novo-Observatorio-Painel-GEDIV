"""Agente 2 - Verificador de eventos: republicação sem data do original; Sem efeito sem vínculo."""
from __future__ import annotations

import collections
import json

from observatorio.gerencias.gediv.processo import INICIO_DA_BASE


def verificar(conn) -> dict:
    tot, casos = collections.Counter(), []
    for id_, tipo, estado, citadas, original, sugerido in conn.execute(
            "select id, tipo, coalesce(estado,''), coalesce(publicacoes_citadas,'[]'), ato_original_id, ato_sugerido_id "
            "from evento where gerencia = 'GEDIV'"):
        tot[f"eventos_{tipo}"] += 1
        try:
            datas = json.loads(citadas) or []
        except ValueError:
            datas = []
        problema = None
        if datas and all(d < INICIO_DA_BASE for d in datas) and not (original or sugerido):
            tot["ORIGINAL_ANTERIOR_A_BASE"] += 1     # informação, não falha: não há como vincular a um Diário que a base não cobre
        elif tipo == "REPUBLICACAO" and not datas:
            problema = "REPUBLICACAO_SEM_DATA_ORIGINAL"
        elif tipo in ("SEM_EFEITO", "TORNADO_SEM_EFEITO") and not (original or sugerido):
            problema = "SEM_EFEITO_SEM_VINCULO"
        if problema:
            tot[problema] += 1
            casos.append({"evento": id_, "problema": problema, "estado": estado})
    return {"publico": dict(tot), "privado": casos}
