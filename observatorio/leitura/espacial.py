"""Leitura espacial e detecção geométrica de grades do DOE-PB (Casos 001 e 002).

Implementa:
1. Detecção do divisor vertical central (Coluna Esquerda vs. Coluna Direita).
2. Detecção geométrica de grades de tabelas via morfologia OpenCV (linhas
   horizontais e verticais), separando tabelas com cabeçalho de tabelas de
   continuação sem cabeçalho e calculando assinatura normalizada de colunas.
3. Auditoria de integridade textual de fontes PDF (Type 3 / Type 0 sem /ToUnicode)
   para acionar OCR localizado ou recuperação CMap em memória sem perdas silenciosas.
4. Máquina de estados determinística para preservação da resenha ativa entre
   colunas e quebras de página (página N col. direita -> página N+1 col. esquerda),
   com encerramento explícito por PUBLIQUE-SE ou novo cabeçalho e bloqueio
   obrigatório quando a página anterior não foi lida.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Iterable, Sequence

RESENHA_RE = re.compile(
    r"\bRESENHA\s*(?:N[º°o.]?\s*)?(\d{1,4}\s*/\s*\d{4})\b",
    re.IGNORECASE,
)
NOVO_ATO_RE = re.compile(
    r"\b(?:PORTARIA|ATO\s+GOVERNAMENTAL|DECRETO|LEI\s+N[º°o.]?)\s+\d+",
    re.IGNORECASE,
)
PUBLIQUE_SE_RE = re.compile(r"\bPUBLIQUE\s*-?\s*SE\b", re.IGNORECASE)
REPUBLICADO_RE = re.compile(r"\bREPUBLICAD[OA]\b", re.IGNORECASE)
CABECALHO_TABELA_RE = re.compile(
    r"\b(?:PROCESSO|MATR[IÍ]CULA|SERVIDOR(?:A)?|NOME|CARGO|CLASSE|N[IÍ]VEL)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class GradeGeometrica:
    """Representação geométrica de uma grade de tabela detectada em uma coluna."""

    y0: int
    y1: int
    largura: int
    altura: int
    total_linhas: int
    assinatura_colunas: tuple[float, ...] = ()
    sem_cabecalho: bool = False

    @property
    def linhas_dados(self) -> int:
        if self.sem_cabecalho:
            return self.total_linhas
        return max(0, self.total_linhas - 1)


@dataclass(frozen=True)
class BlocoColuna:
    """Unidade lógica posicionada em uma página e coluna (ESQ ou DIR)."""

    pagina: int
    coluna: str  # "ESQ" ou "DIR"
    ordem: int
    tipo: str  # "CABECALHO_RESENHA", "TABELA", "PUBLIQUE_SE", "NOVO_ATO", "TEXTO"
    resenha: str | None = None
    registros: int = 0
    sem_cabecalho: bool = False
    assinatura_colunas: tuple[float, ...] = ()
    texto: str = ""


@dataclass(frozen=True)
class RegistroAtribuido:
    """Resultado auditável da vinculação espacial de um bloco de tabela."""

    pagina: int
    coluna: str
    resenha: str | None
    registros: int
    status: str  # "ATRIBUIDO", "CONTINUACAO_ATRIBUIDA", "BLOQUEADO_PAGINA_ANTERIOR_AUSENTE", "PENDENTE_SEM_CABECALHO", "PENDENTE_ASSINATURA_DIVERGENTE"
    motivo: str = ""


@dataclass
class ResultadoMaquinaEstados:
    atribuicoes: list[RegistroAtribuido] = field(default_factory=list)
    totais_por_resenha: dict[str, int] = field(default_factory=dict)
    bloqueios: list[RegistroAtribuido] = field(default_factory=list)
    resenhas_republicadas: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class FonteSemToUnicode:
    pagina: int
    nome_pdf: str
    subtipo: str
    base_font: str


@dataclass
class ResumoColunaPDF:
    pagina: int
    coluna: str
    chars: int
    tem_publique_se: bool
    tem_republicado: bool
    resenhas_detectadas: list[str]
    grades: list[GradeGeometrica]


@dataclass
class ResumoPaginaPDF:
    pagina: int
    largura: float
    altura: float
    divisor_x: float
    fontes_sem_tounicode: list[FonteSemToUnicode]
    colunas: dict[str, ResumoColunaPDF]


def assinaturas_compativeis(
    a: Sequence[float],
    b: Sequence[float],
    tolerancia: float = 0.03,
) -> bool:
    """Confere se duas assinaturas normalizadas (0..1) de colunas pertencem à mesma grade."""
    if not a or not b:
        return True
    if len(a) != len(b):
        return False
    return all(abs(x - y) <= tolerancia for x, y in zip(a, b))


def _colunas_consecutivas(
    pag_ant: int,
    col_ant: str,
    pag_atual: int,
    col_atual: str,
) -> bool:
    """Valida se (pag_atual, col_atual) é a continuação imediata de (pag_ant, col_ant)."""
    if pag_atual == pag_ant and col_ant == "ESQ" and col_atual == "DIR":
        return True
    if pag_atual == pag_ant + 1 and col_ant == "DIR" and col_atual == "ESQ":
        return True
    return False


def maquina_estados_resenha(
    blocos: Sequence[BlocoColuna],
    paginas_lidas: Iterable[int],
    tolerancia_grade: float = 0.03,
) -> ResultadoMaquinaEstados:
    """Executa a máquina de estados espacial de vinculação de resenhas.

    Regras invioláveis:
    - Leitura estrita em ordem visual: (página, ESQ) -> (página, DIR) -> (página+1, ESQ).
    - PUBLIQUE-SE ou novo cabeçalho encerra imediatamente a resenha ativa.
    - Tabela sem cabeçalho só herda a resenha ativa se:
      (1) a página anterior (no caso de quebra de página) estiver em `paginas_lidas`;
      (2) existir resenha ativa não encerrada;
      (3) a transição de coluna/página for consecutiva;
      (4) a assinatura geométrica das colunas for compatível.
    - Caso contrário, bloqueia a atribuição e registra pendência auditável.
    """
    paginas_set = set(paginas_lidas)
    col_rank = {"ESQ": 0, "DIR": 1}
    ordenados = sorted(
        blocos,
        key=lambda b: (b.pagina, col_rank.get(b.coluna, 9), b.ordem),
    )

    resultado = ResultadoMaquinaEstados()
    resenha_ativa: str | None = None
    origem_pag: int | None = None
    origem_col: str | None = None
    assinatura_ativa: tuple[float, ...] = ()
    ultima_encerrada: tuple[str, int, str] | None = None  # (resenha, pagina, coluna) após PUBLIQUE-SE

    for bloco in ordenados:
        if bloco.tipo == "CABECALHO_RESENHA":
            resenha_ativa = bloco.resenha
            origem_pag = bloco.pagina
            origem_col = bloco.coluna
            assinatura_ativa = bloco.assinatura_colunas
            ultima_encerrada = None
            continue

        if bloco.tipo == "PUBLIQUE_SE":
            if resenha_ativa is not None:
                ultima_encerrada = (resenha_ativa, bloco.pagina, bloco.coluna)
            resenha_ativa = None
            origem_pag = None
            origem_col = None
            assinatura_ativa = ()
            continue

        if bloco.tipo == "REPUBLICADO":
            # Carimbo REPUBLICADO logo abaixo de PUBLIQUE-SE na MESMA página e MESMA coluna
            # vincula-se à resenha recém-encerrada; nunca contamina coluna vizinha.
            if (
                ultima_encerrada is not None
                and ultima_encerrada[1] == bloco.pagina
                and ultima_encerrada[2] == bloco.coluna
            ):
                resultado.resenhas_republicadas.add(ultima_encerrada[0])
            continue

        if bloco.tipo == "NOVO_ATO":
            resenha_ativa = None
            origem_pag = None
            origem_col = None
            assinatura_ativa = ()
            ultima_encerrada = None
            continue

        if bloco.tipo != "TABELA":
            continue

        if not bloco.sem_cabecalho:
            if bloco.resenha:
                resenha_ativa = bloco.resenha
                origem_pag = bloco.pagina
                origem_col = bloco.coluna
            if bloco.assinatura_colunas:
                assinatura_ativa = bloco.assinatura_colunas
            if resenha_ativa is None:
                reg = RegistroAtribuido(
                    pagina=bloco.pagina,
                    coluna=bloco.coluna,
                    resenha=None,
                    registros=bloco.registros,
                    status="PENDENTE_SEM_CABECALHO",
                    motivo="Tabela com cabeçalho mas sem resenha ativa identificada na coluna.",
                )
                resultado.atribuicoes.append(reg)
                resultado.bloqueios.append(reg)
            else:
                reg = RegistroAtribuido(
                    pagina=bloco.pagina,
                    coluna=bloco.coluna,
                    resenha=resenha_ativa,
                    registros=bloco.registros,
                    status="ATRIBUIDO",
                )
                resultado.atribuicoes.append(reg)
                resultado.totais_por_resenha[resenha_ativa] = (
                    resultado.totais_por_resenha.get(resenha_ativa, 0) + bloco.registros
                )
                origem_pag = bloco.pagina
                origem_col = bloco.coluna
            continue

        # Tabela SEM cabeçalho (possível continuação)
        if bloco.coluna == "ESQ" and (bloco.pagina - 1) not in paginas_set:
            reg = RegistroAtribuido(
                pagina=bloco.pagina,
                coluna=bloco.coluna,
                resenha=None,
                registros=bloco.registros,
                status="BLOQUEADO_PAGINA_ANTERIOR_AUSENTE",
                motivo=f"Página anterior ({bloco.pagina - 1}) não foi lida; atribuição bloqueada.",
            )
            resultado.atribuicoes.append(reg)
            resultado.bloqueios.append(reg)
            continue

        if resenha_ativa is None or origem_pag is None or origem_col is None:
            reg = RegistroAtribuido(
                pagina=bloco.pagina,
                coluna=bloco.coluna,
                resenha=None,
                registros=bloco.registros,
                status="PENDENTE_SEM_CABECALHO",
                motivo="Tabela sem cabeçalho sem resenha ativa aberta para herança.",
            )
            resultado.atribuicoes.append(reg)
            resultado.bloqueios.append(reg)
            continue

        mesma_posicao = (bloco.pagina == origem_pag and bloco.coluna == origem_col)
        if not mesma_posicao and not _colunas_consecutivas(
            origem_pag, origem_col, bloco.pagina, bloco.coluna
        ):
            reg = RegistroAtribuido(
                pagina=bloco.pagina,
                coluna=bloco.coluna,
                resenha=None,
                registros=bloco.registros,
                status="PENDENTE_SEM_CABECALHO",
                motivo="Salto não consecutivo entre a resenha ativa e a tabela sem cabeçalho.",
            )
            resultado.atribuicoes.append(reg)
            resultado.bloqueios.append(reg)
            continue

        if not assinaturas_compativeis(
            assinatura_ativa, bloco.assinatura_colunas, tolerancia=tolerancia_grade
        ):
            reg = RegistroAtribuido(
                pagina=bloco.pagina,
                coluna=bloco.coluna,
                resenha=None,
                registros=bloco.registros,
                status="PENDENTE_ASSINATURA_DIVERGENTE",
                motivo="Assinatura geométrica das colunas diverge da tabela anterior.",
            )
            resultado.atribuicoes.append(reg)
            resultado.bloqueios.append(reg)
            continue

        reg = RegistroAtribuido(
            pagina=bloco.pagina,
            coluna=bloco.coluna,
            resenha=resenha_ativa,
            registros=bloco.registros,
            status="CONTINUACAO_ATRIBUIDA",
            motivo=f"Continuação preservada de {resenha_ativa} ({origem_pag}/{origem_col} -> {bloco.pagina}/{bloco.coluna}).",
        )
        resultado.atribuicoes.append(reg)
        resultado.totais_por_resenha[resenha_ativa] = (
            resultado.totais_por_resenha.get(resenha_ativa, 0) + bloco.registros
        )
        origem_pag = bloco.pagina
        origem_col = bloco.coluna

    return resultado


def detectar_fontes_sem_tounicode(
    pdf_path: str | Path,
    paginas: Sequence[int],
) -> dict[int, list[FonteSemToUnicode]]:
    """Lista fontes sem mapa /ToUnicode nas páginas solicitadas (Caso 002)."""
    from pypdf import PdfReader

    reader = PdfReader(str(pdf_path))
    achados: dict[int, list[FonteSemToUnicode]] = {}
    for pnum in paginas:
        page = reader.pages[pnum - 1]
        resources = page.get("/Resources") or {}
        if hasattr(resources, "get_object"):
            resources = resources.get_object()
        fonts = resources.get("/Font") or {}
        if hasattr(fonts, "get_object"):
            fonts = fonts.get_object()
        lista: list[FonteSemToUnicode] = []
        for fname, fref in fonts.items():
            fobj = fref.get_object() if hasattr(fref, "get_object") else fref
            if "/ToUnicode" not in fobj:
                lista.append(
                    FonteSemToUnicode(
                        pagina=pnum,
                        nome_pdf=str(fname),
                        subtipo=str(fobj.get("/Subtype")),
                        base_font=str(fobj.get("/BaseFont")),
                    )
                )
        achados[pnum] = lista
    return achados


def detectar_grades_coluna(col_img) -> list[GradeGeometrica]:
    """Detecta grades geométricas de tabelas em uma imagem em tons de cinza de coluna."""
    import cv2
    import numpy as np

    h_img, w_img = col_img.shape[:2]
    _, bin_inv = cv2.threshold(col_img, 200, 255, cv2.THRESH_BINARY_INV)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w_img // 12), 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, h_img // 60)))
    h_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, h_kernel)
    v_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, v_kernel)
    grid = cv2.add(h_lines, v_lines)

    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    grades: list[GradeGeometrica] = []
    for cnt in cnts:
        x, y, bw, bh = cv2.boundingRect(cnt)
        # Ignora moldura externa da coluna inteira e artefatos muito pequenos
        if bw < w_img * 0.45 or bh < 25 or bh > h_img * 0.85:
            continue
        sub_h = h_lines[y : y + bh, x : x + bw]
        proj_h = (sub_h.sum(axis=1) > bw * 255 * 0.35).astype(int)
        n_h = int(((proj_h[1:] == 1) & (proj_h[:-1] == 0)).sum()) + (1 if proj_h[0] == 1 else 0)
        total_linhas = max(0, n_h - 1)
        if total_linhas == 0:
            continue

        # Assinatura normalizada de divisórias verticais (0..1)
        sub_v = v_lines[y : y + bh, x : x + bw]
        proj_v = (sub_v.sum(axis=0) > bh * 255 * 0.35).astype(int)
        xs = np.where((proj_v[1:] == 1) & (proj_v[:-1] == 0))[0] + 1
        if proj_v[0] == 1:
            xs = np.concatenate(([0], xs))
        assinatura = tuple(round(float(px) / float(bw), 3) for px in xs)

        grades.append(
            GradeGeometrica(
                y0=int(y),
                y1=int(y + bh),
                largura=int(bw),
                altura=int(bh),
                total_linhas=total_linhas,
                assinatura_colunas=assinatura,
            )
        )
    grades.sort(key=lambda g: g.y0)
    return grades


def analisar_paginas_espacial(
    pdf_path: str | Path,
    paginas: Sequence[int],
    escala_render: float = 2.0,
) -> dict[int, ResumoPaginaPDF]:
    """Executa análise espacial completa (divisor, colunas, grades e fontes) em páginas reais."""
    import numpy as np
    import pdfplumber
    import pypdfium2 as pdfium

    pdf_str = str(pdf_path)
    fontes_map = detectar_fontes_sem_tounicode(pdf_str, paginas)
    pdf_render = pdfium.PdfDocument(pdf_str)
    resultados: dict[int, ResumoPaginaPDF] = {}

    with pdfplumber.open(pdf_str) as doc:
        for pnum in paginas:
            pg = doc.pages[pnum - 1]
            w, h = float(pg.width), float(pg.height)
            div_x = w / 2.0
            for rc in pg.rects:
                if (
                    (rc["x1"] - rc["x0"]) < 3.0
                    and (rc["bottom"] - rc["top"]) > h * 0.5
                    and 0.35 * w < rc["x0"] < 0.65 * w
                ):
                    div_x = (float(rc["x0"]) + float(rc["x1"])) / 2.0
                    break

            img = pdf_render[pnum - 1].render(scale=escala_render).to_pil()
            arr = np.array(img.convert("L"))
            mid_px = int(arr.shape[1] * (div_x / w))

            colunas_res: dict[str, ResumoColunaPDF] = {}
            for cname, bbox, col_img in (
                ("ESQ", (0.0, 0.0, div_x, h), arr[:, :mid_px]),
                ("DIR", (div_x, 0.0, w, h), arr[:, mid_px:]),
            ):
                crop = pg.crop(bbox)
                txt = crop.extract_text() or ""
                grades = detectar_grades_coluna(col_img)
                colunas_res[cname] = ResumoColunaPDF(
                    pagina=pnum,
                    coluna=cname,
                    chars=len(txt),
                    tem_publique_se=bool(PUBLIQUE_SE_RE.search(txt)),
                    tem_republicado=bool(REPUBLICADO_RE.search(txt)),
                    resenhas_detectadas=[m.group(1).replace(" ", "") for m in RESENHA_RE.finditer(txt)],
                    grades=grades,
                )

            resultados[pnum] = ResumoPaginaPDF(
                pagina=pnum,
                largura=w,
                altura=h,
                divisor_x=div_x,
                fontes_sem_tounicode=fontes_map.get(pnum, []),
                colunas=colunas_res,
            )

    return resultados


@dataclass(frozen=True)
class CelulaDuplaResolucao:
    """Resultado auditável do OCR localizado célula a célula em duas resoluções (Erro 0)."""

    linha: int
    valor_res1: str
    valor_res2: str
    confirmado: str | None  # preenchido SOMENTE quando res1 == res2 e válido no catálogo


def _ocr_caractere_isolado(img_gray, whitelist: str = "ABCDEF") -> str:
    """Normaliza recorte de célula única (centralização de tinta + altura 64px) e lê via Tesseract --psm 10."""
    import subprocess
    import tempfile
    import cv2
    import numpy as np

    h, w = img_gray.shape[:2]
    if h > 10 and w > 10:
        img_gray = img_gray[3 : h - 3, 3 : w - 3]
    _, bw = cv2.threshold(img_gray, 180, 255, cv2.THRESH_BINARY)
    ink = np.where(bw < 128)
    if len(ink[0]) < 5:
        return ""
    y0, y1 = int(ink[0].min()), int(ink[0].max()) + 1
    x0, x1 = int(ink[1].min()), int(ink[1].max()) + 1
    glyph = bw[y0:y1, x0:x1]
    scale = 64.0 / max(1, glyph.shape[0])
    resized = cv2.resize(
        glyph,
        (max(8, int(glyph.shape[1] * scale)), 64),
        interpolation=cv2.INTER_CUBIC,
    )
    _, resized = cv2.threshold(resized, 128, 255, cv2.THRESH_BINARY)
    canvas = cv2.copyMakeBorder(resized, 32, 32, 32, 32, cv2.BORDER_CONSTANT, value=255)
    with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
        cv2.imwrite(tmp.name, canvas)
        res = subprocess.run(
            [
                "tesseract",
                tmp.name,
                "stdout",
                "--psm",
                "10",
                "-c",
                f"tessedit_char_whitelist={whitelist}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return res.stdout.strip()


def _extrair_coordenadas_grades(col_img):
    import cv2
    import numpy as np

    h_img, w_img = col_img.shape[:2]
    _, bin_inv = cv2.threshold(col_img, 200, 255, cv2.THRESH_BINARY_INV)
    h_k = cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w_img // 12), 1))
    v_k = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(20, h_img // 60)))
    h_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, h_k)
    v_lines = cv2.morphologyEx(bin_inv, cv2.MORPH_OPEN, v_k)
    grid = cv2.add(h_lines, v_lines)
    cnts, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    tables = []
    for cnt in cnts:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < w_img * 0.45 or bh < 25 or bh > h_img * 0.85:
            continue
        sub_h = h_lines[y : y + bh, x : x + bw]
        proj_h = (sub_h.sum(axis=1) > bw * 255 * 0.35).astype(int)
        ys = list(np.where((proj_h[1:] == 1) & (proj_h[:-1] == 0))[0] + 1)
        if proj_h[0] == 1:
            ys = [0] + ys
        sub_v = v_lines[y : y + bh, x : x + bw]
        proj_v = (sub_v.sum(axis=0) > bh * 255 * 0.35).astype(int)
        xs = list(np.where((proj_v[1:] == 1) & (proj_v[:-1] == 0))[0] + 1)
        if proj_v[0] == 1:
            xs = [0] + xs
        if len(ys) >= 2 and len(xs) >= 2:
            tables.append((y, x, bw, bh, ys, xs))
    tables.sort()
    return tables


def recuperar_classes_dupla_resolucao(
    pdf_path: str | Path,
    pagina: int,
    coluna: str,
    indice_tabela: int,
    *,
    escala1: float = 3.5,
    escala2: float = 5.0,
) -> list[tuple[CelulaDuplaResolucao, CelulaDuplaResolucao]]:
    """Recupera pares (Classe Anterior, Classe Nova) em duas resoluções independentes.

    Trava Erro 0: só confirma o valor quando `escala1` e `escala2` retornam exatamente a mesma
    letra no conjunto fechado A–F; qualquer divergência retorna `confirmado=None` (RETER).
    """
    import numpy as np
    import pdfplumber
    import pypdfium2 as pdfium

    pdf_str = str(pdf_path)
    with pdfplumber.open(pdf_str) as doc:
        pg = doc.pages[pagina - 1]
        w, h = float(pg.width), float(pg.height)
        div_x = w / 2.0
        for rc in pg.rects:
            if (
                (rc["x1"] - rc["x0"]) < 3.0
                and (rc["bottom"] - rc["top"]) > h * 0.5
                and 0.35 * w < rc["x0"] < 0.65 * w
            ):
                div_x = (float(rc["x0"]) + float(rc["x1"])) / 2.0
                break

    pdf_render = pdfium.PdfDocument(pdf_str)
    img1 = np.array(pdf_render[pagina - 1].render(scale=escala1).to_pil().convert("L"))
    img2 = np.array(pdf_render[pagina - 1].render(scale=escala2).to_pil().convert("L"))
    mid1 = int(img1.shape[1] * (div_x / w))
    mid2 = int(img2.shape[1] * (div_x / w))

    c1 = img1[:, :mid1] if coluna == "ESQ" else img1[:, mid1:]
    c2 = img2[:, :mid2] if coluna == "ESQ" else img2[:, mid2:]
    t1 = _extrair_coordenadas_grades(c1)[indice_tabela]
    t2 = _extrair_coordenadas_grades(c2)[indice_tabela]

    y1, x1, _, _, ys1, xs1 = t1
    y2, x2, _, _, ys2, xs2 = t2
    n_rows = min(len(ys1), len(ys2)) - 1
    n_cols1, n_cols2 = len(xs1) - 1, len(xs2) - 1
    if n_cols1 != n_cols2 or n_cols1 < 2:
        return []

    pares: list[tuple[CelulaDuplaResolucao, CelulaDuplaResolucao]] = []
    for r_i in range(1, n_rows):
        celulas = []
        for offset in (-2, -1):
            k = n_cols1 + offset
            v1 = _ocr_caractere_isolado(c1[y1 + ys1[r_i] : y1 + ys1[r_i + 1], x1 + xs1[k] : x1 + xs1[k + 1]])
            v2 = _ocr_caractere_isolado(c2[y2 + ys2[r_i] : y2 + ys2[r_i + 1], x2 + xs2[k] : x2 + xs2[k + 1]])
            ok = v1 if (v1 == v2 and len(v1) == 1 and v1 in "ABCDEF") else None
            celulas.append(CelulaDuplaResolucao(linha=r_i, valor_res1=v1, valor_res2=v2, confirmado=ok))
        pares.append((celulas[0], celulas[1]))
    return pares
