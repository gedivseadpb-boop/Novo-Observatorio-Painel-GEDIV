"""OCR de TABELA desenhada em IMAGEM (grade rasterizada), célula por célula, com conferência em duas resoluções.

Problema real (DOE 11/06/2026, p. 11): a página inteira é imagem, com nove tabelas da Polícia Civil em corpo 6. O OCR
da página inteira, atrapalhado pelas linhas da grade, pulava linhas: a resenha 330/2026 tem 16 linhas na imagem e
saíam 7, sem pendência. O mesmo acontece com tabelas coladas como figura em páginas com texto (294/2026, 10/06/2026).

Solução, sem dependência nova (só Pillow e Tesseract, gratuitos e locais):
1. as linhas da grade são achadas na própria imagem: traços horizontais longos e, dentro deles, traços verticais;
2. a tabela, com as linhas da grade apagadas, é lida (psm 6) em duas resoluções maiores que a da página; cada
   palavra vai para a célula que contém o seu centro;
3. a célula só é aceita quando as duas leituras concordam (célula vazia só vale se não houver tinta nela); se
   discordam, uma terceira leitura da linha (resolução ainda maior) desempata por maioria. Sem maioria, a célula sai como "?" e é contada como dúvida:
   nunca se escolhe um valor por palpite.

Cada LINHA da tabela vira uma única palavra posicionada (como em `tabela_ocr`), para que a reconstrução da página
devolva uma linha de texto por linha da tabela. Não conhece regras de gerência.
"""
from __future__ import annotations

import re

from . import ocr
from .pagina import Palavra

LIMIAR_TINTA = 140
MIN_TRACO_H_PT = 100.0      # traço horizontal da grade: bem mais longo que qualquer palavra
TOL_BORDA_PT = 6.0          # bordas esquerda/direita das linhas de uma mesma tabela
MAX_ALTURA_LINHA_PT = 40.0  # distância máxima entre dois traços horizontais consecutivos da mesma tabela
MIN_LINHAS_GRADE = 3        # topo do cabeçalho, base do cabeçalho e ao menos uma linha de dados
FRACAO_TRACO_V = 0.6        # traço vertical: cobre ao menos esta fração da altura da tabela
RECUO_PX = 3
FATOR_PRIMEIRA = 1.5        # primeira leitura da tabela: 1,5 vez a resolução da página
FATOR_SEGUNDA = 2.0         # segunda leitura: o dobro
FATOR_DESEMPATE = 2.5       # desempate, linha a linha
RESOLUCAO_MAXIMA = 900       # teto (dpi) para recortes já lidos em resolução alta
DUVIDA = "?"


def _binario(imagem):
    cinza = imagem.convert("L")
    return cinza.point(lambda v: 0 if v < LIMIAR_TINTA else 255), cinza.size


def _tracos(dados: bytes, largura: int, altura: int, minimo: int) -> list[tuple[int, int, int]]:
    """(y, x0, x1) de cada trecho escuro contínuo de pelo menos `minimo` pixels, linha a linha."""
    padrao = re.compile(rb"\x00{%d,}" % minimo)
    saida = []
    for y in range(altura):
        for m in padrao.finditer(dados, y * largura, (y + 1) * largura):
            saida.append((y, m.start() - y * largura, m.end() - y * largura))
    return saida


def _juntar(tracos: list[tuple[int, int, int]]) -> list[list[int]]:
    """Traços em pixels vizinhos (linha grossa) viram uma linha só: [y0, y1, x0, x1]."""
    linhas: list[list[int]] = []
    for y, x0, x1 in sorted(tracos):
        for l in linhas:
            if y - l[1] <= 2 and x0 < l[3] and x1 > l[2]:
                l[1], l[2], l[3] = y, min(l[2], x0), max(l[3], x1)
                break
        else:
            linhas.append([y, y, x0, x1])
    return sorted(linhas)


