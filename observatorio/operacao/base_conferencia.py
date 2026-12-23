"""BASE OFICIAL DE CONFERÊNCIA: a planilha duvidas-para-conferir.xlsx na pasta do projeto no Google Drive (03/12/2026,
pedido da responsável: "essa planilha como base a ser preenchida").

Regras (valem para a coleta das 09h04 e das 14h04 e para qualquer outra gravação):
  1. Arquivo: <pasta 01.PROJETO DOE GEDIV no Drive>/duvidas-para-conferir.xlsx, em formato Excel (.xlsx). Aba de
     trabalho: "duvidas-para-conferir" (a 1ª). As outras abas (ex.: "corrigida") ficam como estão.
  2. Uma linha por decisão dos 2 eixos (Progressão Funcional e Tempo de Serviço). Decisão republicada conta uma vez
     (D-19): fica a versão vigente consolidada, nunca duas linhas da mesma decisão.
  3. O robô SÓ ACRESCENTA linhas novas no fim da aba. Não muda, não apaga e não reordena nenhuma linha que já está lá.
     Linha nova = ID_Decisao que ainda não está na planilha e que também não está com o mesmo nº de resenha e processo.
  4. Colunas dela, que o robô nunca escreve: "Concorda (SIM/NAO)", "Correcao_se_NAO", "OBSERVAÇÃO" e qualquer coluna
     que não seja das listadas em COLUNAS_DO_ROBO. O robô LÊ a OBSERVAÇÃO (ex.: "Publicado no D.O.E ... 07/04/2026
     Republicado por Incorreção" vira a data da 1ª publicação no painel), mas não escreve nada nela.
  5. As dúvidas do robô vão em Tipo_Duvida e Motivos_da_Duvida, só nas linhas novas.
  6. O que vale para o painel: "SIM" na coluna Concorda entra; "NAO" fica fora (basta um NAO em qualquer planilha);
     em branco continua dependendo do consenso das leituras. Publicação só com erro 0 no gabarito completo.
  7. Se a planilha estiver aberta e o Windows não deixar gravar, nada é perdido: as linhas novas entram na próxima coleta.
  8. A gravação mexe só no XML da aba: formatação, cores, larguras e fórmulas dela são preservadas.

PRIVADA: tem nomes e matrículas. Fica no Drive dela e no computador, nunca no Git nem no site.
"""
from __future__ import annotations

import json
import os
import re
import string
import zipfile
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

from ..gerencias.gediv import catalogo as C
from ..painel.exportacao import seguro, xlsx, _coluna
from . import csv_diario as X
from .revisao_planilha import ler_xlsx

NOME = "duvidas-para-conferir.xlsx"
ABA = "duvidas-para-conferir"
PASTA_PROJETO = "01.PROJETO DOE GEDIV"
COLUNAS_BASE = ["ID_Decisao", "Resenha", "Data_Publicacao", "Pagina_PDF", "Link_PDF_Oficial", "Tipo_Duvida",
                "Motivos_da_Duvida", "Eixo", "Modalidade", "Grupo", "Servico_Tempo", "Resultado", "Processo", "Servidor",
                "Matricula", "Cargo", "Nivel_ou_Classe_Lido", "O_que_o_sistema_entendeu", "Concorda (SIM/NAO)",
                "Correcao_se_NAO", "", "OBSERVAÇÃO"]
COLUNAS_DELA = ("Concorda (SIM/NAO)", "Correcao_se_NAO", "OBSERVAÇÃO")
COLUNAS_DO_ROBO = tuple(c for c in COLUNAS_BASE if c and c not in COLUNAS_DELA)
_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def pasta_do_projeto(raizes: list[Path] | None = None, profundidade: int = 4) -> Path | None:
    """A pasta do projeto no "Google Drive para computador" (G:\\Meu Drive\\...\\01.PROJETO DOE GEDIV)."""
    env = (os.environ.get("GEDIV_PASTA_PROJETO_DRIVE") or "").strip()
    if env and Path(env).is_dir():
        return Path(env)
    if raizes is None:
        raizes = []
        for letra in string.ascii_uppercase:
            base = Path(f"{letra}:/")
            if base.exists():
                raizes += [base / "Meu Drive", base / "My Drive", base]
    for raiz in raizes:
        if not raiz.is_dir():
            continue
        fila = [(raiz, 0)]
        while fila:
            atual, nivel = fila.pop(0)
            if atual.name == PASTA_PROJETO:
                return atual
            if nivel >= profundidade:
                continue
            try:
                fila += [(p, nivel + 1) for p in sorted(atual.iterdir()) if p.is_dir() and not p.name.startswith(".")]
            except OSError:
                continue
    return None


