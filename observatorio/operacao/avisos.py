"""Avisos no registro do robô (CC-08): o que antes falhava calado aparece uma vez por execução.
O registro da nuvem é público: nunca passar nome de pessoa, matrícula ou processo."""
from __future__ import annotations

import sys
from pathlib import Path

_dados: set[str] = set()


def avisar(mensagem: str) -> None:
    if mensagem not in _dados:
        _dados.add(mensagem)
        print("AVISO: " + mensagem, file=sys.stderr, flush=True)


def planilha_nao_lida(arquivo: Path, erro: Exception) -> None:
    avisar(f"a planilha de conferência {Path(arquivo).name} não foi lida ({type(erro).__name__}); "
           "as respostas dela não estão valendo")
