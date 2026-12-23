"""python -m observatorio.nuvem {configurar|implantar|enviar|staging|concluir|usuarios|usuario criar|usuario remover|usuario listar} --dados PASTA

Veja observatorio/nuvem/cloudflare.py e docs/OPERACAO.md (seção "Painel na nuvem").
"""
from __future__ import annotations

import argparse
import json
import sys

from . import cloudflare as CF
from ..operacao import saida


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="observatorio.nuvem", description=CF.__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dados", default="dados")
    sub = ap.add_subparsers(dest="acao", required=True)
    c = sub.add_parser("configurar")
    c.add_argument("--dados", default=argparse.SUPPRESS)
    c.add_argument("--projeto", default=CF.PROJETO_PADRAO)
    for nome in ("implantar", "enviar", "staging", "concluir", "usuarios"):
        sub.add_parser(nome).add_argument("--dados", default=argparse.SUPPRESS)
    u = sub.add_parser("usuario")
    u.add_argument("--dados", default=argparse.SUPPRESS)
    us = u.add_subparsers(dest="operacao", required=True)
    cr = us.add_parser("criar")
    cr.add_argument("login")
    cr.add_argument("--nome", required=True)
    cr.add_argument("--dados", default=argparse.SUPPRESS)
    rm = us.add_parser("remover")
    rm.add_argument("login")
    rm.add_argument("--dados", default=argparse.SUPPRESS)
    us.add_parser("listar").add_argument("--dados", default=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    try:
        if a.acao == "configurar":
            r = CF.configurar(a.dados, a.projeto)
        elif a.acao == "implantar":
            r = CF.implantar(a.dados)
        elif a.acao == "enviar":
            r = CF.enviar(a.dados, liberar=True)
        elif a.acao == "staging":                    # versão de TESTE; o painel oficial não muda
            r = CF.staging(a.dados)
            print(json.dumps(r, ensure_ascii=False, indent=2))
            print()
            print(f"Versão de teste no ar: {r['endereco']}")
            print("Entre com o mesmo usuário e a mesma senha do painel oficial. O painel oficial não foi alterado.")
            print("Se a página não abrir de primeira, espere 1 minuto e recarregue.")
            return saida.SUCESSO
        elif a.acao == "concluir":                   # tudo de uma vez, com perguntas simples
            from . import assistente
            assistente.concluir(a.dados)
            return saida.SUCESSO
        elif a.acao == "usuarios":                   # atalho da Área de Trabalho
            from . import assistente
            assistente.menu_usuarios(a.dados)
            return saida.SUCESSO
        elif a.operacao == "criar":
            r = CF.usuario_criar(a.dados, a.login, a.nome)
        elif a.operacao == "remover":
            r = CF.usuario_remover(a.dados, a.login)
        else:
            r = CF.usuario_listar(a.dados)
    except (CF.ErroNuvem, ValueError, AssertionError) as erro:
        print(json.dumps({"situacao": "RECUSADO", "resultado": {"motivos": [str(erro)]}}, ensure_ascii=False, indent=2))
        return saida.FALHA
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return saida.SUCESSO


if __name__ == "__main__":
    sys.exit(main())
