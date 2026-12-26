"""Passagem da base do computador para a nuvem, sem o Google Drive para computador e sem passo manual.

O computador da responsável já tem acesso ao armazenamento do painel na Cloudflare (é por ele que publica o painel).
Então o computador deixa ali, por pouco tempo, o pacote da base (sem os PDFs e sem o segredo das senhas), em partes
de até 20 MB. Na leitura seguinte da nuvem, o robô do GitHub junta as partes, confere a impressão digital (SHA-256),
grava o pacote no arquivo reservado da base no Drive e APAGA as partes da Cloudflare.

As chaves usadas ("migracao:...") nunca são servidas pelo painel: o site só lê as chaves do painel, da tela de login
e dos usuários. A importação só acontece enquanto o arquivo da base no Drive ainda for a reserva vazia: depois que a
nuvem começou, um pacote antigo do computador nunca substitui a base da nuvem (ele é apagado sem ser usado).
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import estado  # noqa: E402

PREFIXO = os.environ.get("GEDIV_MIGRACAO_PREFIXO") or "migracao:"
PARTE = 20 * 1024 * 1024                  # o limite da Cloudflare é 25 MB por chave
NAMESPACE_TITULO = "observatorio-gediv-painel"
API_CF = "https://api.cloudflare.com/client/v4"


class ErroMigracao(RuntimeError):
    pass


def _manifesto_chave() -> str:
    return PREFIXO + "manifesto"


def _parte_chave(i: int) -> str:
    return f"{PREFIXO}parte-{i:03d}"


# ---------------------------------------------------------------- lado do computador (wrangler já logado)

def enviar_do_computador(pacote: Path, kv_id: str, wrangler, aviso=None) -> dict:
    """Grava o pacote em partes e, por último, o manifesto (a nuvem só importa quando o manifesto existe)."""
    dados = pacote.read_bytes()
    partes = [dados[i:i + PARTE] for i in range(0, len(dados), PARTE)] or [b""]
    with tempfile.TemporaryDirectory() as tmp:
        for i, pedaco in enumerate(partes):
            arq = Path(tmp) / f"parte-{i:03d}"
            arq.write_bytes(pedaco)
            if aviso:
                aviso(f"  Enviando parte {i + 1} de {len(partes)}...", flush=True)
            wrangler(["kv", "key", "put", _parte_chave(i), "--namespace-id", kv_id, "--path", str(arq), "--remote"])
            arq.unlink()
        manifesto = {"partes": len(partes), "tamanho": len(dados), "sha256": hashlib.sha256(dados).hexdigest(),
                     "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        arq = Path(tmp) / "manifesto.json"
        arq.write_text(json.dumps(manifesto), encoding="utf-8")
        wrangler(["kv", "key", "put", _manifesto_chave(), "--namespace-id", kv_id, "--path", str(arq), "--remote"])
    return manifesto


# ---------------------------------------------------------------- lado da nuvem (API da Cloudflare com o token)

def _cf(metodo: str, caminho: str, bruto: bool = False):
    req = urllib.request.Request(API_CF + caminho, method=metodo,
                                 headers={"Authorization": "Bearer " + os.environ["CLOUDFLARE_API_TOKEN"]})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            corpo = r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise ErroMigracao(f"Cloudflare respondeu HTTP {e.code}") from None
    except (OSError, HTTPException) as e:
        raise ErroMigracao(f"Cloudflare fora do ar ({type(e).__name__})") from None
    return corpo if bruto else json.loads(corpo)


def _namespace(conta: str) -> str | None:
    lista = (_cf("GET", f"/accounts/{conta}/storage/kv/namespaces?per_page=100") or {}).get("result") or []
    achados = [n["id"] for n in lista if n.get("title") == NAMESPACE_TITULO]
    return achados[0] if len(achados) == 1 else None


def _valor(conta: str, ns: str, chave: str) -> bytes | None:
    return _cf("GET", f"/accounts/{conta}/storage/kv/namespaces/{ns}/values/{urllib.parse.quote(chave, safe='')}",
               bruto=True)


def _apagar(conta: str, ns: str, chaves: list[str]) -> None:
    for chave in chaves:
        _cf("DELETE", f"/accounts/{conta}/storage/kv/namespaces/{ns}/values/{urllib.parse.quote(chave, safe='')}")


def importar_para_drive() -> str:
    """Se o computador deixou a base na Cloudflare, grava no Drive e apaga da Cloudflare.

    Devolve: SEM_TOKEN, SEM_PACOTE, IMPORTADA ou IGNORADA_BASE_JA_NA_NUVEM. Erros viram ErroMigracao/ErroEstado."""
    conta = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not os.environ.get("CLOUDFLARE_API_TOKEN") or not conta:
        return "SEM_TOKEN"
    ns = _namespace(conta)
    if not ns:
        return "SEM_PACOTE"
    bruto = _valor(conta, ns, _manifesto_chave())
    if bruto is None:
        return "SEM_PACOTE"
    manifesto = json.loads(bruto)
    chaves = [_parte_chave(i) for i in range(int(manifesto["partes"]))] + [_manifesto_chave()]
    info = estado.localizar()                          # o arquivo reservado da base precisa existir (1 só)
    if not estado.e_reserva(info):
        _apagar(conta, ns, chaves)                     # a nuvem já tem a base: o pacote antigo não é usado
        return "IGNORADA_BASE_JA_NA_NUVEM"
    with tempfile.TemporaryDirectory() as tmp:
        pacote = Path(tmp) / estado.NOME_NO_DRIVE
        resumo = hashlib.sha256()
        with open(pacote, "wb") as f:
            for chave in chaves[:-1]:
                pedaco = _valor(conta, ns, chave)
                if pedaco is None:
                    raise ErroMigracao("falta uma parte do pacote na Cloudflare")
                resumo.update(pedaco)
                f.write(pedaco)
        if pacote.stat().st_size != int(manifesto["tamanho"]) or resumo.hexdigest() != manifesto["sha256"]:
            raise ErroMigracao("o pacote chegou diferente do que o computador enviou")
        conferencia = Path(tmp) / "conferencia"            # abre o pacote e confere a base antes de gravar no Drive
        import tarfile
        with tarfile.open(pacote, "r:gz") as t:
            t.extractall(conferencia, filter="data")
        estado._conferir_banco(conferencia / estado.BANCO)
        estado.gravar_conteudo(info["id"], pacote)
        print(f"base importada do computador: {pacote.stat().st_size / 1_048_576:.1f} MB compactados", file=sys.stderr)
    _apagar(conta, ns, chaves)
    return "IMPORTADA"
