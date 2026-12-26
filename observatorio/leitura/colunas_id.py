"""Leitura com ID de coluna (PLA-48 e PLA-52, 25/12/2026).

O texto corrido da página mistura células quando o nome ou a lotação quebra em duas linhas (COL-049: regime, dias e datas perdidos no
DOE de 17/07/2026, p. 5). Aqui a tabela é cortada pela grade e o título impresso diz o ID de cada coluna (COL-001 a COL-020 da
planilha 00, aba Colunas); o valor nasce preso a esse ID e a ordem das colunas deixa de importar.

- tabela em texto: cada letra vai para a célula onde está o centro dela, sem OCR;
- tabela em figura, ou em fonte sem mapa de letras: grade achada na imagem (também a de linha cinza-clara) e célula lida pelo RapidOCR;
- título desconhecido não ganha ID; dois títulos com o mesmo ID deixam a tabela sem leitura, com aviso;
- continuação sem título herda as colunas da tabela anterior só com a mesma quantidade e as mesmas larguras;
- C30 (26/12/2026): vale o título impresso logo acima; a moldura da página não se mistura com a tabela; tabela sem traço no PDF é lida pela
  grade da página desenhada; letra trocada por código, ou desenhada como traço, é lida pela figura;
- C31 (26/12/2026): tabela de uma linha só, título separado da grade e última linha no alto da coluna seguinte também são lidos;
- célula vazia fica vazia. Nada é adivinhado e nada é gravado aqui: quem usa decide.
"""
from __future__ import annotations

import re
import unicodedata

COLUNAS = (   # ID na planilha 00, campo, título sem acento, espaço nem sinal
    ("COL-002", "documento", r"(?:N?O?DO)?DOCUMENTO"), ("COL-001", "processo", r"(?:N[RO]?(?:DO)?)?PROCESSO"),
    ("COL-003", "matricula", r"MATRICULA(?:FUNCIONAL)?|MATR?|MATRIC"), ("COL-004", "nome", r"NOME(?:D[OA](?:SERVIDORA?)?)?|SERVIDORA?"),
    ("COL-005", "nivel_anterior", r"NI?VE?L?ANT(?:ERIOR)?"), ("COL-006", "nivel_novo", r"(?:NI?VE?L?)?ATUAL"),
    ("COL-007", "classe_anterior", r"CLASSE(?:ANT(?:ERIOR)?)?"), ("COL-008", "classe_nova", r"P(?:ARA)?CLASSE"), ("COL-009", "cargo", r"CARGO"),
    ("COL-010", "orgao_lotacao", r"LOT(?:ACAO)?|SECRETARIA|ORGAO(?:SECRETARIA)?"), ("COL-011", "regime", r"REG(?:IME)?(?:FUNCIONAL)?(?:PREVID(?:ENCIA)?)?"),
    ("COL-012", "dias", r"DIAS"), ("COL-013", "licenca_inicio", r"INICIO|DATADEINICIO"), ("COL-014", "licenca_termino", r"TERMINO|DATADETERMINO|DATA(?:DE)?FIM"),
    ("COL-015", "periodo_inicial", r"PERIODOINICIAL"), ("COL-016", "periodo_final", r"PERIODOFINAL"), ("COL-017", "parecer", r"N?O?PARECERN?O?"),
    ("COL-018", "origem_tempo", r"ORIGEMD[OE]TEMPO"), ("COL-019", "tempo_inicio", r"DATAINICI(?:O|AL)"), ("COL-019", "tempo_final", r"DATAFINAL"),
    ("COL-019", "total_dias", r"TOTAL(?:DE)?DIAS"), ("COL-020", "dias_privada", r"PRIVADA"), ("COL-020", "dias_federal", r"FEDERAL"),
    ("COL-020", "dias_estadual", r"ESTADUAL"), ("COL-020", "dias_municipal", r"MUNICIPAL"))
