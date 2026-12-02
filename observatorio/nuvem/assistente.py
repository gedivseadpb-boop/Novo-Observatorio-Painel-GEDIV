"""Assistente de uma vez só (02/12/2026): a responsável não quer mais digitar comandos.

`concluir` faz, numa única execução, tudo o que ainda faltava no computador dela:
1. cria o primeiro usuário (se ainda não houver nenhum) — a senha é a única coisa que só ela pode fazer;
2. gera o painel (só decisões confirmadas, só os 2 eixos, de jan/2026 até a última edição lida) e valida;
3. mostra o resumo e só envia se ela digitar PUBLICAR (é o "pode publicar" dela). Sem isso nada vai ao ar;
4. põe na Área de Trabalho o atalho "GEDIV - usuarios", para criar ou remover acesso com dois cliques.
Depois do primeiro envio a rotina das 09h04 e 14h04 atualiza o painel sozinha.
"""
from __future__ import annotations

import getpass
import os
from datetime import date
from pathlib import Path

from . import cloudflare as CF

NOMES_EIXO = {"progressao": "Progressão Funcional", "tempo": "Tempo de Serviço"}


def _perguntar_usuario(dados, entrada, senha_fn) -> dict:
    login = (entrada("Nome de usuário (Enter = ylena): ").strip().lower() or "ylena")
    nome = entrada("Nome que aparece (Enter = igual ao usuário): ").strip() or login
    senha = senha_fn(f"Senha ({CF.SENHA_MINIMA} caracteres ou mais, não aparece na tela): ")
    if senha != senha_fn("Repita a senha: "):
        raise ValueError("as duas senhas não conferem; rode de novo")
    return CF.usuario_criar(dados, login, nome, senha=senha)


def resumo(preliminar: dict) -> list[str]:
    rows = preliminar["rows"]
    linhas = [f"Período: {preliminar['periodo']['inicio']} a {preliminar['periodo']['fim']}",
              f"Decisões confirmadas: {len(rows)}"]
    for eixo, nome in NOMES_EIXO.items():
        linhas.append(f"  {nome}: {sum(r.get('axis') == eixo for r in rows)}")
    linhas.append(f"Deferidos: {sum(r.get('merit') == 'deferido' for r in rows)} · "
                  f"Indeferidos: {sum(r.get('merit') == 'indeferido' for r in rows)}")
    return linhas


def atalhos(dados, area_de_trabalho: Path | None = None) -> Path | None:
    """Cria 'GEDIV - usuarios.cmd' na Área de Trabalho (só no Windows)."""
    if area_de_trabalho is None:
        if os.name != "nt":
            return None
        casa = Path(os.environ.get("USERPROFILE", Path.home()))
        candidatos = [casa / "OneDrive" / "Desktop", casa / "OneDrive" / "Área de Trabalho", casa / "Desktop"]
        area_de_trabalho = next((c for c in candidatos if c.is_dir()), None)
        if area_de_trabalho is None:
            return None
    alvo = area_de_trabalho / "GEDIV - usuarios.cmd"
    alvo.write_bytes(("@echo off\r\nchcp 65001 >nul\r\n"
                    f'cd /d "{CF.RAIZ}"\r\n'
                    f'python -m observatorio.nuvem usuarios --dados "{Path(dados).resolve()}"\r\n'
                    "pause\r\n").encode("utf-8"))
    return alvo


def menu_usuarios(dados, entrada=input, senha_fn=getpass.getpass, mostrar=print) -> None:
    mostrar("GEDIV · acesso ao painel")
    mostrar("1 = criar ou trocar senha   2 = remover   3 = ver quem tem acesso")
    op = entrada("Escolha: ").strip()
    if op == "1":
        r = _perguntar_usuario(dados, entrada, senha_fn)
        mostrar(f"Pronto: {r['usuario']} pode entrar em até 1 minuto.")
    elif op == "2":
        login = entrada("Usuário a remover: ").strip().lower()
        if login and entrada(f"Confirma remover {login}? (S/N): ").strip().upper() == "S":
            CF.usuario_remover(dados, login)
            mostrar(f"Pronto: {login} perde o acesso em até 1 minuto.")
        else:
            mostrar("Nada foi removido.")
    elif op == "3":
        mostrar("Com acesso: " + (", ".join(CF.usuario_listar(dados)["usuarios"]) or "ninguém"))
    else:
        mostrar("Nada foi feito.")


def concluir(dados, entrada=input, senha_fn=getpass.getpass, mostrar=print, exportar=None) -> dict:
    from ..operacao import painel_drive
    import json
    dados = Path(dados)
    CF._exigir(dados)
    resultado: dict = {}
    CF.implantar(dados)                              # programa do site atualizado (/login, nome de quem entrou + Sair)
    CF.atualizar_login(dados)                        # tela de login com o nome atual
    try:                                             # endereço próprio: tem de existir na Cloudflare ANTES do Registro.br
        d = CF.dominio(dados)
        resultado["dominio"] = d["dominio"]
        mostrar(f"   Endereço {d['dominio']} ligado na Cloudflare.")
    except CF.ErroNuvem as erro:
        resultado["dominio_erro"] = str(erro)
        mostrar(f"   Não consegui ligar o endereço próprio agora ({erro}). Cole esta tela para o Claude.")
    if not CF.usuario_listar(dados)["usuarios"]:
        mostrar("1) Criar o seu usuário do painel")
        resultado["usuario"] = _perguntar_usuario(dados, entrada, senha_fn)["usuario"]
        mostrar(f"   Usuário {resultado['usuario']} criado.")
    mostrar("2) Gerando e conferindo o painel (pode levar alguns minutos)...")
    (exportar or painel_drive.exportar)(dados, dados / "painel", date(2026, 1, 1), None)
    preliminar = json.loads((dados / "exportacao" / "preliminar.json").read_text(encoding="utf-8"))
    CF.montar_painel(preliminar)                     # mesma validação do envio: se falhar, nada vai ao ar
    for linha in resumo(preliminar):
        mostrar("   " + linha)
    resultado["decisoes"] = len(preliminar["rows"])
    caminho = atalhos(dados)
    if caminho:
        mostrar(f"   Atalho para criar/remover usuários: {caminho}")
    if CF.configurado(dados):                        # ela já disse PUBLICAR antes: segue como a rotina automática
        resultado.update(CF.enviar(dados))
        mostrar("   Painel atualizado no ar.")
        return resultado
    mostrar("3) Para colocar ESTE painel no ar agora, digite PUBLICAR. Qualquer outra coisa: nada é enviado.")
    if entrada("> ").strip().upper() != "PUBLICAR":
        resultado["situacao"] = "NAO_ENVIADO"
        mostrar("   Nada foi enviado.")
        return resultado
    resultado.update(CF.enviar(dados, liberar=True))
    mostrar("   No ar. A partir de agora o painel se atualiza sozinho depois de cada coleta (09h04 e 14h04).")
    return resultado
