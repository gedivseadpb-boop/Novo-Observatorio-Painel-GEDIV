"""Passa o Observatório do computador para a nuvem (roda UMA vez, no computador da responsável, por um .bat).

1. espera a rotina do computador terminar, se estiver rodando;
2. desliga as tarefas agendadas do Windows "ObservatorioGEDIV-..." (não apaga: dá para religar);
3. empacota a pasta de dados SEM os PDFs e sem o segredo das senhas (nuvem/producao/estado.py);
4. deixa o pacote no armazenamento do painel na Cloudflare, pelo mesmo acesso que o computador usa para publicar
   o painel (nuvem/producao/migracao.py). A leitura seguinte da nuvem grava o pacote no Drive e apaga da Cloudflare.

Se algo falhar, as tarefas do Windows são religadas e nada muda. Nada é apagado do computador: a base continua em
C:\\GEDIV\\dados como cópia de segurança.

    python nuvem/producao/migrar.py --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import argparse
import csv
import io
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import estado  # noqa: E402
import migracao  # noqa: E402

PREFIXO_TAREFAS = "ObservatorioGEDIV"


def esperar_rotina(dados: Path, espera: float = 30, vezes: int = 40) -> None:
    """Espera a leitura do computador terminar. Trava órfã (computador desligado no meio de uma leitura, ou a janela
    fechada) não é leitura rodando: é apagada e o envio segue na hora."""
    from observatorio.operacao import rotina
    trava = dados / ".rotina.lock"
    for _ in range(vezes):
        if not trava.exists():
            return
        if rotina._trava_orfa(trava):
            trava.unlink(missing_ok=True)
            print("  Havia uma marca antiga de leitura interrompida; foi limpa.", flush=True)
            return
        print("  A leitura do computador está rodando agora. Esperando ela terminar...", flush=True)
        time.sleep(espera)
    raise SystemExit("  A leitura do computador não terminou em 20 minutos. Nada foi feito; tente de novo mais tarde.")


def _tarefas() -> list[str]:
    if sys.platform != "win32":
        return []
    r = subprocess.run(["schtasks", "/Query", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                       encoding="cp850", errors="replace")
    return sorted({linha[0] for linha in csv.reader(io.StringIO(r.stdout))
                   if linha and linha[0].lstrip("\\").startswith(PREFIXO_TAREFAS)})


def _mudar_tarefas(nomes: list[str], acao: str) -> list[str]:
    feitas = []
    for nome in nomes:
        if subprocess.run(["schtasks", "/Change", "/TN", nome, acao], capture_output=True).returncode == 0:
            feitas.append(nome)
    return feitas


def principal() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dados", required=True)
    a = ap.parse_args()
    dados = Path(a.dados)
    if not (dados / estado.BANCO).is_file():
        print(f"  Não achei a base em {dados}. Nada foi feito.")
        return 1
    from observatorio.nuvem import cloudflare as CF
    cfg = CF.ler_config(dados)
    if not cfg or not cfg.get("kv_id"):
        print("  Este computador não tem a configuração do painel. Nada foi feito.")
        return 1

    print("  Começando. Não feche esta janela até aparecer PRONTO.", flush=True)
    esperar_rotina(dados)
    tarefas = _tarefas()
    desligadas = _mudar_tarefas(tarefas, "/DISABLE")
    if len(desligadas) != len(tarefas):
        # Se a leitura do computador continuasse ligada, computador e nuvem publicariam bases diferentes no painel.
        _mudar_tarefas(desligadas, "/ENABLE")
        print("  O Windows não deixou desligar a leitura automática deste computador. Nada mudou.")
        print("  Clique com o botão direito neste arquivo e escolha \"Executar como administrador\".")
        return 1
    print(f"  Leitura automática do computador desligada ({len(desligadas)} tarefa(s)).", flush=True)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pacote = Path(tmp) / estado.NOME_NO_DRIVE
            print("  Preparando a base (sem os PDFs do Diário)...", flush=True)
            estado.empacotar(dados, pacote)
            print(f"  Enviando a base para a nuvem ({pacote.stat().st_size / 1_048_576:.1f} MB)...", flush=True)
            manifesto = migracao.enviar_do_computador(pacote, cfg["kv_id"], CF._wrangler, aviso=print)
    except Exception as erro:  # noqa: BLE001 - qualquer falha: religa o computador e não muda nada
        religadas = _mudar_tarefas(desligadas, "/ENABLE")
        print(f"  NÃO DEU CERTO ({type(erro).__name__}). A leitura do computador foi religada "
              f"({len(religadas)} tarefa(s)); nada mudou.")
        return 1
    print(f"  PRONTO. Base enviada em {manifesto['partes']} parte(s). A nuvem assume a partir da próxima leitura.")
    print("  A base continua neste computador em", dados, "como cópia de segurança.")
    return 0


if __name__ == "__main__":
    sys.exit(principal())
