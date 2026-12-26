"""Tabela em fonte sem mapa de letras, lida pela CHAVE da própria fonte (C14, 24/12/2026).

O PDF guarda o texto da tabela com as letras trocadas ("BCDEFBGE..." no lugar de "SAD-PSE-..."), sempre a mesma troca. O OCR lê
o desenho e erra letra solta: "D → G" onde está impresso "C → D" (538/2026, DOE de 07/10/2026). Aqui as duas leituras são
alinhadas linha a linha: cada código do PDF ganha a letra que o OCR leu na grande maioria das vezes, e a linha é reescrita com
essa chave. É exato, não custa nada e não conhece regra de gerência.

Só troca a linha quando todos os seus códigos têm letra decidida (vistos mais de uma vez, sem disputa; a letra rara, vista uma vez,
fica a do OCR se nenhum outro código já for ela) e o resultado se parece com o que o OCR leu. Na dúvida, a linha fica como o OCR a deixou. A chave vale para UMA tabela: a tabela vizinha pode usar outra.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from difflib import SequenceMatcher

from .pagina import Palavra

SEM_LETRA = re.compile(r"\(cid:\d+\)|\ufffd")

MIN_LINHAS = 3
MIN_VOTOS = 2
MIN_PUREZA = 0.8           # fração das vezes em que o OCR leu a mesma letra para o código
MIN_SEMELHANCA = 0.85      # do que o OCR leu na linha, quanto está no decifrado
MAX_ALTURA = 9.0           # pt entre a letra e o centro da linha da tabela
INICIO = 24                # começo da linha (número do processo e matrícula): sem espaços, casa posição por posição
MAX_VOLTAS = 10
VAO_CELULA = 3.5           # pt sem letra: outra célula
ESPACO = " "


_PROVAS: list[str] | None = None


@contextmanager
def provas():
    """Enquanto aberto, junta cada linha como as OUTRAS linhas da tabela a leem: segunda leitura, sem a opinião da própria linha. Letra que
    só ela tem sai "?"."""
    global _PROVAS
    anterior, _PROVAS = _PROVAS, []
    try:
        yield _PROVAS
    finally:
        _PROVAS = anterior


def _linhas_impressas(lidas, letras) -> dict[int, list[list[dict]]]:
    """Letras de cada linha da tabela, já separadas em células (esquerda para a direita; duas linhas na célula, de cima para baixo)."""
    por_linha = defaultdict(list)
    for c in letras:
        meio = (c["x0"] + c["x1"]) / 2
        perto = [(abs(c["y"] - y), i) for i, (y, x0, x1, _) in enumerate(lidas) if x0 - 2 <= meio <= x1 + 2 and abs(c["y"] - y) <= MAX_ALTURA]
        if perto:
            por_linha[min(perto)[1]].append(c)
    saida = {}
    for i, cs in por_linha.items():
        alturas: list[list[dict]] = []
        for c in sorted(cs, key=lambda c: c["y"]):
            if alturas and c["y"] - alturas[-1][0]["y"] <= 1.8:
                alturas[-1].append(c)
            else:
                alturas.append([c])
        pedacos = []
        for altura in alturas:
            for c in sorted(altura, key=lambda c: c["x0"]):
                if pedacos and pedacos[-1][0] is altura and c["x0"] - pedacos[-1][1][-1]["x1"] <= VAO_CELULA:
                    pedacos[-1][1].append(c)
                else:
                    pedacos.append((altura, [c]))
        celulas: list[list[list[dict]]] = []
        for _, p in sorted(pedacos, key=lambda p: p[1][0]["x0"]):
            dona = next((cel for cel in celulas if any(min(p[-1]["x1"], q[-1]["x1"]) - max(p[0]["x0"], q[0]["x0"]) > 0 for q in cel)), None)
            if dona is None:
                celulas.append([p])
            else:
                dona.append(p)
        saida[i] = [p for cel in celulas for p in sorted(cel, key=lambda p: p[0]["y"])]
    return saida


def _alinhar(codigos: list[str], texto: str, chave: dict[str, str]) -> list[tuple[str, str | None]]:
    """Alinhamento global código × letra: letra já sabida puxa, conflito empurra, falta de um lado custa pouco."""
    n, m = len(codigos), len(texto)
    falta = -0.6
    pula = [0.0 if chave.get(c) == ESPACO else falta for c in codigos]          # código do espaço não tem letra do outro lado
    pontos = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        pontos[i][0] = pontos[i - 1][0] + pula[i - 1]
    for j in range(1, m + 1):
        pontos[0][j] = j * falta
    valor = lambda c, l: 0.1 if c not in chave else 1.0 if chave[c] == l else -0.5
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            pontos[i][j] = max(pontos[i - 1][j - 1] + valor(codigos[i - 1], texto[j - 1]), pontos[i - 1][j] + pula[i - 1], pontos[i][j - 1] + falta)
    pares, i, j = [], n, m
    while i:
        if j and abs(pontos[i][j] - pontos[i - 1][j - 1] - valor(codigos[i - 1], texto[j - 1])) < 1e-9:
            pares.append((codigos[i - 1], texto[j - 1]))
            i, j = i - 1, j - 1
        elif j and abs(pontos[i][j] - pontos[i][j - 1] - falta) < 1e-9:
            j -= 1
        else:
            pares.append((codigos[i - 1], None))
            i -= 1
    return pares


def _decidir(votos: dict[str, Counter]) -> dict[str, str]:
    """Código → letra (ou espaço), sem duas letras para um código nem dois códigos fortes para a mesma letra."""
    chave = {}
    for codigo, c in votos.items():
        (letra, n), total = c.most_common(1)[0], sum(c.values())
        if n >= MIN_VOTOS and n >= MIN_PUREZA * total:
            chave[codigo] = ESPACO if letra is None else letra
    donos = defaultdict(list)
    for codigo, letra in chave.items():
        if letra != ESPACO:
            donos[letra].append(codigo)
    for letra, codigos in donos.items():
        if len(codigos) > 1:
            forca = sorted(codigos, key=lambda c: votos[c][letra], reverse=True)
            for fraco in forca[1:] if votos[forca[0]][letra] >= 3 * votos[forca[1]][letra] else forca:
                del chave[fraco]
    return chave


def _codigo_do_espaco(impressas, lidas) -> dict[str, str]:
    """O espaço não tem desenho: é o código que aparece, em cada linha, tantas vezes quantos são os espaços de dentro das células."""
    erro: Counter = Counter()
    contagem = {i: Counter(c["text"] for p in ps for c in p) for i, ps in impressas.items()}
    todos = set().union(*contagem.values())
    for i, ps in impressas.items():
        esperado = max(0, len(lidas[i][3].split()) - len(ps))
        for codigo in todos:
            erro[codigo] += abs(contagem[i][codigo] - esperado)
    codigo, menor = min(erro.items(), key=lambda x: (x[1], x[0]))
    segundo = min((e for c, e in erro.items() if c != codigo), default=menor + 1)
    return {codigo: ESPACO} if menor <= len(impressas) and segundo > menor else {}


def decifrar(lidas: list[tuple[float, float, float, str]], letras: list[dict]) -> dict[int, str]:
    """{índice da linha: texto certo} para as linhas que a chave da fonte lê por inteiro.

    `lidas`: (centro vertical, x0, x1, texto do OCR) de cada linha de UMA tabela; `letras`: {"text", "x0", "x1", "y"} do PDF."""
    if len(lidas) < MIN_LINHAS or not letras:
        return {}
    impressas = _linhas_impressas(lidas, letras)
    if len(impressas) < MIN_LINHAS:
        return {}
    textos = {i: "".join(lidas[i][3].split()) for i in impressas}
    codigos = {i: [c["text"] for p in pedacos for c in p] for i, pedacos in impressas.items()}
    espaco = _codigo_do_espaco(impressas, lidas)
    votos: dict[str, Counter] = defaultdict(Counter)
    da_linha_i: dict[int, dict[str, Counter]] = {}
    for i in impressas:                                  # primeira volta: só o começo da linha
        for codigo, letra in zip(codigos[i][:INICIO], textos[i][:INICIO]):
            votos[codigo][letra] += 1
    chave = {**_decidir(votos), **espaco}
    for _ in range(MAX_VOLTAS):
        votos = defaultdict(Counter)
        for i in impressas:
            da_linha_i[i] = defaultdict(Counter)
            for codigo, letra in _alinhar(codigos[i], textos[i], chave):
                # Letra sem par: com o espaço já conhecido, é só a que o OCR perdeu ("?" por "III"). Não vota contra ninguém.
                if letra != "?" and not (letra is None and espaco):
                    votos[codigo][letra] += 1
                    da_linha_i[i][codigo][letra] += 1
        nova = {**_decidir(votos), **espaco}
        if nova == chave:
            break
        chave = nova
    saida = {}
    usadas = {letra for letra in chave.values()}
    for i, pedacos in impressas.items():
        da_linha = dict(chave)
        for codigo, letra in _alinhar(codigos[i], textos[i], chave):
            if codigo not in chave:
                # Letra rara, vista uma vez só: fica a do OCR, desde que nenhum outro código já seja ela.
                da_linha[codigo] = None if letra in (None, "?") or letra in usadas or da_linha.get(codigo, letra) != letra else letra
        if any(da_linha[c] is None for c in codigos[i]):
            continue
        texto = " ".join(" ".join("".join(da_linha[c["text"]] for c in p).split()) for p in pedacos)
        texto = " ".join(texto.split())
        # O que o OCR leu tem de estar no decifrado; a célula que ele não leu ("?") pode faltar.
        lido = textos[i].replace("?", "")
        iguais = sum(b.size for b in SequenceMatcher(None, texto.replace(" ", ""), lido, autojunk=False).get_matching_blocks())
        if lido and iguais >= MIN_SEMELHANCA * len(lido):
            saida[i] = texto
            if _PROVAS is not None:
                sem_ela = {**_decidir({c: v - da_linha_i[i].get(c, Counter()) for c, v in votos.items() if v - da_linha_i[i].get(c, Counter())}), **espaco}
                lida = " ".join(" ".join("".join(sem_ela.get(c["text"], "?") for c in p).split()) for p in pedacos)
                _PROVAS.append(" ".join(lida.split()))
    return saida


def _na_ordem_da_imagem(certa: str, lida: str) -> str:
    """As mesmas palavras em outra ordem não corrigem letra nenhuma: o PDF grava pedaços da célula fora do lugar. Vale a imagem."""
    return lida if sorted(certa.split()) == sorted(lida.split()) else certa


def aplicar(pagina, palavras: list[Palavra]) -> tuple[list[Palavra], int]:
    """(linhas da tabela com o texto certo, quantas "?" foram resolvidas). `palavras`: uma por linha de UMA tabela. Só age onde o
    PDF tem letra sem mapa; texto legível e foto ficam como estão."""
    if len(palavras) < MIN_LINHAS:
        return palavras, 0
    x0, x1 = min(p.x0 for p in palavras), max(p.x1 for p in palavras)
    topo, base = min(p.topo for p in palavras) - MAX_ALTURA, max(p.topo for p in palavras) + MAX_ALTURA
    letras = [{"text": c["text"], "x0": float(c["x0"]), "x1": float(c["x1"]), "y": (float(c["top"]) + float(c["bottom"])) / 2}
              for c in getattr(pagina, "chars", None) or () if x0 - 3 <= c["x0"] <= x1 + 3 and topo <= (c["top"] + c["bottom"]) / 2 <= base]
    if not any(SEM_LETRA.search(c["text"]) for c in letras):
        return palavras, 0
    certas = decifrar([(p.topo, p.x0, p.x1, p.texto) for p in palavras], letras)
    novas = [Palavra(p.x0, p.x1, p.topo, _na_ordem_da_imagem(certas.get(i, p.texto), p.texto)) for i, p in enumerate(palavras)]
    return novas, sum(p.texto.split().count("?") - n.texto.split().count("?") for p, n in zip(palavras, novas))
