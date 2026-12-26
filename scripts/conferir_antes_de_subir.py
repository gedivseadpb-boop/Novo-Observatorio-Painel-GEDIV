#!/usr/bin/env python3
"""Conferência antes de subir ao GitHub (passo 1 do docs/versao-unica/PLANO-GITHUB.md). Só lê: não envia nada e não muda nada.

uso: python3 scripts/conferir_antes_de_subir.py [pasta] --base <observatorio.sqlite3> [--base <outra base>]

Procura, em todo arquivo que o Git levaria: nome, matrícula e processo que existem de verdade na base (que fica fora do Git), CPF, chave ou
senha, e-mail, endereço do Drive, arquivo privado e automação que ligaria sem ser a cópia exata da pronta. O valor achado nunca é mostrado, só arquivo, linha e tipo.
Sai com 0 quando pode subir, 1 quando achou algo e 2 quando faltou a base: sem ela não há como conferir nome, matrícula e processo.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import subprocess
import sys
import unicodedata
import zipfile
from bisect import bisect_right
from contextlib import closing
from pathlib import Path

FORA = {".git", "__pycache__", "node_modules", ".venv"}
NAO_SOBE = {".pdf", ".sqlite", ".sqlite3", ".db", ".gedivbak", ".fernet", ".key", ".pem", ".p12", ".csv", ".zip", ".gz", ".tar", ".log"}
NOMES_QUE_NAO_SOBEM = {"prova-foto.json", "conferencia-dot.csv", "releituras.json", "releitor-ia.json", "cobertura.json", "cobertura-memoria.json", ".env"}
SEM_TEXTO = {".onnx", ".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2"}
PRONTAS = "configuracao-github/workflows"                       # automações prontas e desligadas; ligar é copiar para .github/workflows
GRANDE = 50 * 1024 * 1024                                       # o GitHub avisa acima de 50 MB e recusa acima de 100 MB
_CHAVE = re.compile(r"gh[pousr]_[0-9A-Za-z]{30,}|github_pat_[0-9A-Za-z_]{30,}|AIza[0-9A-Za-z_-]{30,}|ya29\.[0-9A-Za-z_-]{20,}|AKIA[0-9A-Z]{16}|"
                    r"xox[abprs]-[0-9A-Za-z-]{10,}|eyJ[0-9A-Za-z_-]{15,}\.eyJ[0-9A-Za-z_-]{15,}\.|-----BEGIN [A-Z ]*PRIVATE KEY-----|Gediv\w*\d{4}!")
_DRIVE = re.compile(r"(?:drive|docs|script)\.google\.com/\S*?[0-9A-Za-z_-]{20,}")
_EMAIL = re.compile(r"[\w.+-]+@((?:[\w-]+\.)+[A-Za-z]{2,})")
_EMAIL_LIVRE = ("exemplo.com", "example.com", "example.org", "example.invalid", "exemplo.invalid", "anthropic.com",
                "auniao.pb.gov.br")                             # o último é o site do Diário, nos testes de endereço
_CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-\d{2}(?!\d)")
_CPF_DE_EXEMPLO = "12345678909"
_MATRICULA = re.compile(r"(?<![0-9A-Za-z])\d{2,4}\.?\d{3}-?\d(?![0-9A-Za-z])|(?<![\d] )(?<!\d)\d(?: \d){5,7}(?! ?\d)")     # colada em letra é código (SHA-256)
_PROCESSO = re.compile(r"[A-Z]{2,6}\s*-\s*[A-Z]{2,4}\s*-\s*\d{4}\s*[/-]?\s*\d{4,7}(?!\d)")
_PEDACO = 8


def _sem_acento(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().upper()


def _letras(texto: str) -> str:
    return re.sub(r"[^A-Z]+", "", _sem_acento(texto))


def _da_base(bases: list[Path]) -> tuple[dict[str, list[str]], set[str], set[str]]:
    """Nomes (só letras, também os três primeiros nomes), matrículas e processos de todas as tabelas que têm essas colunas."""
    nomes, matriculas, processos = set(), set(), set()
    for base in bases:
        with closing(sqlite3.connect(f"file:{Path(base).resolve().as_posix()}?mode=ro", uri=True)) as con:
            for tabela in [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
                colunas = {r[1] for r in con.execute(f'PRAGMA table_info("{tabela}")')}
                for coluna in colunas & {"servidor", "matricula", "processo"}:
                    for (valor,) in con.execute(f'SELECT DISTINCT {coluna} FROM "{tabela}" WHERE {coluna} IS NOT NULL'):
                        valor = str(valor)
                        if coluna == "matricula":
                            matriculas.add(re.sub(r"\D", "", valor))
                        elif coluna == "processo":
                            processos.add(re.sub(r"[^A-Z0-9]", "", valor.upper()))
                        else:
                            palavras = valor.split()
                            nomes |= {n for n, minimo in ((_letras(valor), 12), (_letras(" ".join(palavras[:3])), 14)) if len(palavras) >= 2 and len(n) >= minimo}
    por_inicio: dict[str, list[str]] = {}
    for n in nomes:
        por_inicio.setdefault(n[:_PEDACO], []).append(n)
    return por_inicio, {m for m in matriculas if len(m) >= 6}, {p for p in processos if len(p) >= 12}


def _cpf_valido(numero: str) -> bool:
    d = [int(x) for x in re.sub(r"\D", "", numero)]
    if len(set(d)) == 1 or "".join(map(str, d)) == _CPF_DE_EXEMPLO:
        return False
    return all((sum(d[i] * (n + 1 - i) for i in range(n)) * 10) % 11 % 10 == d[n] for n in (9, 10))


def _no_texto(texto: str, nomes: dict, matriculas: set, processos: set) -> set[tuple[int, str]]:
    achados, juntas, inicios, soma = set(), [], [], 0
    for n, linha in enumerate(texto.splitlines(), 1):
        maiuscula = _sem_acento(linha)
        so_letras = re.sub(r"[^A-Z]+", "", maiuscula)
        juntas.append(so_letras)
        inicios.append(soma)
        soma += len(so_letras)
        if _CHAVE.search(linha):
            achados.add((n, "chave ou senha"))
        if _DRIVE.search(linha):
            achados.add((n, "endereço do Drive"))
        if any(not dominio.lower().endswith(_EMAIL_LIVRE) for dominio in _EMAIL.findall(linha)):
            achados.add((n, "e-mail"))
        if any(_cpf_valido(c) for c in _CPF.findall(linha)):
            achados.add((n, "CPF"))
        if matriculas and any(re.sub(r"\D", "", m) in matriculas for m in _MATRICULA.findall(linha)):
            achados.add((n, "matrícula"))
        if processos and any(re.sub(r"[^A-Z0-9]", "", p) in processos for p in _PROCESSO.findall(maiuscula)):
            achados.add((n, "processo"))
    if nomes:                                                   # o nome pode estar partido em duas linhas ou sem espaço
        tudo = "".join(juntas)
        for i in range(len(tudo) - _PEDACO + 1):
            if any(tudo.startswith(nome, i) for nome in nomes.get(tudo[i:i + _PEDACO], ())):
                achados.add((bisect_right(inicios, i), "nome de servidor"))
    return achados


def _arquivos(pasta: Path) -> list[Path]:
    """O que o Git levaria. Sem Git (pacote aberto do ZIP), tudo o que está na pasta."""
    if (pasta / ".git").exists():
        r = subprocess.run(["git", "-C", str(pasta), "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True)
        if r.returncode == 0:
            return sorted(p for p in (pasta / n for n in r.stdout.decode("utf-8").split("\0") if n) if p.is_file())
    return sorted(p for p in pasta.rglob("*") if p.is_file() and not FORA & set(p.relative_to(pasta).parts))


def conferir(pasta: Path, bases: list[Path]) -> list[dict]:
    pasta, achados = Path(pasta), []
    nomes, matriculas, processos = _da_base(bases)
    for arq in _arquivos(pasta):
        rel, sufixo = arq.relative_to(pasta), arq.suffix.lower()
        def anotar(tipo, linha=None):
            achados.append({"arquivo": rel.as_posix(), "linha": linha, "tipo": tipo})
        if sufixo in NAO_SOBE or arq.name in NOMES_QUE_NAO_SOBEM:
            anotar("arquivo que não sobe")
            continue
        if arq.stat().st_size > GRANDE:
            anotar("arquivo grande demais")
            continue
        if rel.parts[:2] == (".github", "workflows"):
            pronta = pasta / PRONTAS / arq.name
            if not pronta.is_file() or pronta.read_bytes() != arq.read_bytes():
                anotar("automação que ligaria ao subir")
        if sufixo in SEM_TEXTO:
            continue
        try:
            if sufixo in (".xlsx", ".docx"):
                with zipfile.ZipFile(arq) as z:
                    texto = " ".join(re.sub(r"<[^>]+>", " ", z.read(n).decode("utf-8")).replace("\n", " ") for n in z.namelist() if n.endswith(".xml"))
            else:
                texto = arq.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, zipfile.BadZipFile):
            anotar("arquivo que não deu para ler")
            continue
        for linha, tipo in sorted(_no_texto(texto, nomes, matriculas, processos)):
            anotar(tipo, linha)
    return achados


def main(argumentos: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Conferência antes de subir ao GitHub. Só lê.")
    p.add_argument("pasta", nargs="?", default=str(Path(__file__).resolve().parents[1]))
    p.add_argument("--base", action="append", default=[], help="base de verdade, fora do Git, para achar nome, matrícula e processo reais")
    a = p.parse_args(argumentos)
    achados = conferir(Path(a.pasta), [Path(b) for b in a.base])
    for x in achados:
        print(f"{x['arquivo']}{':' + str(x['linha']) if x['linha'] else ''}: {x['tipo']}")
    if achados:
        print(f"NÃO PODE SUBIR: {len(achados)} ponto(s) para resolver.")
        return 1
    if not a.base:
        print("Nada achado, mas a conferência foi feita sem a base: nome, matrícula e processo reais não foram procurados. Repita com --base.")
        return 2
    ligadas = sorted(p.name for p in (Path(a.pasta) / ".github" / "workflows").glob("*.y*ml"))
    print(f"PASSA A RODAR AO SUBIR: {', '.join(ligadas)}." if ligadas else "NENHUMA AUTOMAÇÃO LIGA AO SUBIR.")
    print("PODE SUBIR: nada de servidor, chave ou arquivo privado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
