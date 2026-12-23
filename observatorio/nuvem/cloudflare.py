"""Observatório na Cloudflare, plano gratuito, sem cartão (D-47, 02/12/2026).

O site fica sempre no ar na Cloudflare, abre numa tela de login e só depois mostra o painel. A senha é conferida
no servidor da Cloudflare. Tudo é feito daqui do PC, pelo PowerShell:

    python -m observatorio.nuvem configurar --dados C:\\GEDIV\\dados          (uma vez, depois do "npx wrangler login")
    python -m observatorio.nuvem usuario criar maria.silva --nome "Maria da Silva" --dados C:\\GEDIV\\dados
    python -m observatorio.nuvem usuario remover maria.silva --dados C:\\GEDIV\\dados
    python -m observatorio.nuvem usuario listar --dados C:\\GEDIV\\dados
    python -m observatorio.nuvem enviar --dados C:\\GEDIV\\dados               (a rotina faz sozinha após cada coleta)
    python -m observatorio.nuvem implantar --dados C:\\GEDIV\\dados            (só quando o programa do site mudar)
    python -m observatorio.nuvem staging --dados C:\\GEDIV\\dados              (versão de TESTE em staging.<projeto>.pages.dev)

Sem SSO, sem recuperação de senha, sem cadastro pela página. Esqueceu a senha: crie de novo com "usuario criar".

O que sai do PC: o painel aprovado com as decisões CONFIRMADAS dos 2 eixos (mesmo conteúdo validado de
`publicacao/preliminar.json`, D-44/D-46), a tela de login e o hash das senhas. Nunca sai: banco, PDFs, CSV,
casos difíceis, senhas em texto.

A conversa com a Cloudflare usa o programa oficial `wrangler` (via `npx`, gratuito), com o login que a
responsável faz uma vez no navegador (`npx wrangler login`). Nenhuma chave é copiada ou colada.
"""
from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
WORKER = RAIZ / "nuvem" / "cloudflare" / "_worker.js"
HTML_APROVADO = RAIZ / "observatorio" / "web" / "unificado" / "index.html"
WRANGLER = "wrangler@4.170.0"                 # versão fixa: o mesmo programa em toda execução
PROJETO_PADRAO = "observatorio-gediv-pb"
DOMINIO_PADRAO = "paineldoepb.centralgestaopublica.com.br"   # endereço dela (Registro.br), autorizado em 02/12/2026
NAMESPACE_TITULO = "observatorio-gediv-painel"
NOME = "Observatório de Dados da GEDIV"            # nome escolhido pela responsável (02/12/2026)
TROCAS_DE_NOME = (("OBSERVATÓRIO DOE · GEDIV", "OBSERVATÓRIO DE DADOS DA GEDIV"),
                  ("Observatório DOE · GEDIV", NOME),
                  ("OBSERVATÓRIO DOE", "OBSERVATÓRIO DE DADOS DA GEDIV"),
                  ("Observatório de Dados GEDIV", NOME))


def com_nome(html: str) -> str:
    """Só troca o texto do nome; layout, cores e dados ficam como estão."""
    for antigo, novo in TROCAS_DE_NOME:
        html = html.replace(antigo, novo)
    return html
ITERACOES = 20000                             # cabe nos 10 ms de CPU do plano gratuito; a "pimenta" fica só no servidor e no PC
LOGIN_RE = re.compile(r"^[a-z0-9._-]{3,40}$")
SENHA_MINIMA = 10


class ErroNuvem(RuntimeError):
    pass


# ---------------------------------------------------------------- configuração local (fica só no PC)

def pasta_nuvem(dados: str | Path) -> Path:
    return Path(dados) / "nuvem"


def _arquivo_config(dados) -> Path:
    return pasta_nuvem(dados) / "cloudflare.json"


def ler_config(dados) -> dict | None:
    arq = _arquivo_config(dados)
    return json.loads(arq.read_text(encoding="utf-8")) if arq.is_file() else None


def configurado(dados) -> bool:
    """A rotina só envia sozinha depois do primeiro envio manual, feito com o "pode publicar" da responsável."""
    cfg = ler_config(dados)
    return bool(cfg and cfg.get("kv_id") and cfg.get("projeto") and cfg.get("implantado_em") and cfg.get("envio_liberado"))