SO_NUMERO = {"dias", "total_dias", "dias_privada", "dias_federal", "dias_estadual", "dias_municipal"}
_UM_POR_PESSOA = {"matricula": r"\S*\d\S*", "processo": r"\S*\d\S*", "documento": r"\S*\d\S*", "regime": r"\S+", "dias": r"\d+",
                  "licenca_inicio": r"\d\d/\d\d/\d{4}", "licenca_termino": r"\d\d/\d\d/\d{4}"}
_TIPO = {"matricula": r"\d{4}|^\W*$", "processo": r"\d{4}", "documento": r"\d{4}", "dias": r"^\d", "regime": r"^\D+$", "nome": r"^\D+$",
         "licenca_inicio": r"\d\d/\d\d/\d{4}", "licenca_termino": r"\d\d/\d\d/\d{4}",
         "classe_anterior": r"^\W*[A-H]?\W*$", "classe_nova": r"^\W*[A-H]?\W*$",
         "nivel_anterior": r"(?i)^(N[IÍ]VEL)?[IVXL1-9| ]+$", "nivel_novo": r"(?i)^(N[IÍ]VEL)?[IVXL1-9| ]+$"}
_MATRICULA = re.compile(r"(?<![\w/])\d{2,3}\.?\d{3}\s?[-.]?\s?\d(?![\w/])")
_SUBTITULO = re.compile(r"TIPO\s*DE\s*LICEN\w*\W*(.*)")
FOLGA_CONTINUACAO_PT = 5.0     # a mesma tabela na página seguinte sai com a coluna um pouco diferente (DOE de 08/08/2026, p. 2); os valores conferem o tipo
FOLGA_PT = 3.0                 # diferença aceita entre as bordas de duas tabelas com as mesmas colunas
GRADE_CLARA = 235              # tom até o qual a linha da grade conta na segunda tentativa (DOE de 09/10/2026, p. 4: cinza-claro)
MIN_FIGURA = (100.0, 30.0, 0.015)      # largura, altura (pt) e fração da página
MAX_CELULA = 200               # célula com mais letras que isto é texto corrido emoldurado, não campo


def limpo(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "").replace("º", " ").replace("°", " ").upper())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def coluna_do_titulo(titulo) -> tuple[str, str] | None:
    t = re.sub(r"[^A-Z]", "", limpo(titulo))
    if t == "CLASSE" and str(titulo).strip().startswith("/"):          # "P/Classe" sem o P, que ficou na célula do lado (DOE de 05/12/2026, p. 2)
        t = "PCLASSE"
    return next(((ident, campo) for ident, campo, padrao in COLUNAS if re.fullmatch(padrao, t)), None) if t else None


def _colunas_grudadas(titulo) -> tuple[str, str] | None:
    """"Órgão/SecretariaNome": o traço entre as duas não saiu na figura (DOE de 11/06/2026, p. 12). Os dois títulos são conhecidos, mas o
    valor das duas fica junto e não serve a nenhuma."""
    t = re.sub(r"[^A-Z]", "", limpo(titulo))
    for i in range(3, len(t) - 2):
        a, b = coluna_do_titulo(t[:i]), coluna_do_titulo(t[i:])
        if a and b and a[1] != b[1]:
            return f"{a[0]}+{b[0]}", f"{a[1]}+{b[1]}"
    return None


def _devolver_letra(titulos) -> list[str]:
    """"Process" + "o Matricula" (DOE de 13/01/2026, p. 6): a letra impressa por cima do traço volta para o título dela, só quando os dois
    títulos ficam conhecidos com isso."""
    t = [str(x or "") for x in titulos]
    for i in range(len(t) - 1):
        a, b = t[i], t[i + 1]
        if coluna_do_titulo(a) and coluna_do_titulo(b):
            continue
        opcoes = []
        if m := re.fullmatch(r"(\S{1,2})\s+(.+)", b):
            opcoes.append((a + m.group(1), m.group(2)))
        if m := re.fullmatch(r"(.+)\s+(\S{1,2})", a):
            opcoes.append((m.group(1), m.group(2) + b))
        t[i], t[i + 1] = next((o for o in opcoes if all(map(coluna_do_titulo, o))), (a, b))
    return t


