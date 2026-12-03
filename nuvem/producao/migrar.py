"""Passa o Observatório do computador para a nuvem (roda UMA vez, no computador da responsável, por um .bat).

1. espera a rotina do computador terminar, se estiver rodando;
2. desliga as tarefas agendadas do Windows "ObservatorioGEDIV-..." (não apaga: dá para religar);
3. empacota a pasta de dados SEM os PDFs e sem o segredo das senhas (nuvem/producao/estado.py);
4. grava o pacote e a planilha do painel na subpasta "nuvem" da pasta do projeto, dentro do Google Drive para
   computador. O Drive sobe os arquivos sozinho; a partir daí a nuvem lê e regrava esses mesmos arquivos.

Nada é apagado do computador: a base continua em C:\\GEDIV\\dados como cópia de segurança.

    python nuvem/producao/migrar.py --dados C:\\GEDIV\\dados --pasta-projeto "<nome da pasta do projeto no Drive>"
"""
from __future__ import annotations

import argparse
import csv
import io
import shutil
import string
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import estado  # noqa: E402

PREFIXO_TAREFAS = "ObservatorioGEDIV"
RAIZES_DRIVE = ("Meu Drive", "My Drive", "Mi unidad")


def achar_pasta_projeto(nome: str) -> Path | None:
    """Procura a pasta do projeto nas unidades do Google Drive para computador (G:, H:...)."""
    candidatos = []
    for letra in string.ascii_uppercase[3:]:
        for raiz in RAIZES_DRIVE:
            base = Path(f"{letra}:/") / raiz
            if not base.is_dir():
                continue
            direto = base / nome
            if direto.is_dir():
                return direto
            try:
                candidatos += [p for p in base.glob(f"*/{nome}") if p.is_dir()]
                candidatos += [p for p in base.glob(f"*/*/{nome}") if p.is_dir()]
            except OSError:
                pass
    return candidatos[0] if len(candidatos) == 1 else None


def esperar_rotina(dados: Path) -> None:
    trava = dados / ".rotina.lock"
    for _ in range(120):
        if not trava.exists():
            return
        print("  A leitura do computador está rodando agora. Esperando ela terminar...", flush=True)
        time.sleep(30)
    raise SystemExit("  A leitura do computador não terminou em 1 hora. Nada foi feito; tente de novo mais tarde.")


def desligar_tarefas() -> list[str]:
    if sys.platform != "win32":
        return []
    r = subprocess.run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       encoding="cp850", errors="replace")
    nomes = sorted({linha[0] for linha in csv.reader(io.StringIO(r.stdout))
                    if linha and linha[0].lstrip("\\").startswith(PREFIXO_TAREFAS)})
    desligadas = []
    for nome in nomes:
        if subprocess.run(["schtasks", "/Change", "/TN", nome, "/DISABLE"], capture_output=True).returncode == 0:
            desligadas.append(nome.lstrip("\\"))
    return desligadas


def principal() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dados", required=True)
    ap.add_argument("--pasta-projeto", required=True)
    a = ap.parse_args()
    dados = Path(a.dados)
    if not (dados / estado.BANCO).is_file():
        print(f"  Não achei a base em {dados}. Nada foi feito.")
        return 1
    projeto = achar_pasta_projeto(a.pasta_projeto)
    if projeto is None:
        print("  Não achei a pasta do projeto no Google Drive deste computador. Nada foi feito.")
        print("  Confira se o Google Drive para computador está aberto e sincronizando.")
        return 1
    print(f"  Pasta do projeto no Drive: {projeto}")

    esperar_rotina(dados)
    desligadas = desligar_tarefas()
    print(f"  Leitura automática do computador desligada ({len(desligadas)} tarefa(s)).")

    destino = projeto / "nuvem"
    destino.mkdir(exist_ok=True)
    temporario = dados.parent / estado.NOME_NO_DRIVE
    print("  Preparando a base (sem os PDFs do Diário)...", flush=True)
    tamanho = estado.empacotar(dados, temporario)
    shutil.move(str(temporario), destino / estado.NOME_NO_DRIVE)
    copiados = 0
    for nome in ("painel-observatorio.csv", "preliminar.json", "situacao-leituras.csv"):
        for origem in (dados / "painel" / nome, dados / "exportacao" / nome):
            if origem.is_file():
                shutil.copy2(origem, destino / nome)
                copiados += 1
                break
    print(f"  Base colocada no Drive: {tamanho / 1_048_576:.1f} MB. Planilhas do painel: {copiados}.")
    print("  O Google Drive vai subir os arquivos sozinho. Deixe o computador ligado alguns minutos.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
