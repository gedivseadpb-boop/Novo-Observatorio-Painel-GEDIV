"""Lupa por célula (24/12/2026): segundo motor de OCR em toda decisão da GEDIV, começando pelas que ficaram retidas.

O Tesseract é o motor de todos os outros leitores de imagem; em letra pequena ele erra o mesmo algarismo em todas as leituras. Aqui
entra outro motor, o RapidOCR (modelos do PaddleOCR em ONNX, Apache-2.0, gratuito, roda local, nada sai do computador):

1. a grade da tabela dá o lugar de cada célula; a célula é recortada sem as bordas e separada em linhas de texto pela tinta. O motor só
   lê: não procura texto na página, então não alcança a coluna vizinha;
2. a linha da decisão é achada pelo que já estava gravado (processo ou documento, matrícula, nome), sem lista nem gabarito;
3. cada valor precisa sair igual em duas ampliações do RapidOCR E bater com outro motor: o valor que o leitor principal já tinha gravado ou,
   se ele estava vazio ou errado, a mesma célula relida pelo Tesseract (nível em romano: pela forma do desenho). Matrícula também passa pelo
   dígito verificador. Um motor sozinho nunca grava nem libera;
4. o que estava vazio é preenchido; o que muda guarda o valor de antes em ``detalhe["lupa_celula"]``;
5. decisão já liberada só é relida nas outras ampliações se a primeira leitura discordar do gravado (nome ou cargo cortado na quebra da célula);
6. sem o RapidOCR instalado, nada muda: a decisão continua retida.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

VERSAO = "lupa-celula-2"
RESOLUCAO = 300
PROCURA = 450                 # leitura da página inteira, para achar a linha
AMPLIACOES = (450, 600)       # leituras que precisam concordar
_OUTRO_MOTOR = (600, 450, 750)      # ampliações da célula relida pelo Tesseract
PAGINAS_POR_VEZ = 20
_ROMANOS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
_IMPRESSO = re.compile(r"[A-Z]{2,6}-(?:PSE|PRC|OFI)-20\d\d[/-]\d{3,6}")
_AVISOS = {"matricula": r"matr[ií]cula impressa e n[aã]o lida", "cargo": r"cargo impresso e n[aã]o lido|nenhum cargo (?:foi )?separado",
           "periodo": r"dias ou per[ií]odo impressos", "nivel": r"leitura sem sentido depois do cargo", "impresso": r"processo n[aã]o reconhecido na linha"}
_motor = None


def disponivel() -> bool:
    if os.environ.get("GEDIV_LUPA_CELULA") == "0":
        return False
    try:
        import rapidocr  # noqa: F401
        return True
    except Exception:
        return False


def _ler_tira(tira) -> str:
    """Uma linha de texto já recortada."""
    global _motor
    import numpy as np
    if _motor is None:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        from ..leitura import modelos
        _motor = RapidOCR(params={"Rec.model_path": str(modelos.LATINO), "Rec.lang_type": LangRec.LATIN, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE,
                                  "EngineConfig.onnxruntime.intra_op_num_threads": 1, "Global.log_level": "critical"})
    lido = _motor(np.array(tira.convert("RGB")), use_det=False, use_cls=False, use_rec=True)
    return lido.txts[0] if lido.txts else ""


# ---- geometria --------------------------------------------------------------------------------------------------------------------
def linhas_de_texto(celula) -> list[tuple[int, int, int, int]]:
    """Caixas das linhas de texto da célula, pela tinta. O acento e o til ficam com a linha deles; cisco não é linha."""
    larg, alt = celula.size
    binaria = celula.convert("L").point(lambda p: 255 if p < 150 else 0)
    faixas, inicio = [], None
    for y in range(alt + 1):
        tem = y < alt and binaria.crop((0, y, larg, y + 1)).getbbox() is not None
        if tem and inicio is None:
            inicio = y
        elif not tem and inicio is not None:
            faixas.append([inicio, y])
            inicio = None
    if not faixas:
        return []
    maior = max(b - a for a, b in faixas)
    juntas: list[list[int]] = []
    for a, b in faixas:
        if juntas and b - juntas[-1][0] <= 1.35 * maior and min(b - a, juntas[-1][1] - juntas[-1][0]) < 0.45 * maior:
            juntas[-1][1] = b
        else:
            juntas.append([a, b])
    saida = []
    for a, b in juntas:
        if b - a >= max(6, 0.45 * maior):
            x0, _, x1, _ = binaria.crop((0, a, larg, b)).getbbox()
            saida.append((x0, a, x1, b))
    return saida


def ler_celula(celula, ler=_ler_tira) -> str:
    from PIL import Image
    textos = []
    for x0, y0, x1, y1 in linhas_de_texto(celula):
        m = max(3, (y1 - y0) // 5)
        c = celula.convert("L").crop((max(0, x0 - 2 * m), max(0, y0 - m), min(celula.size[0], x1 + 2 * m), min(celula.size[1], y1 + m)))
        tira = Image.new("L", (max(c.size[0], int(c.size[1] * 1.2)) + 2 * m, c.size[1] + 2), 255)
        tira.paste(c, (m, 1))
        textos.append(ler(tira))
    return " ".join(t for t in textos if t)


def colunas(grade: dict) -> list[tuple[int, int]]:
    """As colunas da grade e a última, quando a borda da direita não foi reconhecida (434/2026, DOE de 11/08/2026: sumia o nível novo)."""
    achadas = list(grade["colunas"])
    sobra = grade["bbox"][2] - achadas[-1][1]
    if sobra > 0.6 * min(b - a for a, b in achadas):
        achadas.append((achadas[-1][1] + 3, grade["bbox"][2]))
    return achadas


def linhas_da_grade(grade: dict) -> list[tuple[int, int]]:
    """As linhas da grade e a que ficou depois do último traço, no pé da coluna (434/2026, DOE de 11/08/2026: a borda de baixo não saiu).
    Se ali não houver linha da tabela, ela não casa com decisão nenhuma."""
    fim = grade["bbox"][3]
    return [*grade["linhas"], (fim + 3, fim + 3 + int(1.1 * max(b - a for a, b in grade["linhas"])))]


def recortar(desenhar, coluna, faixa, dpi: int):
    e = dpi / RESOLUCAO
    return desenhar(dpi).crop((int((coluna[0] + 2) * e) + 1, int((faixa[0] + 2) * e) + 1, int((coluna[1] - 2) * e), int((faixa[1] - 2) * e)))


# ---- valores ----------------------------------------------------------------------------------------------------------------------
def _limpo(texto) -> str:
    t = unicodedata.normalize("NFD", str(texto or "").upper()).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Z0-9/.\- ]", " ", t).split())


def _letras(texto) -> str:
    return re.sub(r"[^A-Z0-9]", "", _limpo(texto))


def _impresso(texto) -> str:
    """Número do processo ou do documento, na escrita impressa. O hífen da quebra de linha não some; nada é completado."""
    t = _limpo(texto).replace(" ", "")
    return t if _IMPRESSO.fullmatch(t) else ""


def _digitos(texto) -> str:
    return re.sub(r"\D", "", str(texto or "")) if re.fullmatch(r"[\d.\- ]+", str(texto or "").strip()) else ""


def nivel(texto) -> str:
    """"NÍVEL 3" ou romano. O motor escreve a haste do I como I, l, 1 ou |; só hastes e V/X valem."""
    t = _letras(texto)
    m = re.fullmatch(r"NIVEL([1-9]|10)", t)
    if m:
        return _ROMANOS[int(m[1]) - 1]
    t = re.sub(r"[Il1|]", "I", re.sub(r"\s", "", str(texto or "")))
    return t if t in _ROMANOS else ""


def classe(texto) -> str:
    t = _letras(texto)
    return t if re.fullmatch("[A-F]", t) else ""


def _data(texto) -> str:
    t = re.sub(r"\s", "", str(texto or ""))
    return t if re.fullmatch(r"\d{2}/\d{2}/\d{4}", t) else ""


def _dias(texto) -> str:
    t = str(texto or "").strip()
    return t.replace(".", "") if re.fullmatch(r"\d{1,5}|\d{1,3}\.\d{3}", t) else ""


def papeis(celulas: list[str], cabecalho: list[str] = (), gravado: str = "") -> dict[str, int]:
    """{campo: coluna}. Processo e matrícula pelo formato do que está impresso; o nome é a coluna seguinte à matrícula e o cargo, a outra;
    nível e classe são as duas últimas, quando as duas trazem o mesmo tipo de valor."""
    p: dict[str, int] = {}
    for i, t in enumerate(celulas):
        if "impresso" not in p and _impresso(t):
            p["impresso"] = i
        elif "matricula" not in p and 6 <= len(_digitos(t)) <= 9 and _dv(t):
            p["matricula"] = i
    if "matricula" not in p or "impresso" not in p:
        return {}
    if any(re.search(r"\d{3}", t) for t in cabecalho):        # continuação sem cabeçalho: a primeira linha já é de dados
        cabecalho = ()
    texto = [i for i, t in enumerate(celulas) if i not in p.values() and len(re.sub(r"[^A-Z]", "", _limpo(t))) >= 5
             and not nivel(t) and not re.search(r"\d{3}", t)]
    titulos = [_letras(t) for t in cabecalho]
    datas = [i for i, t in enumerate(celulas) if _data(t)]
    if len(datas) == 2 and datas[0] > 0 and datas[1] == datas[0] + 1 and _dias(celulas[datas[0] - 1]) and datas[0] - 1 not in p.values():
        p.update(dias=datas[0] - 1, periodo_inicial=datas[0], periodo_final=datas[1])
    a, b = len(celulas) - 2, len(celulas) - 1
    progressao = any(ler(celulas[a]) and ler(celulas[b]) for ler in (nivel, classe))
    nome = [i for i in texto if i < len(titulos) and titulos[i] in ("NOME", "SERVIDOR", "SERVIDORA", "NOMEDOSERVIDOR", "INTERESSADO")]
    if not nome:             # sem título: a coluna que já bate com o nome gravado; senão, só em progressão, onde o nome vem antes do cargo
        nome = [i for i in texto if gravado and _letras(celulas[i]) == _letras(gravado)] or (texto[:1] if progressao else [])
    if nome:
        p["servidor"] = nome[0]
        resto = [i for i in texto if i > nome[0]]
        if resto and (progressao and (not titulos or resto[0] >= len(titulos)) or resto[0] < len(titulos) and titulos[resto[0]].startswith("CARGO")):
            p["cargo"] = resto[0]
    if a > max(p.values()):
        if nivel(celulas[a]) and nivel(celulas[b]):
            p["nivel_anterior"], p["nivel_atual"] = a, b
        elif classe(celulas[a]) and classe(celulas[b]):
            p["classe_anterior"], p["classe_posterior"] = a, b
    return p


def _dv(texto) -> bool:
    from .csv_diario import digito_matricula_ok
    return digito_matricula_ok(_digitos(texto)) is True


def localizar(decisoes: list[dict], linhas: list[list[str]], resenha_da_linha=lambda n: "") -> dict[str, int]:
    """{id: linha da tabela}. Vale a linha com mais valores iguais aos gravados. Empate (o mesmo documento em duas tabelas da página, 440/2026,
    DOE de 11/08/2026) só se resolve pelo título da resenha logo acima da tabela. Linha pedida por duas decisões não é de nenhuma."""
    marcas = []
    for celulas in linhas:
        marcas.append(({_letras(t) for t in celulas if _impresso(t)}, {_digitos(t) for t in celulas if len(_digitos(t)) >= 6}, {_letras(t) for t in celulas}))
    pedidos: dict[str, int] = {}
    empates: dict[str, list[int]] = {}
    for d in decisoes:
        alvo = (_letras(d.get("impresso")), re.sub(r"\D", "", d.get("matricula") or ""), _letras(d.get("servidor")))
        pontos = [sum(bool(v) and v in m[k] for k, v in enumerate(alvo)) for m in marcas]
        melhor = max(pontos, default=0)
        if melhor and pontos.count(melhor) == 1:
            pedidos[d["id"]] = pontos.index(melhor)
        elif melhor:
            empates[d["id"]] = [n for n, v in enumerate(pontos) if v == melhor]
    for d in decisoes:
        livres = [n for n in empates.get(d["id"], ()) if n not in pedidos.values() and d.get("numero") and resenha_da_linha(n) == d["numero"]]
        if len(livres) == 1:
            pedidos[d["id"]] = livres[0]
    return {i: n for i, n in pedidos.items() if list(pedidos.values()).count(n) == 1}


def _algarismo_do_nivel(celula) -> str:
    """"NÍVEL 4" em que o Tesseract lê a palavra e perde o algarismo: ele é relido sozinho, no fim da linha."""
    from PIL import ImageOps
    from ..leitura import ocr
    caixas = linhas_de_texto(celula)
    if len(caixas) not in (1, 2):
        return ""
    x0, y0, x1, y1 = caixas[0]
    linha = celula.convert("L").crop(caixas[0])
    if not _letras(ocr.texto(ImageOps.expand(linha, 20, 255), config="--psm 7")).startswith("NIVE"):
        return ""
    if len(caixas) == 2:                       # "NÍVEL" numa linha e o algarismo na de baixo
        algarismo = celula.convert("L").crop(caixas[1])
    else:
        binaria = linha.point(lambda p: 255 if p < 150 else 0)
        vazias = [x for x in range(linha.size[0]) if binaria.crop((x, 0, x + 1, y1 - y0)).getbbox() is None]
        if not vazias:
            return ""
        algarismo = linha.crop((vazias[-1], 0, x1 - x0, y1 - y0))
    algarismo = ImageOps.expand(algarismo, 30, 255)
    lido = (ocr.texto(algarismo, config="--psm 10 -c tessedit_char_whitelist=0123456789") or "").strip()
    return nivel(f"NIVEL{lido}") if lido else ""


def _tesseract(campo: str, celula) -> str:
    """A mesma célula pelo outro motor. Nível em romano: pela forma do desenho, que o Tesseract não lê bem."""
    from PIL import ImageOps
    from ..leitura import ocr, releitura_celula
    com_margem = ImageOps.expand(celula, 20, 255)
    if campo in ("dias", "periodo_inicial", "periodo_final"):
        return _normal(campo, ocr.texto(com_margem, config="--psm 7 -c tessedit_char_whitelist=0123456789/."))
    if campo == "matricula":
        return _digitos(ocr.numero(com_margem))
    if campo in ("nivel_anterior", "nivel_atual"):
        caixas = linhas_de_texto(celula)
        so_o_texto = ImageOps.expand(celula.convert("L").crop(caixas[0]), 12, 255) if len(caixas) == 1 else celula
        return releitura_celula._romanos_por_forma(celula) or releitura_celula._romanos_por_forma(so_o_texto) or releitura_celula._nivel_por_extenso(com_margem) or _algarismo_do_nivel(celula)
    if campo in ("classe_anterior", "classe_posterior"):
        return classe(ocr.texto(com_margem, config="--psm 10 -c tessedit_char_whitelist=ABCDEF")) or classe(ocr.texto(com_margem, config="--psm 7"))
    return _normal(campo, ocr.texto(com_margem, config="--psm 6"))


def periodo(celulas: list[str]) -> dict[str, object]:
    """Dias e datas do Tempo de Serviço, quando a conta fecha: do primeiro ao último dia são exatamente os dias impressos. A conta é a
    segunda prova; sem ela, nada é confirmado."""
    from datetime import datetime
    datas = [(i, m[0]) for i, t in enumerate(celulas) if (m := re.fullmatch(r"\d{2}/\d{2}/\d{4}", t.replace(" ", "")))]
    if len(datas) != 2 or datas[0][0] == 0:
        return {}
    dias = celulas[datas[0][0] - 1].replace(".", "").strip()
    try:
        a, b = (datetime.strptime(d, "%d/%m/%Y") for _, d in datas)
    except ValueError:
        return {}
    if not dias.isdigit() or (b - a).days + 1 != int(dias):
        return {}
    return {"dias": int(dias), "periodo_inicial": datas[0][1], "periodo_final": datas[1][1]}


def _so_sobra_o_asterisco(lido: str, valor: str) -> bool:
    """O Tesseract lê os asteriscos do republicado como letras soltas ("**** " vira "DAD"). Vale se, tirado um pedaço curto, sobra o nome."""
    a, b = _letras(lido), _letras(valor)
    sobra = len(a) - len(b)
    return 0 < sobra <= 6 and len(b) >= 8 and any(a[:i] + a[i + sobra:] == b for i in range(len(b) // 2, len(b) + 1))


def _tesseract_confere(campo: str, valor: str, celulas, com_asterisco: bool = False) -> bool:
    """O outro motor viu o mesmo valor? Número e nome são longos: basta uma ampliação igual. Letra e nível são curtos: vale a primeira
    leitura que não sai vazia."""
    for celula in celulas:
        lido = _tesseract(campo, celula)
        if campo.startswith(("nivel", "classe")):
            if lido:
                return lido == valor
        elif lido and (_letras(lido) == _letras(valor) or com_asterisco and _so_sobra_o_asterisco(lido, valor)):
            return True
    return False


def _texto(texto) -> str:
    """Nome ou cargo. A barra sozinha é a haste do I ("BASICA |")."""
    return _limpo(re.sub(r"(?<!\S)[|](?!\S)", "I", str(texto or "")))


def _mesmo_desenho(a: str, b: str) -> bool:
    """Diferem só em letras de desenho igual (I, L, 1)? Aí a imagem não decide, e o que está gravado não é trocado."""
    a, b = _letras(a), _letras(b)
    return a != b and re.sub("[L1]", "I", a) == re.sub("[L1]", "I", b)


def _normal(campo: str, texto) -> str:
    return {"impresso": _impresso, "matricula": _digitos, "nivel_anterior": nivel, "nivel_atual": nivel, "classe_anterior": classe,
            "classe_posterior": classe, "dias": _dias, "periodo_inicial": _data, "periodo_final": _data}.get(campo, _texto)(texto)


def _coluna_da_lotacao(gravado: dict, celulas: list[str], usadas) -> int | None:
    """A coluna com a lotação já gravada, quando a célula difere dela por uma letra ("SEC.EST.LEDUCACAO", 192/2026, DOE de 31/03/2026, e
    354/2026, de 09/07/2026). Lotação vazia não é preenchida, e outra secretaria não é troca de letra: nesses casos nada muda."""
    from ..leitura.lotacoes import _a_uma_letra
    antes = _letras(gravado.get("lotacao"))
    if len(antes) < 8:
        return None
    achadas = [i for i, t in enumerate(celulas) if i not in usadas and _letras(t) and _a_uma_letra(_letras(t), antes)]
    return achadas[0] if len(achadas) == 1 and _letras(celulas[achadas[0]]) != antes and not _mesmo_desenho(antes, celulas[achadas[0]]) else None


def conferir_linha(gravado: dict, leituras: list[list[str]], outro_motor_confere, cabecalho: list[str] = ()) -> dict[str, dict]:
    """{campo: {"valor", "por"}} do que os dois motores confirmam na linha. ``leituras``: a linha lida em cada ampliação; ``outro_motor_confere(campo,
    coluna, valor)`` relê a célula com o Tesseract. Campo sem acordo não aparece; ``por`` diz quem é o segundo motor."""
    p = papeis(leituras[0], cabecalho, str(gravado.get("servidor") or ""))
    saida = {}
    for campo, coluna in p.items():
        lidos = [_normal(campo, l[coluna]) for l in leituras]
        chave = (lambda v: _letras(v)) if campo in ("servidor", "cargo", "impresso") else (lambda v: v)
        if not lidos[0] or len({chave(v) for v in lidos}) != 1 or campo == "matricula" and not _dv(lidos[0]):
            continue
        antes = str(gravado.get(campo) or "")
        if campo in ("servidor", "cargo") and _mesmo_desenho(antes, lidos[0]):
            continue
        mesmo = chave(_normal(campo, antes)) == chave(lidos[0]) if antes else False
        valor = lidos[0] if len(set(lidos)) == 1 else (antes if mesmo else "")       # os espaços do nome também têm de se repetir
        if valor and campo == "servidor" and all("*" in l[coluna] for l in leituras) and _so_sobra_o_asterisco(antes, valor):
            mesmo = True               # o leitor principal leu o mesmo nome e mais as letras soltas dos asteriscos
        if mesmo:
            saida[campo] = {"valor": valor, "por": "leitor principal"}
        elif valor and outro_motor_confere(campo, coluna, valor + ("*" if campo == "servidor" and all("*" in l[coluna] for l in leituras) else "")):
            saida[campo] = {"valor": valor, "por": "tesseract"}
    coluna = _coluna_da_lotacao(gravado, leituras[0], p.values()) if p else None
    if coluna is not None:
        lidos = {_texto(l[coluna]) for l in leituras}
        if len(lidos) == 1 and outro_motor_confere("lotacao", coluna, valor := lidos.pop()):
            saida["lotacao"] = {"valor": valor, "por": "tesseract"}
    return saida


def discorda(gravado: dict, celulas: list[str], cabecalho: list[str] = ()) -> list[str]:
    """Campos em que a primeira leitura da lupa difere do que está gravado. Célula que ela não leu não é discordância."""
    saida = []
    p = papeis(celulas, cabecalho, str(gravado.get("servidor") or ""))
    for campo, coluna in p.items():
        lido = _letras(_normal(campo, celulas[coluna]))
        antes = _letras(_normal(campo, gravado.get(campo)))
        if lido and lido != antes and not (campo in ("servidor", "cargo") and _mesmo_desenho(antes, lido)):
            saida.append(campo)
    if p and _coluna_da_lotacao(gravado, celulas, p.values()) is not None:
        saida.append("lotacao")
    return saida


def titulo_acima(desenhar, grade: dict, todas: list[dict]) -> str:
    """Texto do título logo acima da tabela, lido pelo Tesseract, na coluna do jornal. Vazio se há outra tabela ou outro ato no meio."""
    from . import olhar_linha as O
    imagem = desenhar(RESOLUCAO)
    larg, alt = imagem.size
    x0, y0, x1, _ = grade["bbox"]
    if x1 - x0 > larg * 0.6:
        return ""
    cx0, cx1 = (0, larg // 2) if (x0 + x1) / 2 < larg / 2 else (larg // 2, larg)
    acima = [g["bbox"][3] for g in todas if g is not grade and g["bbox"][3] <= y0 and cx0 <= (g["bbox"][0] + g["bbox"][2]) / 2 < cx1]
    inicio = max([int(alt * O._TOPO), *acima])
    texto = _limpo(O._ler(imagem.crop((cx0, inicio, cx1, y0)), "--psm 6")) if y0 - inicio > 20 else ""
    ultimo = list(re.finditer(r"RESENHA", texto))
    return texto[ultimo[-1].start():] if ultimo else ""


def ler_pagina(caminho, numero: int, decisoes: list[dict], ler=_ler_tira) -> dict[str, dict]:
    """{id: {"campos": ..., "resenha": título acima da tabela, "titulo": texto dele}} das decisões localizadas na página."""
    from ..leitura import ocr
    from ..leitura.tabela_raster import grades
    from . import olhar_linha as O
    desenhar = O._pagina(caminho, numero)
    todas = grades(desenhar(RESOLUCAO), RESOLUCAO, 2)
    linhas = [(g, colunas(g), f) for g in todas for f in linhas_da_grade(g)]
    primeira = [[ler_celula(recortar(desenhar, c, f, PROCURA), ler) for c in cs] for _, cs, f in linhas]
    saida, titulos = {}, {}
    ocr.iniciar_arquivo()
    ocr.iniciar_pagina()
    por_id = {d["id"]: d for d in decisoes}

    def do_titulo(n: int) -> tuple[str, str]:
        grade = linhas[n][0]
        if id(grade) not in titulos:
            titulos[id(grade)] = (O.resenha_acima(desenhar, grade, todas), titulo_acima(desenhar, grade, todas))
        return titulos[id(grade)]
    for ident, n in localizar(decisoes, primeira, lambda n: do_titulo(n)[0]).items():
        grade, cs, faixa = linhas[n]
        topo = next(k for k, l in enumerate(linhas) if l[0] is grade)
        if not por_id[ident].get("nova", True) or not por_id[ident].get("retida", True) and not discorda(por_id[ident], primeira[n], primeira[topo]):
            continue
        leituras = [primeira[n], *([ler_celula(recortar(desenhar, c, faixa, dpi), ler) for c in cs] for dpi in AMPLIACOES if dpi != PROCURA)]
        campos = conferir_linha(por_id[ident], leituras, lambda campo, c, valor: _tesseract_confere(
            campo, valor.rstrip("*"), (recortar(desenhar, cs[c], faixa, dpi) for dpi in _OUTRO_MOTOR), valor.endswith("*")), primeira[topo])
        resenha, titulo = do_titulo(n)
        impresso = _letras(por_id[ident].get("impresso"))
        saida[ident] = {"versao": VERSAO, "campos": campos, "resenha": resenha, "titulo": titulo[:400],
                        "documento_repetido": bool(impresso) and sum(impresso in map(_letras, l) for l in primeira) > 1}
    return saida


# ---- base -------------------------------------------------------------------------------------------------------------------------
def gravar_campos(con, ident: str, lido: dict) -> list[str]:
    """Preenche o vazio e corrige o que os dois motores leram diferente do gravado. O valor de antes fica guardado; repetir não muda nada."""
    r = con.execute("SELECT processo, matricula, servidor, cargo, detalhe FROM decisao WHERE id = ?", (ident,)).fetchone()
    if r is None:
        return []
    atual = dict(zip(("processo", "matricula", "servidor", "cargo"), r[:4]))
    if "lotacao" in lido["campos"]:
        atual["lotacao"] = con.execute("SELECT lotacao FROM decisao WHERE id = ?", (ident,)).fetchone()[0]
    det = json.loads(r[4] or "{}") or {}
    mudou: dict[str, object] = {}
    corrigidos = (det.get("republicacao_corrigiu") or {}).get("antes") or {}
    for campo, x in lido["campos"].items():
        valor = x["valor"]
        if campo in corrigidos:            # a republicação já corrigiu este campo: a célula da original não volta por cima
            continue
        if campo == "dias":
            valor = int(valor)
        if campo == "impresso":
            campo = "numero_documento_impresso" if "-OFI-" in valor else "processo"
        antes = atual[campo] if campo in atual else det.get(campo)
        if campo == "matricula":
            if re.sub(r"\D", "", antes or "") == valor:
                continue
            valor = f"{valor[:-1]}-{valor[-1]}"
        elif antes == valor or isinstance(valor, str) and _limpo(antes) == _limpo(valor):
            continue
        elif campo in ("servidor", "cargo") and antes and _letras(antes) == _letras(valor) and antes.count(" ") >= valor.count(" "):      # o RapidOCR às vezes junta palavras
            continue
        mudou[campo] = antes
        if campo in atual:
            atual[campo] = valor
        else:
            det[campo] = valor
            det.pop(campo + "_nao_lida", None)
    lidos = lido["campos"]
    feitos = [k for k in ("matricula", "cargo", "impresso") if k in lidos]
    if {"nivel_anterior", "nivel_atual"} <= lidos.keys() or {"classe_anterior", "classe_posterior"} <= lidos.keys():
        feitos.append("nivel")
    if {"dias", "periodo_inicial", "periodo_final"} <= lidos.keys():
        feitos.append("periodo")
        aviso = "os dias publicados não fecham com o período; mantido como publicado"
        if not periodo([lidos[k]["valor"] for k in ("dias", "periodo_inicial", "periodo_final")]) and aviso not in (det.get("observacoes") or []) \
                and any(re.search(_AVISOS["periodo"], p, re.I) for p in det.get("pendencias") or []):
            det["observacoes"] = [*(det.get("observacoes") or []), aviso]
    avisos = det.get("pendencias") or []
    restam = [p for p in avisos if not any(re.search(_AVISOS[k], p, re.I) for k in feitos)]
    if not mudou and restam == avisos:
        return []
    det["pendencias"] = restam
    if not restam:
        det.pop("pendencias")
    det["lupa_celula"] = {"versao": VERSAO, "antes": {**mudou, **(det.get("lupa_celula") or {}).get("antes", {})}}
    con.execute("UPDATE decisao SET processo = ?, matricula = ?, servidor = ?, cargo = ?, detalhe = ? WHERE id = ?",
                (atual["processo"], atual["matricula"], atual["servidor"], atual["cargo"], json.dumps(det, ensure_ascii=False), ident))
    if "lotacao" in mudou:
        con.execute("UPDATE decisao SET lotacao = ? WHERE id = ?", (atual["lotacao"], ident))
    return sorted(mudou)


def _conflito_respondido(con, ident: str, campos: dict) -> bool:
    """Duas versões do mesmo PDF leram a linha diferente: o que os dois motores leram na célula é igual a uma delas? O registro do conflito
    fica como está."""
    abertos = con.execute("SELECT campo, valor_vigente, valor_proposto FROM conflito WHERE alvo_id = ? AND estado = 'ABERTO'", (ident,)).fetchall()
    return bool(abertos) and all(c in campos and _letras(campos[c]["valor"]) in (_letras(a), _letras(b)) for c, a, b in abertos)


def examinar(con, acervo, retidas: set[str], versao_conferencia: str, alertas, avisar, limite: int | None = None) -> dict:
    """Passa a lupa nas decisões ainda não vistas, página por página (as ``retidas`` primeiro), e guarda o resultado em ``consenso.resenhas["lupa"]``.
    ``alertas``: função que devolve {id: [regras]} depois das correções. O que já foi visto é só regravado, sem ler de novo."""
    from ..gerencias.gediv.republicacao_pares import _como_impressa
    from .concordancia import _IMPRESSO as SQL_IMPRESSO, _num_resenha
    limite = int(os.environ.get("GEDIV_LUPA_PAGINAS", PAGINAS_POR_VEZ)) if limite is None else limite
    vistas, paginas, feitas, republicadas = {}, {}, {}, set()
    for i, sha, pag, impresso, mat, nome, cargo, detalhe, bruto, numero, natureza, lotacao in con.execute(
            f"SELECT d.id, d.sha256, d.pagina, {SQL_IMPRESSO}, d.matricula, d.servidor, d.cargo, d.detalhe, c.resenhas, a.numero, a.natureza, d.lotacao FROM decisao d JOIN ato a "
            "ON a.id = d.ato_id LEFT JOIN consenso c ON c.decisao_id = d.id WHERE a.gerencia = 'GEDIV' "
            "AND (d.vigente = 1 AND a.natureza = 'ORIGINAL' AND c.versao = ? OR a.natureza = 'REPUBLICACAO') ORDER BY a.data_publicacao DESC, d.sha256, d.pagina", (versao_conferencia,)).fetchall():
        det, v = _como_impressa(json.loads(detalhe or "{}") or {}), json.loads(bruto or "{}") or {}
        lupa = v.get("lupa") or {}
        if natureza == "REPUBLICACAO":        # não é decisão nova e pode não ter consenso: a marca de vista fica no detalhe dela
            republicadas.add(i)
            lupa = {"versao": det.get("lupa_vista")}
        nova = lupa.get("versao") != VERSAO and (i in retidas or not lupa.get("campos"))      # a que a lupa já provou fica como está
        if lupa.get("campos"):
            feitas[i] = lupa
        vistas[i] = v
        paginas.setdefault((sha, int(pag)), []).append(
            {**{k: det.get(k) for k in ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior", "dias", "periodo_inicial", "periodo_final")}, "id": i, "impresso": impresso,
             "matricula": mat, "servidor": nome, "cargo": cargo, "lotacao": lotacao, "retida": i in retidas, "nova": nova, "numero": _num_resenha(numero)})
    conta = {"paginas": 0, "localizadas": 0, "campos_gravados": 0, "republicacoes_corrigidas": 0}
    lidas: dict[str, dict | None] = {}
    if disponivel():
        fila = [p for p in paginas.items() if any(d["nova"] for d in p[1])]
        fila.sort(key=lambda p: not any(d["nova"] and d["retida"] for d in p[1]))              # as retidas primeiro
        for (sha, pag), linhas in fila[:limite]:
            caminho = acervo.caminho(sha)
            if not caminho.is_file():
                continue
            try:
                achadas = ler_pagina(caminho, pag, linhas)
            except Exception as erro:              # página corrompida, motor sem modelo: a linha continua retida
                avisar(f"lupa por célula não rodou numa página: {type(erro).__name__}")
                continue
            conta["paginas"] += 1
            conta["localizadas"] += len(achadas)
            lidas.update({d["id"]: achadas.get(d["id"]) or {"versao": VERSAO, "campos": {}} for d in linhas if d["nova"]})
    with con:
        for i, l in {**feitas, **lidas}.items():
            campos = gravar_campos(con, i, l)
            conta["campos_gravados"] += len(campos)
            if i in republicadas:
                conta["republicacoes_corrigidas"] += bool(campos)
                det = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (i,)).fetchone()[0] or "{}") or {}
                con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps({**det, "lupa_vista": VERSAO}, ensure_ascii=False), i))
    todas = {i: l for i, l in {**feitas, **lidas}.items() if i not in republicadas}
    if todas:
        from .csv_diario import DE_OUTRA_PUBLICACAO
        regras = alertas()
        with con:
            for i, l in todas.items():
                atuais = [x for x in regras.get(i, []) if x != "conflito aberto" or not _conflito_respondido(con, i, l["campos"])]
                if i not in retidas and "regras" in l:     # já liberada: o Diário que chegou hoje não a prende de novo (26/12/2026)
                    atuais = [x for x in atuais if x in l["regras"] or x not in DE_OUTRA_PUBLICACAO]
                nova = {**l, "regras": atuais}
                if nova != (vistas[i].get("lupa") or None):
                    con.execute("UPDATE consenso SET resenhas = ? WHERE decisao_id = ?", (json.dumps({**vistas[i], "lupa": nova}, ensure_ascii=False), i))
    return conta


_CONFLITO_DE_IDENTIDADE = ("mesmo processo com outra matrícula", "nome diferente em outra publicação da mesma matrícula")


def confirma(lupa: dict | None, linha: dict, pendencias_do_ato: list, explica=None) -> bool:
    """A linha está provada por dois motores? ``linha``: impresso, matrícula, servidor, nível e classe gravados, documento, nº da resenha,
    modalidade e resultado do ato. As regras que a própria célula responde não seguram; as outras, sim."""
    from .csv_diario import _ESPACO_DIFERENTE, digito_matricula_ok, pendencia_informativa
    campos = (lupa or {}).get("campos") or {}
    chave = lambda c, v: re.sub(r"\D", "", v or "") if c == "matricula" else _letras(v)
    if any(c not in campos or chave(c, linha.get(c)) != chave(c, campos[c]["valor"]) for c in ("impresso", "matricula", "servidor")):
        return False
    if digito_matricula_ok(linha["matricula"]) is not True:
        return False
    for c in ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior"):       # publicado e gravado: os dois motores têm de concordar
        if linha.get(c) and (c not in campos or campos[c]["valor"] != linha[c]):
            return False
    regras = set(lupa.get("regras") or [])
    if linha.get("documento"):
        regras.discard("processo ausente")
    if _limpo(linha["servidor"]) == _limpo(campos["servidor"]["valor"]):
        regras -= {"nome com palavras coladas", _ESPACO_DIFERENTE}
    regras -= set(_CONFLITO_DE_IDENTIDADE)                 # impresso assim: as decisões ficam como o Diário publicou (mesma regra do leitor por linha)
    if regras == {"pendência do classificador"}:
        pesam = [p for p in pendencias_do_ato if not pendencia_informativa(p)]
        titulo = lupa.get("titulo") or ""
        inteiro = bool(linha.get("numero")) and lupa.get("resenha") == linha["numero"] and (linha.get("modalidade") or "?") in titulo \
            and bool(linha.get("resultado")) and re.search(r"\bINDEFERI" if linha["resultado"] == "INDEFERIDO" else r"\bDEFERI", titulo)
        if pesam and all((explica and explica.search(p)) or ("título cortado" in p and inteiro) for p in pesam):
            regras = set()
    return not regras