def _sem_moldura(celulas) -> list:
    """Tira a célula que tem outras dentro: é a moldura da tabela, não uma coluna (DOE de 02/07/2026, p. 14)."""
    return [c for c in celulas if sum(c[0] <= o[0] and o[1] <= c[1] for o in celulas if o is not c and o[1] - o[0] < c[1] - c[0]) < 2]


def mapa_do_titulo(celulas) -> list[tuple] | None:
    """[(x0, x1, ID, campo)] quando a linha é o título de uma tabela de pessoas."""
    celulas = [(x0, x1, t) for (x0, x1, _), t in zip(celulas, _devolver_letra(t for *_, t in celulas))]
    achadas = [coluna_do_titulo(t) or _colunas_grudadas(t) for *_, t in celulas]
    campos = {c for a in achadas if a for c in a[1].split("+")}
    if len(campos) < 3 or "nome" not in campos or not {"matricula", "processo", "documento"} & campos:
        return None
    return [(x0, x1, a[0] if a else None, a[1] if a else "?" + limpo(t)) for (x0, x1, t), a in zip(celulas, achadas)]


def cruza_o_meio(celulas, meio: float) -> bool:
    """O título é de uma tabela da largura toda: há título conhecido dos dois lados do meio da página, ou em cima dele. O texto da outra
    coluna do jornal, encostado na tabela, não conta (DOE de 04/02/2026, p. 3)."""
    titulos = [(x0, x1) for x0, x1, ident, _ in mapa_do_titulo(celulas) or [] if ident]
    return bool(titulos) and titulos[0][0] < meio - 5 and titulos[-1][1] > meio + 5


def _outro_titulo(celulas) -> bool:
    """Título de tabela que não é nossa: há colunas conhecidas, mas não as que identificam a pessoa."""
    cheias = [t for *_, t in celulas if t]
    return len(cheias) >= 3 and not any(re.search(r"\d", t) for t in cheias) and any(coluna_do_titulo(t) for t in cheias)


def _encaixa(celulas, mapa, folga: float = FOLGA_PT) -> bool:
    """As mesmas colunas, mesmo com a tabela em outro lugar da página ou a figura em outro tamanho."""
    a, m = celulas[0][0], mapa[0][0]
    e = (celulas[-1][1] - a) / ((mapa[-1][1] - m) or 1)
    return 0.8 <= e <= 1.25 and all(abs(c[i] - a - (n[i] - m) * e) <= folga for c, n in zip(celulas, mapa) for i in (0, 1))


def _tipos_certos(valores: dict) -> bool:
    """Título herdado de outra tabela só vale se os números e as datas caírem nas colunas de número e de data."""
    return all(not valores.get(k) or re.search(p, valores[k]) for k, p in _TIPO.items())


def _separar(valores: dict) -> list[dict]:
    """Duas pessoas na mesma célula (traço entre elas não reconhecido): só os campos de número se separam, e só com um valor para cada."""
    n = len(_MATRICULA.findall(valores.get("matricula", "")))
    if n < 2:
        return [valores]
    partes = {k: re.findall(p, valores[k]) for k, p in _UM_POR_PESSOA.items() if valores.get(k)}
    if any(len(p) != n for p in partes.values()):
        return []
    return [{k: p[i] for k, p in partes.items()} for i in range(n)]


def linhas_com_id(blocos, pagina: int, largura: float, mapa=None) -> tuple[list[dict], list[str]]:
    """blocos: [(origem, [(y0, y1, [(x0, x1, texto)])])] na ordem de leitura. Devolve (linhas, avisos)."""
    return _percorrer(blocos, pagina, largura, mapa)[:2]


