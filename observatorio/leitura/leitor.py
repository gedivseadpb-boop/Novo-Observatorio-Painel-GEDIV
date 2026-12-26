"""Leitura dos arquivos do acervo e gravação do texto por página no banco.

Para cada página:
1. tenta o texto nativo do PDF, reconstruído por colunas;
   1a. se um trecho usa fonte sem mapeamento de caracteres (o texto sai como "(cid:12)(cid:7)…"), só esse
       trecho é lido por OCR e recolocado no lugar — método TEXTO+OCR (visto no DOE de 02/10/2026, p. 5);
2. se não houver texto, aplica OCR em português (Tesseract) e reconstrói por colunas
   a partir da posição das palavras reconhecidas;
3. atribui uma qualidade, para que nada duvidoso siga adiante como se fosse confiável.

Qualidade da página:
    OK                 texto nativo íntegro, ou OCR com boa confiança;
    BAIXA_CONFIANCA    OCR com confiança média abaixo de 75;
    ILEGIVEL           OCR com confiança abaixo de 50, ou sem palavras reconhecidas em página com conteúdo gráfico;
    INCONSISTENTE      texto nativo com caracteres corrompidos em proporção relevante, sem OCR para recuperá-los;
    OCR_INDISPONIVEL   a página exige OCR e o Tesseract (com idioma português) não está instalado;
    TEXTO_PARCIAL      página MISTA: há texto nativo, mas também uma imagem grande cujo conteúdo não pôde ser lido
                       (sem OCR disponível); o texto nativo é guardado e a página fica pendente;
    VAZIA              página sem texto e sem conteúdo gráfico;
    LEITURA_INCOMPLETA (Etapa 05.3.4) o OCR deixou de ler linhas que têm tinta na imagem, mesmo depois de nova
                       tentativa só sobre elas: a página fica pendente, com o que foi lido guardado;
    ERRO_NA_PAGINA     um erro nesta página não derruba o arquivo: fica o texto nativo, pendente, com o motivo no aviso;
    OCR_ESGOTADO       o OCR estourou o tempo da chamada, da página ou do arquivo: fica o texto nativo, pendente.

Completude (Etapa 05.3.4), além do sinal "(cid:N)":
- fonte com mapeamento ERRADO de caracteres (o texto sai como letras, mas sem vogais ou cheio de sinais): as palavras
  dessa fonte são tratadas como ilegíveis e relidas por OCR, como as "(cid:N)";
- imagem sem nenhuma palavra por cima, mesmo pequena (uma tabela colada como figura): só a região é lida por OCR;
- página por OCR: faixas com tinta de texto e nenhuma palavra reconhecida são relidas uma a uma; as que continuarem
  sem leitura deixam a página como LEITURA_INCOMPLETA.

Cada arquivo é gravado em uma única transação: ou fica lido por inteiro, ou continua na
fila. Arquivos já lidos pela mesma versão do leitor são pulados; mudar a versão faz todos
voltarem à fila, sem apagar nada do acervo. Não conhece regras de nenhuma gerência.
"""
from __future__ import annotations

import functools
import math
import re
import time
import unicodedata
from pathlib import Path

from ..nucleo.acervo import Acervo
from ..nucleo.banco import Banco
from . import foto, ocr, tabela_ocr, tabela_raster
from .pagina import Palavra, identificar_edicao, ler_pagina

VERSAO = "0.8"           # 0.4: cache liberado por página; 0.5: OCR de tabela pela grade vetorial;
                         # 0.6: tolerância proporcional ao corpo da letra; leitura de caracteres sobrepostos
                         # 0.7 (Etapa 05.3.4): linhas de tabela pela geometria, regiões da página, completude do OCR
                         # 0.8 (Etapa 05.3.5): alinhamento do fragmento à célula; conferência dos trechos relidos;
                         #      aviso de texto em contorno e de imagem não examinada
MIN_CARACTERES = 20       # abaixo disso a página é tratada como sem texto nativo
RESOLUCAO_OCR = 300       # pontos por polegada
RESOLUCAO_OCR_TRECHO = 400  # trechos com fonte ilegível costumam ser tabelas em corpo 4: mais resolução
MIN_SINAIS_ILEGIVEIS = 10   # sinais "(cid:N)" num bloco para justificar o OCR do trecho (uma linha inteira costuma vir como uma só "palavra")
CONFIANCA_BOA, CONFIANCA_MINIMA = 75.0, 50.0
FRACAO_IMAGEM_MISTA = 0.25  # imagens cobrindo esta fração da página, junto com texto nativo, indicam página mista
_CORROMPIDO = re.compile(r"\(cid:\d+\)|�")
# Distância horizontal máxima entre letras de uma mesma palavra, PROPORCIONAL ao corpo da letra. Uma tolerância
# fixa em pontos não serve às tabelas do DOE, que usam corpos de 4 a 8 pt: com 3 pt (padrão do pdfplumber) colava
# "LICENÇAPARATRATAR" (04/11/2026); com 1,5 pt ainda colava nomes em tabelas de corpo 4,3 pt (vão de 0,87 pt entre
# palavras, 05/11/2026). Medido em 513 páginas de 12 edições oficiais (12/11/2026): com 0,15 do corpo, 17 páginas
# ficam mais próximas da leitura independente (pypdfium2) que com 1,5 pt, e nenhuma piora.
TOLERANCIA_X_PROPORCIONAL = 0.15
# Caracteres de fontes diferentes desenhados no MESMO lugar (correção impressa por cima do texto original, DOE
# 05/11/2026, resenha 564: camada de texto "A", impresso visível "D" em fonte sem mapeamento). A palavra é relida por
# OCR do próprio recorte, que devolve o que está visível na publicação.
SOBREPOSICAO_MAX_PT = 0.6
RESOLUCAO_OCR_PALAVRA = 400


# --- Etapa 05.3.4: fontes com mapeamento errado, regiões sem texto e linhas não lidas ---------------------------
MIN_LETRAS_FONTE = 40          # letras de uma fonte na página para julgá-la
MAX_FRACAO_ESTRANHOS = 0.30    # sinais fora do alfabeto, dos algarismos e da pontuação comum
MIN_FRACAO_VOGAIS_VIZINHAS = 0.25   # a mesma medida, mais exigente, para as células coladas a um trecho já ilegível da mesma fonte
MIN_FRACAO_VOGAIS = 0.18       # em português as vogais passam de 40% das letras; abaixo disto o texto não é texto
_COMUNS = set(" .,;:!?()[]{}/\\-–—_'\"“”‘’ºª°%$&*+=<>@#|§")
_VOGAIS = set("AEIOUÁÀÂÃÉÊÍÓÔÕÚÜaeiouáàâãéêíóôõúü")
MIN_AREA_IMAGEM = 0.015        # fração da página a partir da qual uma imagem sem palavras por cima é lida por OCR
MIN_LADO_IMAGEM = (60.0, 12.0)  # largura e altura mínimas (pt): um traço ou um ícone não são texto
MAX_DESVIO_FAIXA, MAX_VAO_FAIXA = 25.0, 12.0   # imagem baixa na mesma coluna e encostada na da tabela (pt): é o título dela
MIN_PALAVRAS_REGIAO = 3
MIN_LINHAS_IGNORADAS = 3        # figura sem palavras, mas com 3 ou mais linhas de tinta: pode ser tabela ilegível
MIN_PALAVRAS_REGIAO_DENSA = 15  # a partir daqui a região é texto corrido ou tabela, não um anúncio
LIMIAR_TINTA = 128             # tom de cinza abaixo do qual o ponto é tinta
MIN_TRACOS_LINHA = 6           # grupos de tinta separados numa faixa para ela parecer uma linha de texto (régua tem 1)


