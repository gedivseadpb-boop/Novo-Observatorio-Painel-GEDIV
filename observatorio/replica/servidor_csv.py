"""Réplica PRIVADA do painel para teste, alimentada SOMENTE pelo painel.csv (rodada de 18/12/2026).

Reproduz, em Python e na máquina de teste, o comportamento do programa da Cloudflare (nuvem/cloudflare/_worker.js):
tela de login, conferência de usuário e senha no servidor (PBKDF2, mesma função do projeto), cookie de sessão
assinado e, depois do login, o painel APROVADO montado pela mesma função oficial (observatorio.nuvem.cloudflare.
montar_painel), sem alterar layout, cores nem cabeçalho. Sem sessão, toda rota leva ao /login (nenhum dado exposto).

Entrada única: <pasta>/painel.csv (+ painel.meta.json com período e eventos). Não lê Excel, banco nem PDF.
Não publica nada: escuta só em 127.0.0.1.

Uso:  GEDIV_REPLICA_SENHA=<senha de teste> python -m observatorio.replica.servidor_csv --pasta <pasta> --porta 8765
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import hmac
import io
import json
import os
import secrets
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from ..nuvem import cloudflare as CF

COOKIE = "gediv_sessao"
DURACAO_S = 12 * 3600
CAMPOS_JSON = {"detalhe", "retificacoesAplicadas", "events"}
CAMPOS_INT = {"page"}


def pacote_do_csv(pasta: Path) -> dict:
    meta = json.loads((pasta / "painel.meta.json").read_text(encoding="utf-8"))
    linhas = list(csv.DictReader(io.StringIO((pasta / "painel.csv").read_text(encoding="utf-8")), delimiter=";"))
    rows = []
    for l in linhas:
        r = {}
        for k, v in l.items():
            if v == "":
                r[k] = "" if k not in CAMPOS_JSON else None
                continue
            if k in CAMPOS_JSON:
                r[k] = json.loads(v)
            elif k in CAMPOS_INT and v.isdigit():
                r[k] = int(v)
            elif v in ("true", "false"):
                r[k] = v == "true"
            else:
                r[k] = v
        rows.append({k: v for k, v in r.items() if v is not None})
    return {**meta, "rows": rows}


class Replica:
    def __init__(self, pasta: Path, usuario: str, senha: str):
        self.pasta = pasta
        self.pimenta = secrets.token_hex(16)
        self.segredo = secrets.token_bytes(32)
        self.usuarios = {usuario: CF.registro_usuario(self.pimenta, "Teste da réplica", senha)}
        self.pacote = pacote_do_csv(pasta)
        # Mesma montagem da réplica estática, apenas após autenticação local.
        from .estatico_csv import montar_com_eventos
        self.html, self.estado = montar_com_eventos(self.pacote)
        self.login_html = CF.pagina_login()

    def conferir(self, login: str, senha: str) -> dict | None:
        u = self.usuarios.get(login)
        if not u or not u.get("ativo", True):
            CF.hash_senha(self.pimenta, senha or "-", b"0" * 16)          # tempo parecido para usuário inexistente
            return None
        calc = CF.hash_senha(self.pimenta, senha, base64.b64decode(u["sal"]), int(u["iteracoes"]))
        return u if hmac.compare_digest(calc, u["hash"]) else None

    def cookie(self, login: str) -> str:
        corpo = base64.urlsafe_b64encode(json.dumps({"l": login, "e": int(time.time()) + DURACAO_S}).encode()).decode()
        ass = hmac.new(self.segredo, corpo.encode(), hashlib.sha256).hexdigest()
        return f"{corpo}.{ass}"

    def sessao(self, valor: str | None) -> str | None:
        if not valor or "." not in valor:
            return None
        corpo, ass = valor.rsplit(".", 1)
        if not hmac.compare_digest(ass, hmac.new(self.segredo, corpo.encode(), hashlib.sha256).hexdigest()):
            return None
        d = json.loads(base64.urlsafe_b64decode(corpo))
        return d["l"] if d["e"] > time.time() and d["l"] in self.usuarios else None


def manipulador(rep: Replica):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):            # sem registro de requisições (não grava dados de acesso)
            pass

        def _resp(self, corpo: bytes | str, status=200, tipo="text/html; charset=utf-8", extras=None):
            corpo = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
            self.send_response(status)
            for k, v in {"Content-Type": tipo, "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                         "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", **(extras or {})}.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def _ir(self, destino):
            self._resp(b"", 303, extras={"Location": destino})

        def _quem(self):
            for parte in (self.headers.get("Cookie") or "").split(";"):
                k, _, v = parte.strip().partition("=")
                if k == COOKIE:
                    return rep.sessao(v)
            return None

        def do_POST(self):
            if self.path not in ("/login", "/entrar"):
                return self._resp("Página não encontrada.", 404, "text/plain; charset=utf-8")
            tam = int(self.headers.get("Content-Length") or 0)
            form = parse_qs(self.rfile.read(min(tam, 4096)).decode("utf-8"))
            login = (form.get("usuario") or [""])[0].strip().lower()
            senha = (form.get("senha") or [""])[0]
            if not rep.conferir(login, senha):
                return self._resp(rep.login_html.replace("{{ERRO}}", '<p class="erro">Usuário ou senha incorretos.</p>'), 401)
            self._resp(b"", 303, extras={"Location": "/", "Set-Cookie": f"{COOKIE}={rep.cookie(login)}; HttpOnly; SameSite=Strict; Path=/; Max-Age={DURACAO_S}"})

        def do_GET(self):
            rota = self.path.split("?")[0]
            if rota == "/sair":
                return self._resp(b"", 303, extras={"Location": "/login", "Set-Cookie": f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
            quem = self._quem()
            if not quem:
                if rota == "/login":
                    return self._resp(rep.login_html.replace("{{ERRO}}", ""))
                return self._ir("/login")                       # sem sessão, tudo leva ao /login
            if rota == "/login":
                return self._ir("/")
            if rota in ("/", "/index.html"):
                nome = json.dumps(rep.usuarios[quem]["nome"]).replace("<", "\\u003c")
                return self._resp(rep.html.replace(CF.USUARIO_MARCA, nome))
            if rota == "/estado-publicacao.json":
                return self._resp(rep.estado, tipo="application/json; charset=utf-8")
            if rota == "/painel.csv":
                return self._resp((rep.pasta / "painel.csv").read_bytes(), tipo="text/csv; charset=utf-8",
                                  extras={"Content-Disposition": 'attachment; filename="painel.csv"'})
            return self._resp("Página não encontrada.", 404, "text/plain; charset=utf-8")
    return H


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Réplica privada do painel alimentada só pelo painel.csv")
    ap.add_argument("--pasta", required=True)
    ap.add_argument("--porta", type=int, default=8765)
    ap.add_argument("--usuario", default="teste")
    a = ap.parse_args(argv)
    senha = os.environ.get("GEDIV_REPLICA_SENHA")
    if not senha:
        raise SystemExit("defina GEDIV_REPLICA_SENHA (senha de teste) no ambiente")
    rep = Replica(Path(a.pasta), a.usuario, senha)
    print(json.dumps({"escutando": f"http://127.0.0.1:{a.porta}", "registros": len(rep.pacote["rows"])}), flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.porta), manipulador(rep)).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
