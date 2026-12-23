"""Leitura múltipla com votação: só entra no painel o que todas as leituras derem igual.

Decisão da responsável (02/12/2026): não haverá revisão humana manual. Cada página que tem decisão é lida de novo,
no computador dela e só com ferramentas gratuitas, por leitores INDEPENDENTES do leitor principal (pdfplumber):

- ``pypdf``      : outra biblioteca de texto do PDF;
- ``pdfium``     : o motor de PDF do Chrome (pypdfium2);
- ``pdftotext``  : o programa do Poppler, quando instalado;
- ``ocr``        : Tesseract sobre a imagem da página (não usa a camada de texto, então pega erro de fonte/mapa);
- ``ocr_psm4``   : Tesseract com outra segmentação (psm 4, "uma coluna de tamanhos variáveis"), só em página que já
                   era imagem (OCR) no leitor principal. Substitui o ``ocr_psm6`` (03/12/2026): o psm 6 trata a página
                   inteira como um bloco só, mistura as duas colunas do Diário e devolve a página pela metade; na
                   amostra das retidas, o psm 4 leu certo todas as linhas em que o psm 6 falhou (ver D-52).

Para cada decisão, cada valor extraído (processo, matrícula, nome) precisa aparecer em TODAS as leituras que
devolveram texto da página, e no próprio texto do leitor principal. Resultado por decisão:

- ``CONFIRMADA``       : todos os campos achados por todos os leitores (mínimo de 3 leituras com texto);
- ``DIVERGENTE``       : algum leitor não achou algum valor (ex.: nome colado, dígito trocado, coluna misturada);
- ``INCOMPLETA``       : falta valor (ex.: decisão sem matrícula), que precisa ser procurado na página;
- ``POUCAS_LEITURAS``  : menos de 3 leituras com texto (ex.: página-imagem sem OCR instalado);
- ``ALERTA``           : as leituras concordam, mas uma regra de consistência disparou (ex.: nome com lotação);
- ``SEM_PDF``          : o PDF não está no computador para reler.

Tudo o que não for CONFIRMADA segue para a reanálise (``reanalise_ia``) e fica fora do painel enquanto não houver
consenso. A tabela ``consenso`` guarda só nomes de campos e de leitores, nunca os valores lidos (fora o nº da resenha em que
cada leitor viu o processo, coluna ``resenhas``, que não é dado pessoal).

    python -m observatorio.operacao conferir-leituras --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

from ..nucleo import banco as B
from ..nucleo.acervo import Acervo
from ..gerencias.gediv import catalogo as C
from . import avisos

VERSAO = "1.1"   # 1.1 (03/12/2026): leitor ocr_psm4 no lugar do ocr_psm6 e resenha vista por leitor
MINIMO_LEITURAS = 3
CAMPOS = ("processo", "matricula", "servidor")
CONFIRMADAS = ("CONFIRMADA", "CONFIRMADA_REANALISE")
_MIN_TEXTO = 30


# --- normalização --------------------------------------------------------------------------------------------------
def _maiusculo(texto: str | None) -> str:
    t = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in t if not unicodedata.combining(c)).upper()


def _codigo(valor: str) -> str:
    """Processo/matrícula sem pontuação: 123.456-7 -> 1234567; SEAD-PRC-2026/12 -> SEADPRC202612."""
    return re.sub(r"[^0-9A-Z]", "", _maiusculo(valor))


def _textos_de_codigo(texto: str) -> tuple[str, str]:
    t = _maiusculo(texto)
    junto = re.sub(r"(?<=[0-9A-Z])[.\-/–](?=[0-9A-Z])", "", t)              # tira pontuação dentro do número
    solto = re.sub(r"(?<=\d)\s*[.\-/–]\s*(?=\d)", "", junto)                   # tolera "123.456 - 7" do OCR
    return junto, solto


def _acha_codigo(valor: str, texto: str) -> bool:
    alvo = _codigo(valor)
    if not alvo:
        return False
    padrao = re.compile(rf"(?<![0-9A-Z]){re.escape(alvo)}(?![0-9A-Z])")
    return any(padrao.search(re.sub(r"[^0-9A-Z]+", " ", t)) or padrao.search(t) for t in _textos_de_codigo(texto))


def _palavras(texto: str) -> str:
    return " ".join(re.sub(r"[^A-Z]+", " ", _maiusculo(texto)).split())


def _acha_nome(nome: str, texto: str) -> bool:
    """O nome inteiro, na ordem; ou, quando a tabela quebra a linha no meio do nome, cada palavra inteira na página.
    Nome colado ("MARIADA SILVA") ou com pedaço de outra coluna não passa, porque a palavra não existe na página."""
    alvo, pagina = _palavras(nome), _palavras(texto)
    if not alvo:
        return False
    if f" {alvo} " in f" {pagina} ":
        return True
    existentes = set(pagina.split())
    return all(p in existentes for p in alvo.split())


def achar(campo: str, valor: str, texto: str) -> bool:
    return _acha_nome(valor, texto) if campo == "servidor" else _acha_codigo(valor, texto)


# --- leitores independentes ----------------------------------------------------------------------------------------
def _pypdf(caminho: Path, numero: int) -> str:
    from pypdf import PdfReader
    return PdfReader(str(caminho)).pages[numero - 1].extract_text() or ""


def _pdfium(caminho: Path, numero: int) -> str:
    import pypdfium2 as pdfium
    documento = pdfium.PdfDocument(str(caminho))
    try:
        pagina = documento[numero - 1]
        return pagina.get_textpage().get_text_range() or ""
    finally:
        documento.close()


def _pdftotext(caminho: Path, numero: int) -> str:
    programa = shutil.which("pdftotext")
    if not programa:
        raise FileNotFoundError("pdftotext")
    r = subprocess.run([programa, "-f", str(numero), "-l", str(numero), "-layout", str(caminho), "-"],
                       capture_output=True, timeout=120, check=True)
    return r.stdout.decode("utf-8", "replace")


def _imagem(caminho: Path, numero: int):
    import pypdfium2 as pdfium
    documento = pdfium.PdfDocument(str(caminho))
    try:
        return documento[numero - 1].render(scale=300 / 72).to_pil()
    finally:
        documento.close()


def ocr_pagina(imagem, config: str = "") -> str:
    """OCR pelo módulo central (mesmos limites de tempo do leitor); cada página da conferência tem orçamento próprio."""
    from ..leitura import ocr
    ocr.iniciar_arquivo()
    ocr.iniciar_pagina()
    return ocr.texto(imagem, config) or ""


def _ocr(caminho: Path, numero: int, config: str = "") -> str:
    return ocr_pagina(_imagem(caminho, numero), config)


def ocr_disponivel() -> bool:
    if os.environ.get("GEDIV_OCR_CONFERENCIA", "1") == "0":
        return False
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


LEITORES_TEXTO = {"pypdf": _pypdf, "pdfium": _pdfium, "pdftotext": _pdftotext}


def ler_independente(caminho: Path, numero: int, pagina_ocr: bool, usar_ocr: bool) -> tuple[dict[str, str], dict[str, str]]:
    """Devolve ({leitor: texto}, {leitor: erro}). Leitor que falha não vota (nem a favor nem contra)."""
    textos, erros = {}, {}
    leitores = dict(LEITORES_TEXTO)
    if usar_ocr:
        leitores["ocr"] = _ocr
        if pagina_ocr:
            leitores["ocr_psm4"] = lambda c, n: _ocr(c, n, "--psm 4")
    for nome, funcao in leitores.items():
        try:
            texto = funcao(caminho, numero)
        except Exception as e:                       # biblioteca ausente, página corrompida, tempo esgotado
            erros[nome] = type(e).__name__
            continue
        if len(texto.strip()) >= _MIN_TEXTO:
            textos[nome] = texto
    return textos, erros


# --- votação -------------------------------------------------------------------------------------------------------
def votar(decisao: dict, texto_principal: str, independentes: dict[str, str]) -> tuple[str, dict[str, list[str]]]:
    divergencias: dict[str, list[str]] = {}
    ausentes = [c for c in CAMPOS if not (decisao.get(c) or "").strip()]
    for campo in CAMPOS:
        valor = (decisao.get(campo) or "").strip()
        if not valor:
            continue
        faltou = [n for n, t in independentes.items() if not achar(campo, valor, t)]
        if not achar(campo, valor, texto_principal):
            faltou.insert(0, "leitor_principal")
        if faltou:
            divergencias[campo] = faltou
    if divergencias:
        situacao = "DIVERGENTE"
    elif ausentes:
        situacao = "INCOMPLETA"
    elif len(independentes) + 1 < MINIMO_LEITURAS:
        situacao = "POUCAS_LEITURAS"
    else:
        situacao = "CONFIRMADA"
    for campo in ausentes:
        divergencias[campo] = ["ausente"]
    return situacao, divergencias


def alertas_por_decisao(banco_caminho: Path) -> dict[str, list[str]]:
    """Regras de consistência (csv_diario) que pegam erro de ESTRUTURA que as leituras não pegam: todas as leituras
    acham "SECRETARIA" na página, mas o nome da pessoa não pode conter a lotação. Só nomes de regras, sem valores."""
    from . import csv_diario
    linhas = csv_diario._linhas(banco_caminho)
    dup = csv_diario._duplicadas(linhas)
    saida = {}
    for r in linhas:
        if csv_diario.confianca(r, dup) == "BAIXA":
            motivos = [m for m in csv_diario.alertas(r, dup) if m not in csv_diario._INFORMATIVOS]
            saida[r["id"]] = motivos or ["pendência do classificador"]
    return saida


_SELECAO = ("SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, g.texto AS texto_principal, g.metodo, "
            "a.subcategoria, a.natureza, d.resultado, d.detalhe, a.numero AS numero_ato, a.pagina AS pagina_ato, a.grupo AS grupo_ato, a.grupo_expressao, c.divergencias "
            "FROM decisao d JOIN ato a ON a.id = d.ato_id "
            "LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
            "LEFT JOIN consenso c ON c.decisao_id = d.id ")
_ALERTAS_DE_GRUPO = ("grupo pendente", "pendência do classificador")


def _regras_guardadas(r) -> list:
    try:
        return list((json.loads(r["divergencias"] or "{}") or {}).get("regras") or [])
    except (ValueError, AttributeError):
        return []


def _so_grupo_resolvido(r) -> bool:
    """Já conferida na versão atual, mas presa por um alerta de grupo que a D-53 (03/12/2026) resolveu."""
    if r["grupo_ato"] or not C.grupo_pela_regra_da_gediv(r["grupo_expressao"]):
        return False
    return any(m in _ALERTAS_DE_GRUPO for m in _regras_guardadas(r))


def _decisoes(con, alertas_atuais=None) -> list[dict]:
    """Decisões a conferir: as sem consenso da versão atual e, com ``alertas_atuais`` (função sem argumentos que
    devolve {id: [alertas]}), as presas só por alerta de grupo que a D-53 resolveu e cujos alertas mudaram. As
    leituras continuam exigidas como antes; nada é solto sem conferir de novo."""
    novas = con.execute(
        _SELECAO + "WHERE a.gerencia = 'GEDIV' AND d.vigente = 1 AND (c.decisao_id IS NULL OR c.versao <> ?) "
        "ORDER BY d.sha256, d.pagina", (VERSAO,)).fetchall()
    presas = []
    if alertas_atuais is not None:
        presas = [r for r in con.execute(
            _SELECAO + "WHERE a.gerencia = 'GEDIV' AND d.vigente = 1 AND c.versao = ? AND a.grupo IS NULL "
            "AND c.divergencias LIKE '%regras%'", (VERSAO,)) if _so_grupo_resolvido(r)]
        if presas:
            atuais = alertas_atuais()
            presas = [r for r in presas if atuais.get(r["id"], []) != _regras_guardadas(r)]
    vistos, saida = set(), []
    for r in sorted([*novas, *presas], key=lambda r: (r["sha256"], r["pagina"])):
        if r["id"] not in vistos:
            vistos.add(r["id"])
            saida.append({k: r[k] for k in r.keys() if k not in ("grupo_ato", "grupo_expressao", "divergencias")})
    return saida


def _vinculo_vetorial(d, vistas, prova):
    """Reconstitui apenas as vistas textuais vazias. Os votos brutos ficam intactos."""
    if not prova:
        return vistas
    cab, linha = prova
    alvo = _num_resenha(d["numero_ato"])
    vista = _num_resenha(cab)
    if not alvo or vista != alvo:
        return vistas
    if any(vistas.get(n) != alvo for n in ("leitor_principal", "ocr", "ocr_psm4")):
        return vistas
    if any(vistas.get(n) != "" for n in LEITORES_TEXTO):
        return vistas
    if len(linha) != 7 or not all(d.get(k) for k in CAMPOS):
        return vistas
    if not (_codigo(linha[1]) and _codigo(linha[2]) and _palavras(linha[3])):
        return vistas
    if (_codigo(linha[1]) != _codigo(d["processo"]) or _codigo(linha[2]) != _codigo(d["matricula"])
            or _palavras(linha[3]) != _palavras(d["servidor"])):
        return vistas
    det = json.loads(d["detalhe"] or "{}")
    if list(linha[4:]) != [str(det.get("dias")), det.get("periodo_inicial"), det.get("periodo_final")]:
        return vistas
    return {**vistas, "pypdf": vista, "pdfium": vista, "type3_v1": vista,
            "pypdf_original": vistas["pypdf"], "pdfium_original": vistas["pdfium"]}


def _recuperar_vistas(caminho, d, vistas, div, nomes, falhas):
    if (d["subcategoria"] != "TS-05" or d["natureza"] != "ORIGINAL"
            or d["resultado"] != "DEFERIDO" or d["pagina"] != d["pagina_ato"]
            or not abstem_na_regiao_imagem(div, nomes, d["metodo"])):
        return vistas
    from ..leitura import vinculo_type3
    try:
        prova = vinculo_type3.extrair(caminho, int(d["pagina"]))
        return _vinculo_vetorial(d, vistas, prova)
    except Exception as erro:
        # PDF malformado ou biblioteca indisponível. Jamais assumir confirmação.
        falhas["type3:" + type(erro).__name__] += 1
        return vistas


def conferir(dados: str | Path, limite: int | None = None) -> dict:
    """Confere as decisões ainda sem consenso (ou de versão anterior). Rodar de novo não refaz o que já foi feito."""
    pasta = Path(dados)
    banco = B.Banco(pasta / "observatorio.sqlite3")
    acervo = Acervo(pasta / "acervo")
    usar_ocr = ocr_disponivel()
    contagem: Counter = Counter()
    leitores_usados: Counter = Counter()
    falhas: Counter = Counter()
    try:
        banco.con.row_factory = sqlite3.Row
        garantir_coluna_resenhas(banco.con)
        memo: dict = {}

        def _alertas():
            if "v" not in memo:
                memo["v"] = alertas_por_decisao(pasta / "observatorio.sqlite3")
            return memo["v"]
        pendentes = _decisoes(banco.con, _alertas)
        if limite:
            pendentes = pendentes[:limite]
        regras = _alertas() if pendentes else {}
        cache: dict[tuple[str, int], tuple[dict, dict]] = {}
        for d in pendentes:
            caminho = acervo.caminho(d["sha256"])
            vistas = {}
            if not caminho.is_file():
                situacao, div, nomes = "SEM_PDF", {}, []
            else:
                chave = (d["sha256"], int(d["pagina"]))
                if chave not in cache:
                    cache = {chave: ler_independente(caminho, chave[1], "OCR" in (d["metodo"] or ""), usar_ocr)}
                    for nome in cache[chave][1].values():
                        falhas[nome] += 1
                textos = cache[chave][0]
                situacao, div = votar(d, d["texto_principal"] or "", textos)
                if d["id"] in regras:
                    div["regras"] = regras[d["id"]]
                    if situacao == "CONFIRMADA":
                        situacao = "ALERTA"
                nomes = ["leitor_principal", *textos]
                leitores_usados.update(textos.keys())
                vistas = {n: resenha_vista(t, d["processo"] or "") for n, t in
                          {"leitor_principal": d["texto_principal"] or "", **textos}.items()}
                vistas = _recuperar_vistas(caminho, d, vistas, div, nomes, falhas)
            contagem[situacao] += 1
            with banco.con:
                banco.con.execute(
                    "INSERT INTO consenso (decisao_id, sha256, situacao, leitores, divergencias, versao, conferido_em, "
                    "resenhas) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (decisao_id) DO UPDATE SET sha256 = excluded.sha256, "
                    "situacao = excluded.situacao, leitores = excluded.leitores, divergencias = excluded.divergencias, "
                    "versao = excluded.versao, conferido_em = excluded.conferido_em, resenhas = excluded.resenhas, "
                    "ia_situacao = NULL, ia_votos = NULL, ia_em = NULL",
                    (d["id"], d["sha256"], situacao, json.dumps(nomes), json.dumps(div, ensure_ascii=False),
                     VERSAO, B.agora(), json.dumps(vistas)))
        totais = dict(banco.con.execute("SELECT COALESCE(ia_situacao, situacao), COUNT(*) FROM consenso "
                                        "GROUP BY 1").fetchall())
        por_campo, por_leitor = _resumo_divergencias(banco.con)
    finally:
        banco.fechar()
    return {"conferidas_agora": sum(contagem.values()), "resultado_agora": dict(contagem),
            "ocr_na_conferencia": usar_ocr, "leituras_por_leitor": dict(leitores_usados),
            "leitores_com_falha": dict(falhas), "situacao_na_base": totais,
            "divergentes_por_campo": por_campo, "divergentes_por_leitor_que_nao_achou": por_leitor}


def _resumo_divergencias(con) -> tuple[dict, dict]:
    """Onde as leituras discordam (só nome do campo e do leitor; nenhum dado pessoal)."""
    por_campo: Counter = Counter()
    por_leitor: Counter = Counter()
    for (bruto,) in con.execute("SELECT divergencias FROM consenso WHERE COALESCE(ia_situacao, situacao) = 'DIVERGENTE' "
                                "AND versao = ?", (VERSAO,)):
        try:
            div = json.loads(bruto or "{}")
        except ValueError:
            continue
        for campo, leitores in div.items():
            por_campo[campo] += 1
            if campo in CAMPOS:
                por_leitor.update(f"{campo} · {n}" for n in leitores)
    return dict(por_campo.most_common()), dict(por_leitor.most_common())


def confirmadas_simuladas(banco_caminho: str | Path, ignorar: tuple[str, ...] | dict[str, tuple[str, ...]] = ("ocr_psm6",)
                          ) -> set[str] | None:
    """SIMULAÇÃO (não muda nada no banco nem no painel): quais decisões seriam confirmadas se os leitores em
    ``ignorar`` não votassem. Continua exigindo MINIMO_LEITURAS, todos os outros leitores achando os 3 campos e
    nenhum alerta de regra. Serve só para medir, com a amostra, se a troca manteria o erro 0. A regra da leitura
    inválida da página vale aqui como no painel: parte de ``confirmadas`` e também a soma ao ``ignorar``."""
    base = confirmadas(banco_caminho)
    if base is None:
        return None
    resultado = set(base)
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            return resultado
        invalidos, pagina_de = _leitores_invalidos_por_pagina(con)
        por_campo = ignorar if isinstance(ignorar, dict) else {c: ignorar for c in CAMPOS}
        for decisao_id, leitores, bruto in con.execute(
                "SELECT decisao_id, leitores, divergencias FROM consenso WHERE versao = ? AND situacao = 'DIVERGENTE'",
                (VERSAO,)):
            try:
                div, nomes = json.loads(bruto or "{}"), json.loads(leitores or "[]")
            except ValueError:
                continue
            if any(c not in CAMPOS for c in div):
                continue
            invalidos_aqui = invalidos.get(pagina_de.get(decisao_id), set())
            if invalidos_aqui and _solta_sem_leitores_invalidos(div, nomes, invalidos_aqui, por_campo):
                resultado.add(decisao_id)
                continue
            if any(n not in por_campo.get(campo, ()) for campo, falhas in div.items() for n in falhas):
                continue
            sempre = set.intersection(*(set(por_campo.get(c, ())) for c in CAMPOS))   # leitor que não vota em nada
            if len([n for n in nomes if n not in sempre]) < MINIMO_LEITURAS:
                continue
            resultado.add(decisao_id)
        return resultado - _barradas_pela_resenha(con, resultado)


# Regra 1.1 (D-45, 02/12/2026): o OCR com segmentação "bloco único" (psm6) parte as linhas da tabela e quase nunca
# acha o NOME inteiro; ele deixa de votar só no nome e continua votando em processo e matrícula (onde pega erro).
NAO_VOTA_EM = {"servidor": ("ocr_psm6",)}   # só vale para conferências antigas (versão 1.0); o psm4 vota em tudo
_PAT_REF_RESENHA = re.compile(r"RESENHA\s*(?:N[O°.]*)?\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})")


def _num_resenha(texto: str | None) -> str:
    m = re.search(r"(\d{1,5})\s*/\s*(20\d{2})", texto or "")
    return f"{int(m.group(1))}/{m.group(2)}" if m else ""


def resenhas_na_pagina(texto: str, processo: str) -> tuple[list[str], list[str], bool]:
    """(resenhas citadas antes do processo, depois dele, processo achado) no texto da página."""
    t = _maiusculo(texto or "")
    alvo = _codigo(processo or "")
    compacto, mapa = [], []
    for pos, c in enumerate(t):
        if c.isalnum():
            compacto.append(c)
            mapa.append(pos)
    k = "".join(compacto).find(alvo) if alvo else -1
    pos_proc = mapa[k] if k >= 0 else None
    cab = [(f"{int(m.group(1))}/{m.group(2)}", m.start()) for m in _PAT_REF_RESENHA.finditer(t)]
    if pos_proc is None:
        return [], [n for n, _ in cab], False
    return [n for n, p in cab if p < pos_proc], [n for n, p in cab if p > pos_proc], True


def resenha_coerente(numero_ato: str, pagina_ato: int, pagina_linha: int, metodo: str | None, texto: str,
                     processo: str) -> bool:
    """Trava do nº da resenha (D-45). A linha só vai ao painel se a página mostrar, sem ambiguidade, que ela está
    dentro da resenha gravada:
    - o processo é achado no texto da página;
    - a última resenha citada ANTES do processo é a gravada (ou, numa página de continuação, nenhuma outra aparece antes);
    - em página lida por OCR, as resenhas da página têm de aparecer em ordem crescente: fora de ordem é sinal de
      colunas embaralhadas na leitura (caso real 214/2026: 232, 175, 204, 214), e aí não dá para saber a resenha."""
    alvo = _num_resenha(numero_ato)
    antes, depois, achado = resenhas_na_pagina(texto, processo)
    if not achado or not alvo:
        return False
    if "OCR" in (metodo or "").upper():
        chaves = [(int(n.split("/")[1]), int(n.split("/")[0])) for n in antes + depois]
        if any(b < a for a, b in zip(chaves, chaves[1:])):
            return False
    if antes:
        return antes[-1] == alvo
    return int(pagina_linha) > int(pagina_ato)


def resenha_vista(texto: str, processo: str) -> str:
    """Em que resenha ESTE texto põe o processo: "N/AAAA" (a última citada antes dele), "INICIO" (achado antes de
    qualquer resenha, ou seja, continuação da página anterior) ou "" (processo não achado)."""
    antes, _, achado = resenhas_na_pagina(texto or "", processo or "")
    if not achado:
        return ""
    return antes[-1] if antes else "INICIO"


# Regra D-52 (03/12/2026). A trava D-45 barrava toda página lida por OCR em que as resenhas não aparecem em ordem
# crescente. Na base real isso segurava 2.414 linhas, mas o Diário NÃO numera as resenhas em ordem na página: a pág. 3
# de 01/05/2026 tem, na leitura correta das colunas, 232 e 175 à esquerda e 204 e 214 à direita. A ordem não prova
# nada. O que prova é DUAS FONTES INDEPENDENTES porem a linha na mesma resenha: a IMAGEM da página (OCR padrão, que
# separa as colunas) e a CAMADA DE TEXTO do PDF (pypdf e pdfium, que seguem a ordem em que o PDF foi escrito), além do
# texto do leitor principal. Todas têm de achar o processo e concordar com a resenha gravada; basta uma discordar para a
# linha continuar barrada. Não contam aqui o pdftotext (-layout põe as colunas lado a lado na mesma linha) nem o
# ocr_psm4 (lê a página como coluna única): a ordem deles não é a de leitura. Página só de imagem (sem camada de texto)
# continua na regra antiga, porque aí as duas leituras viriam da mesma imagem com o mesmo motor.
FONTES_DA_RESENHA = ("leitor_principal", "ocr")
CAMADA_DE_TEXTO = ("pypdf", "pdfium")


def resenha_por_duas_fontes(vistas: dict, numero_ato: str, pagina_ato: int, pagina_linha: int) -> bool:
    alvo = _num_resenha(numero_ato)
    if not alvo or not isinstance(vistas, dict):
        return False

    def bate(v) -> bool:
        return v == alvo or (v == "INICIO" and int(pagina_linha or 0) > int(pagina_ato or 0))

    if not all(bate(vistas.get(n, "")) for n in FONTES_DA_RESENHA):
        return False
    camada = [vistas[n] for n in CAMADA_DE_TEXTO if vistas.get(n)]
    return bool(camada) and all(bate(v) for v in camada)


def _vistas(con) -> dict[str, dict]:
    if not garantir_coluna_resenhas(con, so_ler=True):
        return {}
    saida = {}
    for i, bruto in con.execute("SELECT decisao_id, resenhas FROM consenso WHERE versao = ? AND resenhas IS NOT NULL",
                                (VERSAO,)):
        try:
            saida[i] = json.loads(bruto)
        except ValueError:
            continue
    return saida


def _barradas_pela_resenha(con, ids: set[str]) -> set[str]:
    barradas = set()
    vistas = None
    for i, numero, pag_ato, pag, metodo, texto, processo in con.execute(
            "SELECT d.id, a.numero, a.pagina, d.pagina, g.metodo, g.texto, d.processo FROM decisao d "
            "JOIN ato a ON a.id = d.ato_id LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
            "WHERE d.vigente = 1"):
        if i in ids and not resenha_coerente(numero or "", pag_ato or 0, pag or 0, metodo, texto or "", processo or ""):
            if vistas is None:
                vistas = _vistas(con)
            if not resenha_por_duas_fontes(vistas.get(i, {}), numero or "", pag_ato or 0, pag or 0):
                barradas.add(i)
    return barradas


def garantir_coluna_resenhas(con, so_ler: bool = False) -> bool:
    """A coluna ``resenhas`` (D-52) entrou depois; bancos antigos ganham a coluna na próxima conferência."""
    tem = any(r[1] == "resenhas" for r in con.execute("PRAGMA table_info(consenso)"))
    if not tem and not so_ler:
        with con:
            con.execute("ALTER TABLE consenso ADD COLUMN resenhas TEXT")
        tem = True
    return tem


# Linhas que a conferência humana (amostra respondida pela responsável) marcou como ERRADAS nunca entram pelo consenso
# das leituras: a resposta humana vence a máquina. As planilhas ficam no PC (dados/revisao), fora do Git.
# Linhas com "Não" na planilha de conferência da responsável (amostra-conferencia-2026-12-01-CERTO, no Drive).
# Ficam no código para valer em qualquer computador, mesmo sem a planilha na pasta de dados. Só ids, sem dados pessoais.
REJEITADAS_NO_GABARITO = frozenset({
    "8d91900ea316bfef4628",   # nome e cargo
    "0718e9f68d96decfac9e",   # processo
    "b624b1cc55aaeeccdc5e",   # nº da resenha (204 x 214)
    "2207e852bd96b911cf3a",   # nº da resenha (204 x 214)
    "5ee402854d9c7c6f5934",   # cargo colado ao nome
})


# Linhas 2 a 17 da planilha duvidas-para-conferir que a responsável declarou conferidas em 03/12/2026 ("DA LINHA 2 A 17
# ESTA CONFERIDO"), com a coluna Concorda em branco. Republicações por incorreção (Resenha 165/2026 de 16/04, original
# de 07/04; Resenhas 217/2026 e 175/2026, original de 08/04): a decisão conta uma vez (republicacao.consolidar).
# Só ids, sem dados pessoais.
#
# Data da 1ª publicação das linhas 2 a 17 (coluna OBSERVAÇÃO dela: "Publicado no D.O.E Edição do dia 07/04/2026 [ou
# 08/04/2026] Republicado por Incorreção"). D-19: a decisão republicada conta uma vez, com a data da 1ª publicação.
# CC-07: a lista fica em conferidas_pela_responsavel.json, e `conferidas_sumidas` avisa se algum id deixar de existir.
DATA_DA_PRIMEIRA_PUBLICACAO_CONFERIDA = json.loads(
    Path(__file__).with_name("conferidas_pela_responsavel.json").read_text(encoding="utf-8"))["data_da_primeira_publicacao"]
CONFERIDAS_PELA_RESPONSAVEL = frozenset(DATA_DA_PRIMEIRA_PUBLICACAO_CONFERIDA)
# As republicações conferidas são de 16/04/2026 em diante; com folga, uma base que passa desta data deve ter todas.
_BASE_DEVE_TER_AS_CONFERIDAS = "2026-06-30"


def conferidas_sumidas(con) -> list[str]:
    """Ids da lista acima que a base não tem, embora já cubra as datas em que elas saíram."""
    try:
        ultima = con.execute("SELECT MAX(substr(data_publicacao, 1, 10)) FROM ato").fetchone()[0] or ""
    except sqlite3.OperationalError:      # base sem a tabela ou a coluna: é só um aviso, não pode impedir a conferência
        return []
    if ultima <= _BASE_DEVE_TER_AS_CONFERIDAS:
        return []
    return sorted(i for i in CONFERIDAS_PELA_RESPONSAVEL
                  if not con.execute("SELECT 1 FROM decisao WHERE id = ?", (i,)).fetchone())


_REPUBLICADO_EM = re.compile(r"PUBLICAD[OA]\s+NO\s+D\W*O\W*E\W.{0,40}?(\d{2})/(\d{2})/(\d{4}).{0,80}?REPUBLICAD", re.S)


def datas_da_primeira_publicacao(pasta: Path) -> dict[str, str]:
    """{id: AAAA-MM-DD} tirado da OBSERVAÇÃO das conferências ("Publicado no D.O.E ... dd/mm/aaaa ... Republicado") e
    da lista fixa acima. Só vale para linhas com "Sim"."""
    datas = dict(DATA_DA_PRIMEIRA_PUBLICACAO_CONFERIDA)
    try:
        from . import gabarito
    except ImportError:
        return datas
    for arq in sorted((pasta / "revisao").glob("*.xlsx")) if (pasta / "revisao").is_dir() else []:
        try:
            linhas = gabarito._linhas_do_arquivo(arq)
        except Exception as erro:
            avisos.planilha_nao_lida(arq, erro)
            continue
        for l in linhas:
            texto = unicodedata.normalize("NFKD", f"{l.get('Observacao', '')} {l.get('Correcao', '')}").upper()
            m = _REPUBLICADO_EM.search(texto)
            if l.get("Resposta") == "SIM" and m:
                datas[l["ID_Decisao"]] = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return datas


def _respostas_da_conferencia(pasta: Path, resposta: str) -> set[str]:
    ids: set[str] = set()
    try:
        from . import gabarito
        from .revisao_planilha import ler_xlsx
    except ImportError:
        return ids
    for arq in sorted((pasta / "revisao").glob("*.xlsx")) if (pasta / "revisao").is_dir() else []:
        try:
            ids |= {l["ID_Decisao"] for l in gabarito._linhas_do_arquivo(arq) if l.get("Resposta") == resposta}
        except Exception as erro:
            avisos.planilha_nao_lida(arq, erro)
            continue
    treino = pasta / "treino"
    for consolidado in sorted(treino.glob("gabarito-*.xlsx")) if treino.is_dir() else []:
        try:
            linhas = ler_xlsx(consolidado, aba="Gabarito")
            cab = [h.strip() for h in linhas[0]] if linhas else []
            if "ID_Decisao" in cab and "Resposta" in cab:
                a, b = cab.index("ID_Decisao"), cab.index("Resposta")
                ids |= {l[a] for l in linhas[1:] if len(l) > max(a, b) and l[b].strip().upper() == resposta}
        except Exception as erro:
            avisos.planilha_nao_lida(consolidado, erro)
    return ids


def aprovadas_na_conferencia(pasta: Path) -> set[str]:
    """Linhas que a responsável conferiu como certas ("Sim", ou a lista fixa acima). A conferência humana prevalece
    (D-19): entram no painel mesmo sem consenso das leituras, desde que nenhum arquivo diga "Não" para elas. Se a base
    mudar depois da conferência, a comparação com o gabarito completo trava a publicação."""
    return (set(CONFERIDAS_PELA_RESPONSAVEL) | _respostas_da_conferencia(pasta, "SIM")) - rejeitadas_na_conferencia(pasta)


def rejeitadas_na_conferencia(pasta: Path) -> set[str]:
    """Toda linha com resposta "Não" nas planilhas de conferência guardadas em <dados>/revisao, no gabarito
    consolidado (<dados>/treino/gabarito-conferencias.xlsx), no gabarito completo (<dados>/treino/gabarito-completo.xlsx,
    que junta também as planilhas baixadas) e na lista fixa acima. Basta um "Não" para a linha ficar fora."""
    return set(REJEITADAS_NO_GABARITO) | _respostas_da_conferencia(pasta, "NAO")


# Regra da leitura inválida da página (03/12/2026). Na base real, milhares de decisões ficam DIVERGENTES nos três
# campos ao mesmo tempo porque UM leitor devolveu, para a página inteira, um texto que não serve (página errada, mapa de
# fonte quebrado, ordem embaralhada) e por isso não acha valor nenhum de decisão nenhuma da página. Esse leitor pode ser
# declarado inválido NAQUELA página, e só ali, se em TODAS as decisões da página que têm valores (pelo menos 2) ele
# falhou em TODOS os campos. Só podem ser declarados inválidos os leitores da CAMADA DE TEXTO (pypdf, pdfium, pdftotext):
# os três leem a mesma camada de texto do PDF, então não são independentes entre si, e um deles errar sozinho a página
# toda é defeito daquele leitor. O OCR (ocr, ocr_psm6) lê a IMAGEM da página e é a única conferência independente: se o
# OCR não acha nada, pode ser a própria camada de texto que está errada (erro de mapa de fonte), e aí quem está certo é
# ele. Por isso o OCR NUNCA é descartado, e o leitor principal também não (é o texto gravado de onde os valores saíram).
# Além disso, a decisão só é solta se o OCR (imagem) tiver lido a página e achado todos os campos.
LEITORES_DESCARTAVEIS = tuple(LEITORES_TEXTO)
_SEM_VALORES = ("INCOMPLETA", "SEM_PDF", "POUCAS_LEITURAS")


def _leitores_invalidos_por_pagina(con) -> tuple[dict[tuple, set[str]], dict[str, tuple]]:
    """({(sha256, página): leitores inválidos na página}, {decisão: (sha256, página)}). Calculado só com as linhas já
    gravadas em ``consenso`` (versão atual, decisão vigente), sem reler nada."""
    paginas: dict[tuple, list] = {}
    pagina_de: dict[str, tuple] = {}
    for decisao_id, sha, pagina, situacao, bruto in con.execute(
            "SELECT c.decisao_id, c.sha256, d.pagina, c.situacao, c.divergencias FROM consenso c "
            "JOIN decisao d ON d.id = c.decisao_id WHERE c.versao = ? AND d.vigente = 1", (VERSAO,)):
        chave = (sha, pagina)
        pagina_de[decisao_id] = chave
        if situacao in _SEM_VALORES:
            continue
        try:
            div = json.loads(bruto or "{}")
        except ValueError:
            div = None                                      # ilegível: a página não serve de prova
        paginas.setdefault(chave, []).append(div if isinstance(div, dict) else None)
    invalidos: dict[tuple, set[str]] = {}
    for chave, divs in paginas.items():
        if len(divs) < 2 or any(d is None for d in divs):    # uma decisão só não é prova suficiente
            continue
        ruins = set(LEITORES_DESCARTAVEIS)
        for div in divs:
            presentes = [c for c in CAMPOS if "ausente" not in (div.get(c) or [])]
            if not presentes:
                ruins = set()
                break
            ruins &= {n for n in LEITORES_DESCARTAVEIS if all(n in (div.get(c) or []) for c in presentes)}
        if ruins:
            invalidos[chave] = ruins
    return invalidos, pagina_de


def _solta_sem_leitores_invalidos(div: dict, nomes: list, invalidos: set[str], isentos: dict) -> bool:
    """Decisão DIVERGENTE que passa quando os leitores inválidos da página saem da votação: nenhum outro leitor falhou
    (fora a isenção de ``isentos``), nenhuma chave fora dos 3 campos (ex.: "regras"), o OCR leu a página e sobram
    pelo menos MINIMO_LEITURAS leituras."""
    invalidos = set(invalidos) & set(LEITORES_DESCARTAVEIS)        # trava dupla: OCR e principal nunca saem
    if not div or not invalidos or any(c not in CAMPOS for c in div):
        return False
    if any(n not in invalidos and n not in isentos.get(campo, ()) for campo, falhas in div.items() for n in falhas):
        return False
    if "ocr" not in nomes:
        return False
    return len([n for n in nomes if n not in invalidos]) >= MINIMO_LEITURAS



# Regra da região-imagem (20/12/2026, roteiro da Dot GEDIV-CC-TREINAMENTO-20261220). Em página MISTA (uma coluna em
# texto, outra desenhada como imagem — ex.: 09/01 p. 23), a regra da página acima não se aplica, porque os leitores de
# texto acham as decisões da coluna em texto. Para UMA decisão, os três leitores da camada de texto se ABSTÊM (não votam
# contra) somente quando TODAS as condições valem: a página foi lida com OCR; os TRÊS leitores de texto falharam em
# TODOS os três campos (não há nada da linha na camada de texto); NENHUM outro leitor falhou em nada; não há campo
# ausente nem chave de regra (nível/classe, grupo, resenha); e os dois OCRs independentes (ocr e ocr_psm4) leram a
# página e acharam tudo, junto com o leitor principal (mínimo de 3 leituras que concordam). Qualquer outra combinação
# continua DIVERGENTE. Não muda valor lido; só deixa de contar como voto contrário quem não tinha o que ler.
VERSAO_REGIAO_IMAGEM = "regiao-imagem-2026.12.20-1"


def abstem_na_regiao_imagem(div: dict, nomes: list, metodo_pagina: str | None) -> bool:
    if "OCR" not in (metodo_pagina or "").upper():
        return False
    if not isinstance(div, dict) or set(div) != set(CAMPOS):
        return False
    texto = set(LEITORES_TEXTO)
    if not texto <= set(nomes) or not {"ocr", "ocr_psm4", "leitor_principal"} <= set(nomes):
        return False
    if any(set(falhas) != texto for falhas in div.values()):
        return False
    return len([n for n in nomes if n not in texto]) >= MINIMO_LEITURAS

def _avaliar(con) -> tuple[set[str], set[str], dict[tuple, set[str]]]:
    """(confirmadas antes da trava D-45, soltas só pela regra da leitura inválida, leitores inválidos por página)."""
    ids = {r[0] for r in con.execute(
        "SELECT decisao_id FROM consenso WHERE versao = ? AND (situacao = 'CONFIRMADA' OR ia_situacao = 'CONFIRMADA_REANALISE')",
        (VERSAO,))}
    invalidos, pagina_de = _leitores_invalidos_por_pagina(con)
    soltas = set()
    for decisao_id, leitores, bruto in con.execute(
            "SELECT decisao_id, leitores, divergencias FROM consenso WHERE versao = ? AND situacao = 'DIVERGENTE' "
            "AND ia_situacao IS NULL", (VERSAO,)):
        try:
            div, nomes = json.loads(bruto or "{}"), json.loads(leitores or "[]")
        except ValueError:
            continue
        if div and all(c in NAO_VOTA_EM and all(n in NAO_VOTA_EM[c] for n in falhas) for c, falhas in div.items()) \
                and len(nomes) >= MINIMO_LEITURAS:
            ids.add(decisao_id)
            continue
        invalidos_aqui = invalidos.get(pagina_de.get(decisao_id), set())
        if invalidos_aqui and isinstance(div, dict) and isinstance(nomes, list) \
                and _solta_sem_leitores_invalidos(div, nomes, invalidos_aqui, NAO_VOTA_EM):
            soltas.add(decisao_id)
    metodo = dict(con.execute("SELECT d.id, p.metodo FROM decisao d JOIN pagina p ON p.sha256 = d.sha256 "
                              "AND p.numero = d.pagina")) if con.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'pagina'").fetchone() else {}
    for decisao_id, leitores, bruto in con.execute(
            "SELECT decisao_id, leitores, divergencias FROM consenso WHERE versao = ? AND situacao = 'DIVERGENTE' "
            "AND ia_situacao IS NULL", (VERSAO,)):
        if decisao_id in ids or decisao_id in soltas:
            continue
        try:
            div, nomes = json.loads(bruto or "{}"), json.loads(leitores or "[]")
        except ValueError:
            continue
        if abstem_na_regiao_imagem(div, nomes, metodo.get(decisao_id)):
            soltas.add(decisao_id)
    return ids | soltas, soltas, invalidos


def soltas_na_regiao_imagem(banco_caminho: str | Path) -> set[str]:
    """Ids soltos SÓ pela regra da região-imagem (para relatório e conferência por amostra)."""
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        metodo = dict(con.execute("SELECT d.id, p.metodo FROM decisao d JOIN pagina p ON p.sha256 = d.sha256 "
                                  "AND p.numero = d.pagina"))
        out = set()
        for decisao_id, leitores, bruto in con.execute(
                "SELECT decisao_id, leitores, divergencias FROM consenso WHERE versao = ? AND situacao = 'DIVERGENTE' "
                "AND ia_situacao IS NULL", (VERSAO,)):
            try:
                if abstem_na_regiao_imagem(json.loads(bruto or "{}"), json.loads(leitores or "[]"), metodo.get(decisao_id)):
                    out.add(decisao_id)
            except ValueError:
                pass
        return out


def confirmadas(banco_caminho: str | Path, aplicar_gabarito: bool = True, meses: set[str] | None = None) -> set[str] | None:
    """`meses`: só para a duplicidade. Com a lista de meses aprovados, a repetida de um mês que não vai ao painel não pode
    derrubar a de um mês que vai (revisão independente, 22/12/2026).

    Ids das decisões que vão ao painel: consenso das leituras (regra 1.1, leitura inválida da página) ou da
    reanálise, e nº da resenha coerente com a página. None se a conferência nunca rodou."""
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            return None
        if not con.execute("SELECT 1 FROM consenso LIMIT 1").fetchone():
            return None
        ids, _, _ = _avaliar(con)
        sumidas = conferidas_sumidas(con)
        if sumidas:
            avisos.avisar(f"{len(sumidas)} decisão(ões) conferida(s) pela responsável não existe(m) mais na base: {', '.join(sumidas)}")
        aprovadas = aprovadas_na_conferencia(Path(banco_caminho).parent)
        # 03/12/2026: linha que ela corrigiu na planilha do painel conta como conferida por ela
        from . import correcao_painel
        aprovadas = set(aprovadas or ()) | correcao_painel.corrigidas(banco_caminho)
        if aprovadas:
            vigentes = {r[0] for r in con.execute("SELECT id FROM decisao WHERE vigente = 1")}
            ids |= aprovadas & vigentes
        pasta = Path(banco_caminho).parent
        # Prova pela foto (22/12/2026): a página foi olhada e TODOS os campos impressos são iguais aos gravados. Dispensa a
        # votação dos leitores e a trava do nº da resenha só naquela linha; "NAO", gabarito e classificação seguem valendo.
        from . import prova_foto
        prova = prova_foto.avaliar(con, pasta)
        ids |= prova["provadas"]
        ids -= set(prova["divergentes"])
        try:
            from . import aprendizado
            ap = aprendizado.estado(pasta)
        except ImportError:
            ap = {}
        if ap.get("dispensadas"):          # padrão com 20+ SIM e nenhum NAO (aprendizado, 03/12/2026)
            vigentes = {r[0] for r in con.execute("SELECT id FROM decisao WHERE vigente = 1")}
            ids |= (set(ap["dispensadas"]) & vigentes) - set(prova["divergentes"])   # a foto desmentiu: não volta
        ids -= set(ap.get("retidas_por_regra") or ())
        ids -= rejeitadas_na_conferencia(pasta)
        if aplicar_gabarito:               # erro 0: linha que não bate com o gabarito dela fica fora do painel
            from . import gabarito_completo
            ids -= gabarito_completo.divergentes(pasta)
        # Checagem pelas listas oficiais (03/12/2026): grupo, tipo, classe A–F (vertical: qualquer classe para outra),
        # nível I–X (horizontal: 1 por vez, fora do GAJ). O que não passa fica fora até ela marcar SIM.
        from . import checagem_painel
        ids -= set(checagem_painel.barradas(banco_caminho)) - set(aprovadas or ()) - prova["saltos"]
        # Regra permanente dela (04/12/2026): nada de "não informado" ou "outros" no painel. Sem classificação
        # completa a decisão fica fora mesmo com SIM, até ser lida ou corrigida por ela na planilha do painel.
        ids -= set(checagem_painel.sem_classificacao(banco_caminho))
        ids -= _barradas_pela_resenha(con, ids) - prova["provadas"]
        # Republicação que mudou o conteúdo da original: fica fora até ela dizer qual vale (republicacao_pares).
        ids -= {r[0] for r in con.execute("SELECT id FROM decisao WHERE detalhe LIKE '%\"republicacao_diverge\"%'")} - set(aprovadas or ())
        # Duplicidade (03/12/2026, critério dela: a matrícula): a mesma progressão da mesma pessoa publicada de novo
        # em outro ato conta uma vez só, a mais nova. O resto (mesmo ato, indeferidas repetidas) só vai a conferir.
        from . import duplicidade
        no_escopo = ids
        if meses is not None:
            no_escopo = {r[0] for r in con.execute("SELECT d.id, substr(a.data_publicacao, 1, 7) FROM decisao d JOIN ato a ON a.id = d.ato_id")
                         if r[0] in ids and r[1] in meses}
        return ids - set(duplicidade.analisar(banco_caminho, no_escopo)["repetidas"])


def leitura_invalida(banco_caminho: str | Path) -> dict:
    """Só contagens, para o diagnóstico: decisões que a regra da leitura inválida solta (já passadas pela trava
    D-45) e em quantas páginas cada leitor foi declarado inválido. Nenhum valor lido."""
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'consenso'").fetchone():
            return {"soltas": set(), "paginas_por_leitor": {}}
        _, soltas, invalidos = _avaliar(con)
        soltas = soltas - _barradas_pela_resenha(con, soltas)
    por_leitor = Counter(n for ruins in invalidos.values() for n in ruins)
    return {"soltas": soltas, "paginas_por_leitor": dict(sorted(por_leitor.items()))}