def fontes_suspeitas(caracteres, minimo_de_vogais: float = MIN_FRACAO_VOGAIS) -> set[str]:
    """Fontes cujo texto extraído não é texto: mapeamento de caracteres errado, sem o sinal "(cid:N)"."""
    por_fonte: dict[str, list[str]] = {}
    for c in caracteres:
        if c.get("text") and not c["text"].isspace():
            por_fonte.setdefault(c.get("fontname") or "", []).append(c["text"])
    suspeitas = set()
    for fonte, sinais in por_fonte.items():
        texto = "".join(sinais)
        if _CORROMPIDO.search(texto):
            continue                                   # já tratado pelo sinal explícito
        # Ligaduras tipográficas ("ﬁ", "ﬂ") são letras: o DOE usa um subconjunto de fonte só com elas (06/10 e
        # 12/11/2026). Decompostas, voltam a "fi"/"fl" e não contam como sinal estranho.
        texto = unicodedata.normalize("NFKD", texto)
        letras = [c for c in texto if c.isalpha()]
        estranhos = sum(1 for c in texto if not (c.isalnum() and ord(c) < 0x250) and c not in _COMUNS
                        and not unicodedata.combining(c))
        if len(texto) >= MIN_LETRAS_FONTE and estranhos / len(texto) > MAX_FRACAO_ESTRANHOS:
            suspeitas.add(fonte)
        elif len(letras) >= MIN_LETRAS_FONTE and sum(c in _VOGAIS for c in letras) / len(letras) < minimo_de_vogais:
            suspeitas.add(fonte)
    return suspeitas


def _marcar_fontes_suspeitas(pagina, brutas: list[dict]) -> int:
    """Palavras em fonte suspeita passam a carregar o sinal de ilegível ("(cid:0)" por caractere): daí em diante
    seguem o caminho já existente (OCR do trecho ou da tabela; sem OCR, página INCONSISTENTE). Devolve quantas."""
    suspeitas = fontes_suspeitas(pagina.chars)
    if not suspeitas:
        return 0
    ruins = [c for c in pagina.chars if (c.get("fontname") or "") in suspeitas and not c["text"].isspace()]
    marcadas = 0
    for w in brutas:
        dentro = sum(1 for c in ruins if w["x0"] - 0.5 <= (c["x0"] + c["x1"]) / 2 <= w["x1"] + 0.5
                     and w["top"] - 1 <= (c["top"] + c["bottom"]) / 2 <= w["bottom"] + 1)
        if dentro * 2 >= len(w["text"]):
            w["text"] = "(cid:0)" * max(1, len(w["text"]))
            marcadas += 1
    return marcadas


def _imagens_sem_texto(pagina, brutas: list[dict]) -> list[tuple[float, float, float, float]]:
    """Imagens de tamanho relevante sem nenhuma palavra nativa por cima: podem ser texto que o PDF não traz."""
    largura, altura = float(pagina.width), float(pagina.height)
    regioes, baixas = [], set()
    for imagem in pagina.images:
        x0, x1 = max(0.0, float(imagem["x0"])), min(largura, float(imagem["x1"]))
        topo, base = max(0.0, float(imagem["top"])), min(altura, float(imagem["bottom"]))
        if x1 - x0 < MIN_LADO_IMAGEM[0] or base - topo < MIN_LADO_IMAGEM[1]:
            continue
        if any(x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and topo <= (w["top"] + w["bottom"]) / 2 <= base for w in brutas):
            continue
        if (x1 - x0) * (base - topo) < MIN_AREA_IMAGEM * largura * altura:
            baixas.add((x0, topo, x1, base))
            continue
        regioes.append((x0, topo, x1, base))
    return _faixas_coladas(baixas, regioes) + regioes if regioes and baixas else regioes


def _faixas_coladas(baixas, regioes) -> list[tuple[float, float, float, float]]:
    """O título e o preâmbulo colados como imagens baixas, na mesma coluna e encostados na imagem da tabela, são texto dela
    (DOE de 10/11/2026, p. 1: a tabela ficava sem resenha). Faixas seguidas são lidas juntas; faixa solta continua de fora."""
    encosta = lambda a, b: (abs(a[0] - b[0]) <= MAX_DESVIO_FAIXA and abs(a[2] - b[2]) <= MAX_DESVIO_FAIXA
                            and max(a[1] - b[3], b[1] - a[3]) <= MAX_VAO_FAIXA)
    grupos: list[list] = []
    for faixa in sorted(baixas, key=lambda b: (b[1], b[0])):
        grupo = next((g for g in grupos if encosta(g[-1], faixa)), None)
        if grupo is None:
            grupos.append([faixa])
        else:
            grupo.append(faixa)
    return [(min(b[0] for b in g), min(b[1] for b in g), max(b[2] for b in g), max(b[3] for b in g))
            for g in grupos if any(encosta(b, r) for b in g for r in regioes)]


def _ler_regioes_sem_texto(pagina, brutas: list[dict], regioes=None, ignoradas: list | None = None) -> tuple[list[Palavra], list[float], int]:
    """OCR só das imagens sem texto. Uma figura (brasão, foto) não devolve palavras e é ignorada.
    Numa figura com pouco texto (faixa de anúncio com logotipo) ficam só as palavras lidas com confiança: o ruído do
    desenho não entra no texto nem derruba a qualidade da página (12/11/2026, p. 55). Numa região DENSA de texto
    (tabela digitalizada) tudo é guardado, a confiança baixa deixa a página pendente e — Etapa 05.3.5 — as linhas com
    tinta que o OCR não leu são relidas e contadas: devolve também quantas continuaram sem leitura.
    `ignoradas` recebe as figuras descartadas por não darem palavras, mas com linhas de tinta parecidas com texto (tabela
    escaneada muito ruim): vão para o aviso da página, nunca somem caladas (revisão independente, 22/12/2026)."""
    palavras, confiancas, sem_leitura = [], [], 0
    for regiao in (_imagens_sem_texto(pagina, brutas) if regioes is None else regioes):
        lidas, conf, faltam = _ocr_com_conferencia(pagina.crop(regiao), RESOLUCAO_OCR, (regiao[0], regiao[1]))
        com_texto = [(p, c) for p, c in zip(lidas, conf) if sum(ch.isalnum() for ch in p.texto) >= 2]
        boas = [(p, c) for p, c in com_texto if c >= CONFIANCA_MINIMA]
        # Cada linha de tabela volta como uma "palavra" só: cabeçalho e uma pessoa davam duas e a tabela inteira era descartada
        # como desenho (265 e 266/2026, DOE de 08/05/2026). Contam as palavras de dentro da linha.
        if sum(len(p.texto.split()) for p, _ in boas) < MIN_PALAVRAS_REGIAO:
            if ignoradas is not None and faltam >= MIN_LINHAS_IGNORADAS:
                ignoradas.append(regiao)
            continue
        if len(com_texto) >= MIN_PALAVRAS_REGIAO_DENSA:
            sem_leitura += faltam                       # só em região de texto: num anúncio, tinta sem palavra é desenho
            if len(boas) < 0.6 * len(com_texto):
                boas = list(zip(lidas, conf))           # região de texto mal lida: fica tudo, e a página, pendente
        palavras += [p for p, _ in boas]
        confiancas += [c for _, c in boas]
    return palavras, confiancas, sem_leitura


# Etapa 05.3.5 — texto desenhado como CONTORNO vetorial (sem caracteres e sem imagem): o PDF traz cada letra como uma
# curva e a extração não devolve nada. Caso real: DOE de 07/11/2026, p. 6 — uma resenha inteira da GEDIV em contorno,
# que o robô nunca tinha lido; e 12/11/2026, p. 55 — uma página inteira de balanço de empresa.
# Tratamento: as curvas do tamanho de uma letra que não estão sob nenhuma palavra são agrupadas em regiões. Região sem
# nenhuma palavra nativa dentro é lida por OCR, como uma imagem sem texto. Região com palavras nativas não é relida
# para não duplicá-las. Toda região detectada mantém aviso: mesmo com confiança alta, ler algumas palavras não prova
# que todas foram reconhecidas.
MIN_LETRAS_NATIVAS = 10        # letras nativas legíveis numa região desenhada para ela contar como já lida pelo texto
MIN_CONTORNOS = 40             # curvas do tamanho de letra numa região; menos que isso é ornamento
CELULA_CONTORNO = 18.0         # pt da malha usada para agrupar curvas vizinhas
AVISO_CONTORNO = "POSSIVEL_TEXTO_EM_CONTORNO"
AVISO_IMAGEM = "IMAGEM_NAO_EXAMINADA"