def _percorrer(blocos, pagina: int, largura: float, mapa=None):
    """(linhas, avisos, mapa no fim da página, a primeira tabela começou sem título)"""
    linhas, avisos, vistas = [], [], set()
    sem_titulo, houve_titulo = False, mapa is not None
    dono, proprios, subtipos = None, {}, {}
    for n, (origem, faixas, *qual) in enumerate(blocos):
        tabela = qual[0] if qual else ("bloco", n)
        for y0, y1, celulas in faixas:
            if any("(cid:" in t for *_, t in celulas):
                continue                                             # letra sem mapa: vale a leitura da mesma tabela pela imagem
            celulas = _sem_moldura([c for c in celulas if c[2] or 5 < c[1] - c[0] < largura / 2])
            cheias = [c for c in celulas if c[2]]
            if len(cheias) == 1:
                if m := _SUBTITULO.search(limpo(cheias[0][2])):
                    subtipos[tabela] = m.group(1)
                continue
            if novo := mapa_do_titulo(celulas):
                campos = [m[3] for m in novo]
                repetidos = sorted({c for c in campos if campos.count(c) > 1 and not c.startswith("?")})
                if repetidos:
                    avisos.append(f"p. {pagina}: dois títulos com o mesmo ID ({', '.join(repetidos)}); tabela não lida por coluna")
                mapa = proprios[tabela] = None if repetidos else novo
                dono, houve_titulo = tabela, True
                continue
            if _outro_titulo(celulas):
                mapa = proprios[tabela] = None
                houve_titulo = True
            if not houve_titulo and len(cheias) >= 4 and any(_MATRICULA.fullmatch(c[2]) for c in cheias):
                sem_titulo = True
            if len(cheias) < 3:
                continue
            # Vale o título impresso logo acima; se as colunas não forem as dele, o da própria tabela.
            alvo, titulo, herdado = next(((s, m, h) for m, h in ((mapa, dono != tabela), (proprios.get(tabela), False)) if m
                                          for k in range(len(celulas) - len(m) + 1) if _encaixa(s := celulas[k:k + len(m)], m, FOLGA_CONTINUACAO_PT if h else FOLGA_PT)), (None, None, None))
            if alvo is None or any(len(c[2]) > MAX_CELULA for c in alvo):
                continue
            valores = {m[3]: c[2] for m, c in zip(titulo, alvo)}
            if origem == "IMAGEM":
                valores = {k: "0" if k in SO_NUMERO and v in ("o", "O") else v for k, v in valores.items()}
            if not any(re.search(r"\d{4}", valores.get(k, "")) for k in ("matricula", "processo", "documento")):
                continue
            if herdado and not _tipos_certos(valores):
                continue
            if (chave := (round(y0), round(alvo[0][0]))) in vistas:
                continue
            vistas.add(chave)
            separadas = _separar(valores)
            if not separadas:
                avisos.append(f"p. {pagina}: mais de uma pessoa na mesma célula; linha não lida por coluna")
            linhas += [{"pagina": pagina, "y": round(y0, 1), "y1": round(y1, 1), "x": round(alvo[0][0], 1), "origem": origem, "subtipo": subtipos.get(tabela, ""), "valores": v,
                        "ids": {m[3]: m[2] for m in titulo if m[3] in v}} for v in separadas]
    return linhas, avisos, mapa, sem_titulo


def _na_linha(x: float, y: float, linhas, meio: float) -> bool:
    return any((l["x"] >= meio - 20) == (x >= meio - 20) and l["y"] - 1 <= y <= l["y1"] + 1 for l in linhas)


def que_faltam(lidas, outras, meio: float) -> list[dict]:
    """As linhas da segunda leitura que a primeira não trouxe, pelo lugar na página. No mesmo lugar, mas com matrícula que ninguém trouxe e
    diferente da de lá, é a linha que ficou espremida na vizinha (DOE de 10/04/2026, p. 4)."""
    def matricula(l):
        m = re.sub(r"\D", "", l["valores"].get("matricula", ""))
        return m if len(m) >= 5 else ""
    trazidas = {matricula(l) for l in lidas}

    def ja_lida(o):
        perto = [l for l in lidas if _na_linha(o["x"], (o["y"] + o["y1"]) / 2, [l], meio)]
        return bool(perto) and (matricula(o) in trazidas | {""} or not all(map(matricula, perto)))
    return [o for o in outras if not ja_lida(o)]


