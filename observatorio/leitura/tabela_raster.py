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

import io
import re
import unicodedata
from difflib import SequenceMatcher

from PIL import Image, ImageChops, ImageOps, ImageStat

from . import chave_da_fonte, lotacoes, ocr
from .pagina import Palavra

LIMIAR_TINTA = 140
MIN_TRACO_H_PT = 100.0      # traço horizontal da grade: bem mais longo que qualquer palavra
FALHA_NO_TRACO_PT = 5.0     # vão que ainda é o mesmo traço horizontal
TOL_BORDA_PT = 6.0          # bordas esquerda/direita das linhas de uma mesma tabela
MAX_ALTURA_LINHA_PT = 40.0  # distância máxima entre dois traços horizontais consecutivos da mesma tabela
MIN_LINHAS_GRADE = 3        # topo do cabeçalho, base do cabeçalho e ao menos uma linha de dados
FRACAO_TRACO_V = 0.6        # traço vertical: cobre ao menos esta fração da altura da tabela
RECUO_PX = 3
FATOR_PRIMEIRA = 1.5        # primeira leitura da tabela: 1,5 vez a resolução da página
FATOR_SEGUNDA = 2.0         # segunda leitura: o dobro
FATOR_DESEMPATE = 2.5       # desempate, linha a linha
RESOLUCAO_MAXIMA = 900       # teto (dpi) para recortes já lidos em resolução alta
NITIDEZ_BOA = 230              # pontos por polegada; as figuras do Diário costumam ter 300
AMPLIACOES = (3, 4, 5, 6)      # vezes a imagem original
PARECIDO = 0.7                 # semelhança mínima entre a célula lida sozinha e as leituras da tabela
DUVIDA = "?"
_HASTES = ("I", "II", "III")
# Como o OCR escreve "II" e "III" quando une as hastes ("BAS HI", 594/2026, DOE de 04/12/2026). Só vale no cargo de professor e
# só quando o desenho confirma hastes retas e separadas: o "H" de verdade tem a barra e fica como lido.
_HASTES_UNIDAS = ("H", "HI", "IH", "HH", "WI", "IW", "IU", "UI", "IL", "LI", "ILL", "LLL", "Il", "Ill", "lll", "ll", "1", "11", "111")
_ANTES_DO_ALGARISMO = ("BAS", "BASICA")
MAX_LETRAS_DO_ALGARISMO = 4   # "III" já saiu "Hm", "Im", "mm", "1" e "WII"


def _binario(imagem):
    cinza = imagem.convert("L")
    return cinza.point(lambda v: 0 if v < LIMIAR_TINTA else 255), cinza.size


