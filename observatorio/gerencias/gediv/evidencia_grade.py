"""Prova opcional com texto nativo e réguas da própria grade. Não preenche Processo."""
import re
import unicodedata
from collections import Counter
from hashlib import sha256
from io import BytesIO

_LITERAL = re.compile(r"([A-Z]{2,6}-(?:PSE|PRC)-20\d{7})\s+(\d{3}\.\d{3}-\d|\d{5,7}-\d)(?=\s|$)")


def _da_grade(tabelas, literal, mat):
    achados = []
    for tabela in tabelas:
        rotulo = False
        for linha in tabela:
            a, b = [(x or "").strip() for x in (list(linha) + ["", ""])[:2]]
            if literal in a:
                achados.append(rotulo and a == literal and b == mat)
            if re.fullmatch(r"(?:N[º°o]\.?\s+)?(?:do\s+)?Processo", a, re.I) and re.fullmatch(r"Matr[ií]cu[lI]a", b, re.I):
                rotulo = True
            elif not (a and re.fullmatch(r"\d{3}\.\d{3}-\d|\d{5,7}-\d", b)):
                rotulo = False
    return achados == [True]


def _rotulo(s):
    s = unicodedata.normalize("NFKD", s or "").upper()
    return " ".join("".join(x for x in s if not unicodedata.combining(x)).split())


def _matricula_normal(s):
    return re.sub(r"[. -]", "", s or "")


def _pareceres_da_grade(tabelas):
    """Lê só Parecer rotulado, na mesma linha do par Processo/Matrícula."""
    encontrados = {}
    for tabela in tabelas:
        esquema = None
        for linha in tabela:
            rot = [_rotulo(x) for x in linha]
            colunas = [[i for i, c in enumerate(rot) if re.fullmatch(regra, c)]
                       for regra in (r"(?:N[º°O.]?\s+)?(?:DO\s+)?PROCESSOS?", r"MATRICULA", r"PARECER(?: N[º°O.]*)?")]
            if any(colunas):
                esquema = tuple(c[0] for c in colunas) if all(len(c) == 1 for c in colunas) else None
                continue
            if esquema is None or max(esquema) >= len(linha):
                continue
            celulas = [[v.strip() for v in (linha[i] or "").splitlines() if v.strip()] for i in esquema]
            if not celulas[0] or len({len(c) for c in celulas}) != 1:
                esquema = None
                continue
            chaves = []
            for proc, mat, par in zip(*celulas):
                if not (re.fullmatch(r"[A-Z]{2,6}-(?:PSE|PRC)-20\d{2}/\d{3,9}", proc)
                        and re.fullmatch(r"\d{5,7}", _matricula_normal(mat))):
                    esquema = None
                    break
                valor = par if re.fullmatch(r"\d{1,5}/20\d{2}", par) else None
                chaves.append(((proc, _matricula_normal(mat)), valor))
            if esquema is not None:
                for chave, valor in chaves:
                    encontrados.setdefault(chave, []).append(valor)
    return {chave: itens[0] for chave, itens in encontrados.items() if len(itens) == 1 and itens[0]}



def registrar(resultado, paginas, chave, pdf):
    import pdfplumber
    from .grade_fisica import _prova
    candidatos = []
    textos = dict(paginas)
    for d in resultado.decisoes:
        m = _LITERAL.match(d.trecho)
        if not d.processo and m and m[2] == d.matricula and (textos.get(d.pagina) or "").count(m[1]) == 1:
            candidatos.append((d, m[1]))
    eixos = {a.id: a.subcategoria for a in resultado.atos}
    abonos = [d for d in resultado.decisoes if d.processo and d.matricula
              and eixos.get(d.ato_id) == "ABONO_PERMANENCIA"
              and d.detalhe.get("ato_abono") and "parecer" not in d.detalhe]
    if not candidatos and not abonos:
        return
    dados = pdf.read_bytes()
    if sha256(dados).hexdigest() != chave:
        raise ValueError("PDF incompatível com o texto congelado")
    contagem = Counter((d.pagina, lit) for d, lit in candidatos)
    with pdfplumber.open(BytesIO(dados)) as doc:
        for n in sorted({d.pagina for d, _ in candidatos} | {d.pagina for d in abonos}):
            pagina = doc.pages[n-1].filter(lambda x: x["object_type"] in ("rect", "char") and x["top"] >= 0)
            tabelas = [t.extract() for t in pagina.find_tables()]
            if any(d.pagina == n for d in abonos):
                pareceres = _pareceres_da_grade(tabelas)
                for d in abonos:
                    chave_par = (d.processo, _matricula_normal(d.matricula))
                    if d.pagina == n and pareceres.get(chave_par) == d.detalhe.get("ato_abono"):
                        d.detalhe["parecer"] = d.detalhe.pop("ato_abono")
            for d, lit in candidatos:
                if d.pagina == n and contagem[n, lit] == 1 and _da_grade(tabelas, lit, d.matricula) and _prova(pagina, lit, d.matricula):
                    d.detalhe["processo_impresso"] = dict(texto=lit, pagina=n,
                        origem="primeira célula da grade Processo e matrícula integral da mesma linha",
                        situacao="sem separador antes do número", uso="somente conferência")