def ha_perdidas(palavras, lidas, meio: float) -> bool:
    """Há matrícula impressa fora das linhas lidas, ou encostada numa linha que não a trouxe?"""
    def perdida(p):
        perto = [l for l in lidas if _na_linha(p["x0"], (p["top"] + p["bottom"]) / 2, [l], meio)]
        numero = re.sub(r"\D", "", p["text"])
        return not any("valores" not in l or numero in re.sub(r"[^\d ]", "", " ".join(l["valores"].values())) for l in perto)
    return any(_MATRICULA.fullmatch(p["text"]) and perdida(p) for p in palavras)


# ---- a página ---------------------------------------------------------------------------------------------------------------------
def _leitor_de_celula(pagina):
    from pdfplumber.utils import extract_text
    letras = [c for c in pagina.dedupe_chars().chars if c["text"].strip()]

    def dentro(caixa):
        x0, topo, x1, base = caixa
        den = [c for c in letras if x0 <= (c["x0"] + c["x1"]) / 2 < x1 and topo <= (c["top"] + c["bottom"]) / 2 < base]
        return " ".join(extract_text(den, x_tolerance_ratio=0.15, y_tolerance=2).split()) if den else ""
    return dentro


def _da_grade_desenhada(caminho, numero: int, pagina) -> list[tuple]:
    """A grade como aparece na página desenhada, com as letras do PDF, sem OCR. Quando a moldura do jornal se emenda com os traços da
    tabela, o PDF entrega células de tabelas vizinhas misturadas (DOE de 08/05/2026, p. 25)."""
    from ..operacao import lupa_celula as L, olhar_linha as O
    from .tabela_raster import grades
    k, dentro = 72 / L.RESOLUCAO, _leitor_de_celula(pagina)
    return [([v * k for v in g["bbox"]], "TEXTO", [(a * k, b * k, [(x0 * k, x1 * k, dentro((x0 * k, a * k, x1 * k, b * k))) for x0, x1 in L.colunas(g)])
                                                   for a, b in g["linhas"]])
            for g in grades(O._pagina(caminho, numero)(L.RESOLUCAO), L.RESOLUCAO, 2)]


def _do_texto(pagina) -> list[tuple]:
    dentro = _leitor_de_celula(pagina)
    meio, largura, altura = float(pagina.width) / 2, float(pagina.width), float(pagina.height)

    def titulo_no_meio(tabela):
        """Topo do título de colunas com célula em cima do meio da página: a tabela é da largura toda."""
        for r in tabela.rows:
            celulas = [c for c in r.cells if c]
            if len(celulas) >= 3 and celulas[0][0] < meio - 5 and celulas[-1][2] > meio + 5 and cruza_o_meio([(c[0], c[2], dentro(c)) for c in celulas], meio):
                return r.bbox[1]
        return None
    # Cada coluna do jornal em separado: na página inteira os traços de uma cortam as linhas da outra (DOE de 10/06 e 04/08/2026).
    inteiras = [(t, topo) for t in pagina.find_tables() if (topo := titulo_no_meio(t)) is not None]
    # A moldura da página pode vir junto e passar do meio; o lugar da tabela é o da coluna em que ela foi achada.
    metades = [((max(t.bbox[0], x0), t.bbox[1], min(t.bbox[2], x1), t.bbox[3]), t) for x0, x1 in ((0, meio), (meio, largura))
               for t in pagina.crop((x0, 0, x1, altura), strict=False).find_tables()
               if not any(topo < t.bbox[3] and i.bbox[3] > t.bbox[1] for i, topo in inteiras)]
    return [(caixa, "TEXTO", [(r.bbox[1], r.bbox[3], [(c[0], c[2], dentro(c)) for c in r.cells if c]) for r in t.rows if any(r.cells)])
            for caixa, t in [(t.bbox, t) for t, _ in inteiras] + metades]


def em_ordem(blocos, meio: float) -> list[tuple]:
    """[(origem, faixas, número da tabela)] na ordem de leitura: coluna esquerda de cima para baixo, depois a direita. A ordem é a das linhas: a moldura da
    página inteira começa antes de tudo, mas as linhas dela ficam entre as das outras tabelas (DOE de 04/02/2026, p. 3)."""
    saida, ultimo = [], None
    for _, _, i, f in sorted(((caixa[0] >= meio, f[0], i, f) for i, (caixa, _, faixas) in enumerate(blocos) for f in faixas), key=lambda x: x[:3]):
        if i != ultimo:
            saida.append((blocos[i][1], [], i))
            ultimo = i
        saida[-1][1].append(f)
    return saida


