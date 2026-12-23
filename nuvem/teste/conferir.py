"""Conferências do teste da nuvem (ver .github/workflows/nuvem-teste.yml).

Só usa a biblioteca padrão do Python. O registro da execução é público, por isso este
script imprime apenas OK/FALHOU, códigos HTTP e números: nunca nomes de pastas, chaves,
identificadores de conta nem conteúdo dos diários. O PDF baixado é medido e descartado.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser

SITE = "https://auniao.pb.gov.br"
LISTAGEM = SITE + "/doe/edicoes-recentes"
PUBLICO = "observatorio-gediv-porta"
AGENTE = "ObservatorioGEDIV/0.2 (+https://github.com/gedivseadpb-boop/Novo-Observatorio-Painel-GEDIV)"
PROJETO_PAINEL = "observatorio-gediv-pb"

resultados: list[dict] = []


def anotar(etapa: str, ok: bool, detalhe: str) -> None:
    resultados.append({"etapa": etapa, "ok": ok, "detalhe": detalhe})
    print(f"RESULTADO | {etapa} | {'OK' if ok else 'FALHOU'} | {detalhe}", flush=True)


def pedir(url: str, *, metodo: str = "GET", cabecalhos: dict | None = None, corpo: bytes | None = None,
          tempo: float = 60) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, data=corpo, method=metodo, headers=cabecalhos or {})
    try:
        with urllib.request.urlopen(req, timeout=tempo) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read() if e.fp else b""


# 1) Google --------------------------------------------------------------------------
def conferir_google() -> None:
    if os.environ.get("GOOGLE_AUTH") != "success" or not os.environ.get("GOOGLE_TOKEN"):
        anotar("Google: entrar sem arquivo de chave", False, "a federação de identidade recusou o GitHub")
        return
    anotar("Google: entrar sem arquivo de chave", True, "o robô recebeu acesso temporário")
    q = "mimeType='application/vnd.google-apps.folder' and trashed=false"
    url = ("https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode({
        "q": q, "pageSize": "100", "fields": "files(capabilities(canAddChildren))",
        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}))
    status, _, corpo = pedir(url, cabecalhos={"Authorization": "Bearer " + os.environ["GOOGLE_TOKEN"]})
    if status != 200:
        anotar("Google: enxergar a pasta do Drive", False, f"Drive respondeu HTTP {status}")
        return
    pastas = json.loads(corpo).get("files", [])
    gravaveis = sum(1 for p in pastas if p.get("capabilities", {}).get("canAddChildren"))
    anotar("Google: enxergar a pasta do Drive", bool(gravaveis),
           f"{len(pastas)} pasta(s) visível(is), {gravaveis} com permissão de gravar")


# 2) Cloudflare ----------------------------------------------------------------------
def conferir_cloudflare() -> None:
    token = os.environ.get("CLOUDFLARE_API_TOKEN", "")
    if not token:
        anotar("Cloudflare: chave guardada no GitHub", False, "chave ausente no GitHub")
        return
    cab = {"Authorization": "Bearer " + token}
    base = "https://api.cloudflare.com/client/v4"
    # A conta é descoberta pela própria chave, para o identificador nunca aparecer no registro público.
    status, _, corpo = pedir(f"{base}/accounts?per_page=50", cabecalhos=cab)
    contas = [c["id"] for c in json.loads(corpo or b"{}").get("result") or []] if status == 200 else []
    conta = contas[0] if contas else ""
    status, _, corpo = pedir(f"{base}/user/tokens/verify", cabecalhos=cab)
    valido = status == 200 and json.loads(corpo or b"{}").get("result", {}).get("status") == "active"
    if not valido:
        status, _, corpo = pedir(f"{base}/accounts/{conta}/tokens/verify", cabecalhos=cab)
        valido = status == 200 and json.loads(corpo or b"{}").get("result", {}).get("status") == "active"
    anotar("Cloudflare: chave guardada no GitHub", valido, "chave ativa" if valido else f"HTTP {status}")
    status = 0
    for candidata in contas:
        status, _, _ = pedir(f"{base}/accounts/{candidata}/pages/projects/{PROJETO_PAINEL}", cabecalhos=cab)
        if status == 200:
            conta = candidata
            break
    anotar("Cloudflare: alcançar o projeto do painel", status == 200, f"HTTP {status} (só leitura)")
    status, _, _ = pedir(f"{base}/accounts/{conta}/storage/kv/namespaces?per_page=5", cabecalhos=cab)
    anotar("Cloudflare: alcançar o armazenamento do painel", status == 200, f"HTTP {status} (só leitura)")


# 3 e 4) Supabase e porta --------------------------------------------------------------
def token_github() -> str:
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=" + PUBLICO
    _, _, corpo = pedir(url, cabecalhos={"Authorization": "bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    return json.loads(corpo)["value"]


def conferir_porta() -> None:
    publicada = os.environ.get("DEPLOY") == "success"
    anotar("Supabase: publicar a porta em São Paulo", publicada,
           "função publicada" if publicada else "a publicação falhou (ver passo anterior)")
    if not publicada:
        return
    endereco = f"https://{os.environ['SUPABASE_PROJECT_REF']}.supabase.co/functions/v1/porta"
    identidade = token_github()

    def porta(url: str, *, com_identidade: bool = True, tempo: float = 140):
        cab = {"content-type": "application/json", "x-region": "sa-east-1"}
        if com_identidade:
            cab["Authorization"] = "Bearer " + identidade
        return pedir(endereco, metodo="POST", cabecalhos=cab, corpo=json.dumps({"url": url}).encode(), tempo=tempo)

    # A função pode levar alguns segundos para ficar disponível depois de publicada.
    for tentativa in range(6):
        status, cab, _ = porta(SITE + "/robots.txt", com_identidade=False, tempo=30)
        if status not in (404, 503):
            break
        time.sleep(10)
    anotar("Porta: recusa quem não é o GitHub do Observatório", status == 401, f"HTTP {status}")

    status, _, _ = porta("https://example.com/")
    anotar("Porta: recusa outros sites", status == 400, f"HTTP {status}")

    status, cab, corpo = porta(SITE + "/robots.txt")
    regiao = cab.get("x-sb-edge-region") or cab.get("X-Sb-Edge-Region") or cab.get("x-porta-regiao") or "?"
    origem = cab.get("x-porta-status-origem") or cab.get("X-Porta-Status-Origem") or "?"
    anotar("Porta: roda em São Paulo", "sa-east-1" in regiao, f"região {regiao}")
    robots = urllib.robotparser.RobotFileParser()
    if status == 200:
        robots.parse(corpo.decode("utf-8", "replace").splitlines())
    else:
        robots.parse([])
    anotar("Diário Oficial: regras do robots.txt lidas", status == 200, f"HTTP {status}, site respondeu {origem}")
    if status != 200 and origem == "403":
        anotar("Diário Oficial: aceitou a porta de São Paulo", False,
               "o site recusou (403); usar a reserva do celular Android")
        return

    if not robots.can_fetch(AGENTE, LISTAGEM):
        anotar("Diário Oficial: listagem de edições", False, "robots.txt não permite; nada foi baixado")
        return
    inicio = time.time()
    status, cab, corpo = porta(LISTAGEM)
    origem = cab.get("x-porta-status-origem") or cab.get("X-Porta-Status-Origem") or "?"
    html = corpo.decode("utf-8", "replace")
    pdfs = list(dict.fromkeys(re.findall(r'href="(https://auniao\.pb\.gov\.br/servicos/doe/[^"]+?\.pdf)(?:/view)?"', html)))
    anotar("Diário Oficial: aceitou a porta de São Paulo", status == 200,
           f"listagem HTTP {status} (site {origem}) em {time.time() - inicio:.1f}s, {len(pdfs)} edição(ões) listada(s)")
    if not pdfs:
        return

    alvo = pdfs[0]
    data = re.search(r"(\d{2}-\d{2}-\d{4})", alvo)
    if not robots.can_fetch(AGENTE, alvo):
        anotar("Diário Oficial: baixar uma edição", False, "robots.txt não permite; nada foi baixado")
        return
    inicio = time.time()
    status, cab, corpo = porta(alvo)
    tamanho, assinatura = len(corpo), corpo[:5]
    del corpo  # descartado: nada do diário é guardado
    ok = status == 200 and assinatura == b"%PDF-"
    anotar("Diário Oficial: baixar uma edição", ok,
           f"edição de {data.group(1) if data else '?'}: {tamanho / 1_048_576:.1f} MB em {time.time() - inicio:.1f}s, "
           f"{'é PDF' if assinatura == b'%PDF-' else 'não é PDF'} (descartado em seguida)")


def comparar_direto() -> None:
    try:
        status, _, _ = pedir(SITE + "/robots.txt", cabecalhos={"User-Agent": AGENTE}, tempo=15)
        detalhe = f"HTTP {status}"
    except Exception as erro:  # noqa: BLE001 - só para registrar o motivo
        status, detalhe = 0, type(erro).__name__
    anotar("Comparação: GitHub direto (fora do Brasil) é barrado", status != 200, detalhe)


def principal() -> int:
    for etapa in (conferir_google, conferir_cloudflare, conferir_porta, comparar_direto):
        try:
            etapa()
        except Exception as erro:  # noqa: BLE001 - uma falha não pode esconder as outras
            anotar(etapa.__name__, False, f"erro inesperado: {type(erro).__name__}")
    print("RESUMO_JSON " + json.dumps(resultados, ensure_ascii=True), flush=True)
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write("## Teste da nuvem\n\n| Etapa | Resultado | Detalhe |\n|---|---|---|\n")
            for r in resultados:
                f.write(f"| {r['etapa']} | {'OK' if r['ok'] else 'FALHOU'} | {r['detalhe']} |\n")
    return 0 if all(r["ok"] for r in resultados) else 1


if __name__ == "__main__":
    sys.exit(principal())