def _norm(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _numero_resenha(texto) -> str:
    m = re.search(r"(\d{1,5})\s*/\s*(20\d{2})", str(texto or ""))
    return f"{int(m.group(1))}/{m.group(2)}" if m else ""


def _data_br(iso: str) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return str(iso or "")
    return d.strftime("%d/%m/%Y")


def _entendeu(r: dict, grupo: str | None) -> str:
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {s.codigo: s.nome for s in C.SUBCATEGORIAS}
    partes = [C.EIXOS.get(r["eixo"], r["eixo"] or "sem eixo")]
    if r["eixo"] == C.PROGRESSAO:
        partes += [C.MODALIDADES.get(r["modalidade"], "modalidade não identificada"), grupos.get(grupo, "grupo não informado")]
    elif r.get("subcategoria"):
        partes.append(subs.get(r["subcategoria"], r["subcategoria"]))
    partes.append(C.RESULTADOS.get(r["resultado"], r["resultado"] or "resultado não informado"))
    return " · ".join(partes)


def linhas_da_base(dados) -> list[dict]:
    """Todas as decisões vigentes dos 2 eixos, uma por decisão (republicação consolidada), no formato da base."""
    from .duvidas_csv import SO_INFORMATIVOS, _detalhe, _nivel
    banco = Path(dados) / "observatorio.sqlite3"
    brutas = X._linhas(banco)                         # já consolida republicação (D-19)
    dup = X._duplicadas(brutas)
    extra = _detalhe(banco)
    grupos = {g.codigo: g.nome for g in C.GRUPOS}
    subs = {s.codigo: s.nome for s in C.SUBCATEGORIAS}
    saida = []
    for r in brutas:
        if r["eixo"] not in C.EIXOS:
            continue
        motivos = [m for m in X.alertas(r, dup)]
        reais = [m for m in motivos if m not in SO_INFORMATIVOS]
        tipo = ("" if not reais else "Conflito com revisão" if "conflito aberto" in motivos
                else "Grupo/TEC. ADM" if "grupo pendente" in motivos else "Modalidade" if "modalidade pendente" in motivos
                else "Serviço de tempo" if "serviço de tempo pendente" in motivos
                else "Possível duplicidade" if "possível duplicidade" in motivos else "Dados do servidor/processo")
        pend = json.loads(r["pendencias"] or "[]")
        grupo = C.grupo_efetivo(r.get("grupo"), r.get("grupo_expressao"))
        cargo, det = extra.get(r["id"], ("", ""))
        saida.append({
            "ID_Decisao": r["id"], "Resenha": f"{r['tipo'].title()} {r['numero']}{r['sufixo'] or ''}",
            "Data_Publicacao": _data_br(r["data_publicacao"]), "Pagina_PDF": r["pagina"],
            "Link_PDF_Oficial": f"{r['url']}#page={r['pagina']}" if r["url"] else "", "Tipo_Duvida": tipo,
            "Motivos_da_Duvida": "; ".join([*motivos, *[p for p in pend if p not in motivos]]) if reais else "",
            "Eixo": C.EIXOS.get(r["eixo"], ""), "Modalidade": C.MODALIDADES.get(r["modalidade"], ""),
            "Grupo": grupos.get(grupo, ""), "Servico_Tempo": subs.get(r["subcategoria"], ""),
            "Resultado": C.RESULTADOS.get(r["resultado"], r["resultado"] or ""), "Processo": r["processo"] or "",
            "Servidor": r["servidor"] or "", "Matricula": r["matricula"] or "", "Cargo": cargo or "",
            "Nivel_ou_Classe_Lido": _nivel(det), "O_que_o_sistema_entendeu": _entendeu(r, grupo),
            "_ordem": (r["data_publicacao"] or "", str(r["numero"] or ""), r["pagina"] or 0)})
    return saida


def _caminho_da_aba(z: zipfile.ZipFile, aba: str) -> tuple[str, str]:
    """(nome da aba encontrada, caminho do XML dela no zip). Se não houver a aba pedida, a 1ª."""
    wb = z.read("xl/workbook.xml").decode("utf-8")
    abas = re.findall(r'<sheet\b[^>]*?name="([^"]+)"[^>]*?r:id="([^"]+)"', wb)
    if not abas:
        abas = [(n, i) for i, n in re.findall(r'<sheet\b[^>]*?r:id="([^"]+)"[^>]*?name="([^"]+)"', wb)]
    nome, rid = next(((n, i) for n, i in abas if n == aba), abas[0])
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    alvo = None                                       # atributos em qualquer ordem (Excel, Google, openpyxl)
    for rel in re.findall(r"<Relationship\b[^>]*>", rels):
        i, t = re.search(r'\bId="([^"]+)"', rel), re.search(r'\bTarget="([^"]+)"', rel)
        if i and t and i.group(1) == rid:
            alvo = t.group(1)
            break
    if alvo is None:
        raise KeyError(f"aba {nome} sem arquivo no pacote")
    alvo = alvo.lstrip("/")
    return nome, alvo if alvo.startswith("xl/") else f"xl/{alvo}"


def _sem_linhas_vazias_no_fim(xml: str) -> str:
    """Tira só as linhas SEM NENHUM valor que ficam depois da última linha preenchida (sobras de formatação), para
    as decisões novas entrarem logo abaixo da última decisão. Nenhuma linha com conteúdo é tocada."""
    linhas = list(re.finditer(r"<row\b[^>]*?(?:/>|>.*?</row>)", xml, flags=re.S))
    tirar = []
    for m in reversed(linhas):
        if re.search(r"<v>|<t[\s>]|<is>|<f[\s>]", m.group(0)):
            break
        tirar.append(m)
    for m in tirar:                                   # de trás para frente: as posições anteriores não mudam
        xml = xml[:m.start()] + xml[m.end():]
    return xml


def _celula(ref: str, valor) -> str:
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return f'<c r="{ref}"><v>{valor}</v></c>'
    texto = escape(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", seguro(valor)))
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'


def acrescentar(dados, arquivo: str | Path | None = None) -> dict:
    """Acrescenta no fim da aba de trabalho as decisões que ainda não estão na base. Nunca muda o que já existe."""
    if arquivo:
        destino = Path(arquivo)
    else:
        from . import drive_base
        copia = drive_base.copia_local(dados)     # planilha mãe baixada do Drive nesta coleta (nuvem)
        destino = copia if copia.is_file() else (pasta_do_projeto() or Path(dados) / "exportacao") / NOME
    novas_todas = linhas_da_base(dados)
    if not destino.is_file():
        destino.parent.mkdir(parents=True, exist_ok=True)
        corpo = [[l.get(c, "") if c not in COLUNAS_DELA else "" for c in COLUNAS_BASE]
                 for l in sorted(novas_todas, key=lambda x: x["_ordem"])]
        destino.write_bytes(xlsx({ABA: [COLUNAS_BASE] + corpo}))
        return {"situacao": "CRIADA", "arquivo": str(destino), "linhas_novas": len(corpo), "linhas_que_ja_estavam": 0}
    with zipfile.ZipFile(destino) as z:
        nome_aba, xml_aba = _caminho_da_aba(z, ABA)
        conteudo = {n: z.read(n) for n in z.namelist()}
        infos = {i.filename: i for i in z.infolist()}
    existentes = ler_xlsx(destino, aba=nome_aba)
    if not existentes:
        return {"situacao": "ABA_VAZIA", "arquivo": str(destino), "aba": nome_aba}
    cab = [h.strip() for h in existentes[0]]
    ix = {c: i for i, c in enumerate(cab) if c}
    if "ID_Decisao" not in ix:
        return {"situacao": "SEM_COLUNA_ID_Decisao", "arquivo": str(destino), "aba": nome_aba}

    def valor(l, coluna):
        i = ix.get(coluna)
        return (l[i] if i is not None and i < len(l) else "").strip()
    ids = {valor(l, "ID_Decisao") for l in existentes[1:]}
    chaves = {(_numero_resenha(valor(l, "Resenha")), _norm(valor(l, "Processo"))) for l in existentes[1:]}
    novas = [l for l in sorted(novas_todas, key=lambda x: x["_ordem"])
             if l["ID_Decisao"] not in ids
             and not (_norm(l["Processo"]) and (_numero_resenha(l["Resenha"]), _norm(l["Processo"])) in chaves)]
    if not novas:
        return {"situacao": "SEM_NOVIDADE", "arquivo": str(destino), "aba": nome_aba, "linhas_novas": 0,
                "linhas_que_ja_estavam": len(existentes) - 1}
    xml = conteudo[xml_aba].decode("utf-8")
    xml = _sem_linhas_vazias_no_fim(xml)              # o editor do Google pode deixar linhas vazias formatadas
    ultimas = [int(n) for n in re.findall(r'<row\b[^>]*?\br="(\d+)"', xml)]
    proxima = (max(ultimas) if ultimas else len(existentes)) + 1
    linhas_xml = []
    for k, l in enumerate(novas):
        r = proxima + k
        celulas = [_celula(f"{_coluna(ix[c])}{r}", l[c]) for c in COLUNAS_DO_ROBO if c in ix and l.get(c) not in (None, "")]
        linhas_xml.append(f'<row r="{r}">{"".join(celulas)}</row>')
    bloco = "".join(linhas_xml)
    if "</sheetData>" in xml:
        xml = xml.replace("</sheetData>", bloco + "</sheetData>", 1)
    else:
        xml = re.sub(r"<sheetData\s*/>", f"<sheetData>{bloco}</sheetData>", xml, count=1)
    xml = re.sub(r'<dimension\b[^>]*/>', "", xml, count=1)   # o Excel recalcula a área usada
    conteudo[xml_aba] = xml.encode("utf-8")
    temporario = destino.with_name(destino.name + ".gravando")
    try:
        with zipfile.ZipFile(temporario, "w", zipfile.ZIP_DEFLATED) as z:
            for n, dadosz in conteudo.items():
                z.writestr(infos[n], dadosz, compress_type=zipfile.ZIP_DEFLATED)
        os.replace(temporario, destino)
    except PermissionError:                           # aberta no Excel: tenta de novo na próxima coleta
        temporario.unlink(missing_ok=True)
        return {"situacao": "ARQUIVO_ABERTO", "arquivo": str(destino), "linhas_novas": 0,
                "linhas_esperando": len(novas)}
    return {"situacao": "ACRESCENTADAS", "arquivo": str(destino), "aba": nome_aba, "linhas_novas": len(novas),
            "linhas_que_ja_estavam": len(existentes) - 1}