def _faixas_com_colunas(figura, pt: float) -> list[tuple[tuple[int, int], list[tuple[int, int]]]]:
    """[((y0, y1), [(x0, x1)])] medindo as divisórias em cada linha. O subtítulo da licença ocupa a largura toda e interrompe as
    divisórias da tabela; medidas de cima a baixo elas somem (DOE de 07/03/2026, p. 26)."""
    from . import tabela_raster as T
    binaria, (w, h) = T._binario(figura)
    tracos = [t for t in T._juntar(T._tracos(binaria.tobytes(), w, h, int(T.MIN_TRACO_H_PT * pt), int(T.FALHA_NO_TRACO_PT * pt))) if t[3] - t[2] > 0.6 * w]
    saida = []
    for a, b in zip(tracos, tracos[1:]):
        y0, y1 = a[1] + 2, b[0] - 2
        if not 4 * pt <= y1 - y0 <= T.MAX_ALTURA_LINHA_PT * pt:
            continue
        deitada = binaria.crop((0, y0, w, y1)).transpose(method=2)                    # ROTATE_90: divisória vira traço
        lado, alto = deitada.size
        bordas = sorted((w - v[1], w - v[0]) for v in T._juntar(T._tracos(deitada.tobytes(), lado, alto, int(0.8 * lado))))
        saida.append(((y0, y1), [(p[1] + 1, q[0] - 1) for p, q in zip(bordas, bordas[1:]) if q[0] - p[1] > 2 * pt]))
    return saida


def _trocada(cheias) -> bool:
    return len(cheias) >= 3 and not any(re.search(r"\d{3}", c[2]) or coluna_do_titulo(c[2]) for c in cheias) and sum(len(c[2]) for c in cheias) >= 30


def celulas_ilegiveis(blocos) -> list[tuple]:
    """As linhas de tabela com letra sem mapa ou trocada, com as células que o PDF desenha: servem quando a figura não mostra uma grade
    inteira, na tabela de uma pessoa (DOE de 05/02/2026, p. 2) e no título separado da grade (DOE de 04/03/2026, p. 6)."""
    return [(y0, y1, celulas) for _, _, faixas in blocos for y0, y1, celulas in faixas
            if (cheias := [c for c in celulas if c[2]]) and len(cheias) >= 3 and (sum("(cid:" in c[2] for c in cheias) >= 2 or _trocada(cheias))]


def fora_da_grade(faixas, blocos) -> list[tuple]:
    """Das faixas, as que nenhuma linha dos blocos já lidos cobre."""
    lidas = [(cs[0][0], cs[-1][1], y0, y1) for _, _, fs in blocos for y0, y1, cs in fs if len(cs) >= 3]
    return [f for f in faixas if not any(a < f[2][-1][1] and b > f[2][0][0] and y0 - 1 <= (f[0] + f[1]) / 2 <= y1 + 1 for a, b, y0, y1 in lidas)]


def figuras_baixas(imagens, largura: float) -> list[tuple]:
    """Figura baixa demais para valer sozinha, mas com quase a largura da coluna do jornal: pode ser a última linha de uma tabela."""
    return [(i["x0"], i["top"], i["x1"], i["bottom"]) for i in imagens if i["x1"] - i["x0"] > 0.35 * largura and 8 < i["bottom"] - i["top"] <= MIN_FIGURA[1]]


