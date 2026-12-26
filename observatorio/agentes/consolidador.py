"""Agente 4 - Consolidador: roda os outros, dá o veredito (OK / ALERTA) e separa público de privado."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import eventos, regressao, silencio


def _veredito(r: dict) -> list[str]:
    alertas = []
    if r["regressao"]["publico"].get("sumiram"):
        alertas.append("REGRESSAO_DECISOES_SUMIRAM")
    if r["regressao"]["publico"].get("fora_sem_substituta"):
        alertas.append("DECISOES_FORA_SEM_SUBSTITUTA")
    if r["regressao"]["publico"].get("alteradas"):
        alertas.append("REGRESSAO_DECISOES_ALTERADAS")
    for nome in ("silencio", "regressao"):
        if r[nome]["publico"].get("edicoes_com_erro"):
            alertas.append(f"{nome.upper()}_EDICOES_COM_ERRO")
    if r["silencio"]["publico"].get("atos_com_falta"):
        alertas.append("SILENCIO_ATOS_COM_FALTA")
    p = r["eventos"]["publico"]
    for k in ("REPUBLICACAO_SEM_DATA_ORIGINAL", "SEM_EFEITO_SEM_VINCULO"):
        if p.get(k):
            alertas.append(k)
    return alertas


def executar(banco: Path, classificar=None) -> dict:
    if classificar is None:
        from observatorio.gerencias.gediv.classificador import classificar
    conn = sqlite3.connect(f"file:{banco}?mode=ro", uri=True)
    try:
        r = {"silencio": silencio.auditar(conn, classificar),
             "eventos": eventos.verificar(conn),
             "regressao": regressao.comparar(conn, classificar)}
    finally:
        conn.close()
    alertas = _veredito(r)
    return {"quando": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "veredito": "ALERTA" if alertas else "OK", "alertas": alertas,
            "publico": {k: v["publico"] for k, v in r.items()},
            "privado": {k: v["privado"] for k, v in r.items()}}