def _gravar_config(dados, cfg: dict) -> None:
    arq = _arquivo_config(dados)
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(arq)


def _pimenta(dados) -> str:
    """Segredo que entra no cálculo das senhas. Fica no PC e como variável cifrada na Cloudflare; nunca no Git."""
    arq = pasta_nuvem(dados) / "pimenta-senha.txt"
    if not arq.is_file():
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(secrets.token_urlsafe(32), encoding="utf-8")
    return arq.read_text(encoding="utf-8").strip()


# ---------------------------------------------------------------- senhas (mesma conta que o _worker.js faz)

def hash_senha(pimenta: str, senha: str, sal: bytes, iteracoes: int = ITERACOES) -> str:
    material = hmac.new(pimenta.encode(), senha.encode(), hashlib.sha256).digest()
    return base64.b64encode(hashlib.pbkdf2_hmac("sha256", material, sal, iteracoes, 32)).decode()


def registro_usuario(pimenta: str, nome: str, senha: str) -> dict:
    if len(senha) < SENHA_MINIMA:
        raise ValueError(f"a senha precisa ter {SENHA_MINIMA} caracteres ou mais")
    sal = secrets.token_bytes(16)
    return {"nome": nome.strip(), "sal": base64.b64encode(sal).decode(), "iteracoes": ITERACOES,
            "hash": hash_senha(pimenta, senha, sal), "ativo": True,
            "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")}


# ---------------------------------------------------------------- páginas

def _logomarca(html_aprovado: str) -> str:
    """A logomarca do Governo da Paraíba exatamente como está no painel aprovado (nunca alterada)."""
    m = re.search(r'<img src="data:image/png;base64,[A-Za-z0-9+/=]+" alt="Governo da Para[ií]ba">', html_aprovado)
    return m.group(0) if m else ""


def pagina_login(html_aprovado: str | None = None) -> str:
    html_aprovado = html_aprovado if html_aprovado is not None else HTML_APROVADO.read_text(encoding="utf-8")
    logo = _logomarca(html_aprovado)
    return ("<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><meta name=\"robots\" content=\"noindex\">"
            "<link rel=\"icon\" href=\"data:,\"><title>" + NOME + " · Entrar</title><style>"
            "body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f3f7fb;"
            "font:16px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;color:#102b4d}"
            "main{width:min(380px,92vw);background:#fff;border:1px solid #dce8f1;border-radius:12px;padding:28px}"
            ".logo img{max-width:220px;height:auto;display:block;margin:0 auto 14px}"
            "h1{font-size:20px;margin:0 0 2px;color:#072d64;text-align:center}"
            "p.sub{margin:0 0 20px;color:#6a7f99;font-size:14px;text-align:center}"
            "label{display:block;font-weight:600;font-size:14px;margin:12px 0 4px}"
            "input{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid #dce8f1;border-radius:8px;font-size:16px}"
            "button{width:100%;margin-top:18px;padding:11px;border:0;border-radius:8px;background:#072d64;color:#fff;"
            "font-size:16px;font-weight:700;cursor:pointer}button:hover{background:#0b3e7e}"
            ".erro{margin:12px 0 0;color:#f56868;font-weight:600;font-size:14px}"
            "</style></head><body><main>"
            f"<div class=\"logo\">{logo}</div>"
            "<h1>" + NOME + "</h1><p class=\"sub\">Acesso restrito</p>"
            "<form method=\"post\" action=\"/login\">"
            "<label for=\"u\">Usuário</label><input id=\"u\" name=\"usuario\" autocomplete=\"username\" autocapitalize=\"none\" required>"
            "<label for=\"s\">Senha</label><input id=\"s\" name=\"senha\" type=\"password\" autocomplete=\"current-password\" required>"
            "{{ERRO}}<button type=\"submit\">Entrar</button></form></main></body></html>")