def ilegiveis(blocos) -> list[tuple]:
    """Linhas de tabela em que o PDF entrega letras trocadas: três células ou mais, nenhum título conhecido e nenhum número
    (DOE de 04/03/2026, p. 6); ou grade sem letra nenhuma, desenhada como traço (DOE de 19/08/2026, p. 4). Só a figura mostra o impresso."""
    saida = []
    for _, _, faixas in blocos:
        vazias: dict[tuple, list] = {}
        for y0, y1, celulas in faixas:
            if len(celulas) >= 4 and not any(c[2] for c in celulas) and all(10 < c[1] - c[0] < 200 for c in celulas):
                vazias.setdefault(tuple(round(c[0]) for c in celulas), []).append((celulas[0][0], y0, celulas[-1][1], y1))
            cheias = [c for c in celulas if c[2]]
            if _trocada(cheias):
                saida.append((cheias[0][0], y0, cheias[-1][1], y1))
        saida += [f for fs in vazias.values() if len(fs) >= 3 for f in fs]
    return saida


def letras_desenhadas(curvas, letras) -> list[tuple]:
    """As letras de um texto que foi desenhado como traço, sem letra no PDF (DOE de 09/06, 10/06 e 19/08/2026). Um brasão tem poucas curvas ou
    fica numa mancha pequena; uma tabela tem centenas, em linhas largas."""
    ocupado = {(round(c["x0"] / 6), round(c["top"] / 6)) for c in letras}
    soltas = sorted((c for c in curvas if 2 < c["bottom"] - c["top"] < 12 and c["x1"] - c["x0"] < 15
                     and (round(c["x0"] / 6), round(c["top"] / 6)) not in ocupado), key=lambda c: c["top"])
    grupos: list[list] = []
    for c in soltas:
        if grupos and c["top"] - max(g["bottom"] for g in grupos[-1][-60:]) <= 20:
            grupos[-1].append(c)
        else:
            grupos.append([c])
    return [(c["x0"], c["top"], c["x1"], c["bottom"]) for g in grupos if len(g) >= 100
            and max(c["x1"] for c in g) - min(c["x0"] for c in g) > MIN_FIGURA[0] for c in g]


def _da_imagem(caminho, numero: int, pagina, ler=None, ilegivel=(), celulas=()) -> list[tuple]:
    """Só as tabelas que tocam uma figura, uma letra sem mapa ou uma linha ilegível no texto. `celulas`: as de `celulas_ilegiveis`, lidas
    uma a uma no lugar que o PDF dá quando a grade da figura não as traz."""
    from ..operacao import lupa_celula as L, olhar_linha as O
    from .tabela_raster import grades
    if ler is None and not L.disponivel():
        return []
    ler = ler or L._ler_tira
    area = float(pagina.width * pagina.height)
    figuras = [(i["x0"], i["top"], i["x1"], i["bottom"]) for i in pagina.images if i["x1"] - i["x0"] > MIN_FIGURA[0]
               and i["bottom"] - i["top"] > MIN_FIGURA[1] and (i["x1"] - i["x0"]) * (i["bottom"] - i["top"]) > MIN_FIGURA[2] * area]
    alvos = figuras + [(c["x0"], c["top"], c["x1"], c["bottom"]) for c in pagina.chars if "(cid:" in c["text"]] + list(ilegivel)
    alvos += figuras_baixas(pagina.images, float(pagina.width))
    # As duas colunas do jornal em separado, para a caixa de uma não alcançar a outra.
    for lado in (False, True):
        alvos += letras_desenhadas([c for c in pagina.curves if (c["x0"] >= float(pagina.width) / 2) == lado], pagina.chars)
    if not alvos:
        return []
    toca = lambda a, b: a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]
    desenhar, k = O._pagina(caminho, numero), 72 / L.RESOLUCAO
    achadas = list(grades(desenhar(L.RESOLUCAO), L.RESOLUCAO, 2))
    for f in figuras:
        px = [int(max(0, v) / k) for v in f]
        for g in grades(desenhar(L.RESOLUCAO).crop(px).point(lambda v: 0 if v < GRADE_CLARA else 255), L.RESOLUCAO, 2):
            caixa = tuple(v + px[i % 2] for i, v in enumerate(g["bbox"]))
            if not any(toca(o["bbox"], caixa) for o in achadas):
                achadas.append({"bbox": caixa, "linhas": [(a + px[1], b + px[1]) for a, b in g["linhas"]],
                                "colunas": [(a + px[0], b + px[0]) for a, b in g["colunas"]]})
    saida = []

    def ler_faixa(colunas, f):
        def celula(c):
            return L.ler_celula(L.recortar(desenhar, c, f, L.PROCURA), ler)
        textos, inteira = [celula(c) for c in colunas], ""
        if len(colunas) == 1 or re.search(r"TIPO|LICEN", limpo(" ".join(textos))):
            inteira = celula((colunas[0][0], colunas[-1][1]))
        if len(colunas) == 1 or _SUBTITULO.search(limpo(inteira)):
            return f[0] * k, f[1] * k, [(colunas[0][0] * k, colunas[-1][1] * k, inteira)]
        return f[0] * k, f[1] * k, [(a * k, b * k, t) for (a, b), t in zip(colunas, textos)]
    for f in figuras:
        px = [int(max(0, v) / k) for v in f]
        if any(toca(g["bbox"], px) for g in achadas):
            continue
        faixas = [((a + px[1], b + px[1]), [(c + px[0], d + px[0]) for c, d in cs])
                  for (a, b), cs in _faixas_com_colunas(desenhar(L.RESOLUCAO).crop(px), 1 / k) if cs]
        if sum(len(cs) >= 3 for _, cs in faixas) >= 2:
            saida.append((f, "IMAGEM", [ler_faixa(cs, faixa) for faixa, cs in faixas]))
    for g in achadas:
        caixa, colunas = [v * k for v in g["bbox"]], L.colunas(g)
        if len(colunas) < 3 or not any(toca(a, caixa) for a in alvos):
            continue
        saida.append((caixa, "IMAGEM", [ler_faixa(colunas, f) for f in L.linhas_da_grade(g)]))
    for y0, y1, cs in fora_da_grade(celulas, saida):
        saida.append(((cs[0][0], y0, cs[-1][1], y1), "IMAGEM", [ler_faixa([(a / k, b / k) for a, b, _ in cs], (y0 / k, y1 / k))]))
    return saida


