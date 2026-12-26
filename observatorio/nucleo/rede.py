"""Requisições HTTP restritas às fontes oficiais.

Regras aplicadas a toda requisição:
- somente esquemas e servidores previamente autorizados (inclusive após redirecionamento);
- redirecionamentos seguidos manualmente e limitados;
- limite de tamanho da resposta;
- novas tentativas apenas para falhas transitórias (tempo esgotado, conexão, transferência
  truncada e 5xx), com espera progressiva limitada e respeito ao Retry-After;
- HTTP 429 e 403 não são repetidos: são recusas da fonte;
- uma resposta com menos bytes que o Content-Length anunciado é TRUNCADO, mesmo com HTTP 200;
- HTTP 206 (conteúdo parcial) nunca é tratado como arquivo inteiro: o coletor não pede intervalos, e uma resposta 206
  só é aceita se o Content-Range cobrir o arquivo todo (bytes 0-N/N+1) e os bytes recebidos fecharem com ele.
  Outros 2xx que não 200 são recusados;
- cada falha recebe uma categoria, para que o diagnóstico não dependa de texto livre;
- (F-02) quando a política traz um `autorizar`, ele é consultado ANTES de cada salto, inclusive em cada destino de
  redirecionamento: é assim que as regras do robots.txt valem por URL e por autoridade em toda requisição
  (listagens, PDFs, sondas), e não só na primeira listagem.

A validação TLS é sempre a padrão do Python; não há opção para desativá-la.
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field, replace
from typing import Callable

AGENTE = "ObservatorioGEDIV/0.2 (+https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV)"
_SEGUROS = "/%@:+,;=~!$&'()*-._"
_PAT_GEOBLOQUEIO = re.compile(r"somente\s+a\s+partir\s+do\s+Brasil|only\s+from\s+Brazil", re.I)


class ErroRede(Exception):
    def __init__(self, categoria: str, mensagem: str = "", retry_after: float | None = None):
        super().__init__(f"{categoria}: {mensagem}" if mensagem else categoria)
        self.categoria = categoria
        self.retry_after = retry_after

    @property
    def transitorio(self) -> bool:
        # HTTP 429 NÃO é repetido: é um pedido da fonte para parar. Quem decide o que fazer é o lote, que se encerra.
        return self.categoria in {"TEMPO_ESGOTADO", "CONEXAO", "TRUNCADO", "RESPOSTA_PARCIAL"} or self.categoria.startswith("HTTP_5")

    @property
    def recusa(self) -> bool:
        """A fonte recusou o acesso (403/429): não insistir nem tentar endereços alternativos."""
        return self.categoria in {"HTTP_403", "HTTP_429"}


@dataclass(frozen=True)
class Politica:
    servidores: frozenset[str]
    esquemas: frozenset[str] = frozenset({"https"})
    tempo_limite: float = 30.0
    max_bytes: int = 80 * 1024 * 1024
    tentativas: int = 3
    espera: float = 3.0          # base da espera progressiva: espera, 2×espera, 4×espera...
    espera_maxima: float = 60.0  # teto da espera entre tentativas, inclusive quando o Retry-After pede mais
    pausa: float = 1.0  # cortesia entre requisições à mesma fonte
    max_redirecionamentos: int = 5
    agente: str = AGENTE
    # F-02: chamado com a URL de CADA salto antes da requisição; levanta ErroRede para impedir o acesso.
    autorizar: Callable[[str], None] | None = field(default=None, compare=False, hash=False, repr=False)


@dataclass
class Resposta:
    url_final: str
    status: int
    tipo_conteudo: str
    corpo: bytes
    redirecionamentos: list[str] = field(default_factory=list)
    content_length: int | None = None
    segundos: float | None = None
    tentativas: int = 1


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_ABRIDOR = urllib.request.build_opener(_SemRedirecionar)


def normalizar(url: str) -> str:
    """Codifica espaços e acentos do caminho sem alterar o que já está codificado."""
    p = urllib.parse.urlsplit(url.strip())
    caminho = urllib.parse.quote(p.path, safe=_SEGUROS)
    consulta = urllib.parse.quote(p.query, safe=_SEGUROS + "?")
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), caminho, consulta, ""))


def validar(url: str, politica: Politica) -> None:
    p = urllib.parse.urlsplit(url)
    if p.scheme not in politica.esquemas:
        raise ErroRede("URL_NAO_PERMITIDA", f"esquema {p.scheme!r}")
    if "@" in p.netloc or p.netloc.lower() not in politica.servidores:
        raise ErroRede("URL_NAO_PERMITIDA", f"servidor {p.netloc!r}")


def _retry_after(valor: str | None) -> float | None:
    if not valor:
        return None
    try:
        return max(0.0, float(valor.strip()))
    except ValueError:
        return None  # data HTTP: não interpretada; a espera progressiva padrão é usada


def _tamanho_anunciado(valor: str | None) -> int | None:
    try:
        return int(valor) if valor is not None and int(valor) >= 0 else None
    except ValueError:
        return None


_FAIXA = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+)", re.I)


def _faixa_completa(content_range: str | None, recebidos: int) -> bool:
    """Content-Range de uma resposta 206 que cobre o arquivo INTEIRO e coincide com os bytes recebidos."""
    achado = _FAIXA.fullmatch((content_range or "").strip())
    if not achado:
        return False
    primeiro, ultimo, total = (int(x) for x in achado.groups())
    return primeiro == 0 and ultimo + 1 == total == recebidos


# --- Porta no Brasil (modo nuvem) ---------------------------------------------------------------------------------
# Quando GEDIV_PORTA_URL está definida (só no GitHub Actions do Observatório), cada acesso à fonte passa pela função
# "porta" do Supabase em São Paulo (supabase/functions/porta). Ela devolve o código e os cabeçalhos do próprio site,
# então todas as regras acima continuam valendo aqui do mesmo jeito: robots.txt em cada salto, redirecionamentos
# seguidos por este módulo, conferência de tamanho e 403/429 tratados como recusa. A porta só aceita o token de
# identidade que o GitHub emite para as execuções deste repositório.
_IDENTIDADE: dict[str, float | str] = {}
PUBLICO_PORTA = "observatorio-gediv-porta"


def _identidade_github() -> str:
    agora = time.time()
    if _IDENTIDADE.get("valor") and agora < float(_IDENTIDADE.get("ate", 0)):
        return str(_IDENTIDADE["valor"])
    pedido_url = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL")
    pedido_token = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not pedido_url or not pedido_token:
        raise ErroRede("PORTA_SEM_IDENTIDADE", "execução sem token de identidade do GitHub")
    req = urllib.request.Request(pedido_url + "&audience=" + PUBLICO_PORTA,
                                 headers={"Authorization": "bearer " + pedido_token})
    with urllib.request.urlopen(req, timeout=30) as r:
        valor = json.loads(r.read())["value"]
    _IDENTIDADE.update(valor=valor, ate=agora + 240)   # renovado a cada 4 minutos
    return valor


class _RespostaPorta:
    """Embrulha a resposta da porta para parecer a do site (o tamanho anunciado vem do site, não da porta)."""

    def __init__(self, r):
        self._r = r
        self.status = int(r.headers.get("x-porta-status-origem") or r.status)
        self.headers = r.headers
        anunciado = r.headers.get("x-porta-content-length")
        del self.headers["Content-Length"]
        if anunciado is not None:
            self.headers["Content-Length"] = anunciado

    def read(self, n: int = -1) -> bytes:
        return self._r.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._r.close()
        return False


def _abrir(atual: str, politica: Politica, tempo_limite: float):
    porta = os.environ.get("GEDIV_PORTA_URL")
    if not porta:
        pedido = urllib.request.Request(atual, headers={"User-Agent": politica.agente, "Accept": "*/*"})
        return _ABRIDOR.open(pedido, timeout=tempo_limite)
    pedido = urllib.request.Request(
        porta, method="POST", data=json.dumps({"url": atual, "transparente": True}).encode(),
        headers={"Authorization": "Bearer " + _identidade_github(), "Content-Type": "application/json",
                 "x-region": os.environ.get("GEDIV_PORTA_REGIAO", "sa-east-1"), "User-Agent": politica.agente})
    try:
        return _RespostaPorta(_ABRIDOR.open(pedido, timeout=tempo_limite + 30))
    except urllib.error.HTTPError as e:
        if e.headers.get("x-porta-status-origem"):
            raise   # código do próprio site (redirecionamento, 403, 404, 5xx...): tratado como sempre
        e.close()
        if e.code == 504:
            raise ErroRede("TEMPO_ESGOTADO", f"{atual} (porta)") from None
        raise ErroRede("PORTA_RECUSOU", f"HTTP {e.code} da porta") from None


def _uma_requisicao(url: str, politica: Politica) -> Resposta:
    redirecionamentos: list[str] = []
    atual = normalizar(url)
    for _ in range(politica.max_redirecionamentos + 1):
        validar(atual, politica)
        if politica.autorizar is not None:
            politica.autorizar(atual)
        inicio = time.monotonic()
        try:
            with _abrir(atual, politica, politica.tempo_limite) as r:
                anunciado = _tamanho_anunciado(r.headers.get("Content-Length"))
                if anunciado is not None and anunciado > politica.max_bytes:
                    raise ErroRede("TAMANHO_EXCEDIDO", f"{anunciado} bytes anunciados")
                blocos, total = [], 0
                while bloco := r.read(65536):
                    total += len(bloco)
                    if total > politica.max_bytes:
                        raise ErroRede("TAMANHO_EXCEDIDO", f"mais de {politica.max_bytes} bytes")
                    blocos.append(bloco)
                if anunciado is not None and total != anunciado:
                    raise ErroRede("TRUNCADO", f"{atual} ({total} de {anunciado} bytes)")
                if r.status == 206 and not _faixa_completa(r.headers.get("Content-Range"), total):
                    raise ErroRede("RESPOSTA_PARCIAL", f"{atual} (HTTP 206, {r.headers.get('Content-Range') or 'sem Content-Range'})")
                if r.status not in (200, 206):
                    raise ErroRede(f"HTTP_{r.status}", f"{atual} (resposta sem o conteúdo esperado)")
                return Resposta(atual, r.status, r.headers.get("Content-Type", ""), b"".join(blocos), redirecionamentos,
                                anunciado, round(time.monotonic() - inicio, 3))
        except http.client.IncompleteRead as e:
            raise ErroRede("TRUNCADO", f"{atual} ({len(e.partial)} bytes antes da interrupção)") from None
        except urllib.error.HTTPError as e:
            destino = e.headers.get("Location") if e.code in (301, 302, 303, 307, 308) else None
            espera = _retry_after(e.headers.get("Retry-After")) if e.code in (429, 503) else None
            motivo = ""
            if e.code == 403:
                try:
                    trecho = e.read(8192).decode("utf-8", "replace")
                except Exception:
                    trecho = ""
                if _PAT_GEOBLOQUEIO.search(trecho):
                    # Política explícita da fonte (ex.: A União, 25/11/2026: "Acesso permitido somente a partir do
                    # Brasil ou da rede interna"). Continua sendo RECUSA: nada é contornado; a coleta precisa partir
                    # de um executor no Brasil ou na rede institucional (docs/BLOQUEIOS.md, B-01).
                    motivo = " [GEOBLOQUEIO: acesso permitido somente a partir do Brasil ou da rede interna]"
            e.close()
            if not destino:
                raise ErroRede(f"HTTP_{e.code}", atual + motivo, retry_after=espera) from None
            atual = normalizar(urllib.parse.urljoin(atual, destino))
            redirecionamentos.append(atual)
        except (socket.timeout, TimeoutError):
            raise ErroRede("TEMPO_ESGOTADO", atual) from None
        except urllib.error.URLError as e:
            if isinstance(e.reason, (socket.timeout, TimeoutError)):
                raise ErroRede("TEMPO_ESGOTADO", atual) from None
            if "tunnel connection failed" in str(e.reason).lower():
                # Quem recusou foi o proxy do executor, não a fonte: não é evidência sobre o portal oficial.
                raise ErroRede("PROXY_RECUSOU", f"{atual} ({e.reason})") from None
            raise ErroRede("CONEXAO", f"{atual} ({e.reason})") from None
        except (ConnectionError, OSError) as e:
            if "tunnel connection failed" in str(e).lower():
                raise ErroRede("PROXY_RECUSOU", f"{atual} ({e})") from None
            raise ErroRede("CONEXAO", f"{atual} ({e})") from None
    raise ErroRede("REDIRECIONAMENTOS", f"mais de {politica.max_redirecionamentos}")


def espera_entre_tentativas(politica: Politica, tentativa: int, erro: ErroRede) -> float:
    """Espera progressiva (espera × 2^(n-1)); o Retry-After da fonte prevalece se for maior. Sempre com teto."""
    progressiva = politica.espera * (2 ** (tentativa - 1))
    pedida = erro.retry_after or 0.0
    return min(max(progressiva, pedida), politica.espera_maxima)


def obter(url: str, politica: Politica, dormir=time.sleep) -> Resposta:
    ultimo: ErroRede | None = None
    for tentativa in range(1, politica.tentativas + 1):
        try:
            resposta = _uma_requisicao(url, politica)
            resposta.tentativas = tentativa
            return resposta
        except ErroRede as e:
            ultimo = e
            if not e.transitorio or tentativa == politica.tentativas:
                break
            dormir(espera_entre_tentativas(politica, tentativa, e))
    assert ultimo is not None
    raise ultimo


def texto(resposta: Resposta) -> str:
    for codificacao in ("utf-8", "latin-1"):
        try:
            return resposta.corpo.decode(codificacao)
        except UnicodeDecodeError:
            continue
    return resposta.corpo.decode("utf-8", "replace")


def consultar_robots_detalhado(url_base: str, politica: Politica) -> tuple[str, urllib.robotparser.RobotFileParser | None, str]:
    """Lê o robots.txt do servidor. Devolve (situação, regras).

    Situações: LIDO, AUSENTE (404/410: sem restrições declaradas), RECUSADO (403/429 ou outro 4xx:
    a fonte negou a consulta, o que não autoriza presumir ausência de restrições), NAO_E_ROBOTS
    (o servidor devolveu uma página HTML no lugar do arquivo) ou INACESSIVEL.
    """
    p = urllib.parse.urlsplit(url_base)
    endereco = f"{p.scheme}://{p.netloc}/robots.txt"
    try:
        resposta = obter(endereco, replace(politica, autorizar=None))   # o próprio robots.txt é sempre consultável
    except ErroRede as e:
        if e.categoria in ("HTTP_404", "HTTP_410"):
            return "AUSENTE", None, e.categoria
        if e.categoria.startswith("HTTP_4"):
            return "RECUSADO", None, e.categoria
        return "INACESSIVEL", None, str(e)[:300]          # causa de rede preservada para diagnóstico
    conteudo = texto(resposta)
    if conteudo.lstrip().startswith("<"):
        return "NAO_E_ROBOTS", None, "HTML no lugar do robots.txt"
    regras = urllib.robotparser.RobotFileParser()
    regras.parse(conteudo.splitlines())
    return "LIDO", regras, ""


def consultar_robots(url_base: str, politica: Politica) -> tuple[str, urllib.robotparser.RobotFileParser | None]:
    situacao, regras, _ = consultar_robots_detalhado(url_base, politica)
    return situacao, regras


class AutorizadorRobots:
    """F-02: aplica o robots.txt a TODA URL requisitada, por autoridade (servidor), conforme a RFC 9309.

    - LIDO: só segue se `can_fetch` permitir a URL exata (categoria ROBOTS_RESTRINGE em caso contrário);
    - AUSENTE (404/410) ou NAO_E_ROBOTS: sem restrições declaradas;
    - RECUSADO (outro 4xx): a fonte negou a consulta; nada é acessado (ROBOTS_RECUSADO);
    - INACESSIVEL (5xx, rede): a RFC 9309 manda presumir proibição total; nada é acessado (ROBOTS_INACESSIVEL),
      sem suspender a fonte (é transitório).
    As regras de cada servidor são lidas uma vez por execução. `ao_recusar(categoria, detalhe)` permite à guarda da
    fonte registrar a suspensão auditada.
    """

    def __init__(self, politica: Politica, ao_recusar: Callable[[str, str], None] | None = None):
        self.politica = replace(politica, autorizar=None)
        self.ao_recusar = ao_recusar
        self.situacoes: dict[str, tuple[str, urllib.robotparser.RobotFileParser | None]] = {}
        self.detalhes: dict[str, str] = {}
        self.negadas: list[str] = []

    def situacao(self, url: str) -> tuple[str, urllib.robotparser.RobotFileParser | None]:
        p = urllib.parse.urlsplit(url)
        autoridade = f"{p.scheme}://{p.netloc}"
        if autoridade not in self.situacoes:
            situacao, regras, detalhe = consultar_robots_detalhado(url, self.politica)
            self.situacoes[autoridade], self.detalhes[autoridade] = (situacao, regras), detalhe
        return self.situacoes[autoridade]

    def __call__(self, url: str) -> None:
        situacao, regras = self.situacao(url)
        if situacao == "RECUSADO":
            self.negadas.append(url)
            if self.ao_recusar:
                self.ao_recusar("ROBOTS_RECUSADO", f"consulta ao robots.txt recusada pela fonte ({url})")
            raise ErroRede("ROBOTS_RECUSADO", url)
        if situacao == "INACESSIVEL":
            self.negadas.append(url)
            p = urllib.parse.urlsplit(url)
            causa = self.detalhes.get(f"{p.scheme}://{p.netloc}") or "causa não registrada"
            raise ErroRede("ROBOTS_INACESSIVEL",
                           f"{url} (RFC 9309: robots.txt inacessível = acesso não permitido; causa: {causa})")
        if situacao == "LIDO" and regras is not None and not regras.can_fetch(self.politica.agente, url):
            self.negadas.append(url)
            raise ErroRede("ROBOTS_RESTRINGE", url)

    def politica_com_guarda(self, politica: Politica) -> Politica:
        return replace(politica, autorizar=self)
