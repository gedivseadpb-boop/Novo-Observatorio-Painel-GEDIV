"""Matrículas cortadas completadas a partir dos PDFs (pedido de 03/12/2026, ajuste único na planilha mãe).

Outra tarefa conferiu nos PDFs do Diário as matrículas que a leitura deixou só com os 3 primeiros dígitos e gravou o
resultado numa cópia da planilha mãe (a "v2", na mesma pasta do Drive). A planilha mãe continua sendo a única base:
este passo copia da v2 para a mãe SÓ o que mudou por causa disso, linha a linha, achando cada linha pelo ID_Decisao.

Regras (todas precisam valer para a linha mudar):
- a linha ainda não tem resposta dela (Concorda e Correcao_se_NAO vazias);
- a matrícula da mãe é o começo (cortado) da matrícula da v2 e a da v2 é mais longa;
- muda a célula Matricula e, só quando a v2 tirou o aviso "completar pelo PDF", Tipo_Duvida e Motivos_da_Duvida.
  Se a v2 mudou qualquer outro motivo, a linha não é tocada.
Nada mais na planilha muda: as outras células, as outras abas, a formatação e os links ficam como estão.
O arquivo só volta ao Drive pela regra de sempre (drive_base.subir: ninguém editou nos últimos 30 minutos).
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

from .base_conferencia import ABA, _caminho_da_aba
from .revisao_planilha import _NS, _indice, ler_xlsx

AVISO = "completar pelo pdf"
_COL = re.compile(r"[A-Z]+")


def _letra(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _digitos(v: str) -> str:
    return re.sub(r"\D", "", v or "")


def _motivos(v: str) -> set[str]:
    return {m.strip() for m in (v or "").split(";") if m.strip()}


def _por_id(caminho: Path) -> tuple[list[str], dict[str, list[str]]]:
    linhas = ler_xlsx(caminho, aba=ABA)
    cab = [h.strip() for h in linhas[0]]
    return cab, {l[0].strip(): l for l in linhas[1:] if l and l[0].strip()}


def _mudancas(destino: Path, fonte: Path) -> dict[str, dict[str, str]]:
    cab, mae = _por_id(destino)
    cab2, v2 = _por_id(fonte)
    if cab != cab2:
        raise ValueError("as duas planilhas não têm as mesmas colunas")
    ix = {c: i for i, c in enumerate(cab) if c}
    g = lambda l, c: (l[ix[c]] if ix[c] < len(l) else "").strip()  # noqa: E731
    saida: dict[str, dict[str, str]] = {}
    for id_, l in mae.items():
        n = v2.get(id_)
        if n is None or g(l, "Concorda (SIM/NAO)") or g(l, "Correcao_se_NAO"):
            continue
        antes, depois = _digitos(g(l, "Matricula")), _digitos(g(n, "Matricula"))
        if not antes or len(depois) <= len(antes) or not depois.startswith(antes):
            continue
        mud = {"Matricula": g(n, "Matricula")}
        m1, m2 = _motivos(g(l, "Motivos_da_Duvida")), _motivos(g(n, "Motivos_da_Duvida"))
        if m1 != m2:
            if m2 != {m for m in m1 if AVISO not in m.lower()}:
                continue                                  # a v2 mudou outro motivo: não é só a matrícula
            mud["Motivos_da_Duvida"] = g(n, "Motivos_da_Duvida")
            if g(n, "Tipo_Duvida") != g(l, "Tipo_Duvida"):
                mud["Tipo_Duvida"] = g(n, "Tipo_Duvida")
        elif g(n, "Tipo_Duvida") != g(l, "Tipo_Duvida"):
            continue
        saida[id_] = {ix[c]: v for c, v in mud.items()}
    return saida


def _celula(ref: str, estilo: str | None, valor: str) -> str:
    s = f' s="{estilo}"' if estilo else ""
    if not valor:
        return f'<c r="{ref}"{s}/>'
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{escape(valor)}</t></is></c>'


def aplicar(destino: Path, fonte: Path) -> dict:
    destino, fonte = Path(destino), Path(fonte)
    mudancas = _mudancas(destino, fonte)
    if not mudancas:
        return {"situacao": "NADA_A_MUDAR", "linhas_mudadas": 0}
    with zipfile.ZipFile(destino) as z:
        _, xml_aba = _caminho_da_aba(z, ABA)
        conteudo = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}
        compartilhadas = []
        if "xl/sharedStrings.xml" in conteudo:
            for si in ET.fromstring(conteudo["xl/sharedStrings.xml"]).findall("m:si", _NS):
                compartilhadas.append("".join(t.text or "" for t in si.iter(f"{{{_NS['m']}}}t")))
    xml = conteudo[xml_aba].decode("utf-8")
    feitas = set()

    def id_da_linha(linha_xml: str) -> str:
        m = re.search(r'<c r="A\d+"([^>]*?)(?:/>|>(.*?)</c>)', linha_xml, flags=re.S)
        if not m or not m.group(2):
            return ""
        if 't="s"' in m.group(1):
            v = re.search(r"<v>(\d+)</v>", m.group(2))
            return compartilhadas[int(v.group(1))].strip() if v else ""
        t = re.findall(r"<t[^>]*>(.*?)</t>", m.group(2), flags=re.S) or re.findall(r"<v>(.*?)</v>", m.group(2))
        return "".join(t).strip()

    def trocar(m: re.Match) -> str:
        linha_xml = m.group(0)
        id_ = id_da_linha(linha_xml)
        if id_ not in mudancas:
            return linha_xml
        r = re.search(r'<row\b[^>]*?\br="(\d+)"', linha_xml).group(1)
        for col, valor in sorted(mudancas[id_].items()):
            ref = f"{_letra(col)}{r}"
            atual = re.search(r'<c r="' + ref + r'"([^>]*?)(?:/>|>.*?</c>)', linha_xml, flags=re.S)
            if atual:
                estilo = re.search(r'\bs="(\d+)"', atual.group(1))
                linha_xml = linha_xml[:atual.start()] + _celula(ref, estilo and estilo.group(1), valor) + \
                    linha_xml[atual.end():]
            elif valor:                                   # célula ausente: entra na posição da coluna
                depois = next((c for c in re.finditer(r'<c r="([A-Z]+)\d+"', linha_xml)
                               if _indice(c.group(1)) > col), None)
                nova = _celula(ref, None, valor)
                pos = depois.start() if depois else linha_xml.rindex("</row>")
                linha_xml = linha_xml[:pos] + nova + linha_xml[pos:]
        feitas.add(id_)
        return linha_xml

    xml = re.sub(r"<row\b[^>]*?>.*?</row>", trocar, xml, flags=re.S)
    conteudo[xml_aba] = xml.encode("utf-8")
    temporario = destino.with_name(destino.name + ".gravando")
    with zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in conteudo.items():
            z.writestr(infos[n], d, compress_type=zipfile.ZIP_DEFLATED)
    os.replace(temporario, destino)
    return {"situacao": "MUDADAS", "linhas_mudadas": len(feitas),
            "tambem_tipo_ou_motivo": sum(len(v) > 1 for k, v in mudancas.items() if k in feitas)}


# ---------------------------------------------------------------- na rotina (uma vez só)
# v2 = "GEDIV-2-eixos-01-01-a-03-12-2026-v2.xlsx" na pasta 01.PROJETO DOE GEDIV (só lida, nunca regravada)
ID_V2 = os.environ.get("GEDIV_PLANILHA_V2_ID", "")
PASTA = "ajustes"          # fora de revisao/, para a v2 nunca ser lida como gabarito
FEITO = "matriculas-v2.feito"


def na_rotina(dados) -> dict:
    """Baixa a v2 e completa as matrículas na cópia local da planilha mãe (que a rotina sobe depois, pela regra dos
    30 minutos). Repetir é seguro: linha já completada ou já respondida não muda. Quando não sobra nada a mudar, o
    passo se desliga sozinho."""
    from . import drive_base
    pasta = Path(dados) / PASTA
    if (pasta / FEITO).is_file():
        return {"situacao": "JA_FEITO"}
    mae = drive_base.copia_local(dados)
    if not mae.is_file():
        return {"situacao": "SEM_PLANILHA_MAE"}
    fonte = pasta / "v2-matriculas.xlsx"
    baixou = drive_base.baixar_arquivo(os.environ.get("GEDIV_V2_MATRICULAS_ID") or ID_V2, fonte)
    if baixou["situacao"] != "BAIXADA":
        return baixou
    try:
        r = aplicar(mae, fonte)
    finally:
        fonte.unlink(missing_ok=True)                     # a v2 tem matrículas inteiras: não fica guardada
    if r["situacao"] == "NADA_A_MUDAR":
        (pasta / FEITO).write_text("as matrículas da v2 já estão na planilha mãe\n", encoding="utf-8")
    return r