def _tracos(dados: bytes, largura: int, altura: int, minimo: int, falha: int = 0) -> list[tuple[int, int, int]]:
    """(y, x0, x1) de cada trecho escuro contínuo de pelo menos `minimo` pixels, linha a linha.

    `falha`: vão, em pixels, que ainda é o mesmo traço. O traço de baixo de uma tabela veio cortado por 14 pixels (341/2026, DOE de
    11/06/2026) e a tabela inteira deixava de existir. Só se emendam pedaços compridos, que letra nenhuma tem."""
    padrao = re.compile(rb"\x00{%d,}" % (max(1, minimo // 4) if falha else minimo))
    saida = []
    for y in range(altura):
        pedacos: list[list[int]] = []
        for m in padrao.finditer(dados, y * largura, (y + 1) * largura):
            a, b = m.start() - y * largura, m.end() - y * largura
            if pedacos and falha and a - pedacos[-1][1] <= falha:
                pedacos[-1][1] = b
            else:
                pedacos.append([a, b])
        saida += [(y, a, b) for a, b in pedacos if b - a >= minimo]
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


def grades(imagem, resolucao: int, minimo: int = MIN_LINHAS_GRADE) -> list[dict]:
    """Tabelas com grade na imagem: {"bbox": (x0, y0, x1, y1), "linhas": [(y0, y1)], "colunas": [(x0, x1)]} em pixels."""
    pt = resolucao / 72.0
    binaria, (largura, altura) = _binario(imagem)
    dados = binaria.tobytes()
    horizontais = _juntar(_tracos(dados, largura, altura, int(MIN_TRACO_H_PT * pt), int(FALHA_NO_TRACO_PT * pt)))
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
        if len(g) < minimo:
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
        if len(colunas) >= 2 and len(faixas) >= minimo - 1:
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


def _ler_regiao(imagem, escala: float, grade: dict, caixa_grade, config: str, origem=(0, 0), por_linha=None, faixas_lidas=None):
    """{(linha, coluna): texto} lendo uma região (em pixels da grade) da imagem já sem a grade."""
    x0, y0, x1, y1 = caixa_grade
    ox, oy = origem
    corte = (int((x0 - ox) * escala), int((y0 - oy) * escala), int((x1 - ox) * escala), int((y1 - oy) * escala))
    recorte = imagem.crop(corte)
    dados = ocr.dados(recorte, config=config)
    textos: dict[tuple[int, int], list[tuple[float, float, float, str]]] = {}
    caixas: dict[tuple[int, int], list[tuple[int, int, int, int]]] = {}
    confiancas = []
    for texto, conf, x, y, w, h in zip(dados["text"], dados["conf"], dados["left"], dados["top"], dados["width"], dados["height"]):
        if not str(texto).strip() or float(conf) < 0:
            continue
        cx, cy = x0 + (x + w / 2) / escala, y0 + (y + h / 2) / escala
        celula = _celula_de(grade, cx, cy)
        if celula:
            textos.setdefault(celula, []).append((cx, cy, h / escala, str(texto).strip()))
            caixas.setdefault(celula, []).append((x, y, x + w, y + h))
            confiancas.append(float(conf))
            if por_linha is not None:
                por_linha.setdefault(celula[0], []).append(float(conf))
    # Algarismo no fim do cargo ("PROFESSOR DE EDUCACAO BAS III"): o OCR hesita entre "II" e "III" com confiança parecida, e o
    # desenho não (066/2026, DOE de 07/02/2026). A célula que só tem o nível fica com a regra própria, em `ler_tabelas`.
    for celula, palavras in textos.items():
        if any(len(p[3]) > 1 and p[3] not in _HASTES for p in palavras):
            de_professor = any(p[3].upper() in _ANTES_DO_ALGARISMO for p in palavras)
            for i, p in enumerate(palavras):
                if p[3] in _HASTES or (de_professor and p[3] in _HASTES_UNIDAS):
                    palavras[i] = (*p[:3], _hastes_da_palavra(recorte, caixas[celula][i]) or p[3])
            k = _algarismo_do_cargo([(p[3], *caixas[celula][i]) for i, p in enumerate(palavras)])
            if k is not None:
                palavras[k] = (*palavras[k][:3], _hastes_com_folga(recorte, caixas[celula][k]) or palavras[k][3])
            i = next((i for i, p in enumerate(palavras) if p[3].upper() in _ANTES_DO_ALGARISMO), None)
            if i is not None and not any(re.search(r"\w", p[3]) and p[0] > palavras[i][0] and abs(p[1] - palavras[i][1]) <= .6 * palavras[i][2]
                                         for p in palavras):
                hastes = _hastes_depois_da_palavra(recorte, caixas[celula][i], int((grade["colunas"][celula[1]][1] - x0) * escala))
                if hastes:
                    palavras[i] = (*palavras[i][:3], f"{palavras[i][3]} {hastes}")
        # "BB"/"Cc" onde há uma letra só: a classe "B" saía dobrada (043/2026, DOE de 06/02/2026).
        for i, p in enumerate(palavras):
            if re.fullmatch(r"([A-HJ-Z])\1", p[3].upper()) and _uma_letra(recorte, caixas[celula][i]):
                palavras[i] = (*p[:3], p[3][0].upper())
            elif p[3] in ("O)", "0)", "(0", "(O") and _uma_letra(recorte, caixas[celula][i], .85):
                palavras[i] = (*p[:3], "0")      # dias "0" lidos "O)" (084/2026, DOE de 07/02/2026)
        if faixas_lidas is not None:
            faixas_lidas[celula] = [(y0 + y / escala, y0 + b / escala) for _, y, _, b in caixas[celula]]
    return {k: _norm(_na_ordem_de_leitura(v)) for k, v in textos.items()}, confiancas


def _algarismo_do_cargo(palavras: list[tuple]) -> int | None:
    """Posição da última palavra da célula quando ela é curta e vem logo depois de "BAS" (ao lado ou na linha de baixo).
    `palavras`: (texto, x0, topo, x1, base)."""
    if len(palavras) < 2:
        return None
    altura = max(p[4] - p[2] for p in palavras)
    ordem = sorted(range(len(palavras)), key=lambda i: (round((palavras[i][2] + palavras[i][4]) / 2 / max(1, .9 * altura)), palavras[i][1]))
    ultima, anterior = ordem[-1], ordem[-2]
    if palavras[anterior][0].upper() in _ANTES_DO_ALGARISMO and len(palavras[ultima][0]) <= MAX_LETRAS_DO_ALGARISMO:
        return ultima
    return None


def _hastes_com_folga(imagem, caixa) -> str | None:
    """As hastes no lugar da palavra. A caixa do OCR às vezes abraça só uma delas (o "III" lido "1"): a conta é feita com folga
    dos lados e só vale quando toda a tinta desse espaço são hastes retas (24/12/2026, 100/2026, DOE de 04/03/2026)."""
    x0, topo, x1, base = caixa
    h = base - topo
    larga = (max(0, x0 - h), max(0, topo - h // 6), min(imagem.width, x1 + h), min(imagem.height, base + h // 6))
    return _hastes_da_palavra(imagem, larga)


def _blocos_de_tinta(perfil) -> list[tuple[int, int]]:
    """(início, fim) de cada trecho seguido com tinta num perfil de linhas ou de colunas."""
    blocos, inicio = [], None
    for i, v in enumerate([*perfil, 0]):
        if v and inicio is None:
            inicio = i
        elif not v and inicio is not None:
            blocos.append((inicio, i))
            inicio = None
    return blocos


def _uma_letra(imagem, caixa, largura_maxima: float = 1.1) -> bool:
    """A palavra lida tem uma letra só no desenho: um único bloco de tinta, mais alto que largo."""
    tinta = imagem.convert("L").crop(caixa).point(lambda v: 255 if v < LIMIAR_TINTA else 0)
    box = tinta.getbbox()
    if not box:
        return False
    recorte = tinta.crop(box)
    colunas = _blocos_de_tinta(any(recorte.crop((x, 0, x + 1, recorte.height)).tobytes()) for x in range(recorte.width))
    return len(colunas) == 1 and recorte.width <= largura_maxima * recorte.height


def _linha_sem_leitura(binaria_sem_grade, grade: dict, linha: int, coluna: int, faixas_lidas) -> bool:
    """A célula tem uma linha de texto que nenhuma palavra lida cobre (cargo em duas linhas, com a de baixo pulada)."""
    if not faixas_lidas:
        return False
    (t, b), (a, z) = grade["linhas"][linha], grade["colunas"][coluna]
    recorte = binaria_sem_grade.crop((a + RECUO_PX, t + 1, z - RECUO_PX, b - 1))
    alturas = sorted(f - i for i, f in faixas_lidas)
    tipica = alturas[(len(alturas) - 1) // 3]                # as caixas exageradas ficam no fim
    blocos = [(i, f) for i, f in _blocos_de_tinta(0 in recorte.crop((0, y, recorte.width, y + 1)).tobytes() for y in range(recorte.height))
              if .5 * tipica <= f - i <= 2 * tipica]
    # Caixa com altura de duas linhas não prova a leitura das duas: o OCR às vezes abraça a linha que pulou.
    return len(blocos) >= 2 and any(not any(l < t + 1 + f and h > t + 1 + i and h - l <= 1.7 * (f - i) for l, h in faixas_lidas)
                                    for i, f in blocos)


def _vencedor(votos, minimo: int) -> str | None:
    """O texto com pelo menos `minimo` votos. Acento a mais não divide o voto ("EDUCACÃO" e "EDUCACAO"): entre grafias que só
    diferem nele fica a mais votada e, no empate, a sem acento."""
    chave = lambda v: "".join(c for c in unicodedata.normalize("NFD", v) if not unicodedata.combining(c))
    grupos: dict[str, list[str]] = {}
    for v in votos:
        if v:
            grupos.setdefault(chave(v), []).append(v)
    melhor = max(grupos.items(), key=lambda g: len(g[1]), default=None)
    if melhor is None or len(melhor[1]) < minimo:
        return None
    return max(melhor[1], key=lambda v: (melhor[1].count(v), v == melhor[0]))


_NIVEL_POR_EXTENSO = re.compile(r"\W*[A-Za-z]?\W*N[IÍ]VEL\s*A?\s*([0-9])", re.I)


def _nivel_por_extenso(votos) -> str | None:
    """"NÍVEL2" e "NÍVEL 2" são a mesma leitura (442/2026, DOE de 11/08/2026: o espaço dividia o voto e a célula ficava em dúvida).
    Vale o algarismo lido duas vezes, se nenhuma leitura trouxer outro."""
    lidos = [m.group(1) for m in (_NIVEL_POR_EXTENSO.fullmatch(v or "") for v in votos) if m]
    return f"NÍVEL {lidos[0]}" if len(lidos) >= 2 and len(set(lidos)) == 1 else None


def _ler_celula(imagem, escala: float, grade: dict, linha: int, coluna: int) -> str:
    """A célula lida sozinha, sem a vizinhança que atrapalha a leitura da tabela inteira."""
    (t, b), (a, z), (x, y) = grade["linhas"][linha], grade["colunas"][coluna], grade["bbox"][:2]
    recorte = imagem.crop(tuple(int(v * escala) for v in (a - x, t - y, z - x, b - y)))
    d = ocr.dados(recorte, config="--psm 6")
    palavras = [(str(p).strip(), x0, y0, x0 + w, y0 + h) for p, c, x0, y0, w, h in
                zip(d["text"], d["conf"], d["left"], d["top"], d["width"], d["height"]) if str(p).strip() and float(c) >= 0]
    k = _algarismo_do_cargo(palavras)
    if k is not None:
        palavras[k] = (_hastes_com_folga(recorte, palavras[k][1:]) or palavras[k][0], *palavras[k][1:])
    return _norm(" ".join(p[0] for p in palavras))


def _completar(lido: str, da_linha: str) -> str | None:
    """A leitura isolada da linha, quando repete tudo o que as duas anteriores leram e acrescenta o que faltava."""
    return da_linha if lido and da_linha.startswith(lido + " ") and DUVIDA not in da_linha else None


def _tem_tinta(binaria_sem_grade, grade: dict, linha: int, coluna: int) -> bool:
    (t, b), (a, z) = grade["linhas"][linha], grade["colunas"][coluna]
    recorte = binaria_sem_grade.crop((a + RECUO_PX, t + 1, z - RECUO_PX, b - 1))
    escuros = recorte.histogram()[0] if recorte.mode == "L" else 0
    return escuros >= 6


_PROCESSO = re.compile(r"[A-Z]{2,6}-(?:PSE|PRC|OFI)-[0-9]{4}[/-][0-9]{3,9}")
_BARRA_A_MAIS = re.compile(r"[A-Z]{2,6}-(?:PSE|PRC)-[0-9]{4}/[0-9]+/[0-9]+")


def _processo_sem_a_barra(cinco) -> str | None:
    """O OCR põe "/" junto do "7" ou no lugar dele ("2026/02727" → "2026/02/27", 139/2026, DOE de 11/03/2026). Vale o número
    no padrão lido três vezes em cinco, se nenhuma outra leitura no padrão discordar dele."""
    vencedor = _vencedor(cinco, 3)
    return vencedor if vencedor and {v for v in cinco if _PROCESSO.fullmatch(v)} == {vencedor} else None


def _mesma_matricula(processo, a, b):
    """Só admite diferença de hífen do dígito verificador após processo inequívoco."""
    if not _PROCESSO.fullmatch(processo):
        return False
    return bool(re.fullmatch(r"[0-9]{6}-[0-9]", a) and a.replace("-", "") == b)


_MATRICULA = re.compile(r"[0-9]{5,6}-?[0-9]")


def _matricula_relida(votos, lidos) -> str | None:
    """A matrícula lida só na célula dela, pelo modelo de números do Tesseract, em dois tamanhos. O modelo do português troca o 7 em
    letra pequena ("9/000-6", "5/000-6", 270/2026, DOE de 13/05/2026; os números daqui são fictícios). Vale quando as duas leituras são iguais, têm forma de matrícula
    e uma das três anteriores já trazia os mesmos algarismos, ou duas delas trazem os quatro últimos ("5»0116" e "9920116" para
    "9820116", 444/2026, DOE de 11/08/2026: o começo se perdia). A liberação ainda exige os leitores independentes da página.
    Matrícula não tem barra: a "/" lida nela é o 7 (a mesma troca vista no número do processo)."""
    lidos = [re.sub(r"\s", "", l or "").replace("/", "7") for l in lidos]
    if len(lidos) < 2 or len(set(lidos)) != 1 or not _MATRICULA.fullmatch(lidos[0]):
        return None
    so = lambda v: re.sub(r"[^0-9]", "", v or "")
    certa = so(lidos[0])
    return lidos[0] if any(so(v) == certa for v in votos) or sum(so(v)[-4:] == certa[-4:] for v in votos) >= 2 else None


def _ler_numero(imagem, escala: float, grade: dict, linha: int, coluna: int) -> str:
    (t, b), (a, z), (x, y) = grade["linhas"][linha], grade["colunas"][coluna], grade["bbox"][:2]
    return ocr.numero(ImageOps.expand(imagem.convert("L").crop(tuple(int(v * escala) for v in (a - x, t - y, z - x, b - y))), 20, 255))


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
    return _contar_hastes(tinta, box)


def _hastes_da_palavra(imagem, caixa):
    """Quantas hastes há no desenho de uma palavra lida como "I", "II" ou "III"; None quando o desenho não é claro."""
    tinta = imagem.convert("L").crop(caixa).point(lambda v: 255 if v < LIMIAR_TINTA else 0)
    box = tinta.getbbox()
    return _contar_hastes(tinta, box) if box and box[3] - box[1] >= 14 else None


def _hastes_depois_da_palavra(imagem, caixa, fim_da_celula):
    """O "I" que o OCR engoliu depois de "BASICA" (594/2026, DOE de 04/12/2026): hastes logo após a última letra, da mesma altura
    dela. Risco da grade passa da altura das letras ou está longe; nos dois casos, None."""
    x, topo, _, base = caixa
    folga = (base - topo) // 3
    tinta = imagem.convert("L").crop((x, max(0, topo - folga), fim_da_celula, min(imagem.height, base + folga)))
    tinta = tinta.point(lambda v: 255 if v < LIMIAR_TINTA else 0)
    blocos = _blocos_de_tinta(tinta.resize((tinta.width, 1), 4).point(lambda v: 255 if v else 0).tobytes()) if tinta.width > 0 else []
    seguidos = blocos[:1]
    for b in blocos[1:]:
        if b[0] - seguidos[-1][1] > base - topo:
            break
        seguidos.append(b)
    corte = len(seguidos)
    while corte and seguidos[corte - 1][1] - seguidos[corte - 1][0] <= .22 * (base - topo):
        corte -= 1
    if not 0 < corte < len(seguidos):
        return None
    letras = tinta.crop((0, 0, seguidos[corte - 1][1], tinta.height)).getbbox()
    x0 = seguidos[corte][0]
    box = tinta.crop((x0, 0, seguidos[-1][1], tinta.height)).getbbox()
    if box[3] - box[1] < 14 or abs(box[1] - letras[1]) > 3 or abs(box[3] - letras[3]) > 3:
        return None
    return _contar_hastes(tinta, (x0, box[1], seguidos[-1][1], box[3]))


def _contar_hastes(tinta, box):
    """"I", "II" ou "III" quando a tinta da caixa é só isso; uma barra transversal, inclinação ou interrupção invalida."""
    l, topo, r, base = box
    h = base - topo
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


def _imagem_original(pagina, caixa):
    """A imagem gravada no PDF, quando a tabela é uma figura de pouca nitidez; senão None. Ampliar a página inteira deforma a letra
    dessas figuras (459/2026, DOE de 03/09/2026, 169 pontos por polegada: três tamanhos, três números diferentes)."""
    for im in getattr(pagina, "images", None) or ():
        largura, altura = im["x1"] - im["x0"], im["bottom"] - im["top"]
        if not (im["x0"] - 1 <= caixa[0] and im["top"] - 1 <= caixa[1] and caixa[2] <= im["x1"] + 1 and caixa[3] <= im["bottom"] + 1):
            continue
        px, py = im["srcsize"]
        if not largura or not altura or px / largura * 72 >= NITIDEZ_BOA or abs(px / largura - py / altura) > 0.05 * px / largura:
            return None
        try:
            dados = im["stream"].get_data()
            # Cinza de 8 bits sem perda (459/2026): os pontos vêm crus. As outras figuras do Diário são JPEG.
            original = (Image.frombytes("L", (px, py), dados) if len(dados) == px * py and im.get("bits") == 8
                        else Image.open(io.BytesIO(dados)).convert("L"))
        except Exception:
            return None                 # formato que não é uma figura comum: fica a leitura de sempre
        if original.size != (px, py):
            return None
        # A figura pode estar girada ou espelhada na página: só vale se for igual ao que a página mostra.
        vista = pagina.crop((max(im["x0"], pagina.bbox[0]), max(im["top"], pagina.bbox[1]), min(im["x1"], pagina.bbox[2]),
                             min(im["bottom"], pagina.bbox[3]))).to_image(resolution=72).original.convert("L").resize((64, 64))
        diferenca = ImageChops.difference(vista, original.resize((64, 64), Image.LANCZOS))
        return (original, px / largura, im["x0"], im["top"]) if ImageStat.Stat(diferenca).mean[0] < 12 else None
    return None


def _celulas_da_original(fonte, para_pt: float, grade: dict, canto, linha: int, coluna: int) -> list[str]:
    """Processo ou matrícula lidos só na célula, na imagem original ampliada, em quatro tamanhos."""
    original, escala, ox, oy = fonte
    (t, b), (a, z) = grade["linhas"][linha], grade["colunas"][coluna]
    corte = original.crop((round((canto[0] + a * para_pt - ox) * escala), round((canto[1] + t * para_pt - oy) * escala),
                           round((canto[0] + z * para_pt - ox) * escala), round((canto[1] + b * para_pt - oy) * escala)))
    return [re.sub(r"\s", "", ocr.numero(ImageOps.expand(corte.resize((corte.width * k, corte.height * k), Image.LANCZOS), 25, 255)))
            for k in AMPLIACOES]


def _unanime(lidos, forma) -> str | None:
    return lidos[0] if len(lidos) == len(AMPLIACOES) and len(set(lidos)) == 1 and forma.fullmatch(lidos[0]) else None


def ler_tabelas(pagina, imagem, resolucao: int, origem: tuple[float, float] = (0.0, 0.0)):
    """[(palavras — uma por linha da tabela —, confianças, caixa da tabela em pontos, células em dúvida)].

    `pagina`: a página (ou o recorte) do pdfplumber que gerou `imagem` em `resolucao`; serve para reler a tabela em
    resoluções maiores. Coordenadas em pontos da página inteira (somando `origem`)."""
    resultado = []
    para_pt = 72.0 / resolucao
    for grade in grades(imagem, resolucao):
        x0, y0, x1, y1 = grade["bbox"]
        caixa_pt = (origem[0] + x0 * para_pt, origem[1] + y0 * para_pt, origem[0] + x1 * para_pt, origem[1] + y1 * para_pt)
        # Moldura encostada na borda: o arredondamento para pixels passava 0,04 ponto do recorte, o pdfplumber recusava e o
        # Diário inteiro ficava sem leitura (DOE de 21/03/2026).
        borda = getattr(pagina, "bbox", None)
        if borda:
            caixa_pt = (max(caixa_pt[0], borda[0]), max(caixa_pt[1], borda[1]), min(caixa_pt[2], borda[2]), min(caixa_pt[3], borda[3]))
        try:
            sem_grade = _apagar_grade(imagem, 1.0, grade)
            # Na resolução da página, o "1" fino logo após a barra some ("2026/11817" → "2026/1817") nas DUAS leituras
            # de tabela inteira (294/2026, DOE 10/06/2026): as leituras que votam são feitas em resoluções maiores.
            r1 = min(int(resolucao * FATOR_PRIMEIRA), RESOLUCAO_MAXIMA)
            img1 = _apagar_grade(pagina.crop(caixa_pt).to_image(resolution=r1).original, r1 / resolucao, grade, (x0, y0))
            por_linha, faixas_lidas = {}, {}
            primeira, _ = _ler_regiao(img1, r1 / resolucao, grade, grade["bbox"], "--psm 6", (x0, y0), por_linha, faixas_lidas)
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
        incompletas = set()
        for linha in range(len(grade["linhas"])):
            for coluna in range(len(grade["colunas"])):
                p, s_ = primeira.get((linha, coluna), ""), segunda.get((linha, coluna), "")
                if p == s_ and (p or not _tem_tinta(binaria, grade, linha, coluna)):
                    celulas[(linha, coluna)] = p
                    if p and _linha_sem_leitura(binaria, grade, linha, coluna, faixas_lidas.get((linha, coluna))):
                        incompletas.add((linha, coluna))
                        indecisas.setdefault(linha, []).append(coluna)
                else:
                    indecisas.setdefault(linha, []).append(coluna)
        img3 = None
        r3 = min(int(resolucao * FATOR_DESEMPATE), RESOLUCAO_MAXIMA)
        fonte = False                   # a imagem original, procurada só se alguma célula ficar em dúvida
        com_digito = set()
        duvidas = 0
        for linha, colunas in indecisas.items():
            terceira, faixas_da_linha = {}, {}
            try:
                if img3 is None:
                    img3 = _apagar_grade(pagina.crop(caixa_pt).to_image(resolution=r3).original, r3 / resolucao, grade, (x0, y0))
                t, b = grade["linhas"][linha]
                terceira, _ = _ler_regiao(img3, r3 / resolucao, grade, (x0, t - 1, x1, b + 1), "--psm 6", (x0, y0), None, faixas_da_linha)
            except ocr.OcrEsgotado:
                terceira = {}               # sem desempate: a célula fica em dúvida
            for coluna in colunas:
                if (linha, coluna) in incompletas:
                    completa = _completar(celulas[(linha, coluna)], terceira.get((linha, coluna), ""))
                    if completa:
                        celulas[(linha, coluna)] = completa
                    elif (terceira.get((linha, coluna)) != celulas[(linha, coluna)]
                          or _linha_sem_leitura(binaria, grade, linha, coluna, faixas_da_linha.get((linha, coluna)))):
                        duvidas += 1        # o que foi lido fica, com a falta declarada
                    continue
                votos = [primeira.get((linha, coluna), ""), segunda.get((linha, coluna), ""), terceira.get((linha, coluna), "")]
                if any(c.isdigit() for v in votos for c in v):
                    com_digito.add((linha, coluna))
                vencedor = _vencedor(votos, 2)
                # Célula só de letras sem as três leituras iguais: lida sozinha mais duas vezes, decide com três votos em cinco.
                # "SEC.EST.LEDUCACAO" vencia "SEC.EST.EDUCACAO" por dois a um (114/2026, DOE de 27/02/2026).
                if terceira and max(map(len, votos)) >= 4 and not any(c.isdigit() for v in votos for c in v):
                    try:
                        cinco = votos + [_ler_celula(img1, r1 / resolucao, grade, linha, coluna),
                                         _ler_celula(img2, r2 / resolucao, grade, linha, coluna)]
                        tres = _vencedor(cinco, 3)
                        if tres is None and cinco[3] and cinco[3] == cinco[4]:
                            # Cargo em duas linhas, com a de cima encostada no traço (442/2026, DOE de 11/08/2026): as leituras da
                            # tabela erram cada uma de um jeito e a célula sozinha sai igual. Vale se sair igual também no 3º tamanho.
                            # e parecer com o que ao menos duas leituras da tabela viram: sozinha ela não traz texto novo.
                            if sum(SequenceMatcher(None, v, cinco[3]).ratio() >= PARECIDO for v in votos) >= 2:
                                tres = _vencedor(cinco + [_ler_celula(img3, r3 / resolucao, grade, linha, coluna)], 3)
                        vencedor = tres or lotacoes.decidir(cinco) or vencedor
                    except ocr.OcrEsgotado:
                        pass                # fica o que as três leituras decidiram
                if vencedor is None and coluna == 0 and any(_BARRA_A_MAIS.fullmatch(v) for v in votos):
                    try:
                        vencedor = _processo_sem_a_barra(votos + [_ler_celula(img1, r1 / resolucao, grade, linha, coluna),
                                                                  _ler_celula(img2, r2 / resolucao, grade, linha, coluna)])
                    except ocr.OcrEsgotado:
                        pass                # sem as duas leituras a mais, a célula continua em dúvida
                vencedor = vencedor or _nivel_por_extenso(votos)
                if vencedor is None and coluna == 1:
                    processo = celulas.get((linha, 0), "")
                    vencedor = next((a for a in votos for b in votos if _mesma_matricula(processo, a, b)), None)
                    if vencedor is None and _PROCESSO.fullmatch(processo):
                        try:
                            vencedor = _matricula_relida(votos, [_ler_numero(img1, r1 / resolucao, grade, linha, coluna),
                                                                 _ler_numero(img2, r2 / resolucao, grade, linha, coluna)])
                        except ocr.OcrEsgotado:
                            pass
                if linha and coluna < 2:
                    if fonte is False:
                        fonte = _imagem_original(pagina, caixa_pt)
                    if fonte:
                        try:
                            certo = _unanime(_celulas_da_original(fonte, para_pt, grade, origem, linha, coluna),
                                             (_PROCESSO, _MATRICULA)[coluna])
                            if certo and (vencedor is None or re.sub(r"\W", "", vencedor) == re.sub(r"\W", "", certo)):
                                vencedor = certo
                            elif certo:
                                vencedor = None     # a imagem original desmente a ampliação: fica em dúvida, ninguém escolhe
                        except ocr.OcrEsgotado:
                            pass
                if vencedor is None:
                    celulas[(linha, coluna)] = DUVIDA
                    duvidas += 1
                else:
                    celulas[(linha, coluna)] = vencedor
        # Matrícula de seis algarismos: inteira (as antigas) ou sem o começo ("520150" por "9820150", 442/2026, DOE de 11/08/2026)?
        for (linha, coluna), lida in list(celulas.items()):
            if coluna == 1 and re.fullmatch(r"[0-9]{6}", lida) and _PROCESSO.fullmatch(celulas.get((linha, 0), "")):
                try:
                    celulas[(linha, 1)] = _matricula_relida([lida] * 2, [_ler_numero(img1, r1 / resolucao, grade, linha, 1),
                                                                         _ler_numero(img2, r2 / resolucao, grade, linha, 1)]) or lida
                except ocr.OcrEsgotado:
                    break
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
            palavras, resolvidas = chave_da_fonte.aplicar(pagina, palavras)
            duvidas = max(0, duvidas - resolvidas)
            resultado.append((palavras, confiancas, caixa_pt, duvidas))
    return resultado