def grades(imagem, resolucao: int) -> list[dict]:
    """Tabelas com grade na imagem: {"bbox": (x0, y0, x1, y1), "linhas": [(y0, y1)], "colunas": [(x0, x1)]} em pixels."""
    pt = resolucao / 72.0
    binaria, (largura, altura) = _binario(imagem)
    dados = binaria.tobytes()
    horizontais = _juntar(_tracos(dados, largura, altura, int(MIN_TRACO_H_PT * pt)))
    grupos: list[list[list[int]]] = []
    for l in horizontais:              # as duas colunas da página se intercalam na ordem vertical
        g = next((g for g in reversed(grupos) if abs(l[2] - g[0][2]) <= TOL_BORDA_PT * pt
                  and abs(l[3] - g[0][3]) <= TOL_BORDA_PT * pt and l[0] - g[-1][1] <= MAX_ALTURA_LINHA_PT * pt), None)
        if g is not None:
            g.append(l)
        else:
            grupos.append([l])
    saida = []
    for g in grupos:
        if len(g) < MIN_LINHAS_GRADE:
            continue
        x0, x1 = min(l[2] for l in g), max(l[3] for l in g)
        y0, y1 = g[0][0], g[-1][1]
        recorte = binaria.crop((x0, y0, x1 + 1, y1 + 1)).transpose(method=2)   # ROTATE_90: colunas viram linhas
        w, h = recorte.size
        verticais = _juntar(_tracos(recorte.tobytes(), w, h, max(4, int(FRACAO_TRACO_V * w))))
        # depois da rotação, a linha y do recorte corresponde à coluna x1 - y da imagem
        bordas = sorted((x1 - v[1], x1 - v[0]) for v in verticais)
        if len(bordas) < 3:
            continue
        colunas = [(a[1] + 1, b[0] - 1) for a, b in zip(bordas, bordas[1:]) if b[0] - a[1] > 2 * RECUO_PX + 4]
        faixas = [(a[1] + 1, b[0] - 1) for a, b in zip(g, g[1:]) if b[0] - a[1] > 2 * RECUO_PX + 2]
        if len(colunas) >= 2 and len(faixas) >= 2:
            saida.append({"bbox": (x0, y0, x1, y1), "linhas": faixas, "colunas": colunas})
    return saida


def _norm(texto: str) -> str:
    """Espaços colapsados e sem sinais soltos nas pontas ("|", aspas) que a grade e as bordas deixam no OCR."""
    texto = re.sub(r"\s+", " ", texto.replace("|", " ")).strip()
    return re.sub(r"^[^\w(]+|[^\w).]+$", "", texto)


def _apagar_grade(imagem, escala: float, grade: dict, origem=(0, 0)):
    """Cópia da imagem com as linhas da grade pintadas de branco (a grade atrapalha o Tesseract)."""
    from PIL import ImageDraw
    copia = imagem.convert("L").copy()
    d = ImageDraw.Draw(copia)
    x0, y0, x1, y1 = grade["bbox"]
    ox, oy = origem
    bordas_y = [y0] + [v for t, b in grade["linhas"] for v in (t, b)] + [y1]
    for a, b in zip(bordas_y[0::2], bordas_y[1::2]):                    # faixas entre as linhas de texto
        d.rectangle(((x0 - ox) * escala - 2, (a - oy) * escala - 2, (x1 - ox) * escala + 2, (b - oy) * escala + 2), fill=255)
    bordas_x = [x0] + [v for a, z in grade["colunas"] for v in (a, z)] + [x1]
    for a, b in zip(bordas_x[0::2], bordas_x[1::2]):
        d.rectangle(((a - ox) * escala - 2, (y0 - oy) * escala - 2, (b - ox) * escala + 2, (y1 - oy) * escala + 2), fill=255)
    return copia


def _celula_de(grade: dict, cx: float, cy: float):
    linha = next((i for i, (t, b) in enumerate(grade["linhas"]) if t - 2 <= cy <= b + 2), None)
    coluna = next((j for j, (a, z) in enumerate(grade["colunas"]) if a - 2 <= cx <= z + 2), None)
    return (linha, coluna) if linha is not None and coluna is not None else None


def _na_ordem_de_leitura(palavras: list[tuple[float, float, float, str]]) -> str:
    """Palavras de UMA célula, de cima para baixo e da esquerda para a direita. Ordenar só pela posição horizontal
    embaralhava a célula de duas linhas: "FULANO FICTICIO / LEITE" saía "LEITE FULANO FICTICIO" (014/2026, DOE 09/01/2026)."""
    linhas: list[list[tuple[float, float, float, str]]] = []
    for p in sorted(palavras, key=lambda p: p[1]):
        if linhas:
            atual = linhas[-1]
            centro = sum(q[1] for q in atual) / len(atual)
            altura = max(p[2], max(q[2] for q in atual))
            if p[1] - centro <= 0.6 * altura:
                atual.append(p)
                continue
        linhas.append([p])
    return " ".join(p[3] for linha in linhas for p in sorted(linha))


def _ler_regiao(imagem, escala: float, grade: dict, caixa_grade, config: str, origem=(0, 0), por_linha=None):
    """{(linha, coluna): texto} lendo uma região (em pixels da grade) da imagem já sem a grade."""
    x0, y0, x1, y1 = caixa_grade
    ox, oy = origem
    corte = (int((x0 - ox) * escala), int((y0 - oy) * escala), int((x1 - ox) * escala), int((y1 - oy) * escala))
    dados = ocr.dados(imagem.crop(corte), config=config)
    textos: dict[tuple[int, int], list[tuple[float, float, float, str]]] = {}
    confiancas = []
    for texto, conf, x, y, w, h in zip(dados["text"], dados["conf"], dados["left"], dados["top"], dados["width"], dados["height"]):
        if not str(texto).strip() or float(conf) < 0:
            continue
        cx, cy = x0 + (x + w / 2) / escala, y0 + (y + h / 2) / escala
        celula = _celula_de(grade, cx, cy)
        if celula:
            textos.setdefault(celula, []).append((cx, cy, h / escala, str(texto).strip()))
            confiancas.append(float(conf))
            if por_linha is not None:
                por_linha.setdefault(celula[0], []).append(float(conf))
    return {k: _norm(_na_ordem_de_leitura(v)) for k, v in textos.items()}, confiancas