def _contornos_livres(curvas, brutas: list[dict]) -> list[dict]:
    letras = [c for c in curvas if 2 <= c["bottom"] - c["top"] <= 22 and 0.5 <= c["x1"] - c["x0"] <= 30]
    if len(letras) < MIN_CONTORNOS:
        return []
    # índice das palavras por faixa vertical, para não comparar cada curva com cada palavra
    por_faixa: dict[int, list[dict]] = {}
    for w in brutas:
        for f in range(int((w["top"] - 2) // 20), int((w["bottom"] + 2) // 20) + 1):
            por_faixa.setdefault(f, []).append(w)
    livres = []
    for c in letras:
        cx, cy = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
        if not any(w["x0"] - 2 <= cx <= w["x1"] + 2 and w["top"] - 2 <= cy <= w["bottom"] + 2 for w in por_faixa.get(int(cy // 20), [])):
            livres.append(c)
    return livres


def contornos_sem_texto(curvas, brutas: list[dict]) -> int:
    """Quantas curvas do tamanho de uma letra (2–22 pt de altura, até 30 pt de largura) não estão sob nenhuma palavra."""
    return len(_contornos_livres(curvas, brutas))


def regioes_de_contorno(curvas, brutas: list[dict]) -> list[tuple[float, float, float, float, bool]]:
    """Regiões (x0, topo, x1, base, tem_palavra_nativa_dentro) formadas por MIN_CONTORNOS ou mais curvas vizinhas do
    tamanho de letra, fora de palavras. Vizinhas: em células adjacentes de uma malha de CELULA_CONTORNO pt."""
    livres = _contornos_livres(curvas, brutas)
    celulas: dict[tuple[int, int], list[dict]] = {}
    for c in livres:
        celulas.setdefault((int((c["x0"] + c["x1"]) / 2 // CELULA_CONTORNO), int((c["top"] + c["bottom"]) / 2 // CELULA_CONTORNO)), []).append(c)
    regioes, vistas = [], set()
    for inicio in celulas:
        if inicio in vistas:
            continue
        pilha, grupo = [inicio], []
        vistas.add(inicio)
        while pilha:
            i, j = pilha.pop()
            grupo += celulas[(i, j)]
            for vizinha in ((i + di, j + dj) for di in (-1, 0, 1) for dj in (-1, 0, 1)):
                if vizinha in celulas and vizinha not in vistas:
                    vistas.add(vizinha)
                    pilha.append(vizinha)
        if len(grupo) < MIN_CONTORNOS:
            continue
        x0, topo = min(c["x0"] for c in grupo) - 3, min(c["top"] for c in grupo) - 3
        x1, base = max(c["x1"] for c in grupo) + 3, max(c["bottom"] for c in grupo) + 3
        # palavra nativa LEGÍVEL dentro da região; uma palavra em fonte sem mapeamento ("(cid:N)") não conta: ela é
        # parte do que não foi lido e sai junto quando a região vai ao OCR. Letras soltas também não provam leitura: 8
        # letrinhas do rodapé escondiam uma resenha inteira desenhada (067/2026, DOE de 07/02/2026, p. 1).
        nativas = sum(sum(ch.isalnum() for ch in w["text"]) for w in brutas
                      if x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and topo <= (w["top"] + w["bottom"]) / 2 <= base
                      and not _CORROMPIDO.search(w["text"]))
        dentro = nativas >= MIN_LETRAS_NATIVAS
        regioes.append((max(0.0, x0), max(0.0, topo), x1, base, dentro))
    return sorted(regioes, key=lambda r: (r[1], r[0]))


def _avisos(pagina, brutas: list[dict], contornos) -> list[str]:
    """O que a leitura NÃO examinou nesta página e pode esconder texto. Não muda a qualidade da página; vai para as
    inconsistências do arquivo, que fica "lido com pendências"."""
    avisos = []
    sem_ocr = not ocr_disponivel()[0]
    if contornos:
        avisos.append(AVISO_CONTORNO)                   # conferir mesmo quando o OCR leu parte da região
    if sem_ocr and _imagens_sem_texto(pagina, brutas):
        avisos.append(AVISO_IMAGEM)                     # sem Tesseract, a imagem pequena não pôde ser lida
    return avisos


def faixas_sem_leitura(imagem, caixas) -> list[tuple[int, int, int, int]]:
    """Regiões da imagem (x0, y0, x1, y1, em pontos da imagem) com tinta de TEXTO e nenhuma palavra reconhecida.
    `caixas`: (x0, y0, x1, y1) das palavras do OCR, na mesma escala. Não depende do Tesseract."""
    from PIL import Image
    cinza = imagem.convert("L").point(lambda v: 255 if v < LIMIAR_TINTA else 0)
    largura, altura = cinza.size
    por_linha = list(cinza.resize((1, altura), Image.BOX).getdata())
    faixas, inicio = [], None
    for y, valor in enumerate(por_linha + [0]):
        if valor > 0 and inicio is None:
            inicio = y
        elif valor == 0 and inicio is not None:
            faixas.append((inicio, y))
            inicio = None
    alturas = sorted(y1 - y0 for _, y0, _, y1 in caixas) if caixas else []
    tipica = alturas[len(alturas) // 2] if alturas else max(8, altura // 120)
    faltando = []
    for y0, y1 in faixas:
        if not 0.4 * tipica <= y1 - y0 <= 4 * tipica:
            continue                                   # régua fina, moldura ou figura alta: não é uma linha de texto
        por_coluna = list(cinza.crop((0, y0, largura, y1)).resize((largura, 1), Image.BOX).getdata())
        tracos, comeco = [], None
        for x, valor in enumerate(por_coluna + [0]):
            if valor > 0 and comeco is None:
                comeco = x
            elif valor == 0 and comeco is not None:
                tracos.append((comeco, x))
                comeco = None
        segmentos: list[list] = []
        for a, b in tracos:                            # traços próximos formam um segmento (uma linha numa coluna)
            if segmentos and a - segmentos[-1][1] < 0.03 * largura:
                segmentos[-1][1] = b
                segmentos[-1][2] += 1
            else:
                segmentos.append([a, b, 1])
        for a, b, n in segmentos:
            if n < MIN_TRACOS_LINHA:
                continue
            if not any(cx0 < b and cx1 > a and cy0 < y1 and cy1 > y0 for cx0, cy0, cx1, cy1 in caixas):
                faltando.append((a, y0, b, y1))
    return faltando


@functools.lru_cache(maxsize=1)
def ocr_disponivel() -> tuple[bool, str]:
    try:
        import pytesseract
        if "por" not in pytesseract.get_languages(config=""):
            return False, "idioma português (por) não instalado no Tesseract"
        return True, f"Tesseract {pytesseract.get_tesseract_version()}"
    except Exception as e:
        return False, f"{type(e).__name__}: {e}"[:200]


def _ocr(pagina, resolucao: int = RESOLUCAO_OCR, origem: tuple[float, float] = (0.0, 0.0)) -> tuple[list[Palavra], float | None]:
    palavras, confiancas = _ocr_bruto(pagina, resolucao, origem)
    return palavras, (round(sum(confiancas) / len(confiancas), 1) if confiancas else None)


def _ocr_com_conferencia(pagina, resolucao: int, origem: tuple[float, float] = (0.0, 0.0)) -> tuple[list[Palavra], list[float], int]:
    """OCR de uma página ou de um recorte dela, com conferência de COMPLETUDE: faixas com tinta de texto e sem palavra
    reconhecida são relidas uma a uma (linha isolada, `--psm 7`). Devolve (palavras, confianças, linhas que continuaram
    sem leitura). `origem`: canto do recorte na página, em pontos."""
    imagem = pagina.to_image(resolution=resolucao).original
    dados = ocr.dados(imagem)
    escala = 72.0 / resolucao
    palavras, confiancas, caixas = [], [], []
    for texto, conf, x, y, w, h in zip(dados["text"], dados["conf"], dados["left"], dados["top"], dados["width"], dados["height"]):
        if texto.strip() and float(conf) >= 0:
            palavras.append(Palavra(origem[0] + x * escala, origem[0] + (x + w) * escala, origem[1] + (y + h / 2) * escala, texto.strip()))
            confiancas.append(float(conf))
            caixas.append((x, y, x + w, y + h))
    sem_leitura = 0
    # Tabelas desenhadas na imagem: lidas célula por célula, com conferência (o OCR corrido pula linhas da grade).
    tabelas = tabela_raster.ler_tabelas(pagina, imagem, resolucao, origem)
    lidas = [t for t in tabelas if t[0]]
    for _, _, _, duvidas in tabelas:
        sem_leitura += duvidas
    if lidas:
        dentro = lambda p: any(c[0] <= (p.x0 + p.x1) / 2 <= c[2] and c[1] <= p.topo <= c[3] for _, _, c, _ in lidas)
        mantidas = [i for i, p in enumerate(palavras) if not dentro(p)]
        palavras = [palavras[i] for i in mantidas] + [p for t in lidas for p in t[0]]
        confiancas = [confiancas[i] for i in mantidas] + [c for t in lidas for c in t[1]]
        caixas = [caixas[i] for i in mantidas] + [tuple((v - origem[k % 2]) / escala for k, v in enumerate(t[2])) for t in lidas]
    for x0, y0, x1, y1 in faixas_sem_leitura(imagem, caixas):
        margem = 4
        recorte = imagem.crop((max(0, x0 - margem), max(0, y0 - margem), min(imagem.size[0], x1 + margem), min(imagem.size[1], y1 + margem)))
        relido = ocr.dados(recorte, config="--psm 7")
        achou = False
        for texto, conf, x, y, w, h in zip(relido["text"], relido["conf"], relido["left"], relido["top"], relido["width"], relido["height"]):
            if texto.strip() and float(conf) >= 0 and sum(c.isalnum() for c in texto) >= 1:
                gx, gy = max(0, x0 - margem) + x, max(0, y0 - margem) + y
                palavras.append(Palavra(origem[0] + gx * escala, origem[0] + (gx + w) * escala, origem[1] + (gy + h / 2) * escala, texto.strip()))
                confiancas.append(float(conf))
                achou = True
        sem_leitura += not achou
    return palavras, confiancas, sem_leitura


def _ocr_completo(pagina, resolucao: int = RESOLUCAO_OCR) -> tuple[list[Palavra], float | None, int]:
    """OCR da página inteira com conferência de completude: (palavras, confiança média, linhas sem leitura)."""
    palavras, confiancas, sem_leitura = _ocr_com_conferencia(pagina, resolucao)
    return palavras, (round(sum(confiancas) / len(confiancas), 1) if confiancas else None), sem_leitura


def _ocr_bruto(pagina, resolucao: int, origem: tuple[float, float]) -> tuple[list[Palavra], list[float]]:
    imagem = pagina.to_image(resolution=resolucao).original
    dados = ocr.dados(imagem)
    escala = 72.0 / resolucao
    palavras, confiancas = [], []
    for texto, conf, x, y, w, h in zip(dados["text"], dados["conf"], dados["left"], dados["top"], dados["width"],
                                       dados["height"]):
        if texto.strip() and float(conf) >= 0:
            # No OCR a caixa acompanha cada desenho de letra (um hífen é mais baixo que uma palavra);
            # usa-se o centro vertical para que sinais pequenos fiquem na mesma linha do texto.
            palavras.append(Palavra(origem[0] + x * escala, origem[0] + (x + w) * escala, origem[1] + (y + h / 2) * escala, texto.strip()))
            confiancas.append(float(conf))
    return palavras, confiancas


FOLGA_DA_BORDA = 8.0           # pt: até onde se procura a borda da tabela que ficou fora da região


def _ate_a_borda_da_tabela(pagina, regiao: tuple, brutas: list[dict]) -> tuple:
    """A região de contorno é medida pelas letras e pode deixar de fora a moldura da tabela: sem o traço de cima, a tabela de uma
    linha só não era reconhecida e perdia parte do nome e do cargo (102/2026, DOE de 04/03/2026, p. 6). Estende até a moldura,
    poucos pontos, desde que nenhuma palavra nativa legível entre junto."""
    x0, topo, x1, base = regiao
    larga = (max(0.0, x0 - FOLGA_DA_BORDA), max(0.0, topo - FOLGA_DA_BORDA),
             min(float(pagina.width), x1 + FOLGA_DA_BORDA), min(float(pagina.height), base + FOLGA_DA_BORDA))
    pt = 72.0 / RESOLUCAO_OCR
    nova = list(regiao)
    for g in tabela_raster.grades(pagina.crop(larga).to_image(resolution=RESOLUCAO_OCR).original, RESOLUCAO_OCR):
        a, b, c, d = larga[0] + g["bbox"][0] * pt - 1, larga[1] + g["bbox"][1] * pt - 1, larga[0] + g["bbox"][2] * pt + 1, larga[1] + g["bbox"][3] * pt + 1
        nova = [min(nova[0], a), min(nova[1], b), max(nova[2], c), max(nova[3], d)]
    nova = (max(0.0, nova[0]), max(0.0, nova[1]), min(float(pagina.width), nova[2]), min(float(pagina.height), nova[3]))
    dentro = lambda w, r: r[0] <= (w["x0"] + w["x1"]) / 2 <= r[2] and r[1] <= (w["top"] + w["bottom"]) / 2 <= r[3]
    if any(dentro(w, nova) and not dentro(w, regiao) and not _CORROMPIDO.search(w["text"]) for w in brutas):
        return regiao
    return nova


def _blocos_ilegiveis(brutas: list[dict], largura: float, altura: float) -> list[tuple[float, float, float, float]]:
    """Retângulos (x0, topo, x1, base) que envolvem as palavras em fonte sem mapeamento de caracteres.
    Palavras vizinhas na vertical e na mesma faixa horizontal formam um bloco; as linhas "normais" que ficam
    dentro dele (linhas de tabela na mesma fonte, que saem como letras trocadas) são relidas junto."""
    ruins = sorted((w for w in brutas if _CORROMPIDO.search(w["text"])), key=lambda w: w["top"])
    blocos: list[list[float]] = []
    contagem: list[int] = []
    for w in ruins:
        for i, b in enumerate(blocos):
            if w["top"] - b[3] <= 30 and w["x0"] <= b[2] + 20 and w["x1"] >= b[0] - 20:
                b[0], b[1], b[2], b[3] = min(b[0], w["x0"]), min(b[1], w["top"]), max(b[2], w["x1"]), max(b[3], w["bottom"])
                contagem[i] += len(_CORROMPIDO.findall(w["text"]))
                break
        else:
            blocos.append([w["x0"], w["top"], w["x1"], w["bottom"]])
            contagem.append(len(_CORROMPIDO.findall(w["text"])))
    fundiu = True
    while fundiu:                      # blocos que se tocam viram um só, para nenhum trecho ser lido duas vezes
        fundiu = False
        for i in range(len(blocos)):
            for j in range(i + 1, len(blocos)):
                a, b = blocos[i], blocos[j]
                if a[0] <= b[2] + 8 and b[0] <= a[2] + 8 and a[1] <= b[3] + 8 and b[1] <= a[3] + 8:
                    blocos[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    contagem[i] += contagem[j]
                    del blocos[j], contagem[j]
                    fundiu = True
                    break
            if fundiu:
                break
    # Pedaços da MESMA linha impressa, na mesma metade da página, somam: o cargo separa as células e cada pedaço ficava abaixo do
    # mínimo, e a tabela de uma ou duas linhas nunca era relida (172/2026, DOE de 11/04/2026, p. 5; 553/2026, de 10/10/2026).
    i = 0
    while i < len(blocos):
        j = next((j for j in range(i + 1, len(blocos)) if min(contagem[i], contagem[j]) < MIN_SINAIS_ILEGIVEIS
                  and min(blocos[i][3], blocos[j][3]) - max(blocos[i][1], blocos[j][1]) > 0.5 * min(b[3] - b[1] for b in (blocos[i], blocos[j]))
                  and (max(blocos[i][2], blocos[j][2]) <= largura / 2 or min(blocos[i][0], blocos[j][0]) >= largura / 2)), None)
        if j is None:
            i += 1
            continue
        a, b = blocos[i], blocos.pop(j)
        blocos[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        contagem[i] += contagem.pop(j)
        i = 0
    return [(max(0.0, b[0] - 4), max(0.0, b[1] - 4), min(largura, b[2] + 4), min(altura, b[3] + 4))
            for b, n in zip(blocos, contagem) if n >= MIN_SINAIS_ILEGIVEIS]


def _marcar_ilegiveis(brutas: list[dict], letras: list[dict]) -> None:
    """As palavras formadas por essas letras passam a carregar o sinal de ilegível (altera `brutas`)."""
    for w in brutas:
        if not _CORROMPIDO.search(w["text"]) and 2 * sum(
                1 for c in letras if w["x0"] - 0.5 <= (c["x0"] + c["x1"]) / 2 <= w["x1"] + 0.5
                and w["top"] - 1 <= (c["top"] + c["bottom"]) / 2 <= w["bottom"] + 1) >= len(w["text"]):
            w["text"] = "(cid:0)" * max(1, len(w["text"]))


def _alargar_blocos(pagina, brutas: list[dict], blocos: list[tuple]) -> list[tuple]:
    """Estende o bloco ilegível às células vizinhas da mesma fonte que saíram com as letras trocadas e sem sinal nenhum.

    Há fonte em que só o espaço sai como "(cid:N)". A célula de uma palavra só ("BCDEFBGE..." no lugar de "SAD-PSE-...")
    passava por texto bom, só a coluna do nome era relida e a tabela se perdia (088/2026, DOE de 10/03/2026, p. 11: 11
    decisões). Só alarga na mesma metade da página, nas linhas do bloco e quando o texto dessas células, na fonte do bloco,
    também não é texto; essas células passam a contar como ilegíveis (altera `brutas`). Bloco sem sobra dos lados e vizinho legível ficam como estão."""
    meio = float(pagina.width) / 2
    saida = []
    for b in blocos:
        x0, topo, x1, base = b
        centro = lambda o: (o["x0"] + o["x1"]) / 2
        if not (x1 <= meio or x0 >= meio):
            saida.append(b)
            continue
        chars = [c for c in pagina.chars if c.get("text") and not c["text"].isspace()
                 and topo <= (c["top"] + c["bottom"]) / 2 <= base and (centro(c) < meio) == (x1 <= meio)]
        fontes = {c.get("fontname") or "" for c in chars if _CORROMPIDO.search(c["text"])}
        fora = [c for c in chars if (c.get("fontname") or "") in fontes and not _CORROMPIDO.search(c["text"])
                and not x0 <= centro(c) <= x1]
        # A última linha impressa pode não ter espaço nenhum, e então nenhum sinal: o recorte passava pelo meio dela e a segunda linha do
        # nome e do cargo saía embaralhada (263/2026, DOE de 09/05/2026). O bloco desce até o fim dessa linha,
        # com a mesma folga dos outros lados: a moldura entra e a tabela é lida célula por célula.
        cortadas = [c for c in pagina.chars if c.get("text") and not c["text"].isspace() and (c.get("fontname") or "") in fontes
                    and x0 <= centro(c) <= x1 and c["top"] < base < c["bottom"] + 1]
        if cortadas and not any(_CORROMPIDO.search(c["text"]) for c in cortadas) \
                and fontes_suspeitas([{**c, "fontname": "trecho"} for c in [*chars, *cortadas]
                                      if (c.get("fontname") or "") in fontes and not _CORROMPIDO.search(c["text"])], MIN_FRACAO_VOGAIS_VIZINHAS):
            base = min(float(pagina.height), max(c["bottom"] for c in cortadas) + 4)
            b = (x0, topo, x1, base)
        # As fontes sem nome próprio ("unknown") chegam juntas: o julgamento é do trecho, como se fosse uma fonte só.
        if fora and fontes_suspeitas([{**c, "fontname": "trecho"} for c in fora], MIN_FRACAO_VOGAIS_VIZINHAS):
            x0, x1 = min(x0, min(c["x0"] for c in fora) - 4), max(x1, max(c["x1"] for c in fora) + 4)
            b = (max(0.0, x0), topo, min(float(pagina.width), x1), base)
            _marcar_ilegiveis(brutas, fora)            # daqui em diante valem como ilegíveis (tabela lida célula por célula)
        saida.append(b)
    return saida


MARGEM_DA_GRADE = 24.0         # pt acima e abaixo do trecho ilegível em que a grade dele é procurada


def _ate_a_grade_do_trecho(pagina, bloco: tuple, brutas: list[dict]) -> tuple:
    """Estende o trecho ilegível até a grade desenhada da tabela a que ele pertence, na mesma metade da página.

    Há célula que sai com as letras trocadas e sem sinal nenhum ("?@ABC..." no lugar do processo) e moldura que fica poucos
    pontos fora do trecho: relido só o pedaço, a linha saía sem processo e sem matrícula (172/2026, DOE de 11/04/2026, p. 5) ou
    a grade não era reconhecida (553/2026, DOE de 10/10/2026). Só vale quando toda linha da grade, fora o cabeçalho, tem célula
    ilegível e nenhum número legível: a linha que já está legível não é trocada pela releitura."""
    meio, largura, altura = float(pagina.width) / 2, float(pagina.width), float(pagina.height)
    if not (bloco[2] <= meio + 4 or bloco[0] >= meio - 4):
        return bloco
    faixa = (0.0 if bloco[2] <= meio + 4 else meio, max(0.0, bloco[1] - MARGEM_DA_GRADE),
             meio if bloco[2] <= meio + 4 else largura, min(altura, bloco[3] + MARGEM_DA_GRADE))
    pt = 72.0 / RESOLUCAO_OCR
    for g in tabela_raster.grades(pagina.crop(faixa).to_image(resolution=RESOLUCAO_OCR).original, RESOLUCAO_OCR):
        a, b, c, d = faixa[0] + g["bbox"][0] * pt - 1, faixa[1] + g["bbox"][1] * pt - 1, faixa[0] + g["bbox"][2] * pt + 1, faixa[1] + g["bbox"][3] * pt + 1
        if min(c, bloco[2]) - max(a, bloco[0]) < 0.5 * (bloco[2] - bloco[0]) or min(d, bloco[3]) - max(b, bloco[1]) < 0.5 * min(d - b, bloco[3] - bloco[1]):
            continue
        linhas = [[w for w in brutas if a <= (w["x0"] + w["x1"]) / 2 <= c
                   and faixa[1] + t * pt <= (w["top"] + w["bottom"]) / 2 <= faixa[1] + f * pt] for t, f in g["linhas"]]
        ilegivel = lambda ws: any(_CORROMPIDO.search(w["text"]) for w in ws)
        if all(ilegivel(ws) for ws in linhas[1:]) and not any(
                re.search(r"\d{3}", w["text"]) for ws in linhas for w in ws if not _CORROMPIDO.search(w["text"])):
            bloco = (max(0.0, min(bloco[0], a)), max(0.0, min(bloco[1], b)), min(largura, max(bloco[2], c)), min(altura, max(bloco[3], d)))
    return bloco


def _reler_trechos_ilegiveis(numero: int, pagina, brutas: list[dict], regioes=()) -> dict | None:
    """Substitui por OCR somente os trechos em fonte ilegível. None quando não há o que reler.
    `regioes`: regiões de texto em contorno da mesma página, lidas na mesma passada (Etapa 05.3.5)."""
    largura, altura = float(pagina.width), float(pagina.height)
    blocos = _blocos_ilegiveis(brutas, largura, altura)
    if not blocos:
        return None
    blocos = _alargar_blocos(pagina, brutas, blocos)
    dentro = lambda w, b: b[0] <= (w["x0"] + w["x1"]) / 2 <= b[2] and b[1] <= (w["top"] + w["bottom"]) / 2 <= b[3]
    lidas_por_bloco, confiancas, areas, sem_leitura = [], [], [], 0
    for b in blocos:
        centro = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        if any(a[0] <= centro[0] <= a[2] and a[1] <= centro[1] <= a[3] for a in areas):
            continue                                     # trecho já relido junto com a tabela a que pertence
        # Tabela com grade vetorial: OCR coluna a coluna, célula por célula (tabela_ocr). Sem grade: o bloco inteiro.
        tabela = tabela_ocr.ler_tabela(pagina, b, brutas, lambda t: bool(_CORROMPIDO.search(t)))
        if tabela:
            lidas, conf, area = tabela
        else:
            b = _ate_a_grade_do_trecho(pagina, b, brutas)
            # Etapa 05.3.5: o trecho relido também é conferido — linha com tinta e sem palavra não passa em silêncio.
            lidas, conf, faltam = _ocr_com_conferencia(pagina.crop(b), RESOLUCAO_OCR_TRECHO, (b[0], b[1]))
            sem_leitura += faltam
            area = b
        lidas_por_bloco += lidas
        confiancas += conf
        areas.append(area)
    palavras = [Palavra(float(w["x0"]), float(w["x1"]), float(w["top"]), w["text"]) for w in brutas
                if not any(dentro(w, a) for a in areas) and not _CORROMPIDO.search(w["text"])]
    palavras += lidas_por_bloco
    if not confiancas:
        return None
    regioes = list(regioes) + [b for b in _imagens_sem_texto(pagina, brutas)
                              if not any(b[0] < a[2] and b[2] > a[0] and b[1] < a[3] and b[3] > a[1]
                                         for a in [*areas, *regioes])]
    if regioes:
        extras, confiancas_das_regioes, faltam = _ler_regioes_sem_texto(pagina, brutas, list(regioes))
        palavras += extras
        confiancas += confiancas_das_regioes
        sem_leitura += faltam
    confianca = round(sum(confiancas) / len(confiancas), 1)
    texto, colunas = ler_pagina(palavras, largura)
    qualidade = "LEITURA_INCOMPLETA" if sem_leitura else "OK" if confianca >= CONFIANCA_BOA else "BAIXA_CONFIANCA"
    return {"numero": numero, "metodo": "TEXTO+OCR", "colunas": colunas, "texto": texto, "palavras": len(palavras),
            "qualidade": qualidade, "confianca": confianca}


def _fracao_coberta_por_imagens(pagina) -> float:
    largura, altura = float(pagina.width), float(pagina.height)
    area = 0.0
    for imagem in pagina.images:
        x0, x1 = max(0.0, float(imagem["x0"])), min(largura, float(imagem["x1"]))
        topo, base = max(0.0, float(imagem["top"])), min(altura, float(imagem["bottom"]))
        area += max(0.0, x1 - x0) * max(0.0, base - topo)
    return min(1.0, area / (largura * altura)) if largura and altura else 0.0


def _classificar_ocr(numero, palavras, confianca, largura, sem_leitura: int = 0) -> dict:
    texto, colunas = ler_pagina(palavras, largura)
    if not palavras or confianca < CONFIANCA_MINIMA:
        qualidade = "ILEGIVEL"
    elif sem_leitura:
        qualidade = "LEITURA_INCOMPLETA"       # há linhas com tinta que o OCR não leu, nem na segunda tentativa
    elif confianca < CONFIANCA_BOA:
        qualidade = "BAIXA_CONFIANCA"
    else:
        qualidade = "OK"
    return {"numero": numero, "metodo": "OCR", "colunas": colunas if palavras else 0, "texto": texto,
            "palavras": len(palavras), "qualidade": qualidade, "confianca": confianca}


def _ler_sobreposicoes(pagina, brutas: list[dict]) -> int:
    """Relê por OCR as palavras em que dois caracteres diferentes ocupam a mesma posição e um deles está em fonte
    sem mapeamento. Altera `brutas` no lugar; devolve quantas palavras foram relidas."""
    relidas = 0
    for w in brutas:
        if not _CORROMPIDO.search(w["text"]):
            continue
        caracteres = sorted((c for c in pagina.chars if w["x0"] - 0.5 <= c["x0"] <= w["x1"] and w["top"] - 2 <= c["top"] <= w["bottom"]),
                            key=lambda c: c["x0"])
        if not any(b["x0"] - a["x0"] < SOBREPOSICAO_MAX_PT and a["text"] != b["text"] and a["fontname"] != b["fontname"]
                   for a, b in zip(caracteres, caracteres[1:])):
            continue
        caixa = (max(0.0, w["x0"] - 1.5), max(0.0, w["top"] - 1.5), min(float(pagina.width), w["x1"] + 1.5),
                 min(float(pagina.height), w["bottom"] + 1.5))
        imagem = pagina.crop(caixa).to_image(resolution=RESOLUCAO_OCR_PALAVRA).original
        lido = ocr.texto(imagem, config=f"--psm {10 if len(_CORROMPIDO.sub('x', w['text'])) <= 2 else 7}").strip()
        if lido and not _CORROMPIDO.search(lido):
            w["text"] = lido
            relidas += 1
    return relidas


def _reguas(pagina) -> list[tuple[float, float, float]]:
    """Segmentos horizontais da grade vetorial (y, x0, x1): linhas e retângulos finos. Delimitam linhas de tabela."""
    reguas = [(float(l["top"]), float(l["x0"]), float(l["x1"])) for l in pagina.lines if abs(l["top"] - l["bottom"]) < 1.5]
    for r in pagina.rects:
        if float(r["bottom"]) - float(r["top"]) < 1.5:
            reguas.append((float(r["top"]), float(r["x0"]), float(r["x1"])))
        elif float(r["x1"]) - float(r["x0"]) > 20:      # célula ou moldura: as bordas de cima e de baixo
            reguas += [(float(r["top"]), float(r["x0"]), float(r["x1"])), (float(r["bottom"]), float(r["x0"]), float(r["x1"]))]
    return reguas


_PROCESSO_IMPRESSO = re.compile(r"^[A-Z]{2,6}-(?:PSE|PRC|OFI)-\d{4}[/-]\d{3,}")
_CID_CLASSE = re.compile(r"^\(cid:(3[6-9]|4[01])\)$")


def _decodificar_classes(brutas: list) -> list:
    """Em tabelas de Progressão Vertical, a fonte de uma célula pode não ter mapa de caracteres: a letra da classe sai
    como "(cid:36)" (36 = "A", 37 = "B", ... 41 = "F": código do glifo = código do caractere - 29). Só se decodifica
    a palavra INTEIRA, de 36 a 41, em página que tem a coluna "Classe" (resenha 192/2026, DOE de 11/04/2026) ou, quando a
    tabela continua de outra página sem repetir o cabeçalho, na linha que tem processo e a classe de destino ao lado
    (160/2026, DOE de 07/04/2026)."""
    tem_coluna = any(w["text"].upper() == "CLASSE" for w in brutas)
    saida = []
    for w in brutas:
        m = _CID_CLASSE.match(w["text"])
        if not m:
            saida.append(w)
            continue
        # A célula da classe de origem costuma estar 2-3 pt mais baixa que o resto da linha: sem alinhar com a classe de
        # destino (a célula à direita), a linha sairia com as duas letras trocadas ("E A" em vez de "A E").
        vizinha = min((v for v in brutas if w["x0"] < v["x0"] <= w["x0"] + 60 and abs(v["top"] - w["top"]) <= 6
                       and re.fullmatch(r"[A-F]", v["text"])), key=lambda v: abs(v["top"] - w["top"]), default=None)
        if not tem_coluna and not (vizinha and any(abs(v["top"] - vizinha["top"]) <= 2 and 0 < w["x0"] - v["x0"] < 320
                                                   and _PROCESSO_IMPRESSO.match(v["text"]) for v in brutas)):
            saida.append(w)
            continue
        saida.append({**w, "text": chr(int(m.group(1)) + 29), **({"top": vizinha["top"]} if vizinha else {})})
    return saida



def _sem_copias_exatas(pagina):
    """A página sem as letras impressas duas vezes no mesmo ponto, com a mesma fonte e o mesmo tamanho. O cabeçalho da 597/2026
    (DOE de 04/12/2026) saía "RREESSEENNHHAA" e as 13 decisões sumiam sem pendência. Sem cópia exata, é a própria página."""
    vistas = set()
    for c in pagina.chars:
        if c["text"].isspace():
            continue
        chave = (c["text"], c.get("fontname"), round(float(c["size"]), 2), round(float(c["x0"]), 2), round(float(c["top"]), 2))
        if chave in vistas:
            return pagina.dedupe_chars(tolerance=0.05, extra_attrs=("fontname", "size"))
        vistas.add(chave)
    return pagina


def _remontar_linhas_entrelacadas(pagina, brutas: list) -> list:
    """Duas linhas de tabela vizinhas lidas como uma só viram letras soltas ("S A D - P S E ..."): o agrupamento por
    altura do pdfplumber encadeia linhas próximas quando outra coluna tem texto entre elas, e as letras das duas linhas
    se intercalam pela posição horizontal. Caso 045/2026 (DOE de 06/02/2026, p. 7): duas decisões sumiam sem pendência.

    Só remonta letras que o próprio critério do pdfplumber juntaria numa palavra (mesma altura exata e caixa encostada
    ou sobreposta à anterior), usando só os caracteres daquela altura. Nada é inferido: o texto é o mesmo do PDF."""
    from collections import defaultdict
    from pdfplumber.utils import extract_words

    soltas = defaultdict(list)
    for w in brutas:
        if len(w["text"]) == 1 and w.get("upright", True):
            soltas[round(float(w["top"]), 2)].append(w)
    alvos = []
    for topo, ws in soltas.items():
        ws.sort(key=lambda w: w["x0"])
        encostadas = sum(1 for a, b in zip(ws, ws[1:]) if a["x0"] <= b["x0"] <= a["x1"] + 0.01)
        if len(ws) >= 8 and encostadas >= 6:
            alvos.append(topo)
    if not alvos:
        return brutas
    saida = list(brutas)
    for topo in alvos:
        chars = [c for c in pagina.chars if abs(float(c["top"]) - topo) < 0.01 and c.get("upright", True)]
        if not chars:
            continue
        novas = extract_words(chars, x_tolerance_ratio=TOLERANCIA_X_PROPORCIONAL)
        # Todas as palavras desta altura saem e voltam remontadas só com os caracteres desta altura (outra coluna na
        # mesma altura também volta, pelo mesmo critério); as palavras nunca misturam alturas diferentes.
        saida = [w for w in saida if round(float(w["top"]), 2) != topo] + novas
    return saida


# Vão máximo, em relação ao corpo, entre letras que se encostam. O espaço de verdade mede 0,2 do corpo ou mais.
VAO_DE_ESPACO_FALSO = 0.05
SOBREPOSICAO_DE_KERNING = 0.15      # "A" encostado em "Y" entra um pouco na caixa do vizinho


def _unir_letras_espacadas(brutas: list) -> list:
    """Texto espichado para caber na célula: o PDF grava um espaço entre as letras ("C A R LO S H ENRYQUE"), mas na folha elas se
    encostam. A distância impressa diz onde a palavra acaba (176/2026 de 10/04/2026, 217/2026 de 01/05, 218/2026 de 05/05).
    Só junta três pedaços ou mais, com maioria de até duas letras. Dois pedaços ("H" + "ENRYQUE") só na linha que já tem um grupo desses."""
    ordem = sorted(range(len(brutas)), key=lambda i: (round(float(brutas[i]["top"]), 1), float(brutas[i]["x0"])))
    grupos: list[list[int]] = []
    for i in ordem:
        w, a = brutas[i], brutas[grupos[-1][-1]] if grupos else None
        corpo = float(w["bottom"]) - float(w["top"])
        if a is not None and w["text"].isalpha() and a["text"].isalpha() and abs(float(a["top"]) - float(w["top"])) < 0.2 \
                and -SOBREPOSICAO_DE_KERNING * corpo <= float(w["x0"]) - float(a["x1"]) <= VAO_DE_ESPACO_FALSO * corpo:
            grupos[-1].append(i)
        else:
            grupos.append([i])
    junta, fora = {}, set()
    espichado = lambda g: len(g) >= 3 and sum(len(brutas[i]["text"]) <= 2 for i in g) * 2 > len(g)
    alturas = {round(float(brutas[g[0]]["top"]), 1) for g in grupos if espichado(g)}
    for g in grupos:
        if espichado(g) or (len(g) == 2 and round(float(brutas[g[0]]["top"]), 1) in alturas and any(len(brutas[i]["text"]) == 1 for i in g)):
            junta[g[0]] = {**brutas[g[0]], "text": "".join(brutas[i]["text"] for i in g), "x1": brutas[g[-1]]["x1"]}
            fora.update(g[1:])
    return [junta.get(i, w) for i, w in enumerate(brutas) if i not in fora]


def _ler_uma_pagina(numero: int, pagina) -> dict:
    pagina = _sem_copias_exatas(pagina)
    largura = float(pagina.width)
    brutas = _decodificar_classes(_unir_letras_espacadas(_remontar_linhas_entrelacadas(
        pagina, pagina.extract_words(x_tolerance_ratio=TOLERANCIA_X_PROPORCIONAL))))
    _marcar_fontes_suspeitas(pagina, brutas)
    # Etapa 05.3.5: regiões de texto em contorno. As que não têm texto nativo legível dentro vão ao OCR; as palavras
    # ilegíveis ("(cid:N)") que estiverem dentro delas saem já aqui, para não desviarem a página para a releitura de
    # trecho ilegível (que leria só um pedaço — 07/11/2026, p. 6).
    contornos = regioes_de_contorno(pagina.curves, brutas)
    legiveis = [(x0, topo, min(largura, x1), min(float(pagina.height), base)) for x0, topo, x1, base, dentro in contornos if not dentro]
    if legiveis and ocr_disponivel()[0]:
        legiveis = [_ate_a_borda_da_tabela(pagina, r, brutas) for r in legiveis]
        brutas = [w for w in brutas if not (_CORROMPIDO.search(w["text"]) and any(
            x0 <= (w["x0"] + w["x1"]) / 2 <= x1 and topo <= (w["top"] + w["bottom"]) / 2 <= base for x0, topo, x1, base in legiveis))]
    sobrepostas = _ler_sobreposicoes(pagina, brutas) if ocr_disponivel()[0] else 0
    palavras = [Palavra(float(w["x0"]), float(w["x1"]), float(w["top"]), w["text"]) for w in brutas]
    texto, colunas = ler_pagina(palavras, largura, _reguas(pagina))
    base = {"numero": numero, "confianca": None}
    if len(re.sub(r"\s", "", texto)) >= MIN_CARACTERES:
        corrompidos = len(_CORROMPIDO.findall(texto))
        qualidade = "INCONSISTENTE" if corrompidos > max(3, 0.02 * len(palavras)) or corrompidos >= MIN_SINAIS_ILEGIVEIS else "OK"
        avisos = _avisos(pagina, brutas, contornos)
        nativo = {**base, "metodo": "TEXTO+OCR" if sobrepostas else "TEXTO", "colunas": colunas, "texto": texto,
                  "palavras": len(palavras), "qualidade": qualidade, "avisos": avisos}
        if corrompidos and ocr_disponivel()[0]:
            relida = _reler_trechos_ilegiveis(numero, pagina, brutas, legiveis)
            if relida:
                return {**relida, "avisos": avisos}
        def com_as_regioes():
            """Texto nativo + só as imagens sem palavra por cima (tabela colada como figura) e o texto em contorno."""
            ignoradas: list = []
            extras, confiancas, sem_leitura = _ler_regioes_sem_texto(pagina, brutas, _imagens_sem_texto(pagina, brutas) + legiveis, ignoradas)
            if ignoradas and AVISO_IMAGEM not in avisos:
                avisos.append(AVISO_IMAGEM)             # `nativo` guarda esta mesma lista
            if not extras:
                return nativo
            confianca = round(sum(confiancas) / len(confiancas), 1)
            texto_, colunas_ = ler_pagina(palavras + extras, largura, _reguas(pagina))
            da_regiao = "LEITURA_INCOMPLETA" if sem_leitura else "OK" if confianca >= CONFIANCA_BOA else "BAIXA_CONFIANCA"
            return {**nativo, "metodo": "TEXTO+OCR", "colunas": colunas_, "texto": texto_, "palavras": len(palavras) + len(extras),
                    "qualidade": qualidade if qualidade != "OK" else da_regiao, "confianca": confianca}

        if _fracao_coberta_por_imagens(pagina) < FRACAO_IMAGEM_MISTA:
            return com_as_regioes() if ocr_disponivel()[0] and (pagina.images or legiveis) else nativo
        # Página mista: cabeçalho em texto e corpo digitalizado, por exemplo. O texto nativo sozinho pode ser só uma parte.
        if not ocr_disponivel()[0]:
            return {**nativo, "qualidade": "TEXTO_PARCIAL" if qualidade == "OK" else qualidade}
        palavras_ocr, confianca, sem_leitura = _ocr_completo(pagina)
        if len(palavras_ocr) > 1.3 * len(palavras) + 15:      # a imagem tinha texto que o PDF não trazia: vale a página inteira por OCR
            return _classificar_ocr(numero, palavras_ocr, confianca, largura, sem_leitura)
        # 22/12/2026 (DOE 11/02/2026, p. 10): coluna direita em texto e quatro tabelas da GEDIV em imagem na esquerda. O OCR da
        # página não passava de 1,3x o texto nativo e as imagens eram descartadas em silêncio (076, 057 e 087: 19 decisões).
        return com_as_regioes()
    tem_conteudo = bool(pagina.images or pagina.rects or pagina.curves or pagina.lines)
    if not tem_conteudo:
        return {**base, "metodo": "NENHUM", "colunas": 0, "texto": "", "palavras": 0, "qualidade": "VAZIA"}
    if not ocr_disponivel()[0]:
        return {**base, "metodo": "NENHUM", "colunas": 0, "texto": "", "palavras": 0, "qualidade": "OCR_INDISPONIVEL"}
    if foto.e_foto(pagina) and foto.disponivel():
        palavras, confianca, sem_leitura = foto.ler(pagina)
        lida = _classificar_ocr(numero, palavras, confianca, largura, sem_leitura)
        return {**lida, "qualidade": foto.qualidade(sem_leitura) if lida["qualidade"] == "OK" else lida["qualidade"]}
    palavras, confianca, sem_leitura = _ocr_completo(pagina)
    return _classificar_ocr(numero, palavras, confianca, largura, sem_leitura)


ERRO_NA_PAGINA = "ERRO_NA_PAGINA"


def _pagina_com_ocr_esgotado(numero: int, pagina) -> dict:
    """O OCR não respondeu a tempo: fica o texto nativo que houver, e a página vira pendência para nova tentativa
    (`processar(..., refazer_pendentes=True)`). O robô segue para a página seguinte em vez de travar."""
    pagina = _sem_copias_exatas(pagina)
    brutas = _remontar_linhas_entrelacadas(pagina, pagina.extract_words(x_tolerance_ratio=TOLERANCIA_X_PROPORCIONAL))
    palavras = [Palavra(float(w["x0"]), float(w["x1"]), float(w["top"]), w["text"]) for w in brutas]
    texto, colunas = ler_pagina(palavras, float(pagina.width)) if palavras else ("", 0)
    return {"numero": numero, "metodo": "TEXTO" if palavras else "NENHUM", "colunas": colunas, "texto": texto,
            "palavras": len(palavras), "qualidade": "OCR_ESGOTADO", "confianca": None}


def ler_arquivo(caminho: str | Path) -> dict:
    import pdfplumber  # importado aqui para que a coleta funcione sem esta biblioteca

    paginas, erro = [], None
    ocr.iniciar_arquivo()
    with pdfplumber.open(str(caminho)) as documento:
        for numero, pagina in enumerate(documento.pages, start=1):
            ocr.iniciar_pagina()
            try:
                try:
                    paginas.append(_ler_uma_pagina(numero, pagina))
                except ocr.OcrEsgotado:
                    paginas.append(_pagina_com_ocr_esgotado(numero, pagina))
                except Exception as e:
                    # Um erro na página 25, sem nada da GEDIV, deixou o DOE de 21/03/2026 inteiro sem leitura. A página fica com o texto
                    # nativo e vira pendência, com o motivo escrito; as outras são lidas.
                    erro = e
                    paginas.append({**_pagina_com_ocr_esgotado(numero, pagina), "qualidade": ERRO_NA_PAGINA,
                                    "avisos": [f"{ERRO_NA_PAGINA} ({type(e).__name__}: {str(e)[:120]})"]})
            finally:
                # Sem isto o pdfplumber guarda caracteres, objetos e o mapa de texto de TODAS as páginas lidas
                # até o fim do arquivo (pico de 0,8–1,2 GB por edição medido em 12/11/2026).
                pagina.close()
    if not paginas:
        raise ValueError("o documento não tem páginas")
    if all(p["qualidade"] == ERRO_NA_PAGINA for p in paginas):
        raise erro
    numero_edicao, data_edicao = identificar_edicao(paginas[0]["texto"])
    return {"paginas": paginas, "numero_edicao": numero_edicao, "data_edicao": data_edicao}


def conferir_com_a_origem(resultado: dict, origens) -> list[str]:
    """Compara o que o documento diz de si mesmo com o que a origem informou."""
    achados = []
    if resultado["numero_edicao"] is None:
        achados.append("NUMERO_DA_EDICAO_NAO_IDENTIFICADO")
    if resultado["data_edicao"] is None:
        achados.append("DATA_DA_EDICAO_NAO_IDENTIFICADA")
    else:
        datas = sorted({o["data_publicacao"] for o in origens if o["data_publicacao"]})
        if datas and resultado["data_edicao"] not in datas:
            achados.append(f"DATA_DIVERGENTE: cabeçalho {resultado['data_edicao']}, origem {', '.join(datas)}")
    return achados


def avisos_do_arquivo(paginas: list[dict]) -> list[str]:
    """Avisos das páginas (texto em contorno, imagem não examinada) como inconsistências do arquivo, com as páginas."""
    por_aviso: dict[str, list[int]] = {}
    for p in paginas:
        for aviso in p.get("avisos") or []:
            por_aviso.setdefault(aviso, []).append(p["numero"])
    return [f"{aviso}: página(s) {', '.join(map(str, numeros))}" for aviso, numeros in sorted(por_aviso.items())]


def processar(banco: Banco, acervo: Acervo, limite: int | None = None, refazer_pendentes: bool = False, minutos: float = math.inf) -> dict:
    """Lê os arquivos do acervo ainda não lidos por esta versão do leitor (de qualquer origem).
    Com `refazer_pendentes`, tenta de novo os que terminaram em erro ou com páginas pendentes.
    Passados os `minutos`, não começa outro arquivo (o primeiro é sempre lido): o resto fica na fila para a próxima execução."""
    contagem = {"LIDA": 0, "LIDA_COM_PENDENCIAS": 0, "ERRO": 0, "na_fila": 0}
    fila, prazo = banco.arquivos_sem_leitura(VERSAO, refazer_pendentes), time.monotonic() + minutos * 60
    for indice, arquivo in enumerate(fila):
        if (limite is not None and indice >= limite) or (indice and time.monotonic() >= prazo):
            contagem["na_fila"] = len(fila) - indice
            break
        sha = arquivo["sha256"]
        try:
            if not acervo.conferir(sha):
                raise ValueError("arquivo ausente ou adulterado no acervo")
            resultado = ler_arquivo(acervo.caminho(sha))
        except Exception as e:  # um arquivo problemático não pode parar a fila
            banco.registrar_leitura(sha, "ERRO", VERSAO, [], None, None, f"{type(e).__name__}: {e}"[:300])
            contagem["ERRO"] += 1
            continue
        inconsistencias = conferir_com_a_origem(resultado, banco.origens(sha)) + avisos_do_arquivo(resultado["paginas"])
        pendencia = inconsistencias or any(p["qualidade"] not in ("OK", "VAZIA") for p in resultado["paginas"])
        situacao = "LIDA_COM_PENDENCIAS" if pendencia else "LIDA"
        comparacao = banco.registrar_leitura(sha, situacao, VERSAO, resultado["paginas"], resultado["numero_edicao"],
                                resultado["data_edicao"], None, inconsistencias)
        if comparacao == "PERDA_DE_CONTEUDO":
            # A tentativa perdeu páginas ou qualidade: a leitura válida anterior foi mantida (Etapa 05.3.3).
            contagem["RELEITURA_RECUSADA"] = contagem.get("RELEITURA_RECUSADA", 0) + 1
            continue
        contagem[situacao] += 1
    return contagem
