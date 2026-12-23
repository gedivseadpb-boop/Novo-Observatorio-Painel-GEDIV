"""Base do Observatório guardada no Google Drive, para a leitura rodar na nuvem sem o computador.

A pasta de dados do Observatório (bancos, revisões, exportações e configuração do painel), SEM os PDFs do Diário e sem
o segredo das senhas, fica compactada num arquivo da pasta do projeto no Drive. O arquivo é criado uma única
vez a partir do computador da responsável (o robô do Google não tem espaço próprio no Drive); depois disso o robô só
baixa e regrava o conteúdo desse mesmo arquivo. Não guarda PDF do Diário: só a base.

    python nuvem/producao/estado.py baixar <pasta de dados>     -> imprime a versão baixada
    python nuvem/producao/estado.py subir <pasta de dados> <versão baixada>
    python nuvem/producao/estado.py empacotar <pasta de dados> <arquivo .tar.gz>   (usado uma vez, no computador)

Para não apagar o trabalho de outra execução, a regravação só acontece se a versão do arquivo no Drive ainda for a
mesma que foi baixada. O token do Google vem de GOOGLE_TOKEN (entregue pelo GitHub sem arquivo de chave).
O registro mostra só tamanhos e versões, nunca o conteúdo nem o identificador do arquivo.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import shutil
import sqlite3
import sys
import tarfile
import tempfile
from contextlib import closing
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NOME_NO_DRIVE = os.environ.get("GEDIV_ESTADO_NOME") or "observatorio-nuvem-estado.tar.gz"
BANCO = "observatorio.sqlite3"
# Nunca vão para o Drive: PDFs do Diário (não se guardam diários), cópias temporárias e o segredo das senhas.
FORA = ("acervo", "quarentena", "cache", "diagnostico", "rotina", ".rotina.lock", "nuvem/pimenta-senha.txt")
API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
TAMANHO_RESERVA = 1024           # abaixo disso, o arquivo da base no Drive é só a reserva vazia


class ErroEstado(RuntimeError):
    pass


class BaseAusente(ErroEstado):
    """Ainda não há base no Drive (antes da passagem para a nuvem). Não é o mesmo que o Drive falhar."""


def _pedir(url: str, *, metodo: str = "GET", dados: bytes | None = None, cabecalhos: dict | None = None,
           tempo: float = 300):
    cab = {"Authorization": "Bearer " + os.environ["GOOGLE_TOKEN"], **(cabecalhos or {})}
    req = urllib.request.Request(url, data=dados, method=metodo, headers=cab)
    try:
        return urllib.request.urlopen(req, timeout=tempo)
    except urllib.error.HTTPError as e:
        raise ErroEstado(f"Drive respondeu HTTP {e.code}") from None
    except OSError as e:                               # sem rede, nome não resolvido, tempo esgotado
        raise ErroEstado(f"Drive não respondeu ({type(e).__name__})") from None


def localizar() -> dict:
    q = f"name = '{NOME_NO_DRIVE}' and trashed = false"
    url = API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id,version,size,md5Checksum,parents)",
                                              "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
    with _pedir(url) as r:
        achados = json.loads(r.read()).get("files", [])
    if not achados:
        raise BaseAusente("esperado 1 arquivo da base no Drive, encontrados 0")
    if len(achados) != 1:
        raise ErroEstado(f"esperado 1 arquivo da base no Drive, encontrados {len(achados)}")
    return achados[0]


def _conferir_banco(caminho: Path) -> None:
    with closing(sqlite3.connect(f"file:{caminho.as_posix()}?mode=ro", uri=True)) as con:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ErroEstado("a base não passou na verificação de integridade")


def _fica_de_fora(relativo: str) -> bool:
    return any(relativo == f or relativo.startswith(f + "/") for f in FORA)


def baixar(pasta: Path) -> str:
    """Baixa o pacote inteiro, confere tamanho e impressão digital do Drive e só então abre. Antes (CC-16) ele era aberto
    enquanto chegava: conforme o ponto, um corte no caminho parecia o fim normal, faltavam arquivos (a memória das
    releituras, o gabarito) e a base incompleta voltava ao Drive no fim do dia."""
    info = localizar()
    with tempfile.TemporaryDirectory() as tmp:
        recebido = Path(tmp) / "base.tar.gz"
        try:
            with _pedir(f"{API}/{info['id']}?alt=media&supportsAllDrives=true", tempo=900) as r, open(recebido, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
        except (OSError, http.client.HTTPException) as e:
            raise ErroEstado(f"o download da base foi interrompido ({type(e).__name__})") from None
        digital = hashlib.md5()                        # o Drive só informa MD5; aqui serve para achar corte, não como segurança
        with open(recebido, "rb") as f:
            for parte in iter(lambda: f.read(1 << 20), b""):
                digital.update(parte)
        if (info.get("size") and recebido.stat().st_size != int(info["size"])) or \
                (info.get("md5Checksum") and digital.hexdigest() != info["md5Checksum"]):
            raise ErroEstado("a base chegou diferente da que está no Drive; nada foi feito")
        pasta.mkdir(parents=True, exist_ok=True)
        try:
            with tarfile.open(recebido, mode="r:gz") as pacote:
                pacote.extractall(pasta, filter="data")
        except (tarfile.TarError, EOFError, OSError) as e:
            raise ErroEstado(f"o pacote da base não abriu ({type(e).__name__})") from None
    _conferir_banco(pasta / BANCO)
    print(f"base baixada: versão {info['version']}, {(pasta / BANCO).stat().st_size / 1_048_576:.1f} MB", file=sys.stderr)
    return _marca(info)


def _marca(info: dict) -> str:
    """Identifica o CONTEÚDO do arquivo (a "versão" do Drive também sobe sem mudança de conteúdo)."""
    return str(info.get("md5Checksum") or info["version"])


def empacotar(pasta: Path, destino: Path) -> int:
    """Gera o .tar.gz da pasta de dados (sem o que fica de fora). Bancos SQLite entram por cópia consistente."""
    _conferir_banco(pasta / BANCO)
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(destino, "w:gz", compresslevel=6) as pacote:
        for item in sorted(pasta.rglob("*")):
            relativo = item.relative_to(pasta).as_posix()
            if not item.is_file() or _fica_de_fora(relativo) or relativo.endswith(("-wal", "-shm", "-journal")):
                continue
            if item.suffix == ".sqlite3":
                copia = Path(tmp) / item.name
                with closing(sqlite3.connect(item)) as origem, closing(sqlite3.connect(copia)) as alvo:
                    origem.backup(alvo)             # fecha as conexões: no Windows, arquivo aberto não sai
                pacote.add(copia, arcname=relativo)
                copia.unlink()
            else:
                pacote.add(item, arcname=relativo)
    return destino.stat().st_size


def e_reserva(info: dict) -> bool:
    """O arquivo da base existe no Drive mas ainda é só a reserva (criada vazia para o robô poder gravar nele)."""
    return int(info.get("size") or 0) < TAMANHO_RESERVA


def gravar_conteudo(id_arquivo: str, compactado: Path) -> None:
    """Troca o conteúdo do arquivo do Drive pelo pacote (o arquivo continua o mesmo, com o mesmo dono)."""
    tamanho = compactado.stat().st_size
    inicio = _pedir(f"{UPLOAD}/{id_arquivo}?uploadType=resumable&supportsAllDrives=true", metodo="PATCH",
                    dados=b"{}", cabecalhos={"Content-Type": "application/json; charset=UTF-8",
                                              "X-Upload-Content-Type": "application/gzip",
                                              "X-Upload-Content-Length": str(tamanho)})
    sessao = inicio.headers["Location"]
    inicio.close()
    with open(compactado, "rb") as f:
        req = urllib.request.Request(sessao, data=f, method="PUT",
                                     headers={"Content-Length": str(tamanho), "Content-Type": "application/gzip"})
        try:
            with urllib.request.urlopen(req, timeout=1800) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise ErroEstado(f"Drive recusou a regravação (HTTP {e.code})") from None
        except (OSError, http.client.HTTPException) as e:
            raise ErroEstado(f"a regravação no Drive foi interrompida ({type(e).__name__})") from None


def subir(pasta: Path, versao_baixada: str) -> str:
    info = localizar()
    if _marca(info) != versao_baixada:
        raise ErroEstado("a base no Drive mudou durante esta execução; nada foi regravado")
    with tempfile.TemporaryDirectory() as tmp:
        compactado = Path(tmp) / NOME_NO_DRIVE
        tamanho = empacotar(pasta, compactado)
        gravar_conteudo(info["id"], compactado)
    final = localizar()
    print(f"base regravada: {tamanho / 1_048_576:.1f} MB compactados, versão {final['version']}", file=sys.stderr)
    return _marca(final)


def principal(argv: list[str]) -> int:
    try:
        if argv[:1] == ["baixar"] and len(argv) == 2:
            print(baixar(Path(argv[1])))
            return 0
        if argv[:1] == ["empacotar"] and len(argv) == 3:
            print(empacotar(Path(argv[1]), Path(argv[2])))
            return 0
        if argv[:1] == ["subir"] and len(argv) == 3:
            subir(Path(argv[1]), argv[2])
            return 0
    except ErroEstado as erro:
        print(f"FALHOU: {erro}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
