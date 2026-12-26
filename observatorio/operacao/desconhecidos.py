"""O que são os "desconhecidos" do painel (D-21): modalidade pendente, subcategoria pendente, grupo não informado e
"sem nível A–F". Só contagens, números de resenha e textos de regra: nenhum nome, matrícula ou processo.

    python -m observatorio.operacao diagnostico-desconhecidos --dados C:\\GEDIV\\dados
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..nucleo.banco import Banco
from ..painel import indicadores


def _resenhas(linhas, limite=12):
    c = Counter((l["resenha"], (l["data"] or "")[:10]) for l in linhas)
    return [{"resenha": r, "data": d, "decisoes": n} for (r, d), n in c.most_common(limite)]


def _motivos(linhas, limite=4):
    c = Counter(p for l in linhas for p in (l.get("pendencias") or []))
    return [{"motivo": m[:140], "decisoes": n} for m, n in c.most_common(limite)]


def _outras(banco: Path) -> dict:
    """Seção "Outros": o que há em `outra_publicacao` (portarias, republicado por incorreção, atos normativos, tema fora dos
    eixos...). Só contagens e títulos GENÉRICOS de ato (tipo e número); nenhum nome, matrícula ou processo."""
    import re
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        linhas = con.execute("SELECT tipo, vinculo, data_publicacao, titulo FROM outra_publicacao WHERE gerencia = 'GEDIV'").fetchall()
        abono = con.execute("SELECT COUNT(*) FROM ato WHERE gerencia='GEDIV' AND subcategoria = 'ABONO_PERMANENCIA' AND natureza = 'ORIGINAL'").fetchone()[0]
    por_tipo = Counter(t for t, *_ in linhas)
    return {
        "total": len(linhas), "por_tipo": dict(por_tipo.most_common()),
        "ocultos_na_tela_por_enquanto": sorted(indicadores.OUTRAS_OCULTAS_POR_ENQUANTO),
        "por_vinculo": dict(Counter(v for _, v, *_ in linhas)),
        "por_mes": dict(sorted(Counter((d or "")[:7] for _, _, d, _ in linhas).items())),
        "com_abono_no_titulo": sum(1 for *_, t in linhas if re.search(r"ABONO", t or "", re.I)),
        "atos_de_abono_de_permanencia_em_tempo_de_servico": abono,
        "titulos_por_tipo": {tipo: [re.sub(r"\s+", " ", t)[:90] for tt, _, _, t in linhas if tt == tipo][:40] for tipo in por_tipo},
    }


def gerar(dados) -> dict:
    caminho = Path(dados) / "observatorio.sqlite3"
    if not caminho.is_file():
        return {"situacao": "SEM_BANCO"}
    banco = Banco(caminho)
    try:
        todas = [l for l in indicadores._linhas(banco) if l["natureza"] == "ORIGINAL"]
    finally:
        banco.fechar()
    prog = [l for l in todas if l["eixo"] == C.PROGRESSAO]
    tempo = [l for l in todas if l["eixo"] == C.TEMPO]
    sem_mod = [l for l in prog if not l["modalidade"]]
    sem_sub = [l for l in tempo if not l["subcategoria"]]
    sem_grupo = [l for l in prog if not l["grupo"]]
    vert = [l for l in prog if l["modalidade"] == C.VERTICAL]
    sem_nivel = [l for l in vert if l["nivel_info"].get("categoria") not in tuple("ABCDEF")]
    por_cat = Counter(l["nivel_info"].get("categoria") for l in sem_nivel)
    nd = [l for l in sem_nivel if l["nivel_info"].get("categoria") == "NAO_DETERMINADO"]
    inc = [l for l in sem_nivel if l["nivel_info"].get("categoria") == "INCONSISTENTE"]
    tec = [l for l in prog if l["grupo_expressao"] == "TEC. ADM"]
    ast = [l for l in prog if l["grupo"] == "AST"]
    por_sub = Counter((C.SUBCATEGORIA_POR_CODIGO[l["subcategoria"]].nome if l["subcategoria"] in C.SUBCATEGORIA_POR_CODIGO
                       else "(sem subcategoria)") for l in tempo)
    return {
        "situacao": "GERADO", "total_decisoes_originais": len(todas), "6_outros_publicacoes": _outras(caminho),
        "7_tempo_de_servico_por_subcategoria": {"total": len(tempo), "decisoes_por_subcategoria": dict(por_sub.most_common()),
                                                "abaixo_do_limiar_publico_5": sorted(n for n, q in por_sub.items() if q < 5)},
        "1_modalidade_pendente": {"decisoes": len(sem_mod), "motivos": _motivos(sem_mod), "resenhas": _resenhas(sem_mod)},
        "2_subcategoria_pendente": {"decisoes": len(sem_sub), "motivos": _motivos(sem_sub), "resenhas": _resenhas(sem_sub)},
        "3_grupo_nao_informado": {
            "decisoes": len(sem_grupo), "expressao_publicada": dict(Counter(l["grupo_expressao"] or "(nenhum grupo reconhecido)" for l in sem_grupo).most_common(6)),
            "motivos": _motivos(sem_grupo), "resenhas": _resenhas(sem_grupo)},
        "5_tec_adm_e_ast": {
            "ast_total": len(ast),
            "ast_por_expressao_publicada": dict(Counter(l["grupo_expressao"] or "AST (sigla publicada)" for l in ast).most_common(5)),
            "tec_adm_total": len(tec),
            "tec_adm_ja_unida_ao_ast": sum(1 for l in tec if l["grupo"] == "AST"),
            "tec_adm_ainda_separada": sum(1 for l in tec if l["grupo"] != "AST"),
            "tec_adm_separada_por_resultado": dict(Counter(l["resultado"] for l in tec if l["grupo"] != "AST")),
            "tec_adm_separada_por_cargo": dict(Counter((l["cargo"] or "(sem cargo lido)") for l in tec if l["grupo"] != "AST").most_common(6)),
            "tec_adm_separada_motivos": _motivos([l for l in tec if l["grupo"] != "AST"]),
            "tec_adm_separada_resenhas": _resenhas([l for l in tec if l["grupo"] != "AST"], 15)},
        "4_sem_nivel_a_f": {
            "decisoes_verticais": len(vert), "sem_nivel": len(sem_nivel), "por_situacao": dict(por_cat),
            "deferidas_sem_nivel_por_motivo": dict(Counter(l["nivel_info"].get("motivo") for l in nd)),
            "resenhas_com_mais_deferidas_sem_nivel": _resenhas(nd),
            "inconsistentes_por_motivo": dict(Counter(l["nivel_info"].get("motivo") for l in inc)),
            "inconsistentes_por_transicao": dict(Counter(l["nivel_info"].get("transicao") for l in inc).most_common(10)),
            "inconsistentes_com_classe_anterior_nao_lida": sum(1 for l in inc if (l.get("detalhe") or {}).get("classe_anterior_nao_lida")),
            "classe_anterior_nao_lida_total": sum(1 for l in vert if (l.get("detalhe") or {}).get("classe_anterior_nao_lida")),
            "resenhas_com_mais_inconsistentes": _resenhas(inc)},
    }