# O site da nuvem já tem login próprio: no lugar do botão "Acesso gerencial / Público" do painel aparece o nome de
# quem entrou e "Sair". O _worker.js troca USUARIO_MARCA pelo nome da sessão (texto JSON, sem HTML).
USUARIO_MARCA = '"__GEDIV_USUARIO_NOME__"'
BOTAO_SAIR = ('<style>#delicateAcctBtn,#delicateAcctMenu{display:none!important}'
              '#sairNuvem{text-decoration:none}</style>'
              '<script>(function(){var nome=' + USUARIO_MARCA + ';'
              'function por(){var c=document.getElementById("delicateHdrControls");if(!c)return false;'
              'if(document.getElementById("sairNuvem"))return true;'
              'var a=document.createElement("a");a.id="sairNuvem";a.href="/sair";a.className="delicate-glass-btn";'
              'a.title="Sair do painel";var d=document.createElement("span");d.className="delicate-dot";'
              'var n=document.createElement("span");n.textContent=nome;var t=document.createElement("span");'
              't.className="delicate-role-tag";t.textContent="Sair";a.append(d,n,t);c.insertBefore(a,c.firstChild);return true}'
              'if(!por()){var o=new MutationObserver(function(){if(por())o.disconnect()});'
              'o.observe(document.documentElement,{childList:true,subtree:true})}})();</script>')


