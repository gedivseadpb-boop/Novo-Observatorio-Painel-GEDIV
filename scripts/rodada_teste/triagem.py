"""Triagem por linha (bastão da Dot de 21/12/2026): os apontamentos da fila agrupados por chave (edição, página,
resenha, linha no ato, decisão), sem contar a mesma linha duas vezes, com três colunas SEPARADAS:

- PROVA DOCUMENTAL: o que a foto do Diário precisa confirmar (número da resenha, campos, existência da linha);
- RETENÇÃO TÉCNICA: todos os bloqueios do robô que seguram a linha (ou "nenhuma" se ela já está no painel de teste);
- LIBERAÇÃO: a regra vigente que decide a saída da linha. CERTO numa resposta NÃO libera nada sozinho.

Só lê os arquivos da rodada; não muda a base nem libera linha. Sem nomes nem matrículas.
Uso: triagem.py <pasta da rodada> <saída.csv>"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def _ler(caminho: Path) -> list[dict]:
    if not caminho.exists():
        return []
    return list(csv.DictReader(open(caminho, encoding="utf-8"), delimiter=";"))


def regra_de_liberacao(bloqueios: str, no_painel: bool) -> str:
    if no_painel:
        return "já liberada pela regra vigente; a foto só confirma os campos apontados (ERRADO vira correção no código)"
    regras = []
    if "listas oficiais" in bloqueios and "sobe 1 nível" in bloqueios:
        regras.append("salto de nível publicado: só sai com SIM da Ylena (regra do painel: 1 nível por vez fora do GAJ)")
    elif "listas oficiais" in bloqueios:
        regras.append("valor fora das listas oficiais: só sai com SIM da Ylena ou com o valor corrigido")
    if "classificação incompleta" in bloqueios:
        regras.append("classificação incompleta: só sai com o valor lido ou corrigido (nada de 'não informado')")
    if "trava da resenha" in bloqueios:
        regras.append("trava da resenha: só sai depois da foto confirmar o nº da resenha (regra mantida, sem afrouxar)")
    if "leituras" in bloqueios:
        regras.append("leituras: sai quando todas concordarem; a foto da Dot diz qual valor está impresso")
    return "; ".join(regras) or "ver etapa no placar"


def prova_documental(campos: set[str], bloqueios: str) -> str:
    itens = []
    if "trava da resenha" in bloqueios:
        itens.append("nº da resenha no cabeçalho do ato desta linha")
    if "sobe 1 nível" in bloqueios or "nivel" in " ".join(campos) or "classe" in " ".join(campos):
        itens.append("nível/classe impressos")
    nomes = {"processo": "processo", "matricula": "matrícula", "servidor": "nome do servidor", "regras": "regra apontada",
             "decisão": "existência da linha e gerência", "linha inteira": "linha inteira"}
    itens += sorted({nomes.get(c, c) for c in campos if c and c not in ("nivel_anterior", "nivel_atual", "classe_anterior",
                                                                          "classe_posterior")})
    return "; ".join(dict.fromkeys(itens)) or "—"


def principal(argv=None) -> int:
    pasta, destino = Path((argv or sys.argv[1:])[0]), Path((argv or sys.argv[1:])[1])
    lacunas = _ler(pasta / "conferencia" / "lacunas.csv")
    diag = {r["decisao_id"]: r for r in _ler(pasta / "conferencia" / "diagnostico-retidas.csv")}
    painel = {r["id"] for r in _ler(pasta / "painel" / "painel.csv")}
    dec = {r["id"]: r for r in _ler(pasta / "excel-csv" / "decisoes.csv")}
    ordem, cont = {}, defaultdict(int)
    for r in _ler(pasta / "excel-csv" / "decisoes.csv"):
        cont[r["ato_id"]] += 1
        ordem[r["id"]] = cont[r["ato_id"]]
    grupos = defaultdict(list)
    for x in lacunas:
        chave = x["decisao_id"] if x["decisao_id"] not in ("", "—") else f"{x['edicao']}|{x['campo']}"
        grupos[chave].append(x)
    saida = []
    for chave, itens in grupos.items():
        d = dec.get(chave, {})
        x0 = itens[0]
        no_painel = chave in painel
        bloqueios = diag.get(chave, {}).get("bloqueios", "") if not no_painel else ""
        campos = {c for x in itens for c in (x["campo"] or "").split(",")}
        if d and d.get("conta_como_decisao") != "SIM":
            estado = "NÃO CONTA (linha de republicação)"
            prova = "existência da linha e vínculo com o ato original"
            tecnica = "—"
            liberacao = "não entra como decisão nova; o vínculo da republicação é decisão da Ylena"
        elif d:
            estado = "NO PAINEL DE TESTE" if no_painel else ("RETIDA" if chave in diag else "FORA DO PAINEL (ver motivo)")
            prova = prova_documental(campos, bloqueios)
            tecnica = bloqueios or ("nenhuma" if no_painel else "ver motivo")
            liberacao = regra_de_liberacao(bloqueios, no_painel)
        else:
            estado = "SEM LINHA NA BASE"
            prova = "; ".join(sorted({x["motivo"].split(":")[0] for x in itens}))
            tecnica = "—"
            liberacao = "decisão humana" if any("Ylena" in x["quem_confere"] for x in itens) else "conferência pela foto ou pelo índice"
        saida.append({
            "edicao": x0["edicao"], "pagina": x0["pagina"], "coluna": x0["coluna"], "resenha": x0["resenha"],
            "linha_no_ato": ordem.get(chave, ""), "codigo": chave, "eixo": d.get("eixo", ""), "grupo": d.get("grupo", ""),
            "modalidade": d.get("modalidade", "") or d.get("subcategoria", ""), "estado": estado,
            "apontamentos": len(itens), "campos_apontados": ", ".join(sorted(c for c in campos if c)),
            "PROVA_DOCUMENTAL": prova, "RETENCAO_TECNICA": tecnica, "LIBERACAO": liberacao,
            "motivos": " | ".join(dict.fromkeys(x["motivo"][:160] for x in itens))})
    saida.sort(key=lambda r: (r["estado"] != "RETIDA", r["grupo"] not in ("MAG", "GAJ"), r["edicao"], str(r["pagina"]).zfill(3),
                              r["resenha"], str(r["linha_no_ato"]).zfill(3)))
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(saida[0]), delimiter=";"); w.writeheader(); w.writerows(saida)
    resumo = {"apontamentos": len(lacunas), "chaves": len(saida),
              "por_estado": {e: sum(1 for r in saida if r["estado"] == e) for e in sorted({r["estado"] for r in saida})},
              "chaves_com_mais_de_um_apontamento": sum(1 for r in saida if r["apontamentos"] > 1)}
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
