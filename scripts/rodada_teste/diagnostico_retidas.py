"""Diagnóstico das linhas retidas (bastão da Dot de 21/12/2026: "uma linha só sai da fila se TODOS os bloqueios dela
estiverem resolvidos"). Para cada decisão vigente que não vai ao painel, lista TODOS os bloqueios, não só o primeiro:

- leituras (consenso): campo a campo, quais leitores não acharam o valor gravado e, para cada um, a grafia mais
  próxima que ele viu na página (para a Dot saber o que olhar na foto);
- listas oficiais: o motivo, com a coluna e o valor que reprovou;
- classificação incompleta;
- trava da resenha: o número de resenha que cada fonte atribuiu à linha (leitor principal, OCR, camada de texto).

Não muda nada na base nem libera linha. Gera dois arquivos: um PRIVADO (com o que cada leitor viu, pode ter nomes e
números publicados no Diário) e um sem nomes nem matrículas (só a natureza da diferença).

Uso: diagnostico_retidas.py <pasta dados> <pasta acervo> <saída> [--sem-ocr]"""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from observatorio.operacao import checagem_painel, concordancia as K  # noqa: E402


def distancia(a: str, b: str) -> int:
    if a == b:
        return 0
    anterior = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1, anterior[j - 1] + (ca != cb)))
        anterior = atual
    return anterior[-1]


def mais_proximo(campo: str, valor: str, texto: str) -> tuple[str, int] | None:
    """A grafia mais parecida com o valor gravado que um leitor viu na página: (grafia, nº de diferenças)."""
    if campo == "servidor":
        alvo = K._palavras(valor).split()
        palavras = K._palavras(texto).split()
        if not alvo or not palavras:
            return None
        n = len(alvo)
        melhores = []
        for tam in {max(1, n - 1), n, n + 1}:
            for i in range(0, max(1, len(palavras) - tam + 1)):
                janela = " ".join(palavras[i:i + tam])
                melhores.append((distancia(" ".join(alvo), janela), janela))
        d, g = min(melhores)
        return g, d
    alvo = K._codigo(valor)
    if not alvo:
        return None
    candidatos = set()
    for t in K._textos_de_codigo(texto):
        candidatos.update(x for x in re.split(r"[^0-9A-Z]+", t) if abs(len(x) - len(alvo)) <= 3 and len(x) >= 4)
    if not candidatos:
        return None
    d, g = min((distancia(alvo, c), c) for c in candidatos)
    return g, d


def descrever_sem_dados(campo: str, achado) -> str:
    if achado is None:
        return "nada parecido na leitura"
    grafia, d = achado
    if d == 0:
        return "achou igual"
    if campo == "servidor":
        return f"nome com {d} letra(s) diferente(s)"
    return f"{d} caractere(s) diferente(s)"


COLUNAS_BASE = ["edicao", "pagina", "resenha", "eixo", "grupo", "modalidade", "decisao_id", "n_bloqueios", "bloqueios"]
COLUNAS_PRIVADO = ["processo", "o_que_cada_leitor_viu"]
COLUNAS_PUBLICO = ["diferencas_por_leitor"]


def gravar(arquivo, linhas, extra):
    """Colunas fixas: sem nenhuma retida, grava só o cabeçalho."""
    with open(arquivo, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS_BASE + extra, delimiter=";"); w.writeheader(); w.writerows(linhas)


