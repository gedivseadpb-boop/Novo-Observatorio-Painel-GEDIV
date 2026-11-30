"""Contas individuais da gerência: login com usuário e senha, sessões e bloqueio por tentativas.

Fica num banco SEPARADO (`contas.sqlite3`, na pasta de dados), para não mexer no esquema do banco principal.
- Senhas: scrypt (n=2^14, r=8, p=1) com sal aleatório; nunca guardadas nem registradas em texto.
- Sessões: token aleatório entregue ao navegador uma única vez; no banco fica só o SHA-256 dele. Expiram.
- Bloqueio: depois de MAX_FALHAS senhas erradas seguidas o usuário fica bloqueado por BLOQUEIO_MINUTOS.
- Respostas de erro iguais para usuário inexistente, senha errada, bloqueado ou desativado (não revelam qual).
Biblioteca padrão apenas.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

USUARIO = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
EMAIL = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")
PAPEIS = ("gerencia", "admin")
MIN_SENHA = 8
MAX_FALHAS = 5
BLOQUEIO_MINUTOS = 15
DURACAO_SESSAO_HORAS = 8
VALIDADE_RECUPERACAO_MINUTOS = 30
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}
_SAL_FICTICIO = b"\0" * 16

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuario (
    usuario        TEXT PRIMARY KEY,
    email          TEXT,
    nome           TEXT NOT NULL,
    papel          TEXT NOT NULL DEFAULT 'gerencia',
    sal            BLOB NOT NULL,
    senha_hash     BLOB NOT NULL,
    ativo          INTEGER NOT NULL DEFAULT 1,
    falhas         INTEGER NOT NULL DEFAULT 0,
    bloqueado_ate  TEXT,
    criado_em      TEXT NOT NULL,
    ultimo_acesso  TEXT
);
CREATE TABLE IF NOT EXISTS sessao (
    token_hash  TEXT PRIMARY KEY,
    usuario     TEXT NOT NULL REFERENCES usuario(usuario),
    criada_em   TEXT NOT NULL,
    expira_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS sessao_usuario ON sessao (usuario);
CREATE TABLE IF NOT EXISTS recuperacao_senha (
    token_hash  TEXT PRIMARY KEY,
    usuario     TEXT NOT NULL REFERENCES usuario(usuario),
    criado_em   TEXT NOT NULL,
    expira_em   TEXT NOT NULL,
    usado_em    TEXT
);
CREATE INDEX IF NOT EXISTS recuperacao_usuario ON recuperacao_senha (usuario);
"""


