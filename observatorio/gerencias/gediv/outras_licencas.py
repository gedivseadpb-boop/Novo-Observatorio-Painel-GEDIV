"""Outras licenças (regra da responsável, 18/12/2026): licença maternidade e licença paternidade.

A GEDIV publica essas licenças no DOE dentro de resenhas que também trazem licenças de saúde, mas elas não são de
responsabilidade da GEDIV. Por isso:
- ficam numa contagem própria ("Outras licenças"), separada dos atos da GEDIV;
- não entram no total da GEDIV, não criam subeixo de Tempo de Serviço e não se misturam com saúde, prorrogação de
  saúde, saúde de familiar ou Licença Especial;
- a classificação segue o SUBTÍTULO FÍSICO de cada bloco ("Tipo de Licença => Licença Maternidade"), nunca o cabeçalho
  geral da resenha;
- campos (secretaria, regime, dias, início, término) só são guardados quando impressos na própria linha; datas de início
  e término não substituem a data do Diário.

Entrada: as páginas já lidas e gravadas na base (tabela `pagina`). Saída: tabela `outra_licenca`. Linhas com o subtítulo
certo mas sem a parte final impressa reconhecível (regime, dias e datas) ficam com situação PENDENTE_DE_LEITURA, sem
valores presumidos. Nada aqui altera atos, decisões ou exclusões já gravados.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

from ...leitura import colunas_id
from ...nucleo.banco import normalizar_texto
from .classificador import gerencia_gediv
from .classificador import _quadro_do_expediente as quadro_do_expediente

SUBTIPOS = ("MATERNIDADE", "PATERNIDADE")

# "Nº da Resenha : 004/2026", "RESENHA Nº : 004/2026" ou, por erro de digitação do Diário, "Resenha nº ; 147/2026" (11/03/2026, p. 9)
PAT_RESENHA = re.compile(r"(?:N(?:[O°º.]|0(?=[\s.:°]))*\s*DA\s+RESENHA|RESENHA\s+N(?:[O°º.]|0(?=[\s.:°]))*)\s*[:;]?\s*(\d{1,5})\s*/\s*(20\d{2})")
# O número também sai com espaços entre os algarismos ("1 2 2 / 20 2 6", DOE de 28/02/2026, p. 3): só no cabeçalho "Nº da Resenha".
PAT_RESENHA_ESPACADA = re.compile(r"\bDA\s+RESENHA\s*:?\s*(\d(?: ?\d){0,4}) ?/ ?(2 ?0(?: ?\d){2})\s*$")
PAT_SUBTITULO = re.compile(r"^\W*TIPO\s+DE\s+LICEN[CÇ]A\s*=?>?\s*(.*)$")
PAT_TEM_TABELA = re.compile(r"TIPO\s*DE\s*LICEN")
# Parte final de uma linha da grade: regime, dias e as duas datas, como impressos.
# O regime aparece como sigla (RPPS/RGPS) ou por extenso (ESTATUTARIO, PRESTADOR, COMISSIONADO...), sempre literal.
# Entre os campos, o OCR de grade em imagem pode deixar traços da divisória ("RGPS 20 |28/12/2025", DOE de 09/01/2026).
_SEP = r"[\s|\[\]]+"
_REGIME = r"(?:RPPS|RGPS|CLT|ESTATUTARI[OA]|PRESTADOR(?:A)?|COMISSIONAD[OA]|CELETISTA|EFETIV[OA]|CONTRATAD[OA])"
PAT_CAUDA = re.compile(rf"\b({_REGIME}){_SEP}(\d{{1,3}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}})[\s|\]]*$")
# Linha da grade de que o OCR só deixou "dias + data(s)" (o começo saiu em outra linha ou se perdeu): é linha física
# impressa; conta, PENDENTE_DE_LEITURA, sem nenhum valor presumido (DOE de 09/01/2026, p. 25).
PAT_SO_DIAS_E_DATAS = re.compile(rf"^[\s|\[\](]*\d{{1,3}}{_SEP}\d{{2}}/\d{{2}}/\d{{4}}(?:{_SEP}\d{{2}}/\d{{2}}/\d{{4}})?[\s|\]]*$")
PAT_MATRICULA = re.compile(r"(?<![\w/.-])(\d{3}\.\d{3}-\d|\d{2,3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8})(?![\w/-])")
# Nome em duas linhas na célula: o texto do PDF põe o resto dele entre o regime e os dias ("1234567 RPPS JUNIOR 20 ...",
# DOE de 18/07 e 04/09/2026; COL-048). Só vale com o regime logo depois da matrícula e só palavras, sem outro regime, no meio.
PAT_CAUDA_COM_NOME = re.compile(rf"(?:\d-?\d){_SEP}({_REGIME}){_SEP}(?!{_REGIME}\b)[A-Z']+(?:\s+(?!{_REGIME}\b)[A-Z']+){{0,3}}"
                                rf"{_SEP}(\d{{1,3}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}})[\s|\]]*$")
# Matrícula colada no fim do nome ("COSTA1234567 RGPS 180 ...", DOE de 29/08 e 25/11/2026; COL-047): só com letras antes e
# o regime logo depois. Código de assinatura por cima da célula tem letra no meio e não serve (18/07/2026; COL-046).
PAT_MATRICULA_COLADA = re.compile(rf"(?<=[A-Z]{{3}})(\d{{3}}\.\d{{3}}-\d|\d{{5,7}}-\d|\d{{6,8}})(?={_SEP}{_REGIME}\b)")
PAT_FIM_DO_ATO = re.compile(r"^\W*PUBLIQUE-?\s*SE\b")
# Fim do bloco: cabeçalho de outra secretaria (inclusive quebrado em duas linhas: "Secretaria de Estado" / "da Saúde"),
# portaria, "O SECRETÁRIO..." ou "RESOLVE" — texto corrido de outro ato, não linha da grade.
PAT_OUTRA_SECAO = re.compile(r"^(?:SECRETARIA\s+DE\s+ESTADO(?!\s+DA\s+ADMINISTRACAO)\b|PORTARIA\b|O\s+SECRETARI[OA]\b|RESOLVE\b)")


def subtipo_do_subtitulo(resto_normalizado: str) -> str | None:
    """MATERNIDADE / PATERNIDADE pelo próprio subtítulo; qualquer outro tipo (saúde, prorrogação, familiar,
    especial) devolve None. "MATERNIDADE (180 DIAS)" é variação de rótulo: não se deduz dias individuais dele."""
    t = resto_normalizado
    if re.search(r"\bSAUDE\b|PRORROGA|FAMILIAR|ESPECIAL|TRATAMENTO", t):
        return None
    if re.search(r"\bMATERNIDADE\b", t):
        return "MATERNIDADE"
    if re.search(r"\bPATERNIDADE\b", t):
        return "PATERNIDADE"
    return None


@dataclass
class OutraLicenca:
    id: str
    sha256: str
    data_publicacao: str
    pagina: int
    resenha: str | None
    subtipo: str
    rotulo_publicado: str
    situacao: str                      # LIDA | PENDENTE_DE_LEITURA
    regime: str | None = None
    dias: str | None = None
    inicio: str | None = None
    termino: str | None = None
    matricula: str | None = None
    texto: str = ""                    # linha impressa (privada; não sai em relatório público)
    pendencias: list = field(default_factory=list)
    registro: str | None = None        # mesmo registro = mesma licença (subtipo, matrícula, início, término) impressa 2x;
                                       # só é afirmado com a linha identificada; cada posição física continua guardada
    coluna_regime: str | None = None   # título impresso da coluna do regime: "REGIME" (ex.: ESTATUTARIO) ou
                                       # "REGIME PREVIDENCIA" (ex.: RPPS); o literal não é convertido de um para o outro


# Cabeçalho do ato: do "Nº da Resenha" até o começo da grade (títulos das colunas ou primeiro subtítulo), no máximo
# LIMITE_CABECALHO linhas. O nome da gerência pode vir depois de 3 linhas de cabeçalho do jornal e da data
# (DOE 13/01 p.7, Resenha 027; 24/01 p.1, Resenha 054). A janela não atravessa a grade: não empresta a gerência de outro ato.
LIMITE_CABECALHO = 8
# Título das colunas da grade; diz o que é o literal da coluna do regime (045 de 22/01: "Regime"; 051 de 23/01:
# "Regime" / "Previdência", às vezes em duas linhas, com "Funcional Previdência" embaixo).
PAT_TITULO_COLUNAS = re.compile(r"\bNOME\b.*\bREGIME\b")
PAT_TITULO_SEGUNDA_LINHA = re.compile(r"^\W*(?:FUNCIONAL\s+)?PREVIDENCIA\W*$")


def _coluna_regime(normas: list[str], i: int) -> str:
    vizinha = normas[i + 1] if i + 1 < len(normas) else ""
    return "REGIME PREVIDENCIA" if "PREVIDENCIA" in normas[i] or PAT_TITULO_SEGUNDA_LINHA.match(vizinha) else "REGIME"


PAT_INICIO_DA_GRADE = re.compile(r"^\W*(?:ORGAO\s*/\s*SECRETARIA|TIPO\s+DE\s+LICEN)")


def _janela_do_cabecalho(normas: list[str], i: int) -> str:
    partes = [normas[i]]
    for n in normas[i + 1:i + LIMITE_CABECALHO]:
        if PAT_INICIO_DA_GRADE.match(n) or PAT_RESENHA.search(n) or PAT_RESENHA_ESPACADA.search(n):
            break
        partes.append(n)
    return " ".join(partes)


def extrair(paginas: list[tuple[int, str]], sha256: str, data_publicacao: str) -> list[OutraLicenca]:
    """paginas: (número, texto já reconstruído pela leitura). Só considera blocos de resenha da GEDIV."""
    saida: list[OutraLicenca] = []
    resenha, gediv, subtipo, rotulo, coluna = None, False, None, "", None
    contagem: dict[str, int] = {}
    for numero, texto in paginas:
        todas = (texto or "").split("\n")
        # O quadro do expediente do jornal é mobiliário da página (mesma regra do classificador): sai antes de tudo,
        # para não fechar o bloco nem entrar na janela do cabeçalho (DOE 31/01 p.2, Resenha 065).
        quadro = quadro_do_expediente([normalizar_texto(x) for x in todas])
        linhas = [x for k, x in enumerate(todas) if k not in quadro]
        normas = [normalizar_texto(x) for x in linhas]
        for i, bruta in enumerate(linhas):
            n = normas[i]
            if not n:
                continue
            m = PAT_RESENHA.search(n) or PAT_RESENHA_ESPACADA.search(n)
            if m:
                resenha = f"{int(m.group(1).replace(' ', '')):03d}/{m.group(2).replace(' ', '')}"
                gediv, subtipo, rotulo = bool(gerencia_gediv(_janela_do_cabecalho(normas, i))[0]), None, ""
                coluna = None
                continue
            if PAT_TITULO_COLUNAS.search(n):
                coluna = _coluna_regime(normas, i)
                continue
            mat = PAT_MATRICULA.search(n) or PAT_MATRICULA_COLADA.search(n)
            cauda = PAT_CAUDA.search(n) or PAT_CAUDA_COM_NOME.search(n)
            # A 1ª coluna da grade também começa com "SECRETARIA DE ESTADO DA ..." (órgão do servidor): só é cabeçalho de
            # outra seção a linha sem matrícula e sem a parte final da grade.
            if PAT_FIM_DO_ATO.match(n) or (PAT_OUTRA_SECAO.match(n) and not mat and not cauda):
                resenha, gediv, subtipo, rotulo, coluna = None, False, None, "", None
                continue
            s = PAT_SUBTITULO.match(n)
            if s:
                subtipo = subtipo_do_subtitulo(s.group(1)) if gediv else None
                rotulo = bruta.strip()
                continue
            if not (gediv and subtipo):
                continue
            parte = not mat and not cauda and PAT_SO_DIAS_E_DATAS.match(n)
            if not mat and not cauda and not parte:
                continue                              # cabeçalho de coluna ou texto que não é linha da grade
            chave = f"{sha256}|{numero}|{resenha}|{subtipo}|{(mat.group(1) if mat else '')}"
            contagem[chave] = contagem.get(chave, 0) + 1
            ident = hashlib.sha256(f"{chave}|{contagem[chave]}".encode()).hexdigest()[:24]
            item = OutraLicenca(id=ident, sha256=sha256, data_publicacao=data_publicacao, pagina=numero, resenha=resenha,
                                subtipo=subtipo, rotulo_publicado=rotulo, situacao="LIDA" if cauda else "PENDENTE_DE_LEITURA",
                                matricula=mat.group(1) if mat else None, texto=bruta.strip()[:300], coluna_regime=coluna)
            if cauda:
                item.regime, item.dias, item.inicio, item.termino = cauda.groups()
            elif parte:
                item.pendencias.append("linha da grade lida só em parte pelo OCR (dias e datas sem o resto da linha); "
                                       "nenhum campo guardado; conferir no PDF")
            else:
                item.pendencias.append("regime, dias e datas não reconhecidos na mesma linha; conferir no PDF")
            if not mat:
                item.pendencias.append("matrícula não reconhecida na linha; conferir no PDF" + _impresso_no_lugar(bruta))
            saida.append(item)
    return saida


def _tem_tabela(texto: str | None) -> bool:
    """Sem o título da tabela em nenhuma página, o Diário não tem linha a extrair e não precisa ser refeito todo dia. Conferência rápida, na
    página inteira, e nunca mais exigente que ``PAT_SUBTITULO``: acento trocado pela leitura ("TÍPO DE LICENÇA") ainda é o título."""
    return bool(PAT_TEM_TABELA.search(unicodedata.normalize("NFKD", texto or "").upper().encode("ascii", "ignore").decode()))


def _impresso_no_lugar(linha: str) -> str:
    """COL-046: o que o Diário imprimiu onde devia estar a matrícula, só para quem confere (DOE de 18/07 e 17/10/2026). Mistura de letra e
    número, ou um traço; número que possa ser CPF nunca é mostrado."""
    m = re.search(rf"(\S+){_SEP}{_REGIME}\b", linha, re.I)
    v = m.group(1) if m else ""
    if re.fullmatch(r"[-–—_]+", v):
        return " (impresso: um traço no lugar do número)"
    if re.fullmatch(r"[A-Za-z0-9./-]{5,30}", v) and re.search(r"[A-Za-z]", v) and re.search(r"\d{3}", v) \
            and not re.search(r"\d{11}|\d{3}\.\d{3}\.\d{3}", v):
        return f" (impresso: {v})"
    return ""


ESQUEMA = """CREATE TABLE IF NOT EXISTS outra_licenca (
    id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, data_publicacao TEXT NOT NULL, pagina INTEGER NOT NULL, resenha TEXT,
    subtipo TEXT NOT NULL, rotulo_publicado TEXT, situacao TEXT NOT NULL, regime TEXT, dias TEXT, inicio TEXT,
    termino TEXT, matricula TEXT, texto TEXT, pendencias TEXT, registro TEXT, coluna_regime TEXT)"""


# ---------------------------------------------------------------------------------------------------------------
# Releitura célula a célula (grade em imagem): só para linhas incompletas. A grade dá a linha física e as 7 colunas
# (Órgão, Nome, Matrícula, Regime, Dias, Início, Término); cada célula é lida por OCR local duas vezes (escalas
# diferentes) e só entra se as duas leituras forem iguais e tiverem o formato do campo. Nada é colado da linha vizinha:
# linha da grade e linha do texto são casadas pela ORDEM, e só quando a quantidade e os subtipos batem.
REGIMES = {"RPPS", "RGPS", "CLT", "ESTATUTARIO", "ESTATUTARIA", "PRESTADOR", "PRESTADORA", "COMISSIONADO", "COMISSIONADA",
           "CELETISTA", "EFETIVO", "EFETIVA", "CONTRATADO", "CONTRATADA"}
COLUNAS_GRADE = 7
def _subtipo_na_grade(resto: str) -> str | None:
    """Subtítulo lido por OCR na grade: tolera o fim da palavra cortado ("PATERNID,"), com as mesmas exclusões."""
    if re.search(r"\bSAUDE\b|PRORROGA|FAMILIAR|ESPECIAL|TRATAMENTO", resto):
        return None
    return "MATERNIDADE" if "MATERN" in resto else "PATERNIDADE" if "PATERN" in resto else None


def _linhas_da_grade(im, d, k):
    """Linhas físicas de grades de licença na página: [(x_tabela, y0, y1, subtipo_ou_None, é_subtítulo)], na ordem de
    leitura (coluna da esquerda primeiro, de cima para baixo)."""
    from ...leitura.releitura_celula import _horizontais_img
    linhas_txt = {}
    for j, t in enumerate(d["text"]):
        if (t or "").strip():
            linhas_txt.setdefault((d["block_num"][j], d["par_num"][j], d["line_num"][j]), []).append(j)
    subtitulos = []
    for idx in linhas_txt.values():
        texto = normalizar_texto(" ".join(d["text"][j] for j in idx))
        s = PAT_SUBTITULO.match(texto)
        if s and "LICEN" in texto[:30]:
            j0 = min(idx, key=lambda j: d["left"][j])
            subtitulos.append((d["left"][j0], d["top"][j0], d["height"][j0], _subtipo_na_grade(s.group(1))))
    tabelas = {}
    for x, y, h, sub in subtitulos:                       # subtítulos alinhados à esquerda = mesma tabela
        chave = next((c for c in tabelas if abs(c - x) < 30 * k), x)
        tabelas.setdefault(chave, []).append((y, h, sub))
    saida = []
    for x, subs in sorted(tabelas.items()):
        x0, x1 = int(x + 2), int(x + 40 * k)
        y_ini = max(0, int(min(y for y, _, _ in subs) - 40 * k))
        ys = []
        for y in _horizontais_img(im, x0, x1, (y_ini + im.height) // 2, (im.height - y_ini) // 2 + 1):
            if not ys or y - ys[-1][-1] > 2:              # traço grosso: um só por grupo de pixels vizinhos
                ys.append([y])
            else:
                ys[-1].append(y)
        tracos = [sum(g) / len(g) for g in ys]
        grade, atual = [], None
        for a, b in zip(tracos, tracos[1:]):
            if b - a > 60 * k:                            # fim da grade (vão grande): para
                break
            if b - a < 6 * k:
                continue
            sub = next((s for y, h, s in subs if a - 2 <= y <= b), "fora")
            if sub != "fora":
                atual = sub
                grade.append((x, a, b, sub, True))
            else:
                grade.append((x, a, b, atual, False))
        saida.extend(grade)
    return saida


PAT_FAIXA = re.compile(r"^\W*(\d{6,8}|\d{5,7}-\d|\d{2,3}\.\d{3}-\d)\W+([A-Z]{3,13})\W+(\d{1,3})\W+(\d{2}/\d{2}/\d{4})"
                       r"\W+(\d{2}/\d{2}/\d{4})\W*$")


def _ler_faixa_da_linha(im, v, y0, y1) -> dict | None:
    """Lê de uma vez as 5 células Matrícula → Término da linha da grade (divisórias apagadas), em duas escalas. Só
    devolve campos se as duas leituras forem idênticas e tiverem o formato completo da linha; senão, None."""
    from PIL import ImageDraw
    from ...leitura import ocr
    x0, x1 = int(v[2] + 3), int(v[7] - 3)
    faixa = im.crop((x0, int(y0 + 3), x1, int(y1 - 3))).copy()
    risco = ImageDraw.Draw(faixa)
    for xv in v[3:7]:                                      # apaga as divisórias internas (não viram "|" no OCR)
        risco.rectangle([int(xv - x0 - 4), 0, int(xv - x0 + 4), faixa.height], fill=255)
    leituras = []
    for escala in (1, 2):
        img = faixa if escala == 1 else faixa.resize((faixa.width * 2, faixa.height * 2))
        m = PAT_FAIXA.match(normalizar_texto(ocr.texto(img, "--psm 7")))
        if not m:
            return None
        leituras.append(m.groups())
    if leituras[0] != leituras[1] or leituras[0][1] not in REGIMES:
        return None
    return dict(zip(("matricula", "regime", "dias", "inicio", "termino"), leituras[0]))


def completar_pela_grade(itens: list, pdf, cache: dict | None = None) -> dict:
    """Completa, pela grade em imagem, os campos ausentes das linhas incompletas de cada página. pdf: caminho do PDF
    lacrado. Devolve um resumo. Valores já lidos nunca são trocados: divergência vira pendência."""
    from ...leitura import ocr
    from ...leitura.releitura_celula import _DPI_IMG, _pagina_ocr, _verticais_img
    import pdfplumber
    resumo = {"paginas": 0, "linhas_alinhadas": 0, "campos_completados": 0, "conflitos": 0, "paginas_sem_alinhamento": 0}
    cache = {} if cache is None else cache
    k = _DPI_IMG / 72
    por_pagina = {}
    for it in itens:
        por_pagina.setdefault(it.pagina, []).append(it)
    ocr.iniciar_arquivo()                                  # o tempo gasto nos outros Diários da mesma execução não conta neste
    with pdfplumber.open(pdf) as doc:
        for numero, da_pagina in sorted(por_pagina.items()):
            if all(it.situacao == "LIDA" and it.matricula for it in da_pagina):
                continue                                   # página completa: nada a reler
            resumo["paginas"] += 1
            ocr.iniciar_pagina()                           # etapa nova sobre a página: orçamento de OCR próprio
            pg = doc.pages[numero - 1]
            im, d = _pagina_ocr(pg, cache, f"{da_pagina[0].sha256}|{numero}")
            todas = _linhas_da_grade(im, d, k)
            bordas = {}                                    # por tabela: bordas esquerda e direita, medidas no subtítulo
            for x, y0, y1, _, e_sub in todas:
                if e_sub and x not in bordas:
                    vs = _verticais_img(im, int(y0 + 3), int(y1 - 3), 0, im.width)
                    esq = max((v for v in vs if v < x), default=None)        # última divisória antes do texto
                    dir_ = min((v for v in vs if v > x), default=None)       # e a seguinte: a moldura da página fica fora
                    if esq is not None and dir_ is not None:
                        bordas[x] = (esq, dir_)
            grade = [g for g in todas if not g[4] and g[3] in SUBTIPOS]
            if len(grade) != len(da_pagina) or [g[3] for g in grade] != [it.subtipo for it in da_pagina]:
                resumo["paginas_sem_alinhamento"] += 1
                for it in da_pagina:
                    if it.situacao != "LIDA" or not it.matricula:
                        it.pendencias.append(f"grade da página não alinhou com o texto ({len(grade)} linhas na grade, "
                                             f"{len(da_pagina)} no texto); campos não completados")
                continue
            for (x, y0, y1, _, _), it in zip(grade, da_pagina):
                esq, dir_ = bordas.get(x, (None, None))
                v = [] if esq is None else _verticais_img(im, int(y0 + 3), int(y1 - 3), int(esq - 2), int(dir_ + 3))
                if len(v) != COLUNAS_GRADE + 1:
                    it.pendencias.append(f"linha da grade sem as {COLUNAS_GRADE} colunas reconhecidas; campos não completados")
                    continue
                resumo["linhas_alinhadas"] += 1
                lidos = []
                try:
                    valores = _ler_faixa_da_linha(im, v, y0, y1)
                except ocr.OcrEsgotado:
                    it.pendencias.append("limite de OCR da página atingido; campos não completados (refazer a leitura)")
                    continue
                for campo, a in (valores or {}).items():
                    atual = getattr(it, campo)
                    if atual is None:
                        setattr(it, campo, a)
                        lidos.append(campo)
                        resumo["campos_completados"] += 1
                    elif normalizar_texto(atual) != normalizar_texto(a):
                        it.pendencias.append(f"{campo}: a linha do texto diz {atual}, a célula da grade diz {a}; mantido o da linha")
                        resumo["conflitos"] += 1
                if lidos:
                    it.pendencias = [p for p in it.pendencias if not p.startswith(("linha da grade lida só em parte",
                                                                                   "regime, dias e datas não reconhecidos",
                                                                                   "matrícula não reconhecida"))]
                    it.pendencias.append(LIDO_NA_GRADE + " (OCR local, duas leituras iguais): " + ", ".join(lidos))
                if it.regime and it.dias and it.inicio and it.termino:
                    it.situacao = "LIDA"
                if not it.matricula and not any(p.startswith("matrícula não reconhecida") for p in it.pendencias):
                    it.pendencias.append("matrícula não reconhecida na linha nem na célula; conferir no PDF")
    return resumo


MESMA_LICENCA = "mesma matrícula, mesmas datas e mesmo regime de outra linha da resenha: conta uma licença só (DEC-75)"
VINCULO_PENDENTE = "mesma matrícula e mesmas datas com regimes diferentes (RPPS e RGPS): pendente de vínculo (DEC-75)"


def marcar_registros(itens: list) -> None:
    """Mesma licença impressa mais de uma vez (mesmo subtipo, matrícula, início e término): mesmo registro. Sem a linha
    identificada, o registro não é afirmado (None). DEC-75: na mesma resenha, a repetida leva o aviso MESMA_LICENCA, mesmo
    com outra lotação; com RPPS numa linha e RGPS na outra, nenhuma é afirmada e as duas ficam VINCULO_PENDENTE."""
    grupos = {}
    for it in itens:
        if it.matricula and it.inicio and it.termino:
            digitos = re.sub(r"\D", "", it.matricula)
            it.registro = hashlib.sha256(f"{it.subtipo}|{digitos}|{it.inicio}|{it.termino}".encode()).hexdigest()[:20]
            grupos.setdefault((it.resenha, it.registro), []).append(it)
    for grupo in grupos.values():
        # Só RPPS x RGPS é conflito: "ESTATUTARIO" é outra coluna do Diário (regime funcional) e não se compara com elas.
        pendente = {"RPPS", "RGPS"} <= {it.regime for it in grupo}
        for it in grupo if pendente else grupo[1:]:
            if pendente:
                it.registro = None
            aviso = VINCULO_PENDENTE if pendente else MESMA_LICENCA
            if aviso not in it.pendencias:
                it.pendencias.append(aviso)


LIDO_NA_GRADE = "campos lidos célula a célula na grade"


def devolver_da_grade(itens: list, anteriores: dict) -> int:
    """O que a grade completou numa rotina anterior volta para a MESMA linha (mesma posição e mesmo texto impresso), só em
    campo vazio. Sem isto, regravar a tabela depois do descarte do PDF apagaria esses campos para sempre (CC-02)."""
    n = 0
    for it in itens:
        a = anteriores.get(it.id)
        if a is None or a["texto"] != it.texto or (it.situacao == "LIDA" and it.matricula):
            continue
        for campo in ("regime", "dias", "inicio", "termino", "matricula"):
            if getattr(it, campo) is None:
                setattr(it, campo, a[campo])
        it.situacao, it.pendencias = a["situacao"], json.loads(a["pendencias"] or "[]")
        n += 1
    return n


def completar_pelo_id(itens: list, linhas: list) -> int:
    """COL-049: regime, dias e datas que o texto corrido perdeu, lidos na coluna deles (`leitura/colunas_id`). Só campo vazio, só na
    mesma página, com a mesma matrícula, e só se todas as linhas dela disserem o mesmo. O que o texto já trazia precisa concordar.
    Na figura, os dias têm de fechar com as datas. Data impressa errada fica literal, com aviso."""
    def numeros(t):
        return re.sub(r"\D", "", t or "")
    n = 0
    for it in itens:
        if it.situacao == "LIDA" or not it.matricula:
            continue
        achadas = {}
        for l in linhas:
            v = l["valores"]
            if l["pagina"] == it.pagina and numeros(v.get("matricula")) == numeros(it.matricula):
                achadas.setdefault(tuple(v.get(c) or "" for c in ("regime", "dias", "licenca_inicio", "licenca_termino")), l["origem"])
        if len(achadas) != 1:
            continue
        (regime, dias, inicio, termino), origem = next(iter(achadas.items()))
        regime = normalizar_texto(regime)
        if not (re.fullmatch(_REGIME, regime) and re.fullmatch(r"\d{1,3}", dias) and all(_DATAS.fullmatch(d) for d in (inicio, termino))):
            continue
        if any(d not in (inicio, termino) for d in _DATAS.findall(it.texto)) or any(
                x != regime for x in re.findall(rf"\b{_REGIME}\b", normalizar_texto(it.texto))):
            continue
        try:
            a, b = (date(int(d[6:]), int(d[3:5]), int(d[:2])) for d in (inicio, termino))
            fecham = (b - a).days in (int(dias) - 1, int(dias))
        except ValueError:
            fecham = False
        if not fecham and origem != "TEXTO":
            continue
        it.regime, it.dias, it.inicio, it.termino, it.situacao = regime, dias, inicio, termino, "LIDA"
        it.pendencias = [p for p in it.pendencias if not p.startswith(("regime, dias e datas não reconhecidos", "linha da grade lida só em parte"))]
        it.pendencias.append(f"{LIDO_NA_GRADE} (ID da coluna, {'texto do PDF' if origem == 'TEXTO' else 'imagem'}): regime, dias, inicio, termino")
        if not fecham:
            it.pendencias.append("os dias não fecham com as datas impressas; mantido como publicado")
        n += 1
    return n


_DATAS = re.compile(r"\d{2}/\d{2}/\d{4}")


def limite_comprovado(subtipo, linhas, grade):
    """Só separar um sufixo de saúde se todas as datas alinharem, inclusive linhas fundidas por coluna."""
    corte = next((i for i, (s, _) in enumerate(grade) if s != subtipo), 0)
    if not corte or corte >= len(linhas) or any(s != "SAUDE" for s, _ in grade[corte:]):
        return None
    pos = 0
    for i, datas in enumerate(linhas):
        if len(datas) not in (2, 4) or (i < corte and len(datas) != 2):
            return None
        bloco = [d for _, d in grade[pos:pos + len(datas)//2]]
        if any(len(d) != 2 for d in bloco):
            return None
        esperado = bloco[0] if len(bloco) == 1 else sum(zip(*bloco), ())
        if tuple(datas) != tuple(esperado):
            return None
        pos += len(bloco)
    return corte if pos == len(grade) else None


def _datas_da_linha(faixa):
    """As duas datas da linha. Barra ou dígito mal lido: relê em outros tamanhos; sem duas datas inteiras, nada."""
    from ...leitura import ocr
    for escala in (1, .6, .8, 1.5):
        copia = faixa if escala == 1 else faixa.resize((max(1, int(faixa.width*escala)), max(1, int(faixa.height*escala))))
        datas = tuple(_DATAS.findall(ocr.texto(copia, config='--psm 7')))
        if len(datas) == 2:
            return datas
    return None


def _grade_com_subtitulos(im):
    """Reconhecer a mudança de bloco na imagem original, sem copiar nomes ou matrículas."""
    from ...leitura import ocr
    d = ocr.dados(im, config="--psm 6")
    linhas = {}
    for j, palavra in enumerate(d['text']):
        if palavra.strip():
            chave = tuple(d[k][j] for k in ('block_num','par_num','line_num'))
            linhas.setdefault(chave, []).append(j)
    titulos = {}
    for idx in linhas.values():
        s = PAT_SUBTITULO.match(normalizar_texto(' '.join(d['text'][i] for i in idx)))
        if s:
            t = s.group(1)
            tipo = subtipo_do_subtitulo(t)
            if re.search(r'\bSAUDE\b', t) and re.search('TRATAMENTO|PRORROGA', t) and 'FAMILIAR' not in t:
                tipo = 'SAUDE'
            titulos[d['top'][idx[0]]] = tipo
    if 'SAUDE' not in titulos.values() or not set(SUBTIPOS).intersection(titulos.values()):
        return []
    w, h = im.size
    pixels = im.convert('L').point(lambda v: 255 if v < 150 else 0).tobytes()
    tracos = []
    ultimo = -10
    for y in range(h):
        if pixels.count(b'\xff', y*w, (y+1)*w) > .63*w:
            if y-ultimo > 3:
                tracos.append(y)
            ultimo = y
    grade, tipo = [], None
    for a, b in zip(tracos, tracos[1:]):
        subs = [v for y,v in titulos.items() if a <= y < b]
        if subs:
            if len(subs) != 1 or not subs[0]:
                return []
            tipo = subs[0]
        elif tipo:
            if b-a < 12:
                return []
            datas = _datas_da_linha(im.crop((int(w*.652), a+5, w-6, b-3)))
            if not datas:
                return []
            grade.append((tipo, datas))
    return grade


# C33: a imagem prova onde a maternidade acaba e a saúde começa, mas o PDF sai depois de lido e a tabela é refeita do texto todo dia. Fica
# guardada só a posição: quantas linhas da página são da tabela. Nada diz de quem é a licença de saúde.
ESQUEMA_SEPARADA = """CREATE TABLE IF NOT EXISTS licenca_saude_separada (
    sha256 TEXT NOT NULL, pagina INTEGER NOT NULL, texto_sha TEXT NOT NULL, lidas INTEGER NOT NULL, mantidas INTEGER NOT NULL,
    linhas_saude INTEGER NOT NULL, PRIMARY KEY (sha256, pagina))"""
SEPARACAO_SEM_PROVA = ("o texto da página mudou depois que a imagem separou a licença de saúde da tabela; conferir no PDF se todas as linhas "
                       "são desta licença")
DIAS_FORA_DO_TITULO = "os dias não são os do título nem os das outras linhas da tabela; mantido como publicado, conferir se é a mesma licença"
PAT_SAUDE_NA_LINHA = re.compile(r"TRATAMENTO\s+DE\s+SAUDE|LICENCA\s+SAUDE")


def _dias_estranhos(itens: list) -> list:
    """Linhas com dias diferentes dos do título ("(180 DIAS)") ou, sem dias no título, dos da maioria da mesma tabela."""
    tabelas = {}
    for it in itens:
        if it.dias:
            tabelas.setdefault((it.pagina, it.resenha, it.subtipo, it.rotulo_publicado), []).append(it)
    estranhas = []
    for (_, _, _, rotulo), linhas in tabelas.items():
        titulo = re.search(r"\(\s*(\d{1,3})\s+DIAS\s*\)", normalizar_texto(rotulo or ""))
        contagem = Counter(it.dias for it in linhas).most_common(2)
        if titulo:
            usual = titulo.group(1)
        elif len(contagem) == 1 or contagem[0][1] > contagem[1][1]:
            usual = contagem[0][0]
        else:
            usual = None                                           # sem maioria: todas pedem conferência
        estranhas += [it for it in linhas if it.dias != usual]
    return estranhas


def _paginas_misturadas(itens: list) -> set:
    """Tabela completa também pode trazer linhas de saúde: dias que destoam ou o nome da licença de saúde no meio da linha pedem a imagem."""
    return {it.pagina for it in _dias_estranhos(itens)} | {it.pagina for it in itens if PAT_SAUDE_NA_LINHA.search(normalizar_texto(it.texto))}


def _sha_do_texto(texto: str | None) -> str:
    return hashlib.sha256((texto or "").encode()).hexdigest()


def _tirar_saude_ja_separada(itens: list, textos: dict, provadas: dict) -> tuple[set, int]:
    """Aplica a separação que a imagem já provou nesta página. Só vale com o mesmo texto e o mesmo número de linhas."""
    certas, retiradas = set(), 0
    for pagina, (texto_sha, lidas, mantidas) in provadas.items():
        grupo = [it for it in itens if it.pagina == pagina]
        if textos.get(pagina) == texto_sha and len(grupo) == lidas:
            retirar = {it.id for it in grupo[mantidas:]}
            itens[:] = [it for it in itens if it.id not in retirar]
            retiradas += len(retirar)
            certas.add(pagina)
    return certas, retiradas


def _separar_saude(itens, pdf, tambem=()):
    """Uma grade por página e resenha. Sem alinhamento unívoco, conservar a pendência. `tambem`: páginas completas que pedem a imagem."""
    import pdfplumber
    from ...leitura import ocr
    resumo = []
    ocr.iniciar_arquivo()
    with pdfplumber.open(pdf) as doc:
        for numero in sorted({it.pagina for it in itens if it.situacao != 'LIDA' or not it.matricula or it.pagina in tambem}):
            grupo = [it for it in itens if it.pagina == numero]
            if len({(it.resenha, it.subtipo) for it in grupo}) != 1:
                continue
            pg = doc.pages[numero-1]
            ocr.iniciar_pagina()
            achados = []
            for img in pg.images:
                x0, topo = max(img['x0'], pg.bbox[0]), max(img['top'], pg.bbox[1])
                x1, base = min(img['x1'], pg.bbox[2]), min(img['bottom'], pg.bbox[3])
                if x1-x0 < 200 or base-topo < 60 or (x1-x0)*(base-topo) > 120000:
                    continue
                recorte = pg.crop((x0, topo, x1, base)).to_image(resolution=500).original.convert('RGB')
                grade = _grade_com_subtitulos(recorte)
                corte = limite_comprovado(grupo[0].subtipo, [_DATAS.findall(it.texto) for it in grupo], grade)
                if corte:
                    achados.append((corte, len(grade)-corte))
            if len(achados) == 1:
                corte, total = achados[0]
                retirar = {it.id for it in grupo[corte:]}
                itens[:] = [it for it in itens if it.id not in retirar]
                resumo.append(dict(sha256=grupo[0].sha256, pagina=numero, linhas_saude=total,
                                   linhas_desvinculadas=len(retirar), lidas=len(grupo)))
    return resumo


def gravar(banco: Path, acervo: Path | None = None) -> dict:
    """Reprocessa todas as edições lidas da base e regrava a tabela outra_licenca (idempotente). A tabela só é trocada no
    fim, de uma vez: uma queda no meio deixa a anterior como estava."""
    con = sqlite3.connect(banco)
    try:
        con.execute(ESQUEMA)
        con.execute(ESQUEMA_SEPARADA)
        existentes = {c[1] for c in con.execute("PRAGMA table_info(outra_licenca)")}
        for coluna in ("registro", "coluna_regime"):                                # base gravada por versão anterior
            if coluna not in existentes:
                con.execute(f"ALTER TABLE outra_licenca ADD COLUMN {coluna} TEXT")
        con.commit()
        nomes = ("id", "texto", "situacao", "pendencias", "regime", "dias", "inicio", "termino", "matricula")
        anteriores = {r[0]: dict(zip(nomes, r)) for r in con.execute(
            f"SELECT {', '.join(nomes)} FROM outra_licenca WHERE pendencias LIKE ?", (f"%{LIDO_NA_GRADE}%",))}
        pubs = con.execute("SELECT DISTINCT p.sha256, substr(p.data_publicacao, 1, 10) FROM publicacao p "
                           "JOIN pagina g ON g.sha256 = p.sha256 ORDER BY 2, 1").fetchall()
        separacoes, separadas, ja_separadas = [], {}, 0
        for sha, pagina, *prova in con.execute("SELECT sha256, pagina, texto_sha, lidas, mantidas FROM licenca_saude_separada"):
            separadas.setdefault(sha, {})[pagina] = tuple(prova)
        prontos, por, grade, devolvidas, completadas, falhas = [], {}, {}, 0, 0, {}
        pdfs = {}
        if acervo:
            for x in Path(acervo).rglob("*.pdf"):
                pdfs[hashlib.sha256(x.read_bytes()).hexdigest()] = x
        for sha, data in pubs:
            paginas = con.execute("SELECT numero, texto FROM pagina WHERE sha256 = ? ORDER BY numero", (sha,)).fetchall()
            itens = extrair(paginas, sha, data) if any(_tem_tabela(x) for _, x in paginas) else []
            textos, provadas = {n: _sha_do_texto(x) for n, x in paginas}, separadas.get(sha, {})
            certas, retiradas = _tirar_saude_ja_separada(itens, textos, provadas)
            ja_separadas += retiradas
            devolvidas += devolver_da_grade(itens, anteriores)
            conferir = (_paginas_misturadas(itens) | set(provadas)) - certas
            if sha in pdfs and (conferir or any(it.situacao != "LIDA" or not it.matricula for it in itens)):
                try:
                    por_coluna = {it.pagina for it in itens if it.situacao != "LIDA" and it.matricula}
                    completadas += completar_pelo_id(itens, colunas_id.ler_paginas(pdfs[sha], por_coluna)[0]) if por_coluna else 0
                    r = completar_pela_grade(itens, pdfs[sha])
                    if r.get("paginas_sem_alinhamento") or conferir:
                        for s in _separar_saude(itens, pdfs[sha], conferir):
                            separacoes.append({**s, "texto_sha": textos[s["pagina"]]})
                            certas.add(s["pagina"])
                    grade = {c: grade.get(c, 0) + v for c, v in r.items()}
                except Exception as erro:                  # uma edição ruim não derruba as outras; só o tipo do erro é guardado
                    tipo = type(erro).__name__
                    falhas[tipo] = falhas.get(tipo, 0) + 1
                    for it in itens:
                        if it.situacao != "LIDA" or not it.matricula:
                            it.pendencias.append(f"releitura pela grade interrompida ({tipo}); campos não completados")
            marcar_registros(itens)
            estranhas = {it.id for it in _dias_estranhos(itens)}
            for it in itens:
                for aviso, vale in ((SEPARACAO_SEM_PROVA, it.pagina in provadas and it.pagina not in certas), (DIAS_FORA_DO_TITULO, it.id in estranhas)):
                    if vale and aviso not in it.pendencias:
                        it.pendencias.append(aviso)
                d = asdict(it)
                d["pendencias"] = json.dumps(d["pendencias"], ensure_ascii=False)
                prontos.append(d)
                por[it.subtipo] = por.get(it.subtipo, 0) + 1
        with con:
            con.execute("DELETE FROM outra_licenca")
            for d in prontos:
                con.execute(f"INSERT INTO outra_licenca ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
            for s in separacoes:
                con.execute("INSERT OR REPLACE INTO licenca_saude_separada VALUES (?, ?, ?, ?, ?, ?)",
                            (s["sha256"], s["pagina"], s["texto_sha"], s["lidas"], s["lidas"] - s["linhas_desvinculadas"], s["linhas_saude"]))
        return {"linhas": len(prontos), "por_subtipo": por, "edicoes_examinadas": len(pubs), "releitura_pela_grade": grade,
                "saude_separada_por_imagem": separacoes, "saude_ja_separada": ja_separadas, "devolvidas_da_grade_anterior": devolvidas, "completadas_pelo_id": completadas, "edicoes_com_falha_na_grade": falhas,
                "registros_unicos_identificados": con.execute("SELECT COUNT(DISTINCT registro) FROM outra_licenca "
                                                              "WHERE registro IS NOT NULL").fetchone()[0],
                "linhas_sem_registro": con.execute("SELECT COUNT(*) FROM outra_licenca WHERE registro IS NULL").fetchone()[0]}
    finally:
        con.close()


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Outras licenças (maternidade/paternidade), contagem separada da GEDIV")
    ap.add_argument("--dados", required=True, help="pasta com observatorio.sqlite3")
    ap.add_argument("--acervo", help="pasta com os PDFs lacrados (para completar linhas incompletas pela grade)")
    a = ap.parse_args(argv)
    print(json.dumps(gravar(Path(a.dados) / "observatorio.sqlite3", Path(a.acervo) if a.acervo else None), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
