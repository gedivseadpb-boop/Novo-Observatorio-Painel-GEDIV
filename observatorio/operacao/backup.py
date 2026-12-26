"""Backup cifrado e restauração verificada da base canônica (SQLite + contas + acervo de PDFs).

Formato `.gedivbak` (versão 1):
    cabeçalho JSON (uma linha): formato, versão, sal do scrypt, parâmetros, tamanho do bloco
    blocos: [4 bytes tamanho][12 bytes nonce][texto cifrado AES-256-GCM + etiqueta]
    O dado associado (AAD) de cada bloco liga o bloco ao cabeçalho, à sua posição e à marca de último bloco:
    reordenar, truncar, trocar ou adulterar qualquer bloco faz a restauração FALHAR (nada é gravado pela metade).

Conteúdo (um tar dentro da cifra):
    observatorio.sqlite3, contas.sqlite3 (cópias consistentes pela API de backup do SQLite),
    releituras.json (o que foi relido na imagem) e as pastas treino, revisao e exportacao,
    acervo/xx/<sha256>.pdf (somente os arquivos registrados no banco) e MANIFESTO.json (SHA-256 de cada item).

A chave vem de uma FRASE-SENHA fora do Git (variável GEDIV_BACKUP_CHAVE ou arquivo indicado em
GEDIV_BACKUP_CHAVE_ARQUIVO), derivada por scrypt. Perder a frase-senha torna o backup irrecuperável: a custódia é
institucional (docs/OPERACAO.md).

Restauração: só em diretório NOVO; confere o SHA-256 de cada item contra o manifesto, roda PRAGMA integrity_check,
confere os PDFs pelo próprio hash e encerra todas as sessões (as contas restauradas precisam de novo login).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
from contextlib import closing
import struct
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

FORMATO = "GEDIVBAK"
VERSAO = 1
BLOCO = 8 * 1024 * 1024
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
MIN_FRASE = 16
BANCOS_OPCIONAIS = ("contas.sqlite3", "processos.sqlite3")
PASTAS_LEVES = ("treino", "revisao", "exportacao")
# CC-01: o que foi relido na imagem, o que foi completado pelo ID da coluna e o que o segundo leitor viu na página fraca; com o PDF
# descartado, só existe aqui
ARQUIVOS_LEVES = ("releituras.json", "colunas-id-memoria.json", "cobertura-memoria.json", "estabilidade.json", "estabilidade-memoria.json")
PADRAO_BACKUP = re.compile(r"^gediv-(?:(?:diario|completo)-)?(\d{8})T(\d{6})Z\.gedivbak$")


class ErroBackup(Exception):
    pass


def _aesgcm(chave: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as erro:                     # dependência declarada em requirements.txt
        raise ErroBackup("biblioteca 'cryptography' ausente: python -m pip install -r requirements.txt") from erro
    return AESGCM(chave)


def frase_senha(explicita: str | None = None) -> str:
    frase = explicita or os.environ.get("GEDIV_BACKUP_CHAVE")
    arquivo = os.environ.get("GEDIV_BACKUP_CHAVE_ARQUIVO")
    if not frase and arquivo:
        frase = Path(arquivo).read_text(encoding="utf-8").strip()
    if not frase or len(frase) < MIN_FRASE:
        raise ErroBackup(f"frase-senha do backup ausente ou curta (mínimo {MIN_FRASE} caracteres): "
                         "defina GEDIV_BACKUP_CHAVE ou GEDIV_BACKUP_CHAVE_ARQUIVO")
    return frase


def _derivar(frase: str, sal: bytes, p=SCRYPT) -> bytes:
    return hashlib.scrypt(frase.encode("utf-8"), salt=sal, n=p["n"], r=p["r"], p=p["p"], dklen=32, maxmem=2 ** 27)


def _sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for parte in iter(lambda: f.read(1 << 20), b""):
            h.update(parte)
    return h.hexdigest()


def _copiar_sqlite(origem: Path, destino: Path) -> None:
    with closing(sqlite3.connect(origem.resolve().as_uri() + "?mode=ro", uri=True)) as src, closing(sqlite3.connect(destino)) as dst:
        src.backup(dst)
    with closing(sqlite3.connect(destino)) as chk:
        if chk.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ErroBackup(f"cópia de {origem.name} reprovada no integrity_check")


def _arquivos_pasta(dados: Path, nome_pasta: str) -> list[tuple[str, Path]]:
    raiz = dados / nome_pasta
    if not raiz.is_dir():
        return []
    achados = []
    for p in sorted(raiz.rglob("*")):
        if not p.is_file() or p.name.endswith((".tmp", ".lock")):
            continue
        rel = p.relative_to(dados).as_posix()
        achados.append((rel, p))
    return achados


def estimar_tamanhos(dados_dir: str | Path) -> dict:
    """Somente leitura: estima o tamanho (sem compressão) do backup diário leve e do backup completo (com acervo)."""
    dados = Path(dados_dir)
    if not dados.is_dir():
        raise ErroBackup(f"pasta de dados ausente: {dados}")
    partes: dict[str, int] = {}
    for nome in ("observatorio.sqlite3", *BANCOS_OPCIONAIS):
        arq = dados / nome
        partes[nome] = arq.stat().st_size if arq.is_file() else 0
    for pasta in PASTAS_LEVES:
        partes[f"{pasta}/"] = sum(p.stat().st_size for _, p in _arquivos_pasta(dados, pasta))
    for nome in ARQUIVOS_LEVES:
        partes[nome] = (dados / nome).stat().st_size if (dados / nome).is_file() else 0
    acervo_dir = dados / "acervo"
    acervo_bytes = sum(p.stat().st_size for p in acervo_dir.rglob("*") if p.is_file()) if acervo_dir.is_dir() else 0
    partes["acervo/"] = acervo_bytes
    diario_bytes = sum(v for k, v in partes.items() if k != "acervo/")
    completo_bytes = diario_bytes + acervo_bytes
    return {
        "diario_leve_bytes": diario_bytes,
        "diario_leve_mb": round(diario_bytes / (1024 * 1024), 2),
        "completo_com_acervo_bytes": completo_bytes,
        "completo_com_acervo_mb": round(completo_bytes / (1024 * 1024), 2),
        "detalhe_bytes": partes,
    }


def _montar_tar(dados: Path, pasta_tmp: Path, *, incluir_acervo: bool = True) -> tuple[Path, dict]:
    banco = dados / "observatorio.sqlite3"
    if not banco.is_file():
        raise ErroBackup(f"banco ausente: {banco}")
    itens: dict[str, str] = {}
    preparados = pasta_tmp / "conteudo"
    preparados.mkdir()
    _copiar_sqlite(banco, preparados / "observatorio.sqlite3")
    itens["observatorio.sqlite3"] = _sha256_arquivo(preparados / "observatorio.sqlite3")
    for nome in BANCOS_OPCIONAIS:
        if (dados / nome).is_file():
            _copiar_sqlite(dados / nome, preparados / nome)
            itens[nome] = _sha256_arquivo(preparados / nome)
    with closing(sqlite3.connect(preparados / "observatorio.sqlite3")) as con:
        hashes = [r[0] for r in con.execute("SELECT sha256 FROM arquivo ORDER BY sha256")]
    ausentes = []
    pastas_contagem: dict[str, int] = {}
    tar_caminho = pasta_tmp / "conteudo.tar"
    with tarfile.open(tar_caminho, "w") as tar:
        for nome in ("observatorio.sqlite3", *BANCOS_OPCIONAIS):
            if nome in itens:
                tar.add(preparados / nome, arcname=nome)
        for pasta in PASTAS_LEVES:
            arqs = _arquivos_pasta(dados, pasta)
            pastas_contagem[pasta] = len(arqs)
            for rel, caminho in arqs:
                tar.add(caminho, arcname=rel)
                itens[rel] = _sha256_arquivo(caminho)
        for nome in ARQUIVOS_LEVES:
            if (dados / nome).is_file():
                shutil.copy2(dados / nome, preparados / nome)     # cópia parada: o hash e o conteúdo são do mesmo instante
                tar.add(preparados / nome, arcname=nome)
                itens[nome] = _sha256_arquivo(preparados / nome)
        if incluir_acervo:
            for sha in hashes:
                relativo = f"acervo/{sha[:2]}/{sha}.pdf"
                caminho = dados / relativo
                if not caminho.is_file():
                    ausentes.append(sha)
                    continue
                if _sha256_arquivo(caminho) != sha:
                    raise ErroBackup(f"PDF do acervo não confere com o próprio hash: {sha}")
                tar.add(caminho, arcname=relativo)
                itens[relativo] = sha
        manifesto = {
            "formato": FORMATO,
            "versao": VERSAO,
            "tipo": "completo" if incluir_acervo else "diario",
            "incluir_acervo": bool(incluir_acervo),
            "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "itens": itens,
            "pdfs_registrados": len(hashes) if incluir_acervo else 0,
            "pdfs_ausentes_no_acervo": ausentes,
            "pastas_extras": pastas_contagem,
        }
        bruto = json.dumps(manifesto, ensure_ascii=False, indent=1).encode("utf-8")
        info = tarfile.TarInfo("MANIFESTO.json")
        info.size = len(bruto)
        tar.addfile(info, io.BytesIO(bruto))
    return tar_caminho, manifesto


def gerar(dados_dir: str | Path, saida_dir: str | Path, frase: str | None = None, *, incluir_acervo: bool = True) -> dict:
    """Gera <saida>/gediv-[diario|completo]-AAAAMMDDTHHMMSSZ.gedivbak (cifrado) e o .sha256 ao lado."""
    dados, saida = Path(dados_dir), Path(saida_dir)
    chave_frase = frase_senha(frase)
    saida.mkdir(parents=True, exist_ok=True)
    sal = secrets.token_bytes(16)
    cabecalho = {"formato": FORMATO, "versao": VERSAO, "kdf": "scrypt", "sal": sal.hex(), **SCRYPT, "bloco": BLOCO}
    linha = (json.dumps(cabecalho, sort_keys=True) + "\n").encode("ascii")
    aes = _aesgcm(_derivar(chave_frase, sal))
    carimbo = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tipo = "completo" if incluir_acervo else "diario"
    destino = saida / f"gediv-{tipo}-{carimbo}.gedivbak"
    tmp_destino = destino.with_suffix(".gedivbak.tmp")
    with tempfile.TemporaryDirectory(prefix="gediv-backup-") as tmp:
        tar_caminho, manifesto = _montar_tar(dados, Path(tmp), incluir_acervo=incluir_acervo)
        tamanho = tar_caminho.stat().st_size
        with open(tar_caminho, "rb") as origem, open(tmp_destino, "wb") as f:
            f.write(linha)
            indice, lidos = 0, 0
            while True:
                bloco = origem.read(BLOCO)
                lidos += len(bloco)
                ultimo = lidos >= tamanho
                aad = linha + struct.pack(">Q?", indice, ultimo)
                nonce = secrets.token_bytes(12)
                cifrado = aes.encrypt(nonce, bloco, aad)
                f.write(struct.pack(">I", len(cifrado)) + nonce + cifrado)
                indice += 1
                if ultimo:
                    break
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp_destino, destino)
    sha = _sha256_arquivo(destino)
    destino.with_suffix(".gedivbak.sha256").write_text(f"{sha}  {destino.name}\n", encoding="utf-8")
    return {
        "resultado": "BACKUP_GERADO",
        "tipo": tipo,
        "arquivo": str(destino),
        "tamanho_bytes": destino.stat().st_size,
        "sha256": sha,
        "itens": len(manifesto["itens"]),
        "pdfs_registrados": manifesto["pdfs_registrados"],
        "pdfs_ausentes_no_acervo": len(manifesto["pdfs_ausentes_no_acervo"]),
        "pastas_extras": manifesto["pastas_extras"],
    }


def _decifrar(arquivo: Path, frase: str, destino_tar: Path) -> None:
    with open(arquivo, "rb") as f:
        linha = f.readline()
        try:
            cab = json.loads(linha)
        except ValueError:
            raise ErroBackup("cabeçalho do backup ilegível") from None
        if cab.get("formato") != FORMATO or cab.get("versao") != VERSAO:
            raise ErroBackup("formato de backup desconhecido")
        aes = _aesgcm(_derivar(frase, bytes.fromhex(cab["sal"]), cab))
        indice, terminou = 0, False
        with open(destino_tar, "wb") as saida:
            while True:
                tamanho = f.read(4)
                if not tamanho:
                    break
                if terminou:
                    raise ErroBackup("dados após o último bloco: arquivo adulterado")
                (n,) = struct.unpack(">I", tamanho)
                nonce, cifrado = f.read(12), f.read(n)
                if len(nonce) != 12 or len(cifrado) != n:
                    raise ErroBackup("backup truncado")
                for ultimo in (False, True):
                    try:
                        claro = aes.decrypt(nonce, cifrado, linha + struct.pack(">Q?", indice, ultimo))
                        terminou = ultimo
                        break
                    except Exception:
                        claro = None
                if claro is None:
                    raise ErroBackup("falha de autenticação: frase-senha errada ou backup adulterado")
                saida.write(claro)
                indice += 1
        if not terminou:
            raise ErroBackup("backup truncado: último bloco ausente")


def restaurar(arquivo: str | Path, destino_dir: str | Path, frase: str | None = None) -> dict:
    """Restaura num diretório NOVO e verifica tudo antes de declarar sucesso."""
    arquivo, destino = Path(arquivo), Path(destino_dir)
    if destino.exists() and any(destino.iterdir()):
        raise ErroBackup(f"destino já existe e não está vazio: {destino} (a restauração nunca sobrescreve)")
    chave_frase = frase_senha(frase)
    with tempfile.TemporaryDirectory(prefix="gediv-restauro-") as tmp:
        tar_caminho = Path(tmp) / "conteudo.tar"
        _decifrar(arquivo, chave_frase, tar_caminho)
        extraido = Path(tmp) / "extraido"
        with tarfile.open(tar_caminho) as tar:
            for membro in tar.getmembers():
                if not membro.isfile() or membro.name.startswith(("/", "..")) or ".." in Path(membro.name).parts:
                    raise ErroBackup(f"item inesperado no backup: {membro.name}")
            tar.extractall(extraido, filter="data")
        manifesto = json.loads((extraido / "MANIFESTO.json").read_text(encoding="utf-8"))
        for relativo, sha in manifesto["itens"].items():
            caminho = extraido / relativo
            if not caminho.is_file() or _sha256_arquivo(caminho) != sha:
                raise ErroBackup(f"item não confere com o manifesto: {relativo}")
        for nome in ("observatorio.sqlite3", *BANCOS_OPCIONAIS):
            if (extraido / nome).is_file():
                with closing(sqlite3.connect(extraido / nome)) as con:
                    if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise ErroBackup(f"{nome} reprovado no integrity_check")
        sessoes_encerradas = 0
        if (extraido / "contas.sqlite3").is_file():
            with closing(sqlite3.connect(extraido / "contas.sqlite3")) as con:
                sessoes_encerradas = con.execute("DELETE FROM sessao").rowcount
                con.commit()
        with closing(sqlite3.connect(extraido / "observatorio.sqlite3")) as con:
            contagens = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                         for t in ("arquivo", "publicacao", "ato", "decisao", "auditoria")}
        if (extraido / "processos.sqlite3").is_file():
            with closing(sqlite3.connect(extraido / "processos.sqlite3")) as con:
                contagens["processos_planilha"] = con.execute("SELECT COUNT(*) FROM processo").fetchone()[0]
        destino.parent.mkdir(parents=True, exist_ok=True)
        if destino.exists():
            _mover_conteudo(extraido, destino)
        else:
            shutil.move(str(extraido), str(destino))      # pode cruzar sistemas de arquivos (tmp -> volume de dados)
    (destino / "MANIFESTO.json").unlink(missing_ok=True)
    return {
        "resultado": "RESTAURADO",
        "tipo": manifesto.get("tipo", "completo"),
        "destino": str(destino),
        "itens_conferidos": len(manifesto["itens"]),
        "contagens": contagens,
        "pastas_extras": manifesto.get("pastas_extras", {}),
        "sessoes_encerradas": sessoes_encerradas,
        "gerado_em": manifesto["gerado_em"],
    }


def _mover_conteudo(origem: Path, destino: Path) -> None:
    for item in origem.iterdir():
        shutil.move(str(item), str(destino / item.name))


def _data_do_backup(caminho: Path) -> datetime | None:
    m = PADRAO_BACKUP.match(caminho.name)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def listar_backups(pasta: str | Path) -> list[Path]:
    """Lista somente arquivos no padrão gediv-*.gedivbak, do mais recente para o mais antigo."""
    raiz = Path(pasta)
    if not raiz.is_dir():
        return []
    achados = [(dt, p) for p in raiz.iterdir() if p.is_file() and (dt := _data_do_backup(p)) is not None]
    achados.sort(key=lambda par: (par[0], par[1].name), reverse=True)
    return [p for _, p in achados]


def precisa_completo_semanal(pasta: str | Path, dias: int = 7, agora: datetime | None = None) -> bool:
    agora = agora or datetime.now(timezone.utc)
    for p in listar_backups(pasta):
        if p.name.startswith("gediv-completo-"):
            dt = _data_do_backup(p)
            return dt is None or (agora - dt) >= timedelta(days=dias)
    return True


def copiar_para_drive(arquivo_backup: str | Path, drive_dir: str | Path) -> dict:
    """Copia atomicamente o .gedivbak e o .sha256 para a pasta sincronizada do Google Drive."""
    origem, destino_dir = Path(arquivo_backup), Path(drive_dir)
    if not origem.is_file():
        raise ErroBackup(f"backup ausente para cópia: {origem}")
    destino_dir.mkdir(parents=True, exist_ok=True)
    dest = destino_dir / origem.name
    tmp = destino_dir / (origem.name + ".tmp")
    shutil.copy2(origem, tmp)
    os.replace(tmp, dest)
    sha_orig = origem.with_suffix(".gedivbak.sha256")
    if sha_orig.is_file():
        sha_dest = dest.with_suffix(".gedivbak.sha256")
        sha_tmp = destino_dir / (sha_dest.name + ".tmp")
        shutil.copy2(sha_orig, sha_tmp)
        os.replace(sha_tmp, sha_dest)
    return {"resultado": "COPIADO_PARA_DRIVE", "destino": str(dest), "tamanho_bytes": dest.stat().st_size}


def verificar(alvo: str | Path, frase: str | None = None) -> dict:
    """Restaura o backup (ou o mais recente de uma pasta) em pasta temporária, confere SHA-256 e contagens, e limpa."""
    caminho = Path(alvo)
    if caminho.is_dir():
        lista = listar_backups(caminho)
        if not lista:
            raise ErroBackup(f"nenhum backup gediv-*.gedivbak encontrado em {caminho}")
        arquivo = lista[0]
    else:
        arquivo = caminho
        if not arquivo.is_file():
            raise ErroBackup(f"arquivo de backup ausente: {arquivo}")
    sha_calculado = _sha256_arquivo(arquivo)
    sha_sidecar = arquivo.with_suffix(".gedivbak.sha256")
    sha_conferido_sidecar = False
    if sha_sidecar.is_file():
        esperado = sha_sidecar.read_text(encoding="utf-8").strip().split()[0]
        if esperado != sha_calculado:
            raise ErroBackup(f"SHA-256 do arquivo não confere com {sha_sidecar.name}")
        sha_conferido_sidecar = True
    with tempfile.TemporaryDirectory(prefix="gediv-verificar-") as tmp:
        r = restaurar(arquivo, Path(tmp) / "restaurado", frase=frase)
    return {
        "resultado": "VERIFICADO_OK",
        "arquivo": str(arquivo),
        "tipo": r["tipo"],
        "sha256": sha_calculado,
        "sha256_sidecar_ok": sha_conferido_sidecar,
        "itens_conferidos": r["itens_conferidos"],
        "contagens": r["contagens"],
        "pastas_extras": r["pastas_extras"],
        "gerado_em": r["gerado_em"],
    }


def aplicar_retencao(
    pasta: str | Path,
    *,
    diarios: int = 14,
    semanais: int = 4,
    simular: bool = False,
    frase: str | None = None,
    verificar_ultimo: bool = True,
) -> dict:
    """Mantém os últimos N backups diários (1 por dia) + M semanais (1 por semana ISO), sempre preservando o mais recente.

    Regras de segurança:
    - só toca em arquivos que casam com PADRAO_BACKUP (gediv-*.gedivbak e seu .sha256);
    - nunca apaga o backup mais recente;
    - se verificar_ultimo=True e a verificação do mais recente falhar, não apaga NADA;
    - com simular=True, apenas informa o que seria apagado sem remover nenhum arquivo.
    """
    lista = listar_backups(pasta)
    if not lista:
        return {"situacao": "SEM_BACKUPS", "manter": [], "apagaria": [], "apagados": []}
    mais_recente = lista[0]
    if verificar_ultimo:
        try:
            verificar(mais_recente, frase=frase)
        except ErroBackup as e:
            return {
                "situacao": "ABORTADO_VERIFICACAO_FALHOU",
                "erro": str(e),
                "manter": [p.name for p in lista],
                "apagaria": [],
                "apagados": [],
            }
    manter: set[Path] = {mais_recente}
    dias_vistos: set[tuple[int, int, int]] = set()
    semanas_vistas: set[tuple[int, int]] = set()
    for p in lista:
        dt = _data_do_backup(p)
        assert dt is not None
        dia = (dt.year, dt.month, dt.day)
        iso = dt.isocalendar()
        semana = (iso.year, iso.week)
        if dia not in dias_vistos and len(dias_vistos) < diarios:
            dias_vistos.add(dia)
            manter.add(p)
        elif semana not in semanas_vistas and len(semanas_vistas) < semanais:
            semanas_vistas.add(semana)
            manter.add(p)
    candidatos = [p for p in lista if p not in manter]
    if simular:
        return {
            "situacao": "SIMULACAO",
            "manter": [p.name for p in lista if p in manter],
            "apagaria": [p.name for p in candidatos],
            "apagados": [],
        }
    apagados = []
    for p in candidatos:
        p.unlink(missing_ok=True)
        p.with_suffix(".gedivbak.sha256").unlink(missing_ok=True)
        apagados.append(p.name)
    return {
        "situacao": "RETENCAO_APLICADA",
        "manter": [p.name for p in lista if p in manter],
        "apagaria": [p.name for p in candidatos],
        "apagados": apagados,
    }