def principal(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("dados"); p.add_argument("acervo"); p.add_argument("saida"); p.add_argument("--sem-ocr", action="store_true")
    a = p.parse_args(argv)
    banco = Path(a.dados) / "observatorio.sqlite3"
    saida = Path(a.saida); saida.mkdir(parents=True, exist_ok=True)
    pdfs = {hashlib.sha256(x.read_bytes()).hexdigest(): x for x in Path(a.acervo).glob("*.pdf")}
    con = sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True); con.row_factory = sqlite3.Row
    confirmadas = K.confirmadas(banco) or set()
    listas = checagem_painel.barradas(banco)
    sem_class = checagem_painel.sem_classificacao(banco)
    vistas = K._vistas(con)
    linhas = [dict(r) for r in con.execute(
        "SELECT d.id, d.sha256, d.pagina, d.processo, d.matricula, d.servidor, a.numero, a.pagina AS pagina_ato, "
        "substr(a.data_publicacao,1,10) AS edicao, a.eixo, a.grupo, a.modalidade, a.subcategoria, "
        "c.situacao, c.divergencias, g.metodo, g.texto AS texto_principal FROM decisao d JOIN ato a ON a.id = d.ato_id "
        "LEFT JOIN consenso c ON c.decisao_id = d.id LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina "
        "WHERE a.natureza = 'ORIGINAL' AND d.vigente = 1 AND a.gerencia = 'GEDIV' ORDER BY 9, d.pagina, a.numero, d.rowid")]
    retidas = [r for r in linhas if r["id"] not in confirmadas]
    barradas_trava = K._barradas_pela_resenha(con, {r["id"] for r in retidas})
    paginas = {}
    for r in retidas:
        chave = (r["sha256"], int(r["pagina"]))
        if chave not in paginas and r["sha256"] in pdfs:
            textos, _ = K.ler_independente(pdfs[r["sha256"]], int(r["pagina"]), pagina_ocr=(r["metodo"] or "") != "texto",
                                           usar_ocr=not a.sem_ocr)
            paginas[chave] = textos
    privado, publico = [], []
    for r in retidas:
        bloqueios, detalhe_priv, detalhe_pub = [], [], []
        if r["situacao"] != "CONFIRMADA":
            bloqueios.append(f"leituras ({r['situacao'] or 'sem conferência'})")
            div = json.loads(r["divergencias"] or "{}")
            textos = dict(paginas.get((r["sha256"], int(r["pagina"])), {}))
            textos["leitor_principal"] = r["texto_principal"] or ""
            for campo, leitores in div.items():
                for leitor in leitores:
                    if leitor in ("ausente",) or leitor not in textos:
                        detalhe_priv.append(f"{campo}/{leitor}: {'campo ausente' if leitor == 'ausente' else 'sem texto'}")
                        detalhe_pub.append(f"{campo}/{leitor}: {'campo ausente' if leitor == 'ausente' else 'sem texto'}")
                        continue
                    achado = mais_proximo(campo, r[campo] or "", textos[leitor])
                    detalhe_priv.append(f"{campo}/{leitor}: gravado '{r[campo]}' × visto '{achado[0] if achado else ''}'")
                    detalhe_pub.append(f"{campo}/{leitor}: {descrever_sem_dados(campo, achado)}")
        if r["id"] in listas:
            bloqueios.append("listas oficiais: " + listas[r["id"]])
        if r["id"] in sem_class:
            bloqueios.append("classificação incompleta: " + sem_class[r["id"]])
        if r["id"] in barradas_trava:
            v = vistas.get(r["id"], {})
            fontes = {k: v.get(k, "") for k in ("leitor_principal", "ocr", "pypdf", "pdfium")}
            alvo = K._num_resenha(r["numero"])
            discordam = [k for k, x in fontes.items() if x and x != alvo]
            vazias = [k for k, x in fontes.items() if not x]
            bloqueios.append("trava da resenha: " + (
                ("discordam " + ", ".join(f"{k}={fontes[k]}" for k in discordam)) if discordam else "")
                + ((" sem leitura em " + ", ".join(vazias)) if vazias else ""))
        if not bloqueios:
            bloqueios.append("duplicidade ou outra etapa (ver placar)")
        base = {"edicao": r["edicao"], "pagina": r["pagina"], "resenha": r["numero"], "eixo": r["eixo"],
                "grupo": r["grupo"] or "", "modalidade": r["modalidade"] or r["subcategoria"] or "", "decisao_id": r["id"],
                "n_bloqueios": len(bloqueios), "bloqueios": " | ".join(bloqueios)}
        privado.append({**base, "processo": r["processo"] or "", "o_que_cada_leitor_viu": " ; ".join(detalhe_priv)})
        publico.append({**base, "diferencas_por_leitor": " ; ".join(detalhe_pub)})
    gravar(saida / "diagnostico-retidas-PRIVADO.csv", privado, COLUNAS_PRIVADO)
    gravar(saida / "diagnostico-retidas.csv", publico, COLUNAS_PUBLICO)
    resumo = {"retidas": len(retidas), "paginas_relidas": len(paginas),
              "com_mais_de_um_bloqueio": sum(1 for x in publico if x["n_bloqueios"] > 1)}
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
