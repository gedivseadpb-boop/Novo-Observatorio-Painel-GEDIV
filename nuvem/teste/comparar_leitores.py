"""TESTE (04/12/2026, pedido dela): mais leitores de PDF, grátis, e a leitura com contexto da edição inteira.

"Vá atrás de mais leitor do PDF aí." / "você tem que procurar alguma coisa para ninguém ter que olhar esses dados."

Nada é publicado e a base real NÃO é regravada: ela só é baixada para ler. Para cada linha que ela conferiu (SIM, ou
NÃO com Campo=valor), cada leitor acha a linha da tabela na página e o modelo da resenha (lupa.reler) separa os campos.
Cada campo é comparado com o que ela conferiu: certo, errado (valor diferente) ou em branco.

Leitores (todos gratuitos, código aberto):
  base             o que o robô tem hoje
  pypdf            camada de texto (pypdf)
  pdfium           camada de texto (motor do Chrome)
  pdftotext        camada de texto (Poppler, por colunas)
  pdfplumber       camada de texto (pdfplumber)
  pdfplumber_tab   tabelas achadas pelo pdfplumber
  pdfminer         camada de texto (pdfminer.six)
  pymupdf          camada de texto (PyMuPDF)
  pymupdf_tab      tabelas achadas pelo PyMuPDF
  tesseract_psm4   OCR da imagem (Tesseract, por linhas)
  tesseract_psm6   OCR da imagem (Tesseract, bloco)
  rapidocr         OCR da imagem (RapidOCR, outro motor de OCR)
  pdfplumber_colunas  camada de texto lida coluna por coluna da página (o Diário tem 2 colunas)
  pymupdf_colunas     palavras com posição, coluna por coluna, juntando a mesma altura numa linha
Combinações:
  junto            vale o valor em que mais leitores concordam (no mínimo 2 e sem empate)
  contexto         o "junto" + contexto da edição: procura a linha nas páginas vizinhas (ato cortado entre páginas),
                   a classe no cabeçalho do ato (vertical) e o nome/cargo da mesma matrícula em outras publicações

Os PDFs são baixados pela porta de São Paulo e apagados no fim (não guarda os diários). O registro do GitHub é
público: aqui só saem contagens. O detalhe (com nomes) vai só para o arquivo do Drive dela.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import comparar_leitura as CL  # noqa: E402
import estado  # noqa: E402
import rodar  # noqa: E402
from observatorio.leitura import lupa  # noqa: E402
from observatorio.operacao import precisao as P  # noqa: E402
from observatorio.painel.exportacao import xlsx  # noqa: E402

ARQUIVO = "2026-12-04 - TESTE MAIS LEITORES DE PDF.xlsx"
CAMPOS = CL.CAMPOS
LEITORES = ("pypdf", "pdfium", "pdftotext", "pdfplumber", "pdfplumber_tab", "pdfminer", "pymupdf", "pymupdf_tab",
            "tesseract_psm4", "tesseract_psm6", "rapidocr", "pdfplumber_colunas", "pymupdf_colunas")
TODOS = ("base",) + LEITORES + ("junto", "contexto")
TEMPO = Counter()


# ------------------------------------------------------------------------------------------------ leitores de página
def _linhas(texto: str) -> list[str]:
    return [l for l in str(texto or "").splitlines() if l.strip()]


def _l_pypdf(pdf, n, _):
    from observatorio.operacao import concordancia as K
    return _linhas(K._pypdf(pdf, n))


def _l_pdfium(pdf, n, _):
    from observatorio.operacao import concordancia as K
    return _linhas(K._pdfium(pdf, n))


def _l_pdftotext(pdf, n, _):
    r = subprocess.run(["pdftotext", "-layout", "-f", str(n), "-l", str(n), str(pdf), "-"], capture_output=True,
                       timeout=120)
    return _linhas(r.stdout.decode("utf-8", "replace"))


def _l_pdfplumber(pdf, n, _):
    import pdfplumber
    with pdfplumber.open(str(pdf)) as d:
        return _linhas(d.pages[n - 1].extract_text() or "")


def _celulas(linha) -> str:
    return " ".join(re.sub(r"\s+", " ", str(c)).strip() for c in linha if c and str(c).strip())


def _l_pdfplumber_tab(pdf, n, _):
    import pdfplumber
    with pdfplumber.open(str(pdf)) as d:
        return [_celulas(l) for t in (d.pages[n - 1].extract_tables() or []) for l in t if _celulas(l)]


def _l_pdfminer(pdf, n, _):
    from pdfminer.high_level import extract_text
    return _linhas(extract_text(str(pdf), page_numbers=[n - 1]))


def _l_pymupdf(pdf, n, _):
    import fitz
    with fitz.open(str(pdf)) as d:
        return _linhas(d[n - 1].get_text())


def _l_pymupdf_tab(pdf, n, _):
    import fitz
    with fitz.open(str(pdf)) as d:
        saida = []
        for t in d[n - 1].find_tables().tables:
            saida += [_celulas(l) for l in t.extract() if _celulas(l)]
        return saida


def _ocr_tesseract(imagem, psm: str) -> list[str]:
    import pytesseract
    dd = pytesseract.image_to_data(imagem, lang="por", config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
    grupos: dict[tuple, list[tuple[int, str]]] = defaultdict(list)
    for i, txt in enumerate(dd["text"]):
        if str(txt).strip():
            grupos[(dd["block_num"][i], dd["par_num"][i], dd["line_num"][i])].append((dd["left"][i], str(txt)))
    return [" ".join(t for _, t in sorted(p)) for _, p in sorted(grupos.items())]


def _l_tess4(pdf, n, img):
    return _ocr_tesseract(img(), "4")


def _l_tess6(pdf, n, img):
    return _ocr_tesseract(img(), "6")


_RAPID = None


def _l_rapidocr(pdf, n, img):
    global _RAPID
    import numpy as np
    if _RAPID is None:
        from rapidocr_onnxruntime import RapidOCR
        _RAPID = RapidOCR()
    resultado, _ = _RAPID(np.array(img().convert("RGB")))
    caixas = []
    for caixa, texto, _conf in resultado or []:
        ys = [p[1] for p in caixa]
        caixas.append(((min(ys) + max(ys)) / 2, max(ys) - min(ys), min(p[0] for p in caixa), texto))
    caixas.sort()
    linhas, atual, y0 = [], [], None
    for y, h, x, t in caixas:
        if y0 is not None and abs(y - y0) > max(h * 0.6, 12):
            linhas.append(" ".join(tt for _, tt in sorted(atual)))
            atual = []
        if not atual:
            y0 = y
        atual.append((x, t))
    if atual:
        linhas.append(" ".join(tt for _, tt in sorted(atual)))
    return linhas


def _l_pdfplumber_colunas(pdf, n, _):
    """A página do Diário tem 2 colunas lado a lado; ler cada metade sozinha não mistura dois atos na mesma linha."""
    import pdfplumber
    with pdfplumber.open(str(pdf)) as d:
        pg = d.pages[n - 1]
        meio = pg.width / 2
        esq = pg.crop((0, 0, meio, pg.height)).extract_text() or ""
        dir_ = pg.crop((meio, 0, pg.width, pg.height)).extract_text() or ""
        return _linhas(esq) + _linhas(dir_)


def _l_pymupdf_colunas(pdf, n, _):
    """Palavras com posição: separa as 2 colunas e junta numa linha as palavras da mesma altura."""
    import fitz
    with fitz.open(str(pdf)) as d:
        pg = d[n - 1]
        meio = pg.rect.width / 2
        palavras = pg.get_text("words")
    saida = []
    for lado in (0, 1):
        ws = sorted(((w[1] + w[3]) / 2, w[0], w[4]) for w in palavras if (w[0] >= meio) == bool(lado))
        atual, y0 = [], None
        for y, x, t in ws:
            if y0 is not None and abs(y - y0) > 2.5:
                saida.append(" ".join(tt for _, tt in sorted(atual)))
                atual = []
            if not atual:
                y0 = y
            atual.append((x, t))
        if atual:
            saida.append(" ".join(tt for _, tt in sorted(atual)))
    return saida


FUNCOES = {"pdfplumber_colunas": _l_pdfplumber_colunas, "pymupdf_colunas": _l_pymupdf_colunas, "pypdf": _l_pypdf, "pdfium": _l_pdfium, "pdftotext": _l_pdftotext, "pdfplumber": _l_pdfplumber,
           "pdfplumber_tab": _l_pdfplumber_tab, "pdfminer": _l_pdfminer, "pymupdf": _l_pymupdf,
           "pymupdf_tab": _l_pymupdf_tab, "tesseract_psm4": _l_tess4, "tesseract_psm6": _l_tess6,
           "rapidocr": _l_rapidocr}


class Paginas:
    """Lê cada página uma vez por leitor (cache). Falha de um leitor vira página vazia e é contada."""

    def __init__(self, acervo):
        self.acervo = acervo
        self.cache: dict[tuple, list[str]] = {}
        self.imagens: dict[tuple, object] = {}
        self.falhas = Counter()

    def _imagem(self, sha, n):
        from observatorio.operacao.concordancia import _imagem
        if (sha, n) not in self.imagens:
            self.imagens = {(sha, n): _imagem(self.acervo.caminho(sha), n)}     # só a última (memória)
        return self.imagens[(sha, n)]

    def ler(self, leitor: str, sha: str, n: int) -> list[str]:
        chave = (leitor, sha, n)
        if chave not in self.cache:
            pdf = self.acervo.caminho(sha)
            t0 = time.time()
            try:
                self.cache[chave] = FUNCOES[leitor](pdf, n, lambda: self._imagem(sha, n)) if n >= 1 else []
            except Exception as erro:
                self.falhas[(leitor, type(erro).__name__)] += 1
                self.cache[chave] = []
            TEMPO[leitor] += time.time() - t0
        return self.cache[chave]


# ------------------------------------------------------------------------------------------------ combinação e contexto
def _maioria(valores: list[str], campo: str) -> str:
    cheios = [v for v in valores if (v or "").strip()]
    grupos: list[list[str]] = []
    for v in cheios:
        for g in grupos:
            if P._equivale(v, g[0], campo) or P._equivale(g[0], v, campo):
                g.append(v)
                break
        else:
            grupos.append([v])
    grupos.sort(key=len, reverse=True)
    if not grupos or len(grupos[0]) < 2 or (len(grupos) > 1 and len(grupos[1]) == len(grupos[0])):
        return ""
    return Counter(grupos[0]).most_common(1)[0][0]


_PAR = re.compile(r"CLASSE\s*[\"'“”‘’]?\s*([A-F])\s*[\"'“”‘’]?\s*(?:PARA|P/|A)\s*(?:A\s+)?CLASSE\s*[\"'“”‘’]?\s*([A-F])\b")
_DESTINO = re.compile(r"PARA\s+A\s+CLASSE\s*[\"'“”‘’]?\s*([A-F])\b")


def _cabecalho_do_ato(linhas: list[str], alvo: str) -> str:
    """Texto do ato antes da linha da pessoa (desde a última menção a RESENHA/PORTARIA)."""
    t = [lupa.norm(l) for l in linhas]
    fim = next((i for i, l in enumerate(t) if alvo and alvo in re.sub(r"[^0-9]", "", l)), None)
    if fim is None:
        return ""
    ini = max((i for i in range(fim) if re.search(r"RESENHA|PORTARIA", t[i])), default=max(0, fim - 25))
    return " ".join(t[ini:fim])


def _classe_pelo_cabecalho(texto: str) -> str:
    pares = {(a, b) for a, b in _PAR.findall(texto)}
    if len(pares) == 1:
        a, b = pares.pop()
        return f"{a} → {b}"
    destinos = set(_DESTINO.findall(texto))
    return destinos.pop() if len(destinos) == 1 else ""


def _mesma_matricula(con, matricula: str, did: str) -> dict:
    """Nome e cargo da mesma matrícula em OUTRAS decisões da base (outras publicações)."""
    dig = re.sub(r"[^0-9]", "", matricula or "")
    if len(dig) < 6:
        return {}
    nomes, cargos = Counter(), Counter()
    for s, c, m in con.execute("SELECT servidor, cargo, matricula FROM decisao WHERE vigente = 1 AND id != ? "
                               "AND matricula LIKE ?", (did, f"%{dig[-4:]}%")):
        if re.sub(r"[^0-9]", "", m or "") == dig:
            if (s or "").strip():
                nomes[s.strip()] += 1
            if (c or "").strip():
                cargos[c.strip()] += 1
    saida = {}
    if nomes and (len(nomes) == 1 or nomes.most_common(2)[0][1] > nomes.most_common(2)[1][1]):
        saida["Servidor"] = nomes.most_common(1)[0][0]
    if cargos and (len(cargos) == 1 or cargos.most_common(2)[0][1] > cargos.most_common(2)[1][1]):
        saida["Cargo"] = cargos.most_common(1)[0][0]
    return saida


def principal() -> int:
    import sqlite3
    os.environ["GEDIV_SEM_ACERVO"] = "1"
    os.environ.pop("GEDIV_ESTADO_NOME", None)
    with tempfile.TemporaryDirectory() as tmp:
        dados = Path(tmp) / "dados"
        estado.baixar(dados)                       # só leitura: esta base NUNCA é regravada por este teste
        gab = CL._gabarito(dados)
        banco = dados / "observatorio.sqlite3"
        con = sqlite3.connect(banco)
        con.row_factory = sqlite3.Row
        regs = {}
        for l, _ in gab:
            r = con.execute("SELECT d.*, a.eixo, a.modalidade, a.subcategoria, a.grupo, a.grupo_expressao, "
                            "a.data_publicacao AS data, a.numero FROM decisao d JOIN ato a ON a.id = d.ato_id "
                            "WHERE d.id = ? AND d.vigente = 1", (l.get("ID_Decisao", ""),)).fetchone()
            if r is not None:
                regs[r["id"]] = dict(r)
        shas = {r["sha256"] for r in regs.values()}
        print(f"TESTE: {len(gab)} linhas conferidas com valor; {len(regs)} achadas na base; {len(shas)} edições",
              flush=True)
        baixadas = CL._baixar_edicoes(dados, shas)
        print(f"TESTE: {len(baixadas)} de {len(shas)} edições baixadas pela porta", flush=True)
        from observatorio.nucleo.acervo import Acervo
        pags = Paginas(Acervo(dados / "acervo"))
        placar = {l: {c: Counter() for c in CAMPOS} for l in TODOS}
        detalhe = [["Resenha", "Data", "Página", "Tipo", "Campo", "Conferido por você", *TODOS, "Nota do contexto",
                    "De onde veio o contexto", "Código da decisão"]]
        classe_branca = [["Resenha", "Data", "Página", "Classe conferida", "Classe na base", "Classe pelo cabeçalho",
                          "Texto do ato antes da linha (pdftotext)", "Código da decisão"]]
        achou = Counter()
        sem_pdf = 0
        for l, certos in gab:
            r = regs.get(l.get("ID_Decisao", ""))
            if r is None:
                continue
            if r["sha256"] not in baixadas:
                sem_pdf += 1
                continue
            layout = lupa.layout_de(r["eixo"], r["modalidade"], r["subcategoria"], r["trecho"] or "")
            proc, mat = r["processo"] or "", r["matricula"] or ""
            n = int(r["pagina"] or 0)
            campos_de: dict[str, dict] = {}
            for leitor in LEITORES:
                linha = CL._achar_linha(pags.ler(leitor, r["sha256"], n), proc, mat)
                achou[(leitor, bool(linha))] += 1
                campos_de[leitor] = lupa.reler(layout, linha, r["data"]).campos if linha else {}
            # contexto: páginas vizinhas quando a linha não está na página (ato cortado entre páginas)
            vizinha = {}
            for leitor in ("pdftotext", "pdfplumber", "pdfplumber_colunas", "pymupdf_colunas", "tesseract_psm4"):
                if campos_de[leitor]:
                    continue
                for m in (n - 1, n + 1):
                    linha = CL._achar_linha(pags.ler(leitor, r["sha256"], m), proc, mat)
                    if linha:
                        vizinha[leitor] = lupa.reler(layout, linha, r["data"]).campos
                        break
            alvo = re.sub(r"[^0-9]", "", proc)[-5:] or re.sub(r"[^0-9]", "", mat)[-5:]
            cab = _cabecalho_do_ato(pags.ler("pymupdf_colunas", r["sha256"], n), alvo)
            if not cab and n > 1:
                cab = " ".join(lupa.norm(x) for x in pags.ler("pdftotext", r["sha256"], n - 1)[-30:])
            classe_cab = _classe_pelo_cabecalho(cab) if r["modalidade"] == "VERTICAL" else ""
            outra = _mesma_matricula(con, mat, r["id"])
            base_vals = {"Servidor": r["servidor"], "Matricula": r["matricula"], "Processo": r["processo"],
                         "Cargo": r["cargo"], "Nivel/Classe": P._nivel(r["detalhe"])}
            for campo, certo in certos.items():
                if campo == "Nivel/Classe" and r["eixo"] != "PROGRESSAO":
                    continue                       # tempo de serviço não tem classe nem nível (regra dela)
                vals = {"base": str(base_vals[campo] or "")}
                for leitor in LEITORES:
                    vals[leitor] = CL._valor_modelo(campos_de[leitor], campo)
                vals["junto"] = _maioria([vals[x] for x in ("base",) + LEITORES], campo)
                origem = "junto" if vals["junto"] else ""
                ctx = vals["junto"]
                if not ctx and vizinha:
                    ctx = _maioria([vals["base"]] + [CL._valor_modelo(c, campo) for c in vizinha.values()]
                                   + [vals[x] for x in LEITORES], campo)
                    origem = "página vizinha" if ctx else ""
                if not ctx and campo == "Nivel/Classe" and classe_cab:
                    ctx, origem = classe_cab, "cabeçalho do ato"
                if not ctx and campo in outra:
                    ctx, origem = outra[campo], "mesma matrícula em outra publicação"
                vals["contexto"] = ctx
                for leitor in TODOS:
                    placar[leitor][campo][CL._nota(vals[leitor], certo, campo)] += 1
                detalhe.append([r["numero"] or "", r["data"] or "", r["pagina"], layout, CL.NOME_CAMPO[campo], certo,
                                *[vals[x] for x in TODOS], CL._nota(ctx, certo, campo), origem, r["id"]])
                if campo == "Nivel/Classe" and not vals["base"].strip():
                    classe_branca.append([r["numero"] or "", r["data"] or "", r["pagina"], certo, vals["base"],
                                          classe_cab, cab[-600:], r["id"]])
        con.close()
        for arq in (dados / "acervo").rglob("*"):          # não guarda os diários
            if arq.is_file():
                arq.unlink()

        resumo = [["Campo", "Leitor", "Certo", "Errado", "Em branco", "Veredito contra a base de hoje"]]
        for campo in CAMPOS:
            b = placar["base"][campo]
            for leitor in TODOS:
                c = placar[leitor][campo]
                if leitor == "base":
                    v = "é a leitura de hoje"
                elif c["errado"] <= b["errado"] and c["certo"] > b["certo"]:
                    v = "MELHOR (acerta mais sem errar mais)"
                elif c["errado"] < b["errado"] and c["certo"] >= b["certo"] - 2:
                    v = "MELHOR (erra menos)"
                else:
                    v = "NÃO é melhor"
                resumo.append([CL.NOME_CAMPO[campo], leitor, c["certo"], c["errado"], c["branco"], v])
                print(f"PLACAR | {campo} | {leitor} | certo {c['certo']} | errado {c['errado']} | "
                      f"branco {c['branco']} | {v}", flush=True)
        achados = [["Leitor", "Linha achada na página", "Não achada", "Segundos lendo"]]
        for leitor in LEITORES:
            achados.append([leitor, achou[(leitor, True)], achou[(leitor, False)], round(TEMPO[leitor])])
            print(f"ACHOU | {leitor} | {achou[(leitor, True)]} | {achou[(leitor, False)]} | {round(TEMPO[leitor])}s",
                  flush=True)
        for (leitor, erro), q in sorted(pags.falhas.items()):
            print(f"FALHA_LEITOR | {leitor} | {erro} | {q}", flush=True)
        print(f"TESTE: {sem_pdf} linha(s) sem PDF; classe em branco na base: {len(classe_branca) - 1}", flush=True)
        saida = Path(os.environ.get("GEDIV_SAIDA") or (Path(tmp) / "saida"))
        saida.mkdir(parents=True, exist_ok=True)
        (saida / ARQUIVO).write_bytes(xlsx({"Placar": resumo, "Linha achada": achados, "Linha a linha": detalhe,
                                            "Classe em branco": classe_branca}))
        if os.environ.get("GEDIV_SAIDA"):          # o envio ao Drive fica num passo seguinte, com acesso novo
            print("TESTE: detalhe gravado para o passo de envio", flush=True)
        else:
            feitos = rodar._atualizar_planilhas(saida, (ARQUIVO,))
            print(f"TESTE: detalhe no Drive: {'sim' if feitos else 'não'}", flush=True)
        print("PLACAR_JSON " + json.dumps({l: {c: dict(placar[l][c]) for c in CAMPOS} for l in TODOS}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