class AcessoNegado(Exception):
    """Login recusado. A mensagem é sempre a mesma, para não indicar se o usuário existe."""


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _hash_senha(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode("utf-8"), salt=sal, **_SCRYPT)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Contas:
    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        with self._conexao() as con:
            con.executescript(ESQUEMA)
            cols = {r["name"] for r in con.execute("PRAGMA table_info(usuario)").fetchall()}
            if "papel" not in cols:
                con.execute("ALTER TABLE usuario ADD COLUMN papel TEXT NOT NULL DEFAULT 'gerencia'")
            if "email" not in cols:
                con.execute("ALTER TABLE usuario ADD COLUMN email TEXT")
            con.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS usuario_email_unico "
                "ON usuario (email) WHERE email IS NOT NULL AND email != ''"
            )

    @contextlib.contextmanager
    def _conexao(self):
        con = sqlite3.connect(self.caminho, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    # --- administração (linha de comando) ---------------------------------
    def criar(self, usuario: str, nome: str, senha: str, papel: str = "gerencia", email: str | None = None) -> None:
        usuario = (usuario or "").strip().lower()
        email_norm = (email or "").strip().lower() or None
        if "@" in usuario:
            if not EMAIL.match(usuario) or len(usuario) > 120:
                raise ValueError("e-mail inválido")
            if email_norm is None:
                email_norm = usuario
        elif not USUARIO.match(usuario):
            raise ValueError("informe um e-mail válido ou usuário (3 a 40 caracteres: letras minúsculas, números, ponto, hífen ou sublinhado)")
        if email_norm is not None and (not EMAIL.match(email_norm) or len(email_norm) > 120):
            raise ValueError("e-mail inválido")
        nome = " ".join(nome.split())
        if not 3 <= len(nome) <= 120:
            raise ValueError("informe o nome da pessoa (3 a 120 caracteres)")
        papel = (papel or "gerencia").strip().lower()
        if papel not in PAPEIS:
            raise ValueError("papel inválido; use 'gerencia' ou 'admin'")
        self._validar_senha(senha, usuario, email_norm)
        sal = secrets.token_bytes(16)
        with self._conexao() as con:
            if con.execute("SELECT 1 FROM usuario WHERE usuario = ?", (usuario,)).fetchone():
                raise ValueError("esse usuário já existe")
            if email_norm and con.execute("SELECT 1 FROM usuario WHERE email = ?", (email_norm,)).fetchone():
                raise ValueError("esse e-mail já está cadastrado")
            con.execute(
                "INSERT INTO usuario (usuario, email, nome, papel, sal, senha_hash, criado_em) VALUES (?,?,?,?,?,?,?)",
                (usuario, email_norm, nome, papel, sal, _hash_senha(senha, sal), _agora().isoformat(timespec="seconds")),
            )

    def definir_email(self, usuario: str, email: str) -> None:
        usuario = (usuario or "").strip().lower()
        email_norm = (email or "").strip().lower()
        if not EMAIL.match(email_norm) or len(email_norm) > 120:
            raise ValueError("e-mail inválido")
        with self._conexao() as con:
            if con.execute("SELECT 1 FROM usuario WHERE email = ? AND usuario != ?", (email_norm, usuario)).fetchone():
                raise ValueError("esse e-mail já está cadastrado em outra conta")
            if not con.execute("UPDATE usuario SET email = ? WHERE usuario = ?", (email_norm, usuario)).rowcount:
                raise ValueError("usuário não encontrado")

    def definir_papel(self, usuario: str, papel: str) -> None:
        papel = (papel or "").strip().lower()
        if papel not in PAPEIS:
            raise ValueError("papel inválido; use 'gerencia' ou 'admin'")
        usuario = (usuario or "").strip().lower()
        with self._conexao() as con:
            if not con.execute("UPDATE usuario SET papel = ? WHERE usuario = ?", (papel, usuario)).rowcount:
                raise ValueError("usuário não encontrado")
            con.execute("DELETE FROM sessao WHERE usuario = ?", (usuario,))

    def trocar_senha(self, usuario: str, senha: str) -> None:
        usuario = (usuario or "").strip().lower()
        with self._conexao() as con:
            u = con.execute("SELECT usuario, email FROM usuario WHERE usuario = ? OR email = ?", (usuario, usuario)).fetchone()
            if not u:
                raise ValueError("usuário não encontrado")
            self._validar_senha(senha, u["usuario"], u["email"])
            sal = secrets.token_bytes(16)
            con.execute(
                "UPDATE usuario SET sal = ?, senha_hash = ?, falhas = 0, bloqueado_ate = NULL WHERE usuario = ?",
                (sal, _hash_senha(senha, sal), u["usuario"]),
            )
            con.execute("DELETE FROM sessao WHERE usuario = ?", (u["usuario"],))   # senha nova encerra sessões abertas

    def definir_ativo(self, usuario: str, ativo: bool) -> None:
        usuario = (usuario or "").strip().lower()
        with self._conexao() as con:
            u = con.execute("SELECT usuario FROM usuario WHERE usuario = ? OR email = ?", (usuario, usuario)).fetchone()
            if not u:
                raise ValueError("usuário não encontrado")
            con.execute("UPDATE usuario SET ativo = ? WHERE usuario = ?", (int(ativo), u["usuario"]))
            if not ativo:
                con.execute("DELETE FROM sessao WHERE usuario = ?", (u["usuario"],))

    def listar(self) -> list[dict]:
        with self._conexao() as con:
            return [
                dict(r)
                for r in con.execute(
                    "SELECT usuario, email, nome, papel, ativo, bloqueado_ate, criado_em, ultimo_acesso "
                    "FROM usuario ORDER BY usuario"
                )
            ]

    @staticmethod
    def _validar_senha(senha: str, usuario: str, email: str | None = None) -> None:
        if len(senha) < MIN_SENHA:
            raise ValueError(f"a senha precisa ter pelo menos {MIN_SENHA} caracteres")
        if not any(c.islower() for c in senha):
            raise ValueError("a senha precisa conter pelo menos uma letra minúscula")
        if not any(c.isupper() for c in senha):
            raise ValueError("a senha precisa conter pelo menos uma letra maiúscula")
        if not any(c.isdigit() for c in senha):
            raise ValueError("a senha precisa conter pelo menos um número")
        if not any((not c.isalnum()) and (not c.isspace()) for c in senha):
            raise ValueError("a senha precisa conter pelo menos um caractere especial")
        s_low = senha.lower()
        if usuario and len(usuario) >= 3 and usuario.lower() in s_low:
            raise ValueError("a senha não pode conter o nome de usuário")
        if email and "@" in email:
            parte_local = email.split("@", 1)[0].lower()
            if len(parte_local) >= 3 and parte_local in s_low:
                raise ValueError("a senha não pode conter a parte inicial do e-mail")

    # --- login, sessão e recuperação ---------------------------------------
    def entrar(self, usuario: str, senha: str) -> dict:
        ident = (usuario or "").strip().lower()
        agora = _agora()
        resultado = None
        # A recusa só é levantada DEPOIS que a transação grava o contador de falhas (levantar dentro do bloco
        # desfaria a gravação e o bloqueio nunca aconteceria).
        with self._conexao() as con:
            valido = bool(USUARIO.match(ident) or (EMAIL.match(ident) and len(ident) <= 120))
            u = con.execute("SELECT * FROM usuario WHERE usuario = ? OR email = ?", (ident, ident)).fetchone() if valido else None
            calculado = _hash_senha(senha or "", u["sal"] if u else _SAL_FICTICIO)    # mesmo custo com ou sem usuário
            bloqueado = bool(u and u["bloqueado_ate"] and datetime.fromisoformat(u["bloqueado_ate"]) > agora)
            if u is not None and u["ativo"] and not bloqueado:
                if hmac.compare_digest(calculado, u["senha_hash"]):
                    token = secrets.token_urlsafe(32)
                    expira = agora + timedelta(hours=DURACAO_SESSAO_HORAS)
                    con.execute("DELETE FROM sessao WHERE expira_em <= ?", (agora.isoformat(timespec="seconds"),))
                    con.execute("INSERT INTO sessao VALUES (?,?,?,?)", (_hash_token(token), u["usuario"], agora.isoformat(timespec="seconds"),
                                                                         expira.isoformat(timespec="seconds")))
                    con.execute("UPDATE usuario SET falhas = 0, bloqueado_ate = NULL, ultimo_acesso = ? WHERE usuario = ?",
                                (agora.isoformat(timespec="seconds"), u["usuario"]))
                    resultado = {"token": token, "usuario": u["usuario"], "email": u["email"], "nome": u["nome"],
                                 "papel": u["papel"], "expira_em": expira.isoformat(timespec="seconds")}
                else:
                    falhas = u["falhas"] + 1
                    bloqueio = (agora + timedelta(minutes=BLOQUEIO_MINUTOS)).isoformat(timespec="seconds") if falhas >= MAX_FALHAS else None
                    con.execute("UPDATE usuario SET falhas = ?, bloqueado_ate = ? WHERE usuario = ?",
                                (0 if bloqueio else falhas, bloqueio, u["usuario"]))
        if resultado is None:
            raise AcessoNegado()
        return resultado

    def confirmar(self, usuario: str, senha: str) -> str:
        """Confirma usuário e senha SEM manter sessão (ações sensíveis pedem a senha de novo). Mesmo bloqueio por tentativas
        do login; levanta AcessoNegado se não conferir."""
        sessao = self.entrar(usuario, senha)
        self.sair(sessao["token"])
        return sessao["usuario"]

    def sessao(self, token: str) -> dict | None:
        if not token or len(token) > 200:
            return None
        with self._conexao() as con:
            s = con.execute("SELECT s.usuario, s.expira_em, u.email, u.nome, u.papel, u.ativo FROM sessao s JOIN usuario u ON u.usuario = s.usuario "
                            "WHERE s.token_hash = ?", (_hash_token(token),)).fetchone()
        if s is None or not s["ativo"] or datetime.fromisoformat(s["expira_em"]) <= _agora():
            return None
        return {"usuario": s["usuario"], "email": s["email"], "nome": s["nome"], "papel": s["papel"], "expira_em": s["expira_em"]}

    def sair(self, token: str) -> None:
        with self._conexao() as con:
            con.execute("DELETE FROM sessao WHERE token_hash = ?", (_hash_token(token or ""),))

    def solicitar_recuperacao(self, email: str, validade_minutos: int = VALIDADE_RECUPERACAO_MINUTOS) -> dict | None:
        """Gera token único temporário para redefinição de senha por e-mail. Só guarda o hash SHA-256."""
        ident = (email or "").strip().lower()
        if not EMAIL.match(ident) or len(ident) > 120:
            return None
        agora = _agora()
        agora_iso = agora.isoformat(timespec="seconds")
        with self._conexao() as con:
            u = con.execute(
                "SELECT usuario, email, nome, ativo FROM usuario WHERE (email = ? OR usuario = ?) AND ativo = 1",
                (ident, ident),
            ).fetchone()
            if u is None or not u["email"]:
                return None
            con.execute(
                "UPDATE recuperacao_senha SET usado_em = ? WHERE usuario = ? AND usado_em IS NULL",
                (agora_iso, u["usuario"]),
            )
            token = secrets.token_urlsafe(32)
            expira_iso = (agora + timedelta(minutes=validade_minutos)).isoformat(timespec="seconds")
            con.execute(
                "INSERT INTO recuperacao_senha (token_hash, usuario, criado_em, expira_em, usado_em) VALUES (?,?,?,?,NULL)",
                (_hash_token(token), u["usuario"], agora_iso, expira_iso),
            )
            return {"usuario": u["usuario"], "nome": u["nome"], "email": u["email"], "token": token, "expira_em": expira_iso}

    def redefinir_senha_com_token(self, token: str, nova_senha: str) -> str:
        """Valida o token de recuperação e grava nova senha (encerra sessões abertas)."""
        bruto = (token or "").strip()
        if not bruto or len(bruto) > 200:
            raise AcessoNegado("link ou código de recuperação inválido ou expirado")
        agora = _agora()
        agora_iso = agora.isoformat(timespec="seconds")
        th = _hash_token(bruto)
        with self._conexao() as con:
            rec = con.execute(
                "SELECT r.token_hash, r.usuario, r.expira_em, r.usado_em, u.email, u.ativo "
                "FROM recuperacao_senha r JOIN usuario u ON u.usuario = r.usuario WHERE r.token_hash = ?",
                (th,),
            ).fetchone()
            if rec is None or not rec["ativo"] or rec["usado_em"] is not None or datetime.fromisoformat(rec["expira_em"]) <= agora:
                raise AcessoNegado("link ou código de recuperação inválido ou expirado")
            self._validar_senha(nova_senha, rec["usuario"], rec["email"])
            sal = secrets.token_bytes(16)
            con.execute(
                "UPDATE usuario SET sal = ?, senha_hash = ?, falhas = 0, bloqueado_ate = NULL WHERE usuario = ?",
                (sal, _hash_senha(nova_senha, sal), rec["usuario"]),
            )
            con.execute("UPDATE recuperacao_senha SET usado_em = ? WHERE token_hash = ?", (agora_iso, th))
            con.execute("DELETE FROM sessao WHERE usuario = ?", (rec["usuario"],))
            return rec["usuario"]
