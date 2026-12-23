"""Gera a página ESTÁTICA da réplica privada a partir SOMENTE de painel.csv (+ painel.meta.json).

Usa a montagem e a validação oficiais (observatorio.nuvem.cloudflare.montar_painel): layout, cores e cabeçalho do
painel aprovado ficam intactos. Não lê banco, Excel nem PDF. O acesso é controlado por quem hospeda a página
(link privado autenticado); a página não guarda senha. Uso:
  python -m observatorio.replica.estatico_csv --pasta <pasta com painel.csv> --saida <pasta>
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from ..nuvem import cloudflare as CF
from .servidor_csv import pacote_do_csv


def montar_com_eventos(pacote: dict) -> tuple[str, str]:
    """Só para a réplica PRIVADA: o pacote público recusa evento ainda não validado (e deve recusar). Aqui a página é montada e
    validada sem os eventos, e eles entram depois, para testar os cartões Refeitos e Sem efeito em conferência."""
    eventos = pacote.get("events") or []
    html, estado = CF.montar_painel({**pacote, "events": []})
    if eventos:
        partes = html.split("d.events=[];")
        assert len(partes) >= 2, "ponto dos eventos não encontrado na página"
        html = ("d.events=" + json.dumps(eventos, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";").join(partes)
    return html, estado


def gerar(pasta: Path, saida: Path, nome_sessao: str = "Teste privado — réplica") -> dict:
    pacote = pacote_do_csv(pasta)
    html, estado = montar_com_eventos(pacote)
    html = html.replace(CF.USUARIO_MARCA, json.dumps(nome_sessao))
    saida.mkdir(parents=True, exist_ok=True)
    (saida / "index.html").write_text(html, encoding="utf-8")
    csv_bytes = (pasta / "painel.csv").read_bytes()
    man = {"origem_unica": "painel.csv", "painel_csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
           "registros": len(pacote["rows"]), "index_sha256": hashlib.sha256(html.encode("utf-8")).hexdigest(),
           "estado_publicacao": json.loads(estado) if isinstance(estado, str) else estado}
    (saida / "manifesto-replica.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return man


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pasta", required=True)
    ap.add_argument("--saida", required=True)
    a = ap.parse_args()
    m = gerar(Path(a.pasta), Path(a.saida))
    print(json.dumps({k: m[k] for k in ("painel_csv_sha256", "registros", "index_sha256")}))