def montar_painel(pacote: dict, html_aprovado: str | None = None) -> tuple[str, str]:
    """Painel aprovado + dados confirmados, pela mesma montagem e validação do pacote oficial.

    ``pacote`` é o preliminar (sem nomes, D-44) ou o completo (estado PUBLICO: nome, processo e matrícula parcial,
    D-37), que mostra também a coluna "Publicações e processos" e os detalhes de cada publicação."""
    sys.path.insert(0, str(RAIZ))
    from scripts import preparar_pacote_oficial_pages as PK
    from observatorio.operacao import preliminar as P
    from observatorio.operacao import publico as PUB
    completo = pacote.get("estado") == PUB.ESTADO
    (PUB.validar if completo else P.validar)(pacote)
    html_aprovado = html_aprovado if html_aprovado is not None else HTML_APROVADO.read_text(encoding="utf-8")
    if completo:
        html = PK.adaptar_html_oficial_vazio(html_aprovado, None, pacote)
        estado = PK.estado_publicacao(None, None, pacote)
    else:
        html = PK.adaptar_html_oficial_vazio(html_aprovado, pacote)
        estado = PK.estado_publicacao(None, pacote)
    with tempfile.TemporaryDirectory() as t:       # validação fechada do pacote, a mesma do site anterior
        pasta = Path(t)
        (pasta / ".nojekyll").write_text("", encoding="utf-8")
        (pasta / "index.html").write_text(html, encoding="utf-8", newline="\n")
        (pasta / PK.ESTADO_ARQUIVO).write_text(json.dumps(estado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        r = PK.validar_pacote_oficial(pasta)
        assert r["estado"] == ("PUBLICO" if completo else "PRELIMINAR") and r["registros"] == len(pacote["rows"])
    eixos = {row.get("axis") for row in pacote["rows"]}
    if not eixos <= set(P.EIXOS_NO_AR):
        raise ErroNuvem(f"eixo fora do painel: {sorted(eixos - set(P.EIXOS_NO_AR))}")
    assert html.count("</body>") == 1
    html = com_nome(html.replace("</body>", BOTAO_SAIR + "</body>", 1))
    return html, json.dumps(estado, ensure_ascii=False, indent=1) + "\n"


# ---------------------------------------------------------------- wrangler (programa oficial da Cloudflare)

def _npx() -> str:
    caminho = shutil.which("npx") or shutil.which("npx.cmd")
    if not caminho:
        raise ErroNuvem("o Node.js não está instalado neste computador (comando npx não encontrado)")
    return caminho


def _wrangler(args: list[str], entrada: str | None = None, cwd: Path | None = None) -> str:
    cmd = [_npx(), "--yes", WRANGLER, *args]
    r = subprocess.run(cmd, input=entrada, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       cwd=str(cwd) if cwd else None, timeout=600)
    if r.returncode != 0:
        detalhe = (r.stderr or r.stdout or "").strip().splitlines()[-8:]
        raise ErroNuvem("a Cloudflare recusou o comando " + " ".join(args[:3]) + ": " + " | ".join(detalhe))
    return r.stdout


def _kv_gravar(cfg: dict, chave: str, conteudo: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8", newline="\n") as f:
        f.write(conteudo)
        caminho = f.name
    try:
        _wrangler(["kv", "key", "put", chave, "--namespace-id", cfg["kv_id"], "--path", caminho, "--remote"])
    finally:
        Path(caminho).unlink(missing_ok=True)


def _kv_ler(cfg: dict, chave: str) -> str | None:
    try:
        return _wrangler(["kv", "key", "get", chave, "--namespace-id", cfg["kv_id"], "--remote", "--text"])
    except ErroNuvem:
        return None


def _kv_apagar(cfg: dict, chave: str) -> None:
    _wrangler(["kv", "key", "delete", chave, "--namespace-id", cfg["kv_id"], "--remote"])


def _kv_listar(cfg: dict, prefixo: str) -> list[str]:
    saida_txt = _wrangler(["kv", "key", "list", "--namespace-id", cfg["kv_id"], "--prefix", prefixo, "--remote"])
    inicio = saida_txt.find("[")
    return [i["name"] for i in json.loads(saida_txt[inicio:])] if inicio >= 0 else []


def _pasta_implantacao(dados, cfg: dict) -> Path:
    """Pasta só com o programa do site e a configuração (nenhum dado)."""
    base = pasta_nuvem(dados) / "implantacao"
    site = base / "site"
    site.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(WORKER, site / "_worker.js")
    (base / "wrangler.toml").write_text(
        f'name = "{cfg["projeto"]}"\n'
        'pages_build_output_dir = "./site"\n'
        'compatibility_date = "2026-11-01"\n\n'
        '[[kv_namespaces]]\n'
        'binding = "GEDIV"\n'
        f'id = "{cfg["kv_id"]}"\n\n'
        '# Endereço de teste (deploy com --branch staging = ambiente "preview"): o mesmo armazenamento, para o mesmo\n'
        '# login funcionar. kv_namespaces não é herdado pelos ambientes da Cloudflare Pages, por isso é repetido aqui.\n'
        '[[env.preview.kv_namespaces]]\n'
        'binding = "GEDIV"\n'
        f'id = "{cfg["kv_id"]}"\n', encoding="utf-8")
    return base


# ---------------------------------------------------------------- comandos

def atualizar_login(dados) -> None:
    """Regrava a tela de login (nome, logo) sem precisar implantar de novo."""
    _kv_gravar(_exigir(dados), "pagina:login.html", pagina_login())


def configurar(dados, projeto: str = PROJETO_PADRAO) -> dict:
    """Prepara tudo na conta gratuita já criada e logada (npx wrangler login). Pode ser repetido sem duplicar."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,56}", projeto):
        raise ValueError("nome do projeto: só letras minúsculas, números e hífen")
    _wrangler(["whoami"])
    cfg = ler_config(dados) or {}
    cfg["projeto"] = cfg.get("projeto") or projeto
    if not cfg.get("kv_id"):
        lista = json.loads(_json_de(_wrangler(["kv", "namespace", "list"])) or "[]")
        achado = next((n for n in lista if n.get("title") == NAMESPACE_TITULO), None)
        if not achado:
            _wrangler(["kv", "namespace", "create", NAMESPACE_TITULO])
            lista = json.loads(_json_de(_wrangler(["kv", "namespace", "list"])) or "[]")
            achado = next((n for n in lista if n.get("title") == NAMESPACE_TITULO), None)
        if not achado:
            raise ErroNuvem("não consegui criar o armazenamento do painel")
        cfg["kv_id"] = achado["id"]
        _gravar_config(dados, cfg)
    projetos = _wrangler(["pages", "project", "list", "--json"])
    if f'"{cfg["projeto"]}"' not in projetos:
        _wrangler(["pages", "project", "create", cfg["projeto"], "--production-branch", "main"])
    _gravar_config(dados, cfg)
    base = _pasta_implantacao(dados, cfg)
    _wrangler(["pages", "secret", "put", "PIMENTA_SENHA", "--project-name", cfg["projeto"]], entrada=_pimenta(dados) + "\n", cwd=base)
    if not cfg.get("sessao_definida"):
        _wrangler(["pages", "secret", "put", "SEGREDO_SESSAO", "--project-name", cfg["projeto"]],
                  entrada=secrets.token_urlsafe(48) + "\n", cwd=base)
        cfg["sessao_definida"] = True
    _kv_gravar(cfg, "pagina:login.html", pagina_login())
    r = implantar(dados, cfg)
    return {"situacao": "CONFIGURADO", "projeto": cfg["projeto"], "endereco_provisorio": r["endereco"]}


def _json_de(texto: str) -> str:
    i = min([p for p in (texto.find("["), texto.find("{")) if p >= 0] or [-1])
    return texto[i:] if i >= 0 else ""


def implantar(dados, cfg: dict | None = None) -> dict:
    cfg = cfg or ler_config(dados)
    if not cfg:
        raise ErroNuvem("rode primeiro: python -m observatorio.nuvem configurar")
    base = _pasta_implantacao(dados, cfg)
    _wrangler(["pages", "deploy", "site", "--project-name", cfg["projeto"], "--branch", "main", "--commit-dirty=true"], cwd=base)
    cfg["implantado_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _gravar_config(dados, cfg)
    return {"situacao": "IMPLANTADO", "endereco": f"https://{cfg['projeto']}.pages.dev"}


# ---------------------------------------------------------------- endereço próprio (domínio personalizado)

def _token_wrangler() -> str:
    """Lê a credencial que o próprio "wrangler login" guardou neste computador (nunca é mostrada nem copiada)."""
    _wrangler(["whoami"])                             # renova a credencial, se tiver vencido
    casa = Path.home()
    candidatos = []
    for base in filter(None, [os.environ.get("APPDATA"), os.environ.get("XDG_CONFIG_HOME"), str(casa / ".config"),
                              str(casa / "Library" / "Preferences")]):
        candidatos += [Path(base) / "xdg.config" / ".wrangler" / "config" / "default.toml",
                       Path(base) / ".wrangler" / "config" / "default.toml"]
    candidatos.append(casa / ".wrangler" / "config" / "default.toml")
    existentes = sorted((c for c in candidatos if c.is_file()), key=lambda c: c.stat().st_mtime, reverse=True)
    for arq in existentes:
        m = re.search(r'^oauth_token\s*=\s*"([^"]+)"', arq.read_text(encoding="utf-8", errors="replace"), re.M)
        if m:
            return m.group(1)
    raise ErroNuvem("não achei o login do wrangler neste computador (rode: npx.cmd --yes wrangler@4.170.0 login)")


def _api(token: str, metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    req = urllib.request.Request("https://api.cloudflare.com/client/v4" + caminho, method=metodo,
                                 data=json.dumps(corpo).encode() if corpo is not None else None,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as erro:
        try:
            return json.loads(erro.read().decode())
        except ValueError:
            return {"success": False, "errors": [{"message": f"HTTP {erro.code}"}]}


def dominio(dados, nome: str = DOMINIO_PADRAO) -> dict:
    """Liga o endereço próprio ao site (passo da Cloudflare). Tem de vir ANTES da troca do CNAME no Registro.br."""
    cfg = _exigir(dados)
    token = _token_wrangler()
    contas = _api(token, "GET", "/accounts").get("result") or []
    if not contas:
        raise ErroNuvem("a Cloudflare não mostrou a conta (login do wrangler sem acesso)")
    conta = contas[0]["id"]
    base = f"/accounts/{conta}/pages/projects/{cfg['projeto']}/domains"
    r = _api(token, "POST", base, {"name": nome})
    if not r.get("success"):
        ja = _api(token, "GET", f"{base}/{nome}")
        if not ja.get("success"):
            msgs = "; ".join(e.get("message", "") for e in r.get("errors", []))
            raise ErroNuvem("a Cloudflare não aceitou o endereço: " + msgs)
        r = ja
    cfg["dominio"] = nome
    _gravar_config(dados, cfg)
    res = r.get("result") or {}
    return {"situacao": "ENDERECO_LIGADO", "dominio": nome, "estado": res.get("status", ""),
            "cname_no_registro_br": f"{cfg['projeto']}.pages.dev"}


def usuario_criar(dados, login: str, nome: str, senha: str | None = None) -> dict:
    cfg = _exigir(dados)
    login = login.strip().lower()
    if not LOGIN_RE.fullmatch(login):
        raise ValueError("usuário: 3 a 40 letras minúsculas, números, ponto, hífen ou sublinhado")
    if senha is None:
        senha = getpass.getpass(f"Senha para {login} ({SENHA_MINIMA} caracteres ou mais): ")
        if senha != getpass.getpass("Repita a senha: "):
            raise ValueError("as duas senhas não conferem")
    reg = registro_usuario(_pimenta(dados), nome, senha)
    _kv_gravar(cfg, "usuario:" + login, json.dumps(reg, ensure_ascii=False))
    return {"situacao": "CRIADO", "usuario": login, "nome": reg["nome"],
            "observacao": "vale em até 1 minuto; se o usuário já existia, a senha foi trocada e as sessões antigas caíram"}


def usuario_remover(dados, login: str) -> dict:
    cfg = _exigir(dados)
    login = login.strip().lower()
    _kv_apagar(cfg, "usuario:" + login)
    return {"situacao": "REMOVIDO", "usuario": login, "observacao": "o acesso cai em até 1 minuto"}


def usuario_listar(dados) -> dict:
    cfg = _exigir(dados)
    return {"usuarios": [k.split(":", 1)[1] for k in _kv_listar(cfg, "usuario:")]}


ARQUIVO_COMPLETO = "publico.json"


def gerar_completo(dados, meses: set[str] | None = None) -> dict:
    """Gera exportacao/publico.json: decisões confirmadas dos 2 eixos, com nome, processo e matrícula parcial (D-37)."""
    from ..operacao import publico as PUB
    destino = Path(dados) / "exportacao" / ARQUIVO_COMPLETO
    PUB.exportar(dados, None, None, destino, meses)   # meses=None (teste): tudo o que está na base
    return json.loads(destino.read_text(encoding="utf-8"))


def enviar(dados, liberar: bool = False, completo: bool | None = None) -> dict:
    """Envia o painel com as decisões confirmadas.

    O primeiro envio é manual (liberar=True, depois do PUBLICAR dela); a partir dele a rotina envia sozinha após cada
    coleta. A tela completa (com nomes, D-37) tem a sua própria liberação: enquanto ela não digitar PUBLICAR para a
    tela completa, a rotina continua enviando a versão sem nomes."""
    cfg = _exigir(dados)
    if not (liberar or cfg.get("envio_liberado")):
        raise ErroNuvem("o primeiro envio do painel é manual: python -m observatorio.nuvem concluir")
    if completo is None:
        completo = bool(cfg.get("completo_liberado"))
    if completo:                       # no painel oficial, só os meses que a responsável aprovou (22/12/2026)
        from ..operacao import publico as PUB
        pacote = gerar_completo(dados, PUB.meses_aprovados())
    else:
        arq = Path(dados) / "exportacao" / "preliminar.json"
        if not arq.is_file():
            raise ErroNuvem("preliminar.json ainda não foi gerado (rode exportar-painel)")
        pacote = json.loads(arq.read_text(encoding="utf-8"))
        from ..operacao import publico as PUB      # a versão sem nomes obedece à mesma lista de meses
        fora = {r["date"][:7] for r in pacote["rows"]} - PUB.meses_aprovados()
        if fora:
            raise ErroNuvem(f"há {len(fora)} mês(es) não aprovado(s) no pacote; nada foi enviado")
    canceladas = {i for ev in pacote.get("events") or [] for i in ev.get("decisoesVinculadas") or []}
    html, estado = montar_painel(pacote)
    impressao = hashlib.sha256(html.encode()).hexdigest()
    if cfg.get("ultimo_envio_sha256") == impressao and cfg.get("envio_liberado"):
        return {"situacao": "SEM_MUDANCA", "decisoes": len(pacote["rows"])}
    _kv_gravar(cfg, "painel:estado.json", estado)
    _kv_gravar(cfg, "painel:index.html", html)
    cfg["ultimo_envio_sha256"] = impressao
    cfg["envio_liberado"] = True
    if completo:
        cfg["completo_liberado"] = True
    cfg["ultimo_envio_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _gravar_config(dados, cfg)
    return {"situacao": "ENVIADO", "decisoes": len(pacote["rows"]), "periodo": pacote["periodo"], "completo": completo,
            "deferidos": sum(r.get("merit") == "deferido" and r["id"] not in canceladas for r in pacote["rows"]),
            "indeferidos": sum(r.get("merit") == "indeferido" and r["id"] not in canceladas for r in pacote["rows"])}


# ---------------------------------------------------------------- versão de TESTE (staging)
#
# Ela quer VER a tela completa nova antes de publicar. O mesmo programa do site é implantado no ramo "staging" da
# Cloudflare Pages (ambiente "preview"), que responde em https://staging.<projeto>.pages.dev, com o MESMO login e os
# mesmos usuários. Lá o _worker.js lê staging:index.html / staging:estado.json, nunca painel:*. Nada do painel oficial
# muda: nem as chaves painel:*, nem o deploy de produção (--branch main), nem as liberações (envio_liberado,
# completo_liberado, ultimo_envio_sha256). A rotina diária nunca chama este comando.

RAMO_TESTE = "staging"
FAIXA_TESTE = ('<div id="avisoVersaoTeste" role="note" style="background:#fff3e6;border-bottom:1px solid #f7d6ad;'
               'color:#99540a;font-weight:700;text-align:center;padding:8px 12px">'
               'VERSÃO DE TESTE — não é o painel oficial</div>')      # mesmas cores do aviso .date-warning do painel


def endereco_teste(cfg: dict) -> str:
    return f"https://{RAMO_TESTE}.{cfg['projeto']}.pages.dev"


def com_faixa_teste(html: str) -> str:
    """Põe a faixa de aviso logo no começo do <body>; o resto (cabeçalho, cores, dados) fica byte a byte igual."""
    m = re.search(r"<body[^>]*>", html)
    if not m or html.count("<body") != 1:
        raise ErroNuvem("painel sem <body> único; a faixa de teste não foi colocada")
    return html[:m.end()] + FAIXA_TESTE + html[m.end():]


def _configurar_teste(dados, cfg: dict, base: Path) -> bool:
    """Segredos do ambiente "preview" (uma vez só): a mesma pimenta (as mesmas senhas valem) e uma chave de sessão
    própria. Sem eles o endereço de teste responderia "Observatório em configuração"."""
    if cfg.get("staging_configurado"):
        return False
    _wrangler(["pages", "secret", "put", "PIMENTA_SENHA", "--project-name", cfg["projeto"], "--env", "preview"],
              entrada=_pimenta(dados) + "\n", cwd=base)
    _wrangler(["pages", "secret", "put", "SEGREDO_SESSAO", "--project-name", cfg["projeto"], "--env", "preview"],
              entrada=secrets.token_urlsafe(48) + "\n", cwd=base)
    cfg["staging_configurado"] = True
    _gravar_config(dados, cfg)
    return True


def staging(dados) -> dict:
    """Gera a tela COMPLETA como o envio completo gera (mesma validação), com a faixa de teste, e põe no ar só no
    endereço de teste. Não mexe no painel oficial nem nas liberações."""
    cfg = _exigir(dados)
    if not cfg.get("projeto"):
        raise ErroNuvem("a nuvem ainda não foi configurada: rode python -m observatorio.nuvem configurar")
    from ..operacao import publico as PUB
    pacote = gerar_completo(dados, PUB.meses_aprovados())   # quem entra no oficial também entra no teste: mesmos meses (22/12/2026)
    html, estado = montar_painel(pacote)            # mesma montagem e validação do enviar(completo=True)
    html = com_faixa_teste(html)
    base = _pasta_implantacao(dados, cfg)
    primeira_vez = _configurar_teste(dados, cfg, base)
    _kv_gravar(cfg, "staging:estado.json", estado)
    _kv_gravar(cfg, "staging:index.html", html)
    _wrangler(["pages", "deploy", "site", "--project-name", cfg["projeto"], "--branch", RAMO_TESTE,
               "--commit-dirty=true"], cwd=base)
    cfg["staging_enviado_em"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _gravar_config(dados, cfg)
    return {"situacao": "TESTE_ENVIADO", "endereco": endereco_teste(cfg), "decisoes": len(pacote["rows"]),
            "periodo": pacote["periodo"], "segredos_de_teste_criados": primeira_vez}


def _exigir(dados) -> dict:
    cfg = ler_config(dados)
    if not (cfg and cfg.get("kv_id")):
        raise ErroNuvem("a nuvem ainda não foi configurada: rode python -m observatorio.nuvem configurar")
    return cfg