def ler_paginas(caminho, paginas, com_imagem: bool = True) -> tuple[list[dict], list[str]]:
    """Linhas com ID das páginas pedidas: coluna esquerda de cima para baixo, depois a direita. A tabela que começa a página sem título
    busca o título na página anterior (DOE de 17/07/2026, p. 5). Uma página ruim não derruba as outras."""
    import pdfplumber
    linhas, avisos, mapas = [], [], {}
    with pdfplumber.open(caminho) as doc:
        def ler(n: int, mapa=None):
            pagina = doc.pages[n - 1]
            try:
                blocos = _do_texto(pagina)
                blocos += _da_imagem(caminho, n, pagina, ilegivel=ilegiveis(blocos), celulas=celulas_ilegiveis(blocos)) if com_imagem else []
                largura = float(pagina.width)
                blocos = em_ordem(blocos, largura / 2)
                r = _percorrer(blocos, n, largura, mapa)
                if r[3] and mapa is None and n > 1 and (mapa := mapas[n - 1] if n - 1 in mapas else ler(n - 1)[2]):
                    r = _percorrer(blocos, n, largura, mapa)
                if ha_perdidas(pagina.extract_words(), r[0], largura / 2):
                    grade = em_ordem(_da_grade_desenhada(caminho, n, pagina), largura / 2)
                    outra = _percorrer(grade, n, largura, mapa)
                    if outra[3] and mapa is None and n > 1:
                        outra = _percorrer(grade, n, largura, mapas[n - 1] if n - 1 in mapas else ler(n - 1)[2])
                    r = (r[0] + que_faltam(r[0], outra[0], largura / 2), r[1], r[2] or outra[2], r[3])
                mapas[n] = r[2]
                return r
            finally:
                pagina.close()
        for n in sorted(set(paginas)):
            try:
                novas, outros, *_ = ler(n)
                linhas += novas
                avisos += outros
            except Exception as erro:                               # só o tipo do erro: a mensagem pode trazer dado da página
                avisos.append(f"p. {n}: leitura por coluna interrompida ({type(erro).__name__})")
    return linhas, avisos
