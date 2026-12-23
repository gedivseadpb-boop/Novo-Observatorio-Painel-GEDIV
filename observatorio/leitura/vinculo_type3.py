"""Recuperação textual independente do OCR, só para a conferência da resenha.

Suporte deliberadamente estreito: uma fonte Type3 isolada sem ToUnicode,
códigos de um byte, matriz horizontal e ato de uma linha. A evidência vem
do PDF original. Nenhum campo esperado é usado para construir o mapa.
"""
from __future__ import annotations
import hashlib
import io
import json
import re
from pathlib import Path
from .glifos_tounicode import carregar_mapa_glifos, construir_cmap_tounicode


def _mapa(fonte):
    # Chaves completas, sem prefixos nem aproximação por forma. Os nove
    # desenhos adicionais foram identificados por inspeção dos CharProcs.
    conhecidos = carregar_mapa_glifos()
    adicionais = json.loads(Path(__file__).with_name('glifos_conferencia.json').read_text())
    if any(k in conhecidos and conhecidos[k] != v for k, v in adicionais.items()):
        return {}
    conhecidos.update(adicionais)
    procs = fonte['/CharProcs']
    saida = {}
    codigo = None
    for item in fonte['/Encoding']['/Differences']:
        if isinstance(item, int):
            codigo = int(item)
            continue
        if codigo is None or codigo in saida or not 0 <= codigo <= 255 or item not in procs:
            return {}
        chave = hashlib.sha256(procs[item].get_data()).hexdigest()
        if chave not in conhecidos or len(conhecidos[chave]) != 1:
            return {}
        saida[codigo] = conhecidos[chave]
        codigo += 1
    return saida


def _celulas(pg, nome, mapa):
    """Posições PDF em pontos. A distância entre colunas separa os valores
    mesmo se a biblioteca colar os números ou espaçar todas as letras."""
    ativa = False
    espaco = 0.0
    celulas = []
    nova = True
    def visitar(op, args, cm, tm):
        nonlocal ativa, nova, espaco
        if op == b"Tc":
            espaco = float(args[0])
        if op == b'Tf':
            ativa = args[0] == nome
            nova = True
        if not ativa:
            return
        if op in (b'Tm', b'BT', b'ET', b'T*') or (
                op in (b'Td', b'TD') and (abs(float(args[0]) - max(0, espaco)) > 2.5 or args[1])):
            nova = True
        if op in (b"'", b'"'):
            raise ValueError('operador sem suporte')
        if op not in (b'Tj', b'TJ'):
            return
        if list(cm) != [1, 0, 0, 1, 0, 0] or tm[1] or tm[2] or min(tm[0], tm[3]) <= 0:
            raise ValueError('transformação sem suporte')
        for elem in (args if op == b'Tj' else args[0]):
            if isinstance(elem, (int, float)):
                if abs(elem) > 2500:
                    nova = True
                continue
            raw = elem if isinstance(elem, bytes) else elem.original_bytes
            texto = ''.join(mapa[b] for b in raw)
            for i, letra in enumerate(texto):
                if nova or (i and espaco > 2.5):
                    celulas.append([tm[4] + i * (1 + espaco) * tm[0], tm[5], tm[3], ""])
                    nova = False
                celulas[-1][3] += letra
    pg.extract_text(visitor_operand_before=visitar)
    return [(x,y,h,t.strip()) for x,y,h,t in celulas if t.strip()]


def _pagina(caminho, numero):
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    writer = PdfWriter()
    pg = writer.add_page(PdfReader(str(caminho)).pages[numero-1])
    if pg.rotation:
        return
    fontes = [(n, f.get_object()) for n, f in pg['/Resources']['/Font'].items()
              if f.get_object().get('/Subtype') == '/Type3']
    if len(fontes) != 1:
        return
    nome, fonte = fontes[0]
    if '/ToUnicode' in fonte:
        return
    mapa = _mapa(fonte)
    if not mapa:
        return
    stream = DecodedStreamObject()
    stream.set_data(construir_cmap_tounicode(mapa))
    fonte[NameObject('/ToUnicode')] = writer._add_object(stream)
    celulas = _celulas(pg, nome, mapa)
    buf = io.BytesIO()
    writer.write(buf)
    return celulas, buf.getvalue()


def _bloco(celulas):
    cab = [c for c in celulas if 'RESENHA' in c[3].upper()]
    fim = [c for c in celulas if 'PUBLIQUE-SE' in c[3].upper()]
    tabela = [c for c in celulas if 'PROCESSO' in c[3].upper() and len(c[3]) < 18]
    if len(cab) != 1 or len(fim) != 1 or len(tabela) != 1:
        return
    titulo, fecho, grade = cab[0], fim[0], tabela[0]
    if not titulo[1] > grade[1] > fecho[1]:
        return
    linha = sorted(c for c in celulas if fecho[1] < c[1] < grade[1])
    if len(linha) != 7 or max(c[1] for c in linha)-min(c[1] for c in linha) > 1:
        return
    if any(c[1] < fecho[1] for c in celulas):
        return
    if abs(linha[1][0]-grade[0]) > grade[2]:
        return
    corpo = ''.join(t for x,y,h,t in celulas if grade[1] < y < titulo[1])
    if not re.search(r'\bDEFERIU\b.*\bLICENÇA\s+ESPECIAL\b', corpo.upper()):
        return
    if not re.fullmatch(r'RESENHA\s+N[º°O.]?\s*:?\s*\d{1,5}/20\d\d', titulo[3], re.I):
        return
    if fecho[3].upper() != 'PUBLIQUE-SE':
        return
    return titulo, linha, fecho


def extrair(caminho, numero):
    """Duas extrações do bloco. Não atribui resenha a partir de dados da decisão."""
    import pypdfium2 as pdfium
    pagina = _pagina(caminho, numero)
    if not pagina:
        return
    celulas, dados = pagina
    bloco = _bloco(celulas)
    if not bloco:
        return
    titulo, linha, fecho = bloco
    x,y,h,v = linha[-1]
    direita = x + len(v)*h*0.8
    if not (linha[0][0] - h <= fecho[0] < titulo[0] < direita):
        return
    doc = pdfium.PdfDocument(dados)
    try:
        pg = doc[0]
        texto = pg.get_textpage()
        def ler(c, limite):
            x,y,h,_ = c
            return texto.get_text_bounded(x-0.5, y-0.5, limite-1, y+h).strip()
        lidas = [ler(c, prox[0]) for c,prox in zip(linha, linha[1:]+[(direita,)])]
        if (ler(titulo, direita) != titulo[3] or ler(fecho, direita) != fecho[3]
                or lidas != [c[3] for c in linha]):
            return
        # Veta outro cabeçalho na mesma coluna entre o título e o fecho.
        regiao = texto.get_text_bounded(fecho[0]-1,fecho[1]-1,direita,titulo[1]+titulo[2])
        if len(re.findall(r'\bRESENHA\b', regiao, re.I)) != 1:
            return
        return titulo[3], tuple(lidas)
    finally:
        doc.close()