def _tem_tinta(binaria_sem_grade, grade: dict, linha: int, coluna: int) -> bool:
    (t, b), (a, z) = grade["linhas"][linha], grade["colunas"][coluna]
    recorte = binaria_sem_grade.crop((a + RECUO_PX, t + 1, z - RECUO_PX, b - 1))
    escuros = recorte.histogram()[0] if recorte.mode == "L" else 0
    return escuros >= 6


def _mesma_matricula(processo, a, b):
    """Só admite diferença de hífen do dígito verificador após processo inequívoco."""
    if not re.fullmatch(r"[A-Z]{2,6}-(?:PSE|PRC)-[0-9]{4}/[0-9]{3,9}", processo):
        return False
    return bool(re.fullmatch(r"[0-9]{6}-[0-9]", a) and a.replace("-", "") == b)


def _hastes(imagem, escala, grade, linha, coluna):
    """Só aceita de uma a três hastes finas, separadas e verticais em toda a altura."""
    x, y = grade["bbox"][:2]
    a, b = grade["colunas"][coluna]
    t, f = grade["linhas"][linha]
    rec = imagem.crop(tuple(round(v * escala) for v in (a-x, t-y, b-x, f-y)))
    tinta = rec.point(lambda v: 255 if v < LIMIAR_TINTA else 0)
    box = tinta.getbbox()
    if not box:
        return None
    l, topo, r, base = box
    h = base - topo
    if h < 14 or not .25 <= h / rec.height <= .8 or min(l, topo, rec.width-r, rec.height-base) < 2:
        return None
    if abs(l + r - rec.width) > .25 * rec.width:
        return None
    # Uma barra transversal, inclinação ou interrupção invalida a célula.
    linhas = [tinta.crop((l, j, r, j+1)).tobytes() for j in range(topo, base)]
    hastes = list(re.finditer(b'\xff+', linhas[h//2]))
    if not 1 <= len(hastes) <= 3:
        return None
    if any(not .07*h <= m.end()-m.start() <= .22*h for m in hastes):
        return None
    if any(not .16*h <= v.start()-u.end() <= .48*h for u,v in zip(hastes,hastes[1:])):
        return None
    for faixa in linhas:
        partes = list(re.finditer(b'\xff+', faixa))
        if len(partes) != len(hastes) or any(max(abs(a.start()-b.start()), abs(a.end()-b.end())) > 1
                                             for a,b in zip(partes,hastes)):
            return None
    return "I" * len(hastes)


def ler_tabelas(pagina, imagem, resolucao: int, origem: tuple[float, float] = (0.0, 0.0)):
    """[(palavras — uma por linha da tabela —, confianças, caixa da tabela em pontos, células em dúvida)].

    `pagina`: a página (ou o recorte) do pdfplumber que gerou `imagem` em `resolucao`; serve para reler a tabela em
    resoluções maiores. Coordenadas em pontos da página inteira (somando `origem`)."""
    resultado = []
    para_pt = 72.0 / resolucao
    for grade in grades(imagem, resolucao):
        x0, y0, x1, y1 = grade["bbox"]
        caixa_pt = (origem[0] + x0 * para_pt, origem[1] + y0 * para_pt, origem[0] + x1 * para_pt, origem[1] + y1 * para_pt)
        try:
            sem_grade = _apagar_grade(imagem, 1.0, grade)
            # Na resolução da página, o "1" fino logo após a barra some ("2026/11817" → "2026/1817") nas DUAS leituras
            # de tabela inteira (294/2026, DOE 10/06/2026): as leituras que votam são feitas em resoluções maiores.
            r1 = min(int(resolucao * FATOR_PRIMEIRA), RESOLUCAO_MAXIMA)
            img1 = _apagar_grade(pagina.crop(caixa_pt).to_image(resolution=r1).original, r1 / resolucao, grade, (x0, y0))
            por_linha = {}
            primeira, _ = _ler_regiao(img1, r1 / resolucao, grade, grade["bbox"], "--psm 6", (x0, y0), por_linha)
            r2 = min(int(resolucao * FATOR_SEGUNDA), RESOLUCAO_MAXIMA)
            img2 = _apagar_grade(pagina.crop(caixa_pt).to_image(resolution=r2).original, r2 / resolucao, grade, (x0, y0))
            segunda, _ = _ler_regiao(img2, r2 / resolucao, grade, grade["bbox"], "--psm 6", (x0, y0))
        except ocr.OcrEsgotado:
            # Sem limite de OCR para conferir a tabela: ela não é substituída e fica uma dúvida declarada.
            resultado.append(([], [], caixa_pt, 1))
            continue
        binaria = sem_grade.point(lambda v: 0 if v < LIMIAR_TINTA else 255)
        celulas: dict[tuple[int, int], str] = {}
        indecisas: dict[int, list[int]] = {}
        for linha in range(len(grade["linhas"])):
            for coluna in range(len(grade["colunas"])):
                p, s_ = primeira.get((linha, coluna), ""), segunda.get((linha, coluna), "")
                if p == s_ and (p or not _tem_tinta(binaria, grade, linha, coluna)):
                    celulas[(linha, coluna)] = p
                else:
                    indecisas.setdefault(linha, []).append(coluna)
        img3 = None
        r3 = min(int(resolucao * FATOR_DESEMPATE), RESOLUCAO_MAXIMA)
        com_digito = set()
        duvidas = 0
        for linha, colunas in indecisas.items():
            terceira = {}
            try:
                if img3 is None:
                    img3 = _apagar_grade(pagina.crop(caixa_pt).to_image(resolution=r3).original, r3 / resolucao, grade, (x0, y0))
                t, b = grade["linhas"][linha]
                terceira, _ = _ler_regiao(img3, r3 / resolucao, grade, (x0, t - 1, x1, b + 1), "--psm 6", (x0, y0))
            except ocr.OcrEsgotado:
                terceira = {}               # sem desempate: a célula fica em dúvida
            for coluna in colunas:
                votos = [primeira.get((linha, coluna), ""), segunda.get((linha, coluna), ""), terceira.get((linha, coluna), "")]
                if any(c.isdigit() for v in votos for c in v):
                    com_digito.add((linha, coluna))
                vencedor = next((v for v in votos if v and votos.count(v) >= 2), None)
                if vencedor is None and coluna == 1:
                    processo = celulas.get((linha, 0), "")
                    vencedor = next((a for a in votos for b in votos if _mesma_matricula(processo, a, b)), None)
                if vencedor is None:
                    celulas[(linha, coluna)] = DUVIDA
                    duvidas += 1
                else:
                    celulas[(linha, coluna)] = vencedor
        ultima = len(grade["colunas"]) - 1
        def cabecalho(d):
            return (d.get((0, ultima-1), "").upper(), d.get((0, ultima), "").upper())
        if (r1 != r2 and cabecalho(primeira) == cabecalho(segunda)
                and cabecalho(primeira) in {("NIV. ANT.", "ATUAL"), ("NÍV. ANT.", "ATUAL")}):
            # Exigir dois exemplos locais da coluna anterior já aprovados pelo OCR.
            def forma(i, j):
                nivel = _hastes(img1, r1 / resolucao, grade, i, j)
                return nivel if nivel and nivel == _hastes(img2, r2 / resolucao, grade, i, j) else None

            exemplos = sum(v in ("I", "II", "III") and v == forma(i, j)
                           for (i, j), v in celulas.items() if i and j == ultima-1 and (i, j) not in com_digito)
            for (i, j), valor in celulas.items():
                if not i or j not in (ultima-1, ultima):
                    continue
                if valor in ("I", "II", "III") and forma(i, j) not in (None, valor):
                    # CC-21: as leituras concordam, mas o desenho tem outro número de hastes ("III" lido "II" duas vezes).
                    celulas[i, j] = DUVIDA
                    duvidas += 1
                    continue
                if valor not in (DUVIDA, "H", "HI", "HH"):
                    continue
                if exemplos < 2 or (i, j) in com_digito:
                    continue
                nivel = forma(i, j)
                if nivel:
                    celulas[i, j] = nivel
                    duvidas -= int(valor == DUVIDA)
        palavras, confiancas = [], []
        for linha, (t, b) in enumerate(grade["linhas"]):
            textos = [celulas.get((linha, c), "") for c in range(len(grade["colunas"]))]
            if not any(textos):
                continue
            centro = origem[1] + ((t + b) / 2) * para_pt
            # O consumidor associa uma confiança a cada linha emitida, não a cada palavra do OCR.
            notas = por_linha.get(linha) or [0.0]
            confiancas.append(sum(notas) / len(notas))
            palavras.append(Palavra(caixa_pt[0], caixa_pt[2], centro, " ".join(x for x in textos if x)))
        if palavras:
            resultado.append((palavras, confiancas, caixa_pt, duvidas))
    return resultado
