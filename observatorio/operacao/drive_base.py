"""Planilha de conferência e regras aprendidas direto no Google Drive (decisão de 03/12/2026).

A rotina roda na nuvem do GitHub, sem o computador da responsável e sem o "Google Drive para computador". O token do
Google chega em GOOGLE_TOKEN (entrada sem arquivo de chave). Sem token, nada aqui é feito e a rotina segue como antes.

1. ``baixar``: copia a planilha de conferência do Drive para ``<dados>/revisao/base-conferencia-drive.xlsx``. Essa
   cópia é o GABARITO: os SIM/NAO que ela marca são lidos de lá (concordancia, gabarito_completo), não da pasta treino.
2. a etapa "base_de_conferencia" acrescenta na cópia as decisões novas (base_conferencia.acrescentar).
3. ``subir``: regrava a planilha no Drive SÓ se ela não mudou no Drive desde o download e não foi editada nos últimos
   30 minutos (conferência em andamento no editor do Google ou pela extensão). Senão nada é regravado (o trabalho
   dela vence) e as linhas novas entram na próxima coleta.
4. ``subir_regras``: regrava ``regras-aprendidas.xlsx`` no Drive (o arquivo é criado uma vez na pasta do projeto; o
   robô do Google não tem espaço próprio para criar arquivos, só atualiza).

O registro mostra só situações e contagens: nunca o conteúdo nem o identificador do arquivo.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Planilha "GEDIV — 2 eixos — 01-01 a 03-12-2026 (para conferir).xlsx", na pasta 01.PROJETO DOE GEDIV.
ID_PADRAO = os.environ.get("GEDIV_BASE_CONFERENCIA_ID", "")
COPIA = "base-conferencia-drive.xlsx"
_CONTROLE = ".base-conferencia-drive.json"
NOME_REGRAS = os.environ.get("GEDIV_REGRAS_NOME") or "regras-aprendidas.xlsx"   # outro nome só no teste da nuvem


class ErroDrive(RuntimeError):
    pass


def ativo() -> bool:
    return bool((os.environ.get("GOOGLE_TOKEN") or "").strip())


def _id() -> str:
    return (os.environ.get("GEDIV_BASE_CONFERENCIA_ID") or "").strip() or ID_PADRAO


def _pedir(url: str, *, metodo: str = "GET", dados: bytes | None = None, tipo: str | None = None, tempo: float = 300):
    cab = {"Authorization": "Bearer " + os.environ["GOOGLE_TOKEN"]}
    if tipo:
        cab["Content-Type"] = tipo
    try:
        return urllib.request.urlopen(urllib.request.Request(url, data=dados, method=metodo, headers=cab), timeout=tempo)
    except urllib.error.HTTPError as e:
        raise ErroDrive(f"Drive respondeu HTTP {e.code}") from None
    except urllib.error.URLError:
        raise ErroDrive("Drive não respondeu") from None


MINUTOS_EM_USO = int(os.environ.get("GEDIV_MINUTOS_EM_USO") or 30)   # 0 só no teste da nuvem


def _em_uso(info: dict) -> bool:
    """Editada há pouco (conferência aberta no editor do Google ou pela extensão): o robô não regrava por cima."""
    from datetime import datetime, timezone
    m = info.get("modifiedTime")
    if not m:
        return False
    quando = datetime.fromisoformat(m.replace("Z", "+00:00"))
    return (datetime.now(timezone.utc) - quando).total_seconds() < MINUTOS_EM_USO * 60


def _info(id_: str) -> dict:
    url = f"{API}/{id_}?" + urllib.parse.urlencode({"fields": "id,version,md5Checksum,mimeType,trashed,modifiedTime",
                                                    "supportsAllDrives": "true"})
    with _pedir(url) as r:
        return json.loads(r.read())


def _mudou(agora: dict, antes: dict) -> bool:
    """Compara o CONTEÚDO (md5 do Drive): a "versão" do Drive também sobe sem ninguém mudar o arquivo."""
    if agora.get("md5Checksum") and antes.get("md5"):
        return agora["md5Checksum"] != antes["md5"]
    return str(agora["version"]) != str(antes["versao"])


def copia_local(dados) -> Path:
    return Path(dados) / "revisao" / COPIA


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def baixar(dados) -> dict:
    if not ativo():
        return {"situacao": "SEM_TOKEN"}
    info = _info(_id())
    if info.get("trashed") or info.get("mimeType") != XLSX:
        return {"situacao": "PLANILHA_INDISPONIVEL"}
    destino = copia_local(dados)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".baixando")
    with _pedir(f"{API}/{info['id']}?alt=media&supportsAllDrives=true", tempo=600) as r:
        tmp.write_bytes(r.read())
    os.replace(tmp, destino)
    (destino.parent / _CONTROLE).write_text(json.dumps({"versao": info["version"], "md5": info.get("md5Checksum"),
                                                        "sha": _sha(destino)}), encoding="utf-8")
    return {"situacao": "BAIXADA", "versao": info["version"]}


def subir(dados) -> dict:
    if not ativo():
        return {"situacao": "SEM_TOKEN"}
    local, controle = copia_local(dados), copia_local(dados).parent / _CONTROLE
    if not local.is_file() or not controle.is_file():
        return {"situacao": "NADA_BAIXADO"}
    antes = json.loads(controle.read_text(encoding="utf-8"))
    if _sha(local) == antes["sha"]:
        return {"situacao": "SEM_NOVIDADE"}
    agora = _info(_id())
    if _em_uso(agora):
        return {"situacao": "EM_USO", "detalhe": f"a planilha foi editada há menos de {MINUTOS_EM_USO} minutos; "
                "nada foi regravado para não atrapalhar a conferência, e as linhas novas entram na próxima coleta"}
    if _mudou(agora, antes):
        return {"situacao": "MUDOU_NO_DRIVE", "detalhe": "a planilha foi alterada no Drive durante a coleta; "
                "nada foi regravado e as linhas novas entram na próxima coleta"}
    with _pedir(f"{UPLOAD}/{agora['id']}?uploadType=media&supportsAllDrives=true", metodo="PATCH",
                dados=local.read_bytes(), tipo=XLSX) as r:
        novo = json.loads(r.read() or b"{}")
    depois = _info(_id())
    controle.write_text(json.dumps({"versao": depois["version"], "md5": depois.get("md5Checksum"),
                                    "sha": _sha(local)}), encoding="utf-8")
    return {"situacao": "REGRAVADA", "versao": depois["version"], "id_ok": novo.get("id") == agora["id"]}


def baixar_arquivo(id_: str, destino: Path) -> dict:
    """Baixa uma cópia de outro .xlsx da pasta do projeto (só leitura; nada é regravado nele)."""
    if not ativo():
        return {"situacao": "SEM_TOKEN"}
    try:
        info = _info(id_)
    except ErroDrive:
        return {"situacao": "INDISPONIVEL"}
    if info.get("trashed") or info.get("mimeType") != XLSX:
        return {"situacao": "INDISPONIVEL"}
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".baixando")
    with _pedir(f"{API}/{info['id']}?alt=media&supportsAllDrives=true", tempo=600) as r:
        tmp.write_bytes(r.read())
    os.replace(tmp, destino)
    return {"situacao": "BAIXADA"}


def subir_regras(arquivo: Path) -> dict:
    """Regrava regras-aprendidas.xlsx no Drive (só atualiza; precisa existir um único arquivo com esse nome)."""
    if not ativo():
        return {"situacao": "SEM_TOKEN"}
    if not Path(arquivo).is_file():
        return {"situacao": "SEM_ARQUIVO_LOCAL"}
    q = f"name = '{NOME_REGRAS}' and trashed = false"
    url = API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                              "includeItemsFromAllDrives": "true"})
    with _pedir(url) as r:
        achados = json.loads(r.read()).get("files", [])
    if len(achados) != 1:
        return {"situacao": "SEM_ARQUIVO_NO_DRIVE" if not achados else "MAIS_DE_UM_NO_DRIVE"}
    with _pedir(f"{UPLOAD}/{achados[0]['id']}?uploadType=media&supportsAllDrives=true", metodo="PATCH",
                dados=Path(arquivo).read_bytes(), tipo=XLSX) as r:
        r.read()
    return {"situacao": "REGRAVADA"}
