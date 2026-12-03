"""Rotina da manhã no computador da GEDIV, em 2 passos separados (03/12/2026).

Passo 1, ``preparar`` (NÃO publica nada):
  1. guarda uma cópia de segurança do banco (dados/backups-manha/);
  2. roda a conferência das leituras na base real (conferir-leituras);
  3. regrava as planilhas do painel (só confirmadas) e a de situação das leituras, sem nome/matrícula/processo;
  4. monta a tela COMPLETA exatamente como iria ao ar (só confirmadas; zero é um estado válido);
  5. tira a foto dessa tela com o Edge/Chrome do próprio computador e guarda na pasta do projeto no Google Drive
     (se o "Google Drive para computador" estiver instalado) ou na Área de Trabalho, e abre a foto.

Passo 2, ``publicar``: só depois de ela digitar PUBLICAR. Atualiza o programa do site (login) e envia a tela
completa. Não mexe em domínio nem em DNS.

    python scripts/manha_gediv.py preparar --dados C:\\GEDIV\\dados
    python scripts/manha_gediv.py publicar --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import string
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

PASTA_PROJETO = "01.PROJETO DOE GEDIV"
NOME_FOTO = "DEPOIS - painel completo (foto do PC, NAO publicado).png"
LARGURA, ALTURA = 1440, 2700


def _drives_windows() -> list[Path]:
    return [Path(f"{letra}:/") for letra in string.ascii_uppercase if Path(f"{letra}:/").exists()]


def pasta_drive(raizes: list[Path] | None = None, profundidade: int = 4) -> Path | None:
    """Procura a pasta do projeto dentro do Google Drive sincronizado (Meu Drive / My Drive / Google Drive)."""
    if raizes is None:
        casa = Path.home()
        raizes = [d / n for d in (_drives_windows() if os.name == "nt" else []) for n in ("Meu Drive", "My Drive")]
        raizes += [casa / "Google Drive", casa / "Meu Drive", casa / "My Drive", casa / "GoogleDrive"]
    for raiz in raizes:
        if not raiz.is_dir():
            continue
        fila = [(raiz, 0)]
        while fila:
            atual, nivel = fila.pop(0)
            if atual.name == PASTA_PROJETO:
                return atual
            if nivel >= profundidade:
                continue
            try:
                fila += [(p, nivel + 1) for p in sorted(atual.iterdir()) if p.is_dir() and not p.name.startswith(".")]
            except OSError:
                continue
    return None


def navegador() -> str | None:
    """Edge ou Chrome já instalados (nada é baixado). GEDIV_NAVEGADOR permite apontar outro."""
    candidatos = [os.environ.get("GEDIV_NAVEGADOR", "")]
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""),
                 os.environ.get("LOCALAPPDATA", "")):
        if base:
            candidatos += [str(Path(base) / "Microsoft/Edge/Application/msedge.exe"),
                           str(Path(base) / "Google/Chrome/Application/chrome.exe")]
    candidatos += [shutil.which(n) or "" for n in ("msedge", "google-chrome", "chromium", "chrome")]
    return next((c for c in candidatos if c and Path(c).is_file()), None)


def fotografar(html: Path, destino: Path, exe: str | None = None) -> Path | None:
    exe = exe or navegador()
    if not exe:
        return None
    destino.parent.mkdir(parents=True, exist_ok=True)
    perfil = html.parent / "perfil-foto"
    extra = os.environ.get("GEDIV_NAVEGADOR_ARGS", "").split()    # só para testes fora do Windows
    cmd = [exe, *extra, "--headless", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
           f"--user-data-dir={perfil}", f"--window-size={LARGURA},{ALTURA}", "--virtual-time-budget=15000",
           f"--screenshot={destino}", html.resolve().as_uri()]
    try:
        subprocess.run(cmd, check=False, capture_output=True, timeout=180)
    except (subprocess.TimeoutExpired, OSError):
        pass
    shutil.rmtree(perfil, ignore_errors=True)
    return destino if destino.is_file() and destino.stat().st_size > 10_000 else None


def copia_de_seguranca(dados: Path) -> Path:
    destino = dados / "backups-manha" / f"observatorio-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
    destino.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(dados / "observatorio.sqlite3")) as origem, closing(sqlite3.connect(destino)) as copia:
        origem.backup(copia)
    return destino


def _abrir(caminho: Path) -> None:
    try:
        if os.name == "nt":
            os.startfile(str(caminho))
    except OSError:
        pass


def preparar(dados: Path, mostrar=print, foto: bool = True, abrir=_abrir, drive: Path | None = None,
             conferir: bool = True) -> dict:
    from observatorio.nuvem import cloudflare as CF
    from observatorio.operacao import concordancia, painel_drive
    r: dict = {}
    mostrar("1/5 Guardando uma cópia de segurança do banco...")
    r["backup"] = str(copia_de_seguranca(dados))
    if conferir:
        mostrar("2/5 Conferindo as leituras de cada página (pode levar vários minutos)...")
        res = concordancia.conferir(dados)
        r["conferencia"] = {k: v for k, v in res.items() if isinstance(v, (int, str))} if isinstance(res, dict) else {}
    drive = drive if drive is not None else pasta_drive()
    r["pasta_drive"] = str(drive) if drive else None
    mostrar("3/5 Atualizando as planilhas (só decisões confirmadas; sem nome, matrícula ou processo)...")
    saida = (drive / "painel") if drive else (dados / "painel")
    r["planilhas"] = painel_drive.exportar(dados, saida)
    r["planilhas"]["pasta"] = str(saida)
    mostrar("4/5 Montando a tela completa como iria ao ar (só confirmadas)...")
    pacote = CF.gerar_completo(dados)
    html, _ = CF.montar_painel(pacote)
    previa = dados / "nuvem" / "previa-painel.html"
    previa.parent.mkdir(parents=True, exist_ok=True)
    previa.write_text(html.replace(CF.USUARIO_MARCA, json.dumps("Prévia neste computador"), 1), encoding="utf-8",
                      newline="\n")
    r["decisoes_no_painel"] = len(pacote["rows"])
    r["fora_sem_confirmacao"] = pacote.get("retidas_sem_consenso", 0)
    if foto:
        mostrar("5/5 Tirando a foto da tela...")
        local = dados / "exportacao" / NOME_FOTO
        tirada = fotografar(previa, local)
        if tirada:
            alvo = (drive / NOME_FOTO) if drive else (Path.home() / "Desktop" / NOME_FOTO)
            try:
                alvo.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(tirada, alvo)
            except OSError:
                alvo = tirada
            r["foto"] = str(alvo)
            abrir(alvo)
        else:
            r["foto"] = None
            abrir(previa)
    mostrar("")
    mostrar(f"   Decisões confirmadas que iriam ao ar: {r['decisoes_no_painel']}")
    mostrar(f"   Ainda em conferência (fora do painel): {r['fora_sem_confirmacao']}")
    mostrar(f"   Foto: {r.get('foto') or 'não foi possível tirar; a tela foi aberta no navegador'}")
    mostrar("   NADA foi publicado. Para publicar, use o arquivo 2 - PUBLICAR.")
    (dados / "exportacao").mkdir(parents=True, exist_ok=True)
    (dados / "exportacao" / "manha-resultado.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str),
                                                             encoding="utf-8")
    return r


def publicar(dados: Path, entrada=input, mostrar=print) -> dict:
    from observatorio.nuvem import cloudflare as CF
    pacote = CF.gerar_completo(dados)
    CF.montar_painel(pacote)                          # mesma validação do envio: se falhar, nada vai ao ar
    mostrar(f"Vão ao ar {len(pacote['rows'])} decisões confirmadas (só para quem tem login).")
    mostrar("Para colocar no ar, digite PUBLICAR e aperte Enter. Qualquer outra coisa: nada é enviado.")
    if entrada("> ").strip().upper() != "PUBLICAR":
        mostrar("Nada foi enviado.")
        return {"situacao": "NAO_ENVIADO"}
    mostrar("NÃO feche esta janela: pode levar alguns minutos. Ela avisa quando terminar.")
    mostrar("1/3 Atualizando o programa do site (login)...")
    CF.implantar(dados)
    mostrar("2/3 Atualizando a tela de login...")
    CF.atualizar_login(dados)
    mostrar("3/3 Enviando o painel...")
    r = CF.enviar(dados, liberar=True, completo=True)
    mostrar("No ar. O painel passa a se atualizar sozinho depois de cada coleta.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("acao", choices=["preparar", "publicar"])
    ap.add_argument("--dados", default=r"C:\GEDIV\dados")
    a = ap.parse_args(argv)
    dados = Path(a.dados)
    if not (dados / "observatorio.sqlite3").is_file():
        print(f"Não achei o banco em {dados}. Nada foi feito.")
        return 2
    try:
        r = preparar(dados) if a.acao == "preparar" else publicar(dados)
    except Exception as erro:                         # mensagem curta para colar no Claude
        print(f"PAROU: {type(erro).__name__}: {erro}")
        print("Nada foi publicado. Tire uma foto desta tela e mande para o Claude.")
        return 1
    return 0 if r else 1


if __name__ == "__main__":
    sys.exit(main())
