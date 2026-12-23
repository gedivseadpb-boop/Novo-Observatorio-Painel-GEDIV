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
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ...nucleo.banco import normalizar_texto
from .classificador import gerencia_gediv
from .classificador import _quadro_do_expediente as quadro_do_expediente

SUBTIPOS = ("MATERNIDADE", "PATERNIDADE")

# "Nº da Resenha : 004/2026" ou "RESENHA Nº : 004/2026"
PAT_RESENHA = re.compile(r"(?:N[O°º.]*\s*DA\s+RESENHA|RESENHA\s+N[O°º.]*)\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})")
PAT_SUBTITULO = re.compile(r"^\W*TIPO\s+DE\s+LICEN[CÇ]A\s*=?>?\s*(.*)$")
# Parte final de uma linha da grade: regime, dias e as duas datas, como impressos.
# O regime aparece como sigla (RPPS/RGPS) ou por extenso (ESTATUTARIO, PRESTADOR, COMISSIONADO...), sempre literal.
# Entre os campos, o OCR de grade em imagem pode deixar traços da divisória ("RGPS 20 |28/12/2025", DOE de 09/01/2026).
_SEP = r"[\s|\[\]]+"
PAT_CAUDA = re.compile(r"\b(RPPS|RGPS|CLT|ESTATUTARI[OA]|PRESTADOR(?:A)?|COMISSIONAD[OA]|CELETISTA|EFETIV[OA]|CONTRATAD[OA])"
                       rf"{_SEP}(\d{{1,3}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}}){_SEP}(\d{{2}}/\d{{2}}/\d{{4}})[\s|\]]*$")
# Linha da grade de que o OCR só deixou "dias + data(s)" (o começo saiu em outra linha ou se perdeu): é linha física
# impressa; conta, PENDENTE_DE_LEITURA, sem nenhum valor presumido (DOE de 09/01/2026, p. 25).
PAT_SO_DIAS_E_DATAS = re.compile(rf"^[\s|\[\](]*\d{{1,3}}{_SEP}\d{{2}}/\d{{2}}/\d{{4}}(?:{_SEP}\d{{2}}/\d{{2}}/\d{{4}})?[\s|\]]*$")
PAT_MATRICULA = re.compile(r"(?<![\w/.-])(\d{3}\.\d{3}-\d|\d{2,3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8})(?![\w/-])")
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
        if PAT_INICIO_DA_GRADE.match(n) or PAT_RESENHA.search(n):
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
            m = PAT_RESENHA.search(n)
            if m:
                resenha = f"{int(m.group(1)):03d}/{m.group(2)}"
                gediv, subtipo, rotulo = bool(gerencia_gediv(_janela_do_cabecalho(normas, i))[0]), None, ""
                coluna = None
                continue
            if PAT_TITULO_COLUNAS.search(n):
                coluna = _coluna_regime(normas, i)
                continue
            mat = PAT_MATRICULA.search(n)
            cauda = PAT_CAUDA.search(n)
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
                item.pendencias.append("matrícula não reconhecida na linha; conferir no PDF")
            saida.append(item)
    return saida


ESQUEMA = """CREATE TABLE IF NOT EXISTS outra_licenca (
    id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, data_publicacao TEXT NOT NULL, pagina INTEGER NOT NULL, resenha TEXT,
    subtipo TEXT NOT NULL, rotulo_publicado TEXT, situacao TEXT NOT NULL, regime TEXT, dias TEXT, inicio TEXT,
    termino TEXT, matricula TEXT, texto TEXT, pendencias TEXT, registro TEXT, coluna_regime TEXT)"""


# ---------------------------------------------------------------------------------------------------------------
# Releitura célula a célula (grade em imagem): só para linhas incompletas. A grade dá a linha física e as 7 colunas
# (Órgão, Nome, Matrícula, Regime, Dias, Início, Término); cada célula é lida por OCR local duas vezes (escalas
# diferentes) e só entra se as duas leituras forem iguais e tiverem o formato do campo. Nada é colado da linha vizinha:
# linha da grade e linha do texto são casadas pela ORDEM, e só quando a quantidade e os subtipos batem.
PAT_DATA = re.compile(r"\d{2}/\d{2}/\d{4}")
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


def marcar_registros(itens: list) -> None:
    """Mesma licença impressa mais de uma vez (mesmo subtipo, matrícula, início e término): mesmo registro. Sem a linha
    identificada, o registro não é afirmado (None)."""
    for it in itens:
        if it.matricula and it.inicio and it.termino:
            digitos = re.sub(r"\D", "", it.matricula)
            it.registro = hashlib.sha256(f"{it.subtipo}|{digitos}|{it.inicio}|{it.termino}".encode()).hexdigest()[:20]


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


def gravar(banco: Path, acervo: Path | None = None) -> dict:
    """Reprocessa todas as edições lidas da base e regrava a tabela outra_licenca (idempotente). A tabela só é trocada no
    fim, de uma vez: uma queda no meio deixa a anterior como estava."""
    con = sqlite3.connect(banco)
    try:
        con.execute(ESQUEMA)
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
        prontos, por, grade, devolvidas, falhas = [], {}, {}, 0, {}
        pdfs = {}
        if acervo:
            for x in Path(acervo).rglob("*.pdf"):
                pdfs[hashlib.sha256(x.read_bytes()).hexdigest()] = x
        for sha, data in pubs:
            paginas = con.execute("SELECT numero, texto FROM pagina WHERE sha256 = ? ORDER BY numero", (sha,)).fetchall()
            itens = extrair(paginas, sha, data)
            devolvidas += devolver_da_grade(itens, anteriores)
            if sha in pdfs and any(it.situacao != "LIDA" or not it.matricula for it in itens):
                try:
                    r = completar_pela_grade(itens, pdfs[sha])
                    grade = {c: grade.get(c, 0) + v for c, v in r.items()}
                except Exception as erro:                  # uma edição ruim não derruba as outras; só o tipo do erro é guardado
                    tipo = type(erro).__name__
                    falhas[tipo] = falhas.get(tipo, 0) + 1
                    for it in itens:
                        if it.situacao != "LIDA" or not it.matricula:
                            it.pendencias.append(f"releitura pela grade interrompida ({tipo}); campos não completados")
            marcar_registros(itens)
            for it in itens:
                d = asdict(it)
                d["pendencias"] = json.dumps(d["pendencias"], ensure_ascii=False)
                prontos.append(d)
                por[it.subtipo] = por.get(it.subtipo, 0) + 1
        with con:
            con.execute("DELETE FROM outra_licenca")
            for d in prontos:
                con.execute(f"INSERT INTO outra_licenca ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
        return {"linhas": len(prontos), "por_subtipo": por, "edicoes_examinadas": len(pubs), "releitura_pela_grade": grade,
                "devolvidas_da_grade_anterior": devolvidas, "edicoes_com_falha_na_grade": falhas,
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
