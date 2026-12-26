"""Leitura múltipla com votação: só entra no painel o que todas as leituras derem igual.

Decisão da responsável (02/12/2026): não haverá revisão humana manual. Cada página que tem decisão é lida de novo,
no computador dela e só com ferramentas gratuitas, por leitores INDEPENDENTES do leitor principal (pdfplumber):

- ``pypdf``      : outra biblioteca de texto do PDF;
- ``pdfium``     : o motor de PDF do Chrome (pypdfium2);
- ``pdftotext``  : o programa do Poppler, quando instalado;
- ``ocr``        : Tesseract sobre a imagem da página (não usa a camada de texto, então pega erro de fonte/mapa);
- ``ocr_coluna`` : Tesseract com a página cortada no vão entre as colunas, na ordem de leitura do Diário (23/12/2026); só em
                   página com imagem. Não vota: serve de segunda prova quando a tabela é imagem;
- ``lupa``       : (24/12/2026) só nas que ainda sobram: outro motor de OCR (RapidOCR), célula por célula (``lupa_celula``);
- ``linha``      : (24/12/2026) só nas retidas: acha a linha pela grade da tabela, amplia e lê duas vezes (``olhar_linha``);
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
from functools import lru_cache
from pathlib import Path

from ..nucleo import banco as B
from ..nucleo.acervo import Acervo
from ..gerencias.gediv import catalogo as C
from ..gerencias.gediv.classificador import com_numeros_no_padrao
from . import avisos

VERSAO = "1.1"   # 1.1 (03/12/2026): leitor ocr_psm4 no lugar do ocr_psm6 e resenha vista por leitor
MINIMO_LEITURAS = 3
CAMPOS = ("processo", "matricula", "servidor")
CONFIRMADAS = ("CONFIRMADA", "CONFIRMADA_REANALISE")
# Esperar a leitura por IA não é veredito: a marca da reanálise não desliga as outras provas (ensaio da rotina diária, 26/12/2026).
_SEM_VEREDITO = "(ia_situacao IS NULL OR ia_situacao = 'AGUARDA_IA')"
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


_PROCESSO_COM_SIGLA = re.compile(r"([A-Z]{2,5}(?:-[A-Z]{2,5})+)-(20\d{2})/(\d{3,6})")
_QUEBRA = r"[\s\-\xad\ufffe\uffff]"


def _processo_partido(valor: str, texto: str) -> int | None:
    """Posição do processo que a coluna estreita imprimiu em duas linhas: "SAD-PSE-" em cima e "2026/11403" embaixo (294, 327 e
    386/2026). Vale a sigla seguida do número só com quebra no meio; ou o número abrindo a linha, com a sigla em aberto na linha
    de cima (as outras colunas ficam entre os dois). Número solto ou debaixo de outra sigla não prova nada."""
    m = _PROCESSO_COM_SIGLA.fullmatch(_maiusculo(valor).strip())
    if not m:
        return None
    t = _maiusculo(texto)
    partes = m.group(1).split("-")
    sigla = rf"(?<![0-9A-Z]){re.escape(m.group(1))}{_QUEBRA}+"
    # O número pode sair com até duas letras de sobra no fim ("2026/15258SA", 458/2026, DOE de 02/09/2026).
    numero = rf"{m.group(2)}\s?/\s?{m.group(3)}(?:[A-Z]{{1,2}})?(?![0-9A-Z])"
    sigla_partida = r"-\s*".join(map(re.escape, partes))
    junto = re.search(rf"(?<![0-9A-Z]){sigla_partida}{_QUEBRA}+{numero}", t)
    if junto:
        return junto.start()
    # A quebra pode vir antes do fim da sigla: "SAD-" em cima e "PSE-2026/18095" embaixo (473/2026, DOE de 10/09/2026).
    for n in re.finditer(rf"^[^\S\n]*{re.escape('-'.join(partes[1:]))}-{numero}", t, re.M):
        acima = t[:n.start()].rstrip()
        inicio = acima.rfind("\n") + 1
        aberta = re.search(rf"(?<![0-9A-Z\-]){re.escape(partes[0])}-(?=\s|$)", acima[inicio:])
        if aberta:
            return inicio + aberta.start()
    # Algarismos espichados na célula ("20 2 6 / 2 29 9 2", 587/2026, DOE de 05/12/2026): só quando são a linha inteira.
    espichado = rf"{' ?'.join(m.group(2))} ?/ ?{' ?'.join(m.group(3))}[^\S\n]*$"
    for n in re.finditer(rf"^[^\S\n]*(?:{numero}|{espichado})", t, re.M):
        acima = t[:n.start()].rstrip()
        inicio = acima.rfind("\n") + 1
        aberta = re.search(sigla + r"(?!20\d{2}\s?/)(?=[0-9A-Z]|$)", acima[inicio:] + " ")
        if aberta:
            return inicio + aberta.start()
    # Folha de duas colunas no texto com a posição guardada: entre a sigla e o número entra a linha da outra coluna do jornal
    # (406/2026, DOE de 22/08/2026). Vale a sigla aberta até quatro linhas acima, na mesma posição da linha.
    for n in re.finditer(rf"(?<![0-9A-Z\-]){numero}", t):
        coluna = n.start() - (t.rfind("\n", 0, n.start()) + 1)
        fim = t.rfind("\n", 0, n.start())
        for _ in range(4):
            if fim <= 0:
                break
            inicio = t.rfind("\n", 0, fim) + 1
            for aberta in re.finditer(r"(?<![0-9A-Z])[A-Z]{2,5}(?:-[A-Z]{2,5})+-(?=\s|$)", t[inicio:fim]):
                if abs(aberta.start() - coluna) <= 4:
                    return inicio + aberta.start() if aberta.group() == m.group(1) + "-" else None
            fim = inicio - 1
    return None


def _acha_codigo(valor: str, texto: str) -> bool:
    alvo = _codigo(valor)
    if not alvo:
        return False
    padrao = re.compile(rf"(?<![0-9A-Z]){re.escape(alvo)}(?![0-9A-Z])")
    return any(padrao.search(re.sub(r"[^0-9A-Z]+", " ", t)) or padrao.search(t) for t in _textos_de_codigo(texto)) \
        or _processo_partido(valor, texto) is not None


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


# Leitor por coluna (23/12/2026, regra de leitura da responsável): a página do Diário tem duas colunas; lê-se a da esquerda
# de cima a baixo e depois a da direita. O Tesseract escolhe os blocos sozinho e às vezes mistura as duas; aqui a imagem é
# cortada no vão do meio ANTES de ler, então uma linha da direita nunca cai debaixo de um título da esquerda.
COLUNA = "ocr_coluna"
_TINTA_NO_VAO = 0.04            # mais que isso de linhas com tinta no vão: há tabela ou título largo; este leitor não opina


def _vao_do_meio(imagem) -> int | None:
    """Coluna de pontos mais limpa entre 44% e 56% da largura, sem contar o cabeçalho e o rodapé do jornal."""
    from PIL import Image
    larg, alt = imagem.size
    x0, x1 = int(larg * 0.44), int(larg * 0.56)
    faixa = imagem.convert("L").crop((x0, int(alt * 0.12), x1, int(alt * 0.95))).point(lambda v: 255 if v < 140 else 0)
    altura = min(faixa.size[1], 700)
    faixa = faixa.resize((faixa.size[0], altura), Image.BOX).point(lambda v: 255 if v > 25 else 0)
    medias = list(faixa.resize((faixa.size[0], 1), Image.BOX).tobytes())
    folga = max(2, larg // 400)                     # um vão, não um risco: a vizinhança também tem de estar limpa
    notas = [max(medias[max(0, i - folga):i + folga + 1]) for i in range(len(medias))]
    menor = min(notas)
    if menor > 255 * _TINTA_NO_VAO:
        return None
    limpos = [i for i, n in enumerate(notas) if n == menor]
    return x0 + min(limpos, key=lambda i: abs(x0 + i - larg / 2))


def _ocr_coluna(caminho: Path, numero: int) -> str:
    imagem = _imagem(caminho, numero)
    meio = _vao_do_meio(imagem)
    if meio is None:
        return ""
    larg, alt = imagem.size
    return "\n".join(ocr_pagina(imagem.crop(c), "--psm 4") for c in ((0, 0, meio, alt), (meio, 0, larg, alt)))


LEITORES_TEXTO = {"pypdf": _pypdf, "pdfium": _pdfium, "pdftotext": _pdftotext}


def ler_independente(caminho: Path, numero: int, pagina_ocr: bool, usar_ocr: bool) -> tuple[dict[str, str], dict[str, str]]:
    """Devolve ({leitor: texto}, {leitor: erro}). Leitor que falha não vota (nem a favor nem contra)."""
    textos, erros = {}, {}
    leitores = dict(LEITORES_TEXTO)
    if usar_ocr:
        leitores["ocr"] = _ocr
        if pagina_ocr:
            leitores["ocr_psm4"] = lambda c, n: _ocr(c, n, "--psm 4")
            leitores[COLUNA] = _ocr_coluna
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


def niveis_vistos(decisao: dict, textos: dict[str, str]) -> dict[str, list[str]]:
    """{leitor: [nível anterior, nível novo]} de quem mostrou os dois na linha da matrícula. Só para pulo de nível (D-58)."""
    from . import regra_niveis
    try:
        det = json.loads(decisao.get("detalhe") or "{}") or {}
    except ValueError:
        return {}
    if not regra_niveis.pulo_para_cima(det.get("nivel_anterior"), det.get("nivel_atual")):
        return {}
    lidos = {n: regra_niveis.niveis_na_linha(t, decisao.get("matricula") or "") for n, t in textos.items()}
    return {n: list(v) for n, v in lidos.items() if v}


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


# O número impresso fora do padrão ("22032387-9", anterior ao PBDOC; "SAD-PSE-202600189", sem a barra) fica guardado como foi
# impresso, só para conferir: nunca vira processo nem é completado (24/12/2026).
_DOC = ("COALESCE(json_extract(d.detalhe, '$.numero_documento_impresso'), CASE WHEN json_type(d.detalhe, '$.processo_impresso') "
        "= 'object' THEN json_extract(d.detalhe, '$.processo_impresso.texto') END)")
_SELECAO = (f"SELECT d.id, d.sha256, d.pagina, d.processo, {_DOC} AS documento, d.matricula, d.servidor, g.texto AS texto_principal, g.metodo, "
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
                if not (d["processo"] or "").strip() and d["documento"]:
                    d["processo"] = d["documento"]             # só para conferir; na base o documento nunca vira processo
                    if d["id"] in regras:
                        sobra = [m for m in regras[d["id"]] if m != "processo ausente"]
                        regras = {**regras, d["id"]: sobra} if sobra else {k: v for k, v in regras.items() if k != d["id"]}
                textos = dict(cache[chave][0])
                coluna = textos.pop(COLUNA, None)      # não entra na votação comum: só desempata, pelas regras de `_so_faltou_o_psm4`
                situacao, div = votar(d, d["texto_principal"] or "", textos)
                if d["id"] in regras:
                    div["regras"] = regras[d["id"]]
                    if situacao == "CONFIRMADA":
                        situacao = "ALERTA"
                nomes = ["leitor_principal", *textos]
                leitores_usados.update(textos.keys())
                vistas = {n: resenha_vista(t, d["processo"] or "", d["matricula"] or "") for n, t in
                          {"leitor_principal": d["texto_principal"] or "", **textos}.items()}
                vistas = _recuperar_vistas(caminho, d, vistas, div, nomes, falhas)
                if coluna is not None:
                    vistas[COLUNA] = resenha_vista(coluna, d["processo"] or "", d["matricula"] or "")
                    vistas[COLUNA + "_achou"] = [c for c in CAMPOS if (d[c] or "").strip() and achar(c, d[c], coluna)]
                niveis = niveis_vistos(d, cache[chave][0])
                if niveis:
                    vistas["niveis_vistos"] = niveis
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
        na_linha = olhar_retidas(banco.con, acervo) if usar_ocr else 0
        if usar_ocr:
            medir_pulos(banco.con, acervo)
        na_lupa = {}
        if usar_ocr:
            from . import lupa_celula
            presas = {r[0] for r in banco.con.execute("SELECT id FROM decisao WHERE vigente = 1")} - (confirmadas(pasta / "observatorio.sqlite3") or set())
            na_lupa = lupa_celula.examinar(banco.con, acervo, presas, VERSAO, lambda: alertas_por_decisao(pasta / "observatorio.sqlite3"), avisos.avisar)
            if na_lupa["republicacoes_corrigidas"]:            # o nome certo da republicada pode ligar a correção à original (372 e 506/2026)
                from ..gerencias.gediv import republicacao_pares
                republicacao_pares.vincular(pasta / "observatorio.sqlite3")
        totais = dict(banco.con.execute("SELECT COALESCE(ia_situacao, situacao), COUNT(*) FROM consenso "
                                        "GROUP BY 1").fetchall())
        por_campo, por_leitor = _resumo_divergencias(banco.con)
    finally:
        banco.fechar()
    return {"conferidas_agora": sum(contagem.values()), "resultado_agora": dict(contagem),
            "ocr_na_conferencia": usar_ocr, "achadas_pelo_leitor_por_linha": na_linha, "lupa_por_celula": na_lupa, "leituras_por_leitor": dict(leitores_usados),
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
# "RESENHA RESENHA Nº Nº 408/2026 408/2026" (DOE de 19/08/2026): a camada do PDF grava em dobro o título em negrito.
_PAT_REF_RESENHA = re.compile(r"RESENHA\s*(?:RESENHA\s*)?(?:N(?:[O°.]|0(?=[\s.:°]))*\s*){0,2}[:;]?\s*(\d{1,5})\s*/{1,2}\s*(20\d{2})")


@lru_cache(maxsize=64)
def _pagina_em_maiusculas(texto: str) -> str:
    """C33: número de resenha impresso com erro ("4-2027") é lido por todos com a mesma regra do classificador."""
    return com_numeros_no_padrao(_maiusculo(texto), _PAT_REF_RESENHA)


def _num_resenha(texto: str | None) -> str:
    m = re.search(r"(\d{1,5})\s*/\s*(20\d{2})", texto or "")
    return f"{int(m.group(1))}/{m.group(2)}" if m else ""


def _todas(alvo: str, texto: str) -> list[int]:
    saida, k = [], texto.find(alvo) if alvo else -1
    while k >= 0:
        saida.append(k)
        k = texto.find(alvo, k + 1)
    return saida


def resenhas_na_pagina(texto: str, processo: str, matricula: str = "") -> tuple[list[str], list[str], bool]:
    """(resenhas citadas antes do processo, depois dele, processo achado) no texto da página.
    Nas tabelas da Polícia Civil o mesmo Nº do Documento se repete em todas as linhas, às vezes em várias resenhas da página (329 a
    335/2026, DOE de 11/06/2026): vale a repetição mais perto da matrícula. Sem ela, só se todas estiverem na mesma resenha."""
    t = _pagina_em_maiusculas(texto or "")
    alvo = _codigo(processo or "")
    compacto, mapa = [], []
    for pos, c in enumerate(t):
        if c.isalnum():
            compacto.append(c)
            mapa.append(pos)
    cab = [(f"{int(m.group(1))}/{m.group(2)}", m.start()) for m in _PAT_REF_RESENHA.finditer(t)]
    junto = "".join(compacto)
    vezes = _todas(alvo, junto)
    pos_proc = mapa[vezes[0]] if vezes else _processo_partido(processo or "", texto or "") if alvo else None
    if len({sum(p < mapa[k] for _, p in cab) for k in vezes}) > 1 and matricula:
        perto = [(abs(m - k), k) for m in _todas(_codigo(matricula), junto) for k in vezes]
        pos_proc = mapa[min(perto)[1]] if perto else None
    elif len(vezes) > 1 and matricula and "OFI" in alvo and _codigo(matricula) not in junto:
        # O documento é da tabela inteira, não da pessoa. Quem não achou a matrícula não achou a linha: nem confirma nem desmente a
        # resenha (547 e 548/2026, DOE de 09/10/2026: a leitura só enxergou a tabela da 547 e punia as linhas da 548).
        pos_proc = None
    if pos_proc is None:
        return [], [n for n, _ in cab], False
    return [n for n, p in cab if p < pos_proc], [n for n, p in cab if p > pos_proc], True


def resenha_coerente(numero_ato: str, pagina_ato: int, pagina_linha: int, metodo: str | None, texto: str,
                     processo: str, matricula: str = "") -> bool:
    """Trava do nº da resenha (D-45). A linha só vai ao painel se a página mostrar, sem ambiguidade, que ela está
    dentro da resenha gravada:
    - o processo é achado no texto da página;
    - a última resenha citada ANTES do processo é a gravada (ou, numa página de continuação, nenhuma outra aparece antes);
    - em página lida por OCR, as resenhas da página têm de aparecer em ordem crescente: fora de ordem é sinal de
      colunas embaralhadas na leitura (caso real 214/2026: 232, 175, 204, 214), e aí não dá para saber a resenha."""
    alvo = _num_resenha(numero_ato)
    antes, depois, achado = resenhas_na_pagina(texto, processo, matricula)
    if not achado or not alvo:
        return False
    if "OCR" in (metodo or "").upper():
        chaves = [(int(n.split("/")[1]), int(n.split("/")[0])) for n in antes + depois]
        if any(b < a for a, b in zip(chaves, chaves[1:])):
            return False
    if antes:
        return antes[-1] == alvo
    return int(pagina_linha) > int(pagina_ato)


def resenha_vista(texto: str, processo: str, matricula: str = "") -> str:
    """Em que resenha ESTE texto põe o processo: "N/AAAA" (a última citada antes dele), "INICIO" (achado antes de
    qualquer resenha, ou seja, continuação da página anterior) ou "" (processo não achado)."""
    antes, _, achado = resenhas_na_pagina(texto or "", processo or "", matricula or "")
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


_NUMERO_REPETIDO = "mesmo número de resenha em outra data"


def _sem_regra(div: dict, regra: str) -> dict:
    if not isinstance(div, dict) or regra not in (div.get("regras") or []):
        return div
    resto = [r for r in div["regras"] if r != regra]
    return {**{c: v for c, v in div.items() if c != "regras"}, **({"regras": resto} if resto else {})}


def numero_provado(vistas: dict, numero_ato: str, metodo_pagina: str | None) -> bool:
    """26/12/2026. O mesmo número em outra data pode ser número mal lido, ou outra resenha: há mais de uma numeração (44, 158, 294 e
    outras de 2026). O número está provado quando o texto do PDF e a imagem da página o mostram. Página sem texto no PDF só tem a imagem:
    aí a página inteira, a leitura por coluna e o título recortado logo acima da tabela têm de mostrar o mesmo número."""
    alvo = _num_resenha(numero_ato)
    if not alvo or not isinstance(vistas, dict) or vistas.get("leitor_principal") != alvo:
        return False
    titulo = any((vistas.get(n) or {}).get("resenha") == alvo for n in ("linha", "lupa"))
    na_imagem = (vistas.get("ocr") == alvo, vistas.get(COLUNA) == alvo, titulo)
    no_texto = "OCR" not in (metodo_pagina or "OCR").upper() or any(vistas.get(n) == alvo for n in CAMADA_DE_TEXTO)
    return any(na_imagem) if no_texto else all(na_imagem)


def _com_numero_provado(con, vistas: dict) -> set[str]:
    """Decisões que levam o alerta do número repetido e são de um ato com o número provado em alguma linha dele: o título é um só. Se cada
    linha pertence mesmo ao ato, quem confere continua sendo a trava do nº da resenha (``_barradas_pela_resenha``)."""
    com_alerta = {r["decisao_id"] for r in (dict(zip(("decisao_id", "divergencias"), r)) for r in con.execute(
        "SELECT decisao_id, divergencias FROM consenso WHERE versao = ?", (VERSAO,)))
        if _NUMERO_REPETIDO in _regras_guardadas(r) or _NUMERO_REPETIDO in ((vistas.get(r["decisao_id"], {}).get("lupa") or {}).get("regras") or [])}
    if not com_alerta:
        return set()
    linhas = con.execute("SELECT d.id, d.ato_id, a.numero, p.metodo FROM decisao d JOIN ato a ON a.id = d.ato_id "
                         "LEFT JOIN pagina p ON p.sha256 = d.sha256 AND p.numero = d.pagina WHERE d.vigente = 1").fetchall()
    provados = {ato for i, ato, numero, metodo in linhas if numero_provado(vistas.get(i, {}), numero or "", metodo)}
    return {i for i, ato, _, _ in linhas if ato in provados and i in com_alerta}


def resenha_por_duas_fontes(vistas: dict, numero_ato: str, pagina_ato: int, pagina_linha: int) -> bool:
    alvo = _num_resenha(numero_ato)
    if not alvo or not isinstance(vistas, dict):
        return False

    def bate(v) -> bool:
        return v == alvo or (v == "INICIO" and int(pagina_linha or 0) > int(pagina_ato or 0))

    camada = [vistas[n] for n in CAMADA_DE_TEXTO if vistas.get(n)]
    if not bate(vistas.get("leitor_principal", "")) or not all(bate(v) for v in camada):
        return False
    imagem, coluna = bate(vistas.get("ocr", "")), bate(vistas.get(COLUNA, ""))
    # 23/12/2026: tabela que é imagem não tem camada de texto. A segunda prova passa a ser o leitor por coluna, que corta a
    # página no vão antes de ler: a ordem dele não depende do Tesseract. Sem camada, os três têm de concordar; com camada,
    # a imagem pode ser provada por qualquer um dos dois.
    return (imagem or coluna) if camada else (imagem and coluna)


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


# O que a tabela imprime no lugar do processo. "Nº do Documento" (SDS-OFI, resenhas da Polícia Civil) é uma variação do número
# do processo (regra da responsável, 22/12/2026): serve para achar a linha na página e é conferido pelos mesmos leitores.
_IMPRESSO = f"COALESCE(NULLIF(d.processo, ''), {_DOC})"


def resenha_pela_linha(vistas: dict, numero_ato: str, pagina_ato: int, pagina_linha: int, irma_vista: bool = False) -> bool:
    """24/12/2026. O leitor por linha achou o título impresso logo acima da tabela, na coluna do jornal, e ele é o da resenha gravada.
    Vale com o leitor principal de acordo e mais uma prova: a imagem inteira, o leitor por coluna, as duas camadas de texto, ou outra
    linha da mesma tabela já vista na resenha (``irma_vista``). A camada de texto que discorda sozinha não barra: o PDF é gravado
    na ordem em que foi montado, não na ordem de leitura (029/2026 de 13/01, 061/2026 de 07/02)."""
    alvo = _num_resenha(numero_ato)
    linha = (vistas or {}).get("linha") or {}
    lupa = (vistas or {}).get("lupa") or {}

    def bate(v) -> bool:
        return bool(alvo) and (v == alvo or (v == "INICIO" and int(pagina_linha or 0) > int(pagina_ato or 0)))

    if {"impresso", "matricula", "servidor"} <= (lupa.get("campos") or {}).keys() and bate(lupa.get("resenha")) and \
            (lupa.get("documento_repetido") or all(bate(v) for v in (vistas.get(n) for n in ("leitor_principal", *CAMADA_DE_TEXTO)) if v)):
        return True          # a linha provada por dois motores e o título visto logo acima da tabela dela; nenhum leitor de texto desmente
        # (com o mesmo documento em duas tabelas da página, o que eles viram pode ser a outra)
    if not bate(vistas.get("leitor_principal")):
        return False
    inteira = len(linha.get("achou") or []) == 2 and all(set(a) == set(CAMPOS) for a in linha["achou"])
    if not linha.get("resenha"):
        # Tabela que continua na outra coluna, sem título em cima (426/2026, DOE de 08/08/2026): o leitor por linha não opina. Valem
        # a imagem inteira e outra linha da mesma tabela, já vista na resenha, se o leitor por coluna não disser outra.
        return inteira and irma_vista and bate(vistas.get("ocr")) and not vistas.get(COLUNA)
    if not bate(linha["resenha"]):
        return False
    if inteira and not any(vistas.get(n) for n in ("ocr", COLUNA, *CAMADA_DE_TEXTO)):
        # Ninguém mais achou a linha na página (letra pequena): ninguém desmente o título visto logo acima dela (238/2026, 09/06/2026).
        return True
    return bate(vistas.get("ocr")) or bate(vistas.get(COLUNA)) or all(bate(vistas.get(n)) for n in CAMADA_DE_TEXTO) or irma_vista


def _barradas_pela_resenha(con, ids: set[str]) -> set[str]:
    barradas = set()
    vistas = None
    irmas: set[tuple] = set()
    for i, ato, numero, pag_ato, pag, metodo, texto, processo, matricula in con.execute(
            f"SELECT d.id, d.ato_id, a.numero, a.pagina, d.pagina, g.metodo, g.texto, {_IMPRESSO}, d.matricula FROM decisao d "
            "JOIN ato a ON a.id = d.ato_id LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
            "WHERE d.vigente = 1"):
        if i in ids and not resenha_coerente(numero or "", pag_ato or 0, pag or 0, metodo, texto or "", processo or "", matricula or ""):
            if vistas is None:
                vistas = _vistas(con)
                irmas = {(a, p) for j, a, p, n in con.execute(
                    "SELECT d.id, d.ato_id, d.pagina, a.numero FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1")
                    if _num_resenha(n) and _num_resenha(n) in (vistas.get(j, {}).get("ocr"), vistas.get(j, {}).get(COLUNA))}
                # A tabela que abre a página, sem título, é a mesma da página anterior (546/2026, DOE de 09/10/2026).
                irmas |= {(a, p + 1) for a, p in irmas}
            if not resenha_por_duas_fontes(vistas.get(i, {}), numero or "", pag_ato or 0, pag or 0) \
                    and not resenha_pela_linha(vistas.get(i, {}), numero or "", pag_ato or 0, pag or 0, (ato, pag) in irmas):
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
# 8d91900ea316bfef4628 (nome e cargo) saiu daqui em 24/12/2026, com o sim da responsável, SÓ NO TESTE: o leitor passou a ler certo e
# a conferência na imagem confirmou (D-61). Onde a planilha com o "Não" dela estiver na pasta de dados, a linha continua fora.
# As outras quatro (processo da 132, nº da resenha em duas da 214, cargo da 373) saíram no mesmo dia, também com o sim dela e SÓ NO TESTE:
# os dois motores de OCR leram as células e o título iguais ao gravado (D-63). A lista fica, vazia, para um novo "Não" ter onde entrar.
REJEITADAS_NO_GABARITO: frozenset[str] = frozenset()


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

def sem_o_alerta_de_nome_comprido(div: dict, nomes: list) -> dict:
    """"Nome com palavras coladas" é uma suspeita: palavra de 12 letras ou mais. Quando a imagem e outra leitura mostram o nome com
    os mesmos espaços, a palavra é comprida mesmo ("HILBERLANDIO"), e o alerta cai. Os outros alertas ficam."""
    aviso = "nome com palavras coladas"
    if not isinstance(div, dict) or aviso not in (div.get("regras") or []):
        return div
    falhas = set(div.get("servidor") or [])
    viram = [n for n in nomes if n not in falhas]
    if not {"leitor_principal", "ocr"} <= set(viram) or not ("ocr_psm4" in viram or sum(n in viram for n in LEITORES_TEXTO) >= 2):
        return div
    return _sem_regra(div, aviso)


def _so_faltou_o_psm4(div: dict, nomes: list, metodo_pagina: str | None, vistas: dict, matricula: str = "") -> bool:
    """23/12/2026. O psm 4 lê a página inteira como UMA coluna: não achar um valor nele não desmente ninguém. A linha passa sem
    ele quando os valores têm duas origens independentes:
    - texto do PDF (dois ou mais leitores) E imagem (ocr), além do leitor principal; ou
    - em tabela que é imagem (nenhum leitor de texto a enxerga), imagem inteira E leitor por coluna, além do principal.
    A matrícula que só as leituras de imagem não acharam passa pelo texto do PDF quando o dígito verificador dela confere (o
    Tesseract troca algarismo em corpo pequeno; uma troca de fonte no PDF não fecharia a conta).
    Campo ausente, alerta de regra ou qualquer outro leitor sem achar: continua retida."""
    if not isinstance(div, dict) or not div or not isinstance(nomes, list) or any(c not in CAMPOS for c in div):
        return False
    texto = [n for n in LEITORES_TEXTO if n in nomes]
    if not {"leitor_principal", "ocr", "ocr_psm4"} <= set(nomes):
        return False
    resto = [set(f) - {"ocr_psm4"} for f in div.values()]
    if len(texto) >= 2 and not any(resto):
        return True
    if len(texto) >= 2 and all(not (set(f) - {"ocr_psm4"}) or (c == "matricula" and set(f) <= {"ocr", "ocr_psm4"}) for c, f in div.items()):
        from .csv_diario import digito_matricula_ok
        return digito_matricula_ok(matricula) is True
    if "OCR" not in (metodo_pagina or "").upper() or set(vistas.get(COLUNA + "_achou") or ()) != set(CAMPOS):
        return False
    return all(f <= set(texto) for f in resto)


_TABELA_DEPOIS_DO_FECHO = re.compile(r"tabela foi impressa depois do PUBLIQUE-SE", re.I)
_CONTINUIDADE = re.compile(r"continuidade duvidosa|ato continua at[ée] a p[áa]gina", re.I)
# Dúvidas sobre onde o ato TERMINA: não alcançam a linha que está debaixo do título dele, na mesma página (352 e 372/2026).
_DEBAIXO_DO_TITULO = re.compile("|".join((_TABELA_DEPOIS_DO_FECHO.pattern, _CONTINUIDADE.pattern, r"ato sem t[ée]rmino reconhecido",
                                          r"encerrado em um cabe[çc]alho de outra unidade")), re.I)


def vista_na_linha(div: dict, nomes: list, vistas: dict, matricula: str, pendencias_do_ato: list = (), documento: str = "",
                   texto_principal: str = "", nome: str = "", numero_ato: str = "") -> bool:
    """24/12/2026. A linha foi achada na imagem, ampliada e lida duas vezes, com os três valores juntos (``olhar_linha``). Cada valor
    precisa de duas leituras da imagem, ao menos uma delas na linha ampliada; a matrícula, também do dígito verificador.
    O leitor principal tem de concordar. Alerta de regra segura, menos três, que a própria linha responde:
    - continuidade, quando a tabela abre a página seguinte ou quando a linha está debaixo do título da própria resenha;
    - tabela impressa depois do PUBLIQUE-SE, quando o título logo acima dela é o da resenha gravada (115/2026, DOE de 04/03/2026);
    - mesmo processo com outra matrícula, quando as DUAS leituras mostram processo, matrícula e nome juntos: o Diário imprimiu assim
      (136/2026, DOE de 06/03/2026). As duas decisões ficam, e nenhum número é corrigido."""
    linha = (vistas or {}).get("linha") or {}
    achou = linha.get("achou") or []
    if len(achou) != 2 or not isinstance(div, dict) or not isinstance(nomes, list):
        return False
    from .csv_diario import digito_matricula_ok, pendencia_informativa
    if digito_matricula_ok(matricula) is not True:
        return False
    regras = set(div.get("regras") or [])
    if documento:
        regras.discard("processo ausente")
    if all(set(a) == set(CAMPOS) for a in achou):
        regras.discard("mesmo processo com outra matrícula")
    explica = _CONTINUIDADE if linha.get("resenha") == "INICIO" else \
        _DEBAIXO_DO_TITULO if linha.get("resenha") and linha["resenha"] == _num_resenha(numero_ato) else None
    if regras == {"pendência do classificador"} and explica:
        pesam = [p for p in pendencias_do_ato if not pendencia_informativa(p)]
        if pesam and all(explica.search(p) for p in pesam):
            regras = set()
    if regras or any(c not in CAMPOS and c != "regras" for c in div):
        return False
    # Tabela em figura: nenhum leitor do texto do PDF enxerga a linha. O espaço que a página inteira perdeu vale quando as duas
    # leituras da linha ampliada o mostram (213/2026, DOE de 18/04/2026).
    em_figura = set(LEITORES_TEXTO) <= set(div.get("processo") or ()) and all("servidor" in a for a in achou)
    for campo in CAMPOS:
        falhas = set(div.get(campo) or [])
        if "ausente" in falhas and not (campo == "processo" and documento):
            return False
        if "leitor_principal" in falhas and not (campo == "servidor" and (
                _so_o_espaco(nome, texto_principal, falhas, nomes) or (em_figura and _mesmas_letras(nome, texto_principal)))):
            return False
        na_linha = sum(campo in a for a in achou)
        outras = 0 if "ausente" in falhas else sum(n in nomes and n not in falhas for n in ("ocr", "ocr_psm4"))
        outras += campo in (vistas.get(COLUNA + "_achou") or ())
        # Os três leitores do texto do PDF valem uma leitura a mais: a letra é nativa e a imagem só falhou em uma das ampliações
        # (456/2026, DOE de 10/09/2026). Ao menos uma leitura da linha ampliada continua obrigatória.
        outras += "ausente" not in falhas and all(n in nomes and n not in falhas for n in LEITORES_TEXTO)
        if not na_linha or na_linha + outras < 2:
            return False
    return True


def _mesmas_letras(nome: str, texto_principal: str) -> bool:
    return bool(_palavras(nome)) and _palavras(nome).replace(" ", "") in _palavras(texto_principal).replace(" ", "")


def _so_o_espaco(nome: str, texto_principal: str, falhas: set, nomes: list) -> bool:
    """O leitor principal tem as mesmas letras do nome, só sem o espaço, e dois leitores do texto do PDF mostram o espaço."""
    return _mesmas_letras(nome, texto_principal) and sum(n in nomes and n not in falhas for n in LEITORES_TEXTO) >= 2


def _vistas_na_linha(con, vistas: dict, fora: set[str], numero_ok: set[str] = frozenset()) -> set[str]:
    com = {i for i, v in vistas.items() if (v.get("linha") or {}).get("achou")} - fora
    saida = set()
    for r in con.execute(f"SELECT d.id, c.divergencias, c.leitores, d.matricula, a.pendencias, {_DOC}, g.texto, d.servidor, a.numero "
                         "FROM consenso c JOIN decisao d ON d.id = c.decisao_id JOIN ato a ON a.id = d.ato_id "
                         "LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
                         f"WHERE c.versao = ? AND {_SEM_VEREDITO} AND d.vigente = 1", (VERSAO,)) if com else ():
        if r[0] not in com:
            continue
        try:
            leituras, div = json.loads(r[2] or "[]"), json.loads(r[1] or "{}")
            div = _sem_regra(div, _NUMERO_REPETIDO) if r[0] in numero_ok else div
            ok = vista_na_linha(sem_o_alerta_de_nome_comprido(div, leituras), leituras, vistas[r[0]], r[3] or "",
                                json.loads(r[4] or "[]"), r[5] or "", r[6] or "", r[7] or "", r[8] or "")
        except ValueError:
            continue
        if ok:
            saida.add(r[0])
    return saida


def _vistas_na_lupa(con, vistas: dict, fora: set[str], numero_ok: set[str] = frozenset()) -> set[str]:
    """Provadas pelo segundo motor de OCR, célula por célula (``lupa_celula``)."""
    from ..gerencias.gediv.republicacao_pares import _como_impressa
    from . import lupa_celula
    com = {i for i, v in vistas.items() if (v.get("lupa") or {}).get("campos")} - fora
    saida = set()
    for r in con.execute(f"SELECT d.id, {_IMPRESSO}, d.matricula, d.servidor, d.detalhe, {_DOC}, a.numero, a.modalidade, d.resultado, a.pendencias "
                         "FROM consenso c JOIN decisao d ON d.id = c.decisao_id JOIN ato a ON a.id = d.ato_id "
                         f"WHERE c.versao = ? AND {_SEM_VEREDITO} AND d.vigente = 1 AND a.natureza = 'ORIGINAL'", (VERSAO,)) if com else ():
        if r[0] in com:
            det, lupa = _como_impressa(json.loads(r[4] or "{}") or {}), vistas[r[0]]["lupa"]      # a lupa viu a célula da original
            lupa = _sem_regra(lupa, _NUMERO_REPETIDO) if r[0] in numero_ok else lupa
            linha = {**{c: det.get(c) for c in ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior")}, "impresso": r[1],
                     "matricula": r[2], "servidor": r[3], "documento": r[5], "numero": _num_resenha(r[6]), "modalidade": r[7], "resultado": r[8]}
            explica = _CONTINUIDADE if lupa.get("resenha") == "INICIO" else \
                _DEBAIXO_DO_TITULO if lupa.get("resenha") and lupa["resenha"] == linha["numero"] else None
            if lupa_celula.confirma(lupa, linha, json.loads(r[9] or "[]"), explica):
                saida.add(r[0])
    return saida


_PAGINAS_POR_VEZ = 20          # perto de 20 segundos por página; o resto fica para a próxima rotina


def olhar_retidas(con, acervo, limite: int | None = None) -> int:
    """Segunda olhada nas que ficaram retidas e ainda não passaram pelo leitor por linha, das publicações mais novas para as antigas.
    Devolve quantas linhas localizou. Página com erro fica como estava."""
    from . import olhar_linha
    limite = int(os.environ.get("GEDIV_LINHA_PAGINAS", _PAGINAS_POR_VEZ)) if limite is None else limite
    ids, _, _ = _avaliar(con)
    prontas = ids - _barradas_pela_resenha(con, ids)
    paginas: dict[tuple, list[dict]] = {}
    vistas = {}
    for r in con.execute(f"SELECT d.id, d.sha256, d.pagina, {_IMPRESSO}, d.matricula, d.servidor, c.resenhas FROM decisao d "
                         "JOIN ato a ON a.id = d.ato_id JOIN consenso c ON c.decisao_id = d.id WHERE a.gerencia = 'GEDIV' "
                         "AND d.vigente = 1 AND c.versao = ? AND c.situacao IN ('CONFIRMADA', 'DIVERGENTE', 'INCOMPLETA', 'ALERTA') "
                         "ORDER BY a.data_publicacao DESC, d.sha256, d.pagina", (VERSAO,)).fetchall():
        if r[0] in prontas:
            continue
        try:
            v = json.loads(r[6] or "{}")
        except ValueError:
            continue
        if "linha" in v:
            continue
        vistas[r[0]] = v
        paginas.setdefault((r[1], r[2]), []).append(dict(id=r[0], processo=r[3], matricula=r[4], servidor=r[5]))
    achadas = 0
    for (sha, numero), linhas in list(paginas.items())[:limite]:
        caminho = acervo.caminho(sha)
        if not caminho.is_file():
            continue
        try:
            lido = olhar_linha.olhar(caminho, int(numero), linhas)
        except Exception as erro:              # sem Tesseract, página corrompida: a linha continua retida
            avisos.avisar(f"leitor por linha não rodou numa página: {type(erro).__name__}")
            continue
        achadas += len(lido)
        with con:
            for d in linhas:
                con.execute("UPDATE consenso SET resenhas = ? WHERE decisao_id = ?",
                            (json.dumps({**vistas[d["id"]], "linha": lido.get(d["id"])}), d["id"]))
    return achadas


def _linhas_pela_chave(pagina, numero: int) -> list[str]:
    """Linhas de tabela em fonte trocada, lidas pela chave que as OUTRAS linhas ensinam (``leitura/chave_da_fonte``). Só na página que tem
    letra sem mapa."""
    from ..leitura import chave_da_fonte, leitor, ocr
    if not any(chave_da_fonte.SEM_LETRA.search(c["text"]) for c in pagina.chars):
        return []
    with chave_da_fonte.provas() as provadas:
        try:
            leitor._ler_uma_pagina(numero, pagina)
        except Exception as erro:                  # sem a segunda leitura o pulo continua segurado
            avisos.avisar(f"a chave da fonte não rodou numa página: {type(erro).__name__}")
            return []
        finally:
            ocr.iniciar_arquivo()
            ocr.iniciar_pagina()
    return provadas


def niveis_pela_medida(de, para, vistos) -> tuple[str, str] | None:
    """Os níveis impressos, quando o gravado perdeu ou ganhou uma haste (389/2026, DOE de 10/07/2026: "III" gravado "II"). Precisa do desenho da
    célula, igual em duas resoluções, e de outro leitor da imagem com os mesmos dois níveis; ninguém pode ter visto outros. Só entre
    I, II e III: nada é deduzido da regra de progressão."""
    pares = [tuple(v) for v in (vistos or {}).values() if isinstance(v, (list, tuple)) and len(v) == 2]
    if "celula" not in (vistos or {}) or len(pares) < 2 or len(set(pares)) != 1:
        return None
    hastes = {"I", "II", "III"}
    mudou = [(a, b) for a, b in zip((de, para), pares[0]) if a != b]
    return pares[0] if mudou and all({a, b} <= hastes for a, b in mudou) else None


def medir_pulos(con, acervo) -> int:
    """Pulo de nível que as leituras da página não confirmaram: mede os dois níveis na célula da própria linha, uma vez só."""
    import pdfplumber
    from ..leitura import ocr, releitura_celula
    from . import regra_niveis
    paginas: dict[tuple, list] = {}
    for i, sha, numero, processo, matricula, detalhe, bruto in con.execute(
            f"SELECT d.id, d.sha256, d.pagina, {_IMPRESSO}, d.matricula, d.detalhe, c.resenhas FROM decisao d JOIN ato a ON a.id = d.ato_id "
            "JOIN consenso c ON c.decisao_id = d.id WHERE a.gerencia = 'GEDIV' AND d.vigente = 1 AND a.modalidade = 'HORIZONTAL' "
            "AND d.resultado = 'DEFERIDO' AND c.versao = ?", (VERSAO,)).fetchall():
        try:
            det, vistas = json.loads(detalhe or "{}") or {}, json.loads(bruto or "{}") or {}
        except ValueError:
            continue
        de, para, vistos = det.get("nivel_anterior"), det.get("nivel_atual"), vistas.get("niveis_vistos") or {}
        if regra_niveis.pulo_para_cima(de, para) and not vistas.get("celula_medida") and not regra_niveis.leituras_concordam(de, para, vistos):
            paginas.setdefault((sha, int(numero)), []).append((i, processo, matricula, det, vistas))
    medidas = 0
    for (sha, numero), linhas in paginas.items():
        caminho = acervo.caminho(sha)
        if not caminho.is_file():
            continue
        cache: dict = {}
        ocr.iniciar_arquivo()
        ocr.iniciar_pagina()
        with pdfplumber.open(caminho) as pdf:
            provadas = _linhas_pela_chave(pdf.pages[numero - 1], numero)
            for i, processo, matricula, det, vistas in linhas:
                try:
                    lidos = releitura_celula.niveis_na_celula(pdf.pages[numero - 1], processo, matricula, det, cache, f"{sha}|{numero}")
                except ocr.OcrEsgotado:
                    break
                da_chave = regra_niveis.niveis_na_linha("\n".join(provadas), matricula or "")
                if da_chave:
                    lidos = {**lidos, "chave_da_fonte": list(da_chave)}
                medidas += bool(lidos)
                novas = {**vistas, "celula_medida": True, "niveis_vistos": {**(vistas.get("niveis_vistos") or {}), **lidos}}
                certos = niveis_pela_medida(det.get("nivel_anterior"), det.get("nivel_atual"), novas["niveis_vistos"])
                with con:
                    con.execute("UPDATE consenso SET resenhas = ? WHERE decisao_id = ?", (json.dumps(novas), i))
                    if certos:
                        corrigido = {**det, "nivel_anterior": certos[0], "nivel_atual": certos[1],
                                     "nivel_corrigido_pela_medida": {"lido_antes": [det.get("nivel_anterior"), det.get("nivel_atual")]},
                                     "observacoes": [o for o in det.get("observacoes") or [] if not str(o).startswith("salto de ")]}
                        con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(corrigido, ensure_ascii=False), i))
    return medidas


_CABECALHO_REPETIDO = re.compile(r"cabe[çc]alho do ato repetido na mesma p[áa]gina", re.I)


def sem_o_aviso_do_cabecalho(div: dict, pendencias_do_ato: list, vistas: dict, numero_ato: str) -> dict:
    """O título saiu duas vezes na página (303/2026, DOE de 04/06/2026). O aviso deixa de segurar a linha quando os quatro leitores que
    enxergam a imagem dizem que ela está debaixo do título da própria resenha. Linha repetida continua presa pela outra trava."""
    from .csv_diario import pendencia_informativa
    pesam = [p for p in pendencias_do_ato if not pendencia_informativa(p)]
    if not isinstance(div, dict) or div.get("regras") != ["pendência do classificador"] or not pesam \
            or not all(_CABECALHO_REPETIDO.search(p) for p in pesam):
        return div
    alvo = _num_resenha(numero_ato)
    if not alvo or any((vistas or {}).get(n) != alvo for n in ("leitor_principal", "ocr", "ocr_psm4", COLUNA)):
        return div
    return {c: v for c, v in div.items() if c != "regras"}


def _avaliar(con) -> tuple[set[str], set[str], dict[tuple, set[str]]]:
    """(confirmadas antes da trava D-45, soltas só pela regra da leitura inválida, leitores inválidos por página)."""
    ids = {r[0] for r in con.execute(
        "SELECT decisao_id FROM consenso WHERE versao = ? AND (situacao = 'CONFIRMADA' OR ia_situacao = 'CONFIRMADA_REANALISE')",
        (VERSAO,))}
    invalidos, pagina_de = _leitores_invalidos_por_pagina(con)
    vistas = _vistas(con)
    numero_ok = _com_numero_provado(con, vistas)
    soltas, abertas = set(), []
    for decisao_id, situacao, leitores, bruto in con.execute(
            "SELECT decisao_id, situacao, leitores, divergencias FROM consenso WHERE versao = ? AND situacao IN ('DIVERGENTE', 'ALERTA') "
            "AND " + _SEM_VEREDITO, (VERSAO,)):
        try:
            div, nomes = json.loads(bruto or "{}"), json.loads(leitores or "[]")
        except ValueError:
            continue
        if decisao_id in numero_ok:
            div = _sem_regra(div, _NUMERO_REPETIDO)
        if situacao == "ALERTA":                        # todas as leituras concordam: era só o alerta que segurava
            if decisao_id in numero_ok and not div and len(nomes) >= MINIMO_LEITURAS:
                ids.add(decisao_id)
            continue
        abertas.append((decisao_id, nomes, div))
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
    matriculas = dict(con.execute("SELECT id, matricula FROM decisao WHERE vigente = 1")) if metodo else {}
    com_aviso = {i: (n, json.loads(p or "[]")) for i, n, p in con.execute(
        "SELECT d.id, a.numero, a.pendencias FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.pendencias LIKE '%do ato repetido na mesma%'")} \
        if metodo else {}
    for decisao_id, nomes, div in abertas:
        if decisao_id in ids or decisao_id in soltas:
            continue
        if decisao_id in com_aviso:
            numero, avisos_do_ato = com_aviso[decisao_id]
            div = sem_o_aviso_do_cabecalho(div, avisos_do_ato, vistas.get(decisao_id, {}), numero)
        antes, div = div, sem_o_alerta_de_nome_comprido(div, nomes)
        if (antes and not div and len(nomes) >= MINIMO_LEITURAS) or abstem_na_regiao_imagem(div, nomes, metodo.get(decisao_id)) or \
                _so_faltou_o_psm4(div, nomes, metodo.get(decisao_id), vistas.get(decisao_id, {}), matriculas.get(decisao_id, "")):
            soltas.add(decisao_id)
    if metodo:
        soltas |= _vistas_na_linha(con, vistas, ids | soltas, numero_ok)
        soltas |= _vistas_na_lupa(con, vistas, ids | soltas, numero_ok)
    return ids | soltas, soltas, invalidos


def soltas_na_regiao_imagem(banco_caminho: str | Path) -> set[str]:
    """Ids soltos SÓ pela regra da região-imagem (para relatório e conferência por amostra)."""
    with closing(sqlite3.connect(f"file:{Path(banco_caminho).as_posix()}?mode=ro", uri=True)) as con:
        metodo = dict(con.execute("SELECT d.id, p.metodo FROM decisao d JOIN pagina p ON p.sha256 = d.sha256 "
                                  "AND p.numero = d.pagina"))
        out = set()
        for decisao_id, leitores, bruto in con.execute(
                "SELECT decisao_id, leitores, divergencias FROM consenso WHERE versao = ? AND situacao = 'DIVERGENTE' "
                "AND " + _SEM_VEREDITO, (VERSAO,)):
            try:
                if abstem_na_regiao_imagem(json.loads(bruto or "{}"), json.loads(leitores or "[]"), metodo.get(decisao_id)):
                    out.add(decisao_id)
            except ValueError:
                pass
        return out


_CARGO_CORTADO = re.compile(r"\bEDUCACAO BAS(?:ICA)?\.?$")


def _com_campo_pendente(con) -> set[str]:
    """Decisões com campo impresso que o robô avisou não ter lido, ou com o cargo de professor cortado antes do nível.
    A votação olha processo, matrícula e nome; ela pode fechar com a lotação vazia, os dias ilegíveis ou "BAS" no lugar de "BAS III"
    (04/03/2026, resenhas 100 e 124; 05/12/2026, resenha 597). A linha espera a releitura, a prova pela foto ou o SIM da responsável."""
    presas = set()
    for i, cargo, detalhe in con.execute("SELECT id, cargo, detalhe FROM decisao WHERE vigente = 1"):
        avisos = (json.loads(detalhe or "{}") or {}).get("pendencias") or []
        if any(re.search(r"n[ãa]o (?:lid[oa]s?|separad[oa]) com segurança", a) for a in avisos) or _CARGO_CORTADO.search(cargo or ""):
            presas.add(i)
    return presas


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
        # nível I–X (horizontal: só sobe; pulo pede outra leitura, D-58). O que não passa fica fora até ela marcar SIM.
        from . import checagem_painel
        ids -= set(checagem_painel.barradas(banco_caminho)) - set(aprovadas or ()) - prova["saltos"]
        # Regra permanente dela (04/12/2026): nada de "não informado" ou "outros" no painel. Sem classificação
        # completa a decisão fica fora mesmo com SIM, até ser lida ou corrigida por ela na planilha do painel.
        ids -= set(checagem_painel.sem_classificacao(banco_caminho))
        # C34: a trava compara o número gravado com o da página. Resenha impressa sem número legível nunca passaria, nem conferida por ela.
        sem_numero = {r[0] for r in con.execute("SELECT d.id FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.numero = 's/n'")}
        ids -= _barradas_pela_resenha(con, ids) - prova["provadas"] - (sem_numero & set(aprovadas or ()))
        # Republicação sem a original achada não é decisão nova: espera a responsável (DUV-012). Antes ela só ficava de fora por
        # falha de leitura; com o leitor por coluna, passaria (23/12/2026).
        ids -= {r[0] for r in con.execute("SELECT d.id FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.natureza = 'REPUBLICACAO'")} \
            - set(aprovadas or ()) - prova["provadas"]
        ids -= _com_campo_pendente(con) - set(aprovadas or ()) - prova["provadas"]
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
