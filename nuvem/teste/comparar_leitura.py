"""TESTE (03/12/2026, pedido dela): a leitura pelo MODELO da resenha, também na IMAGEM do quadro, lê melhor?

Nada é publicado e a base real NÃO é regravada: ela só é baixada para ler. Para cada linha que ela conferiu (SIM, ou
NÃO com Campo=valor), compara com o valor conferido, campo a campo:

  A. base   = o que o robô tem hoje na base;
  B. modelo = a linha da tabela (texto do PDF) relida pelo modelo do tipo de resenha (lupa.reler);
  C. imagem = a mesma linha achada na IMAGEM da página (OCR Tesseract, grátis) e relida pelo mesmo modelo;
  D. junto  = vale o valor em que pelo menos 2 de A, B, C concordam; sem 2 iguais fica em branco (vai para conferir).

Para cada campo: certo, errado (valor diferente do conferido) e em branco. Uma leitura só é melhor se acerta mais SEM
errar mais (erro 0). Os PDFs são baixados pela porta de São Paulo e apagados no fim (não guarda os diários).

O registro do GitHub é público: aqui só saem contagens. O detalhe (com nomes) vai só para o arquivo
"teste-leitura-modelo-imagem.xlsx" na pasta dela no Drive.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "nuvem" / "producao"))
import estado  # noqa: E402
import rodar  # noqa: E402
from observatorio.leitura import lupa  # noqa: E402
from observatorio.operacao import gabarito_completo as GC, precisao as P  # noqa: E402
from observatorio.painel.exportacao import xlsx  # noqa: E402

ARQUIVO = "teste-leitura-modelo-imagem.xlsx"
CAMPOS = ("Servidor", "Matricula", "Processo", "Cargo", "Nivel/Classe")
LEITORES = ("base", "modelo", "imagem", "junto")
NOME_CAMPO = {"Servidor": "Nome", "Matricula": "Matrícula", "Processo": "Processo", "Cargo": "Cargo",
              "Nivel/Classe": "Classe ou nível"}

MODELO = [  # colunas da tabela, na ordem em que o Diário publica (lupa.reler)
    ["Eixo", "Tipo de publicação", "Colunas na ordem do Diário", "Classe ou nível?", "O que vai ao painel"],
    ["Progressão", "Progressão vertical", "Processo | Matrícula | Nome | Cargo | Classe anterior | Classe nova",
     "Sim: classe de A a F (deferida)", "Nome, matrícula, grupo, tipo, resultado, classe anterior e nova"],
    ["Progressão", "Progressão horizontal", "Processo | Matrícula | Nome | Cargo | Nível anterior | Nível novo",
     "Sim: nível de I a X (deferida)", "Nome, matrícula, grupo, tipo, resultado, nível anterior e novo"],
    ["Tempo de serviço", "Abono de permanência (SEAD)", "Processo | Lotação | Matrícula | Nome | Ato do abono",
     "Não (fica em branco)", "Nome, matrícula, tipo, resultado"],
    ["Tempo de serviço", "Abono de permanência (FUNDAC)",
     "Nº | Nome | Matrícula | Nº do parecer | Processo | Situação", "Não (fica em branco)",
     "Nome, matrícula, tipo, resultado"],
    ["Tempo de serviço", "Averbação de tempo (TS-01)",
     "Lotação | Processo | Nº/ano | Matrícula | Nome | Dias privada | federal | estadual | municipal",
     "Não (fica em branco)", "Nome, matrícula, tipo, resultado"],
    ["Tempo de serviço", "Anotação de tempo (TS-02, TS-05, TS-06)",
     "Lotação | Processo | Matrícula | Nome | Tipo do tempo | Início | Fim | Dias", "Não (fica em branco)",
     "Nome, matrícula, tipo, resultado"],
    ["Tempo de serviço", "Certidão e outros (TS-03, TS-04)", "Processo | Matrícula | Nome | Lotação",
     "Não (fica em branco)", "Nome, matrícula, tipo, resultado"],
]


def _valor_modelo(campos: dict, campo: str) -> str:
    if campo == "Nivel/Classe":
        de = campos.get("classe_anterior") or campos.get("nivel_anterior")
        para = campos.get("classe_posterior") or campos.get("nivel_atual")
        return " → ".join(x for x in (de, para) if x)
    chave = {"Servidor": "servidor", "Matricula": "matricula", "Processo": "processo", "Cargo": "cargo"}[campo]
    return str(campos.get(chave) or "")


def _nota(valor: str, certo: str, campo: str) -> str:
    if not (valor or "").strip():
        return "branco"
    return "certo" if P._equivale(valor, certo, campo) else "errado"


def _junto(valores: list[str], campo: str) -> str:
    cheios = [v for v in valores if (v or "").strip()]
    for v in cheios:
        if sum(P._equivale(w, v, campo) for w in cheios) >= 2:
            return v
    return ""


def _gabarito(dados: Path) -> list[tuple[dict, dict]]:
    saida = []
    for l in GC._gabarito_gravado(dados):
        resp = l.get("Resposta")
        if resp not in ("SIM", "NAO"):
            continue
        if resp == "NAO" and "NAO E SERVIDOR" in P._sem_acento(l.get("Correcao", "")).replace("  ", " "):
            continue
        corr = P.corrigidos(l.get("Correcao", "")) if resp == "NAO" else {}
        if resp == "NAO" and not corr:
            continue
        certos = {}
        for campo, col in GC._COLUNA_DO_GABARITO.items():
            v = P._sem_instrucao(corr.get(campo, l.get(col, "")))
            if v:
                certos[campo] = v
        if certos:
            saida.append((l, certos))
    return saida


def _baixar_edicoes(dados: Path, shas: set[str]) -> set[str]:
    from observatorio.coleta import coletor
    from observatorio.coleta.fontes import FONTES
    from observatorio.nucleo import banco as B
    from observatorio.nucleo.acervo import Acervo
    banco, acervo = B.Banco(dados / "observatorio.sqlite3"), Acervo(dados / "acervo")
    ok = set()
    try:
        linhas = [banco.con.execute("SELECT * FROM publicacao WHERE sha256 = ? ORDER BY id LIMIT 1", (s,)).fetchone()
                  for s in sorted(shas)]
        linhas = [l for l in linhas if l is not None]
        if not linhas:
            return ok
        fonte = FONTES["auniao"]()
        guarda = coletor.Guarda(banco, fonte.sigla)
        p = coletor.politica_da(fonte, None)
        d0 = linhas[0]["data_publicacao"] or "2026-01-01"
        guarda.robots(fonte.url_mes(int(d0[:4]), int(d0[5:7])), p)
        p = guarda.politica_protegida(p)
        for linha in linhas:
            if guarda.suspensa:
                break
            try:
                coletor.baixar_publicacao(fonte, banco, acervo, p, linha, None, guarda)
            except Exception:
                continue
            if acervo.caminho(linha["sha256"]).is_file():
                ok.add(linha["sha256"])
    finally:
        banco.fechar()
    return ok


def _linhas_ocr(imagem) -> list[str]:
    import pytesseract
    d = pytesseract.image_to_data(imagem, lang="por", config="--psm 4", output_type=pytesseract.Output.DICT)
    grupos: dict[tuple, list[tuple[int, str]]] = defaultdict(list)
    for i, txt in enumerate(d["text"]):
        if str(txt).strip():
            grupos[(d["block_num"][i], d["par_num"][i], d["line_num"][i])].append((d["left"][i], str(txt)))
    return [" ".join(t for _, t in sorted(p)) for _, p in sorted(grupos.items())]


def _achar_linha(linhas: list[str], processo: str, matricula: str) -> str:
    alvos = [re.sub(r"[^0-9]", "", x) for x in (processo, matricula) if x]
    alvos = [a[-5:] for a in alvos if len(a) >= 5]
    for i, l in enumerate(linhas):
        compacto = re.sub(r"[^0-9]", "", l)
        if any(a and a in compacto for a in alvos):
            seguinte = linhas[i + 1] if i + 1 < len(linhas) else ""
            return l + ("⏎" + seguinte if seguinte else "")
    return ""


def principal() -> int:
    from observatorio.operacao.concordancia import _imagem
    os.environ["GEDIV_SEM_ACERVO"] = "1"
    os.environ.pop("GEDIV_ESTADO_NOME", None)
    with tempfile.TemporaryDirectory() as tmp:
        dados = Path(tmp) / "dados"
        estado.baixar(dados)                       # só leitura: esta base NUNCA é regravada por este teste
        gab = _gabarito(dados)
        banco = dados / "observatorio.sqlite3"
        with closing(sqlite3.connect(banco)) as con:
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
        baixadas = _baixar_edicoes(dados, shas)
        print(f"TESTE: {len(baixadas)} de {len(shas)} edições baixadas pela porta", flush=True)
        from observatorio.nucleo.acervo import Acervo
        acervo = Acervo(dados / "acervo")
        ocr_cache: dict[tuple, list[str]] = {}
        placar = {l: {c: Counter() for c in CAMPOS} for l in LEITORES}
        detalhe = [["Resenha", "Data", "Página", "Tipo", "Grupo", "Campo", "Conferido por você", "Base (hoje)",
                    "Modelo no texto", "Modelo na imagem", "Junto (2 de 3)", "Nota da base", "Nota do junto",
                    "Código da decisão"]]
        sem_pdf = nao_achou = 0
        for l, certos in gab:
            r = regs.get(l.get("ID_Decisao", ""))
            if r is None:
                continue
            layout = lupa.layout_de(r["eixo"], r["modalidade"], r["subcategoria"], r["trecho"] or "")
            modelo = lupa.reler(layout, r["trecho"] or "", r["data"]).campos
            imagem_campos = {}
            if r["sha256"] in baixadas:
                chave = (r["sha256"], r["pagina"])
                if chave not in ocr_cache:
                    try:
                        ocr_cache[chave] = _linhas_ocr(_imagem(acervo.caminho(r["sha256"]), int(r["pagina"])))
                    except Exception as erro:
                        print(f"TESTE: OCR falhou ({type(erro).__name__})", flush=True)
                        ocr_cache[chave] = []
                linha = _achar_linha(ocr_cache[chave], r["processo"] or modelo.get("processo") or "",
                                     r["matricula"] or modelo.get("matricula") or "")
                if linha:
                    imagem_campos = lupa.reler(layout, linha, r["data"]).campos
                else:
                    nao_achou += 1
            else:
                sem_pdf += 1
            base_vals = {"Servidor": r["servidor"], "Matricula": r["matricula"], "Processo": r["processo"],
                         "Cargo": r["cargo"], "Nivel/Classe": P._nivel(r["detalhe"])}
            for campo, certo in certos.items():
                if campo == "Nivel/Classe" and r["eixo"] != "PROGRESSAO":
                    continue                       # tempo de serviço não tem classe nem nível (regra dela)
                vals = {"base": str(base_vals[campo] or ""), "modelo": _valor_modelo(modelo, campo),
                        "imagem": _valor_modelo(imagem_campos, campo)}
                vals["junto"] = _junto([vals["base"], vals["modelo"], vals["imagem"]], campo)
                for leitor in LEITORES:
                    placar[leitor][campo][_nota(vals[leitor], certo, campo)] += 1
                detalhe.append([r["numero"] or "", r["data"] or "", r["pagina"], layout,
                                r["grupo"] or r["grupo_expressao"] or "", NOME_CAMPO[campo], certo, vals["base"],
                                vals["modelo"], vals["imagem"], vals["junto"], _nota(vals["base"], certo, campo),
                                _nota(vals["junto"], certo, campo), r["id"]])
        for arq in (dados / "acervo").rglob("*"):          # não guarda os diários
            if arq.is_file():
                arq.unlink()
        resumo = [["Campo", "Leitura", "Certo", "Errado", "Em branco"]]
        for campo in CAMPOS:
            for leitor in LEITORES:
                c = placar[leitor][campo]
                resumo.append([NOME_CAMPO[campo], leitor, c["certo"], c["errado"], c["branco"]])
                print(f"PLACAR | {campo} | {leitor} | certo {c['certo']} | errado {c['errado']} | "
                      f"branco {c['branco']}", flush=True)
        print(f"TESTE: {sem_pdf} linha(s) sem PDF; {nao_achou} linha(s) não achadas na imagem", flush=True)
        saida = Path(tmp) / "saida"
        saida.mkdir()
        (saida / ARQUIVO).write_bytes(xlsx({"Placar": resumo, "Linha a linha": detalhe, "Modelo por eixo": MODELO}))
        feitos = rodar._atualizar_planilhas(saida, (ARQUIVO,))
        print(f"TESTE: detalhe no Drive: {'sim' if feitos else 'não'}", flush=True)
        print("PLACAR_JSON " + json.dumps({l: {c: dict(placar[l][c]) for c in CAMPOS} for l in LEITORES}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
