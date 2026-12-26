"""Planilha "PAINEL - dados publicados GEDIV" (PRIVADA: vai só para o Drive dela).

Proposta aceita por ela em 03/12/2026: uma planilha só, porta de entrada do painel, com colunas em português e valores
só das listas oficiais.

- Leia-me: o que é cada aba e cada coluna.
- Publicada: exatamente as decisões que o painel mostraria (o mesmo pacote do envio). Enquanto ela não liberar, nada
  é enviado; o painel no ar continua como está.
- Entrada: todas as decisões dos 2 eixos lidas do Diário, com "Vai ao painel?" e, quando não vai, o porquê.
- Conferir por ato: as que ficaram fora, agrupadas por resenha/portaria, para resolver de uma vez por ato.
- Totais: contagens da aba Publicada (eixo, grupo, tipo, resultado, classe ou nível, mês).
- Listas oficiais: os únicos valores aceitos em cada coluna.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from ..gerencias.gediv import catalogo as C
from ..painel.exportacao import xlsx
from . import checagem_painel, duplicidade

COLUNAS = ["Data", "Resenha", "Órgão", "Página", "Nome", "Matrícula", "Grupo", "Eixo", "Tipo", "Resultado",
           "Classe ou nível anterior", "Classe ou nível novo", "Link do Diário", "Código da decisão", "Data do expediente"]
# C34: a data do expediente é sempre a ÚLTIMA coluna de cada aba, para nenhuma outra sair do lugar em que ela, e as fórmulas dela, já conhecem.
CODIGO = COLUNAS.index("Código da decisão")

EIXO = {C.PROGRESSAO: "Progressão", C.TEMPO: "Tempo de serviço"}
TIPO_PROGRESSAO = {C.VERTICAL: "Progressão vertical", C.HORIZONTAL: "Progressão horizontal"}
RESULTADO = {"DEFERIDO": "Deferido", "INDEFERIDO": "Indeferido"}
# Regra permanente dela (04/12/2026): "não informado", "outros", "não lido" não existem nesta planilha nem no painel.
# Campo que o Diário não traz (grupo e classe no tempo de serviço) ou que o robô não leu fica VAZIO; a linha sem
# classificação completa não vai à aba Publicada e a coluna "Por que não vai" da Entrada diz o que falta.
FORA_SEM_MOTIVO = "as leituras do Diário ainda não concordam (ou você marcou NÃO)"


def _det(texto) -> dict:
    try:
        d = json.loads(texto or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _grupo(grupo, expressao) -> str:
    g = C.grupo_efetivo(grupo, expressao or "") or ""
    return f"{g} · {C.GRUPO_POR_CODIGO[g].nome}" if g in C.GRUPO_POR_CODIGO else ""


def _tipo(eixo, modalidade, subcategoria) -> str:
    if eixo == C.PROGRESSAO:
        return TIPO_PROGRESSAO.get(modalidade, "")
    s = C.SUBCATEGORIA_POR_CODIGO.get(subcategoria)
    return s.nome if s else ""


def _de_para(eixo, modalidade, resultado, det: dict) -> tuple[str, str]:
    if eixo != C.PROGRESSAO or resultado != "DEFERIDO":
        return "", ""
    if modalidade == C.VERTICAL:
        return (f"Classe {det['classe_anterior']}" if det.get("classe_anterior") else "",
                f"Classe {det['classe_posterior']}" if det.get("classe_posterior") else "")
    if modalidade != C.HORIZONTAL:
        return "", ""
    return (f"Nível {det['nivel_anterior']}" if det.get("nivel_anterior") else "",
            f"Nível {det['nivel_atual']}" if det.get("nivel_atual") else "")


def _decisoes(banco: Path) -> list[dict]:
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute(
            "SELECT d.id, d.servidor, d.matricula, d.resultado, d.detalhe, d.pagina, a.numero, a.sufixo, a.pagina AS p0, "
            "a.pagina_final AS p1, a.data_publicacao, a.data_expediente, a.eixo, a.modalidade, a.grupo, a.grupo_expressao, a.subcategoria, "
            "(SELECT MIN(p.url) FROM publicacao p WHERE p.sha256 = d.sha256) AS url "
            "FROM decisao d JOIN ato a ON a.id = d.ato_id "
            "WHERE d.vigente = 1 AND a.gerencia = 'GEDIV' AND a.eixo IN (?, ?) "
            "ORDER BY a.data_publicacao, a.numero, d.pagina, d.rowid", (C.PROGRESSAO, C.TEMPO))]


def _linha(r: dict) -> list:
    r = {"data_expediente": "", **dict(r)}
    det = _det(r["detalhe"])
    de, para = _de_para(r["eixo"], r["modalidade"], r["resultado"], det)
    resenha = str(r["numero"] or "")
    if r["sufixo"]:
        resenha = f"{resenha} · {str(r['sufixo']).strip(' -/')}" if resenha else str(r["sufixo"])
    return [r["data_publicacao"] or "", resenha, str(r["sufixo"] or "").strip(" -/"), r["pagina"],
            r["servidor"] or "", r["matricula"] or "", _grupo(r["grupo"], r["grupo_expressao"]),
            EIXO.get(r["eixo"], ""), _tipo(r["eixo"], r["modalidade"], r["subcategoria"]),
            RESULTADO.get(r["resultado"], ""), de, para, str(r["url"] or "").split("#")[0], r["id"], r["data_expediente"] or ""]


LEIA_ME = [
    ["Aba", "O que tem"],
    ["Publicada", "Exatamente as decisões que o painel mostraria. O painel novo está RETIDO até você liberar. Para "
                  "corrigir um dado, mude aqui mesmo (Nome, Matrícula, Grupo, Tipo, Resultado, Classe ou nível) e "
                  "feche: na leitura seguinte (9h04 ou 14h04) o robô guarda o valor novo. Grupo e Tipo valem para a "
                  "resenha inteira."],
    ["Suas correções", "O que você mudou na aba Publicada e o robô guardou. Valor fora das listas oficiais aparece "
                       "aqui com o motivo e não vai ao painel."],
    ["Entrada", "Todas as decisões dos 2 eixos lidas do Diário. A coluna 'Vai ao painel?' diz SIM ou NÃO e, quando é "
                "NÃO, 'Por que não vai' explica."],
    ["Conferir por ato", "As decisões que ficaram fora, juntas por resenha/portaria. Resolve-se lendo o ato uma vez."],
    ["Duplicidades e republicações", "A mesma pessoa (pela MATRÍCULA) mais de uma vez. Mesma progressão publicada de "
                                     "novo em outro ato conta uma vez, a mais nova. Mesmo ato duas vezes ou indeferida "
                                     "repetida ficam no painel e estão aqui para conferir. Republicação com o mesmo "
                                     "número de resenha já conta uma vez só."],
    ["Totais", "As contagens da aba Publicada, como nos cartões do painel."],
    ["Listas oficiais", "Os únicos valores aceitos em Eixo, Tipo, Resultado, Grupo, Classe e Nível."],
    ["", ""],
    ["Coluna", "O que significa"],
    ["Data", "Data da edição do Diário Oficial."],
    ["Resenha", "Número da resenha/portaria e o setor que assinou (ex.: 591/2026 · DEREH/GS)."],
    ["Órgão", "Setor que assinou a resenha."],
    ["Página", "Página do Diário onde está a decisão."],
    ["Nome / Matrícula", "Servidor da decisão, como está no Diário."],
    ["Grupo", "Grupo ocupacional (lista dos grupos GEDIV). Tempo de serviço não traz grupo no Diário: fica vazio."],
    ["Eixo", "Progressão ou Tempo de serviço. Só estes 2 eixos entram; atos normativos, leis e portarias gerais não."],
    ["Tipo", "Progressão vertical, progressão horizontal ou o tipo de tempo de serviço."],
    ["Classe ou nível", "Vertical: classe de A a F, e vale ir de qualquer classe para outra (A→C, C→B). Horizontal: "
                        "nível de I a X, subindo 1 por vez (o GAJ tem regra própria). Indeferida não tem classe nova."],
    ["Link do Diário", "PDF oficial da edição, no site do Diário."],
    ["Código da decisão", "Identificador interno da decisão, para achar a mesma linha nas outras planilhas."],
    ["Data do expediente", "Dia em que a Administração assinou a resenha, impresso no alto dela. É outra data, anterior à do Diário. Só para consulta: "
                           "as contagens por mês seguem a Data do Diário. Fica vazia quando o Diário não traz a data ou ela saiu cortada."],
    ["Sem 'não informado'", "Regra sua (04/12/2026): no painel e nesta planilha não existe 'não informado', 'outros' "
                            "nem 'não lido'. Decisão sem grupo, tipo, resultado ou classe/nível lidos não vai ao "
                            "painel; fica na Entrada, com o motivo em 'Por que não vai'. Campo que o Diário não traz "
                            "(grupo e classe no tempo de serviço) fica vazio."],
    ["", ""],
    ["Por que mudou", "Esta planilha substitui o painel-observatorio.csv para você conferir. Lá as colunas tinham nomes "
                      "do programa: 'actType' era o tipo de publicação (sempre RESENHA, por isso não informava nada) e "
                      "'condition' marcava PLENA quando a palavra PLENA aparecia no texto da resenha. Nenhuma das duas "
                      "vai ao painel e por isso saíram daqui."],
]


def _listas() -> list[list]:
    colunas = {
        "Eixo": list(EIXO.values()),
        "Tipo": list(TIPO_PROGRESSAO.values()) + [s.nome for s in C.SUBCATEGORIAS],
        "Resultado": list(RESULTADO.values()),
        "Grupo": [f"{g.codigo} · {g.nome}" for g in C.GRUPOS],
        "Classe (vertical)": [f"Classe {c}" for c in checagem_painel.CLASSES],
        "Nível (horizontal)": [f"Nível {n}" for n in checagem_painel.NIVEIS],
    }
    altura = max(len(v) for v in colunas.values())
    return [list(colunas)] + [[v[i] if i < len(v) else "" for v in colunas.values()] for i in range(altura)]


def _totais(publicadas: list[list]) -> list[list]:
    idx = {c: i for i, c in enumerate(COLUNAS)}
    saida = [["Total de decisões na aba Publicada", len(publicadas)], ["", ""]]
    for titulo in ("Eixo", "Grupo", "Tipo", "Resultado", "Classe ou nível novo"):
        saida.append([titulo, "Decisões"])
        cont = Counter(r[idx[titulo]] for r in publicadas if r[idx[titulo]])   # vazio não vira categoria
        saida += [[k, n] for k, n in sorted(cont.items(), key=lambda x: (-x[1], str(x[0])))]
        saida.append(["", ""])
    saida.append(["Mês", "Decisões"])
    saida += [[k or "(sem data)", n] for k, n in sorted(Counter(str(r[0])[:7] for r in publicadas).items())]
    return saida


def gerar(dados: str | Path, pacote: dict, versao: str | None = None, retrato: list | None = None) -> tuple[bytes, dict]:
    """(conteúdo .xlsx, resumo só com números). ``pacote`` é o mesmo que o envio do painel mandaria."""
    banco = Path(dados) / "observatorio.sqlite3"
    ids_painel = {r.get("id") for r in (pacote.get("rows") or [])}
    barr = checagem_painel.barradas(banco)
    dup = duplicidade.analisar(banco)
    publicadas, entrada = [], []
    por_ato: dict[tuple, Counter] = defaultdict(Counter)
    ato_info: dict[tuple, list] = {}
    for r in _decisoes(banco):
        linha = _linha(r)
        vai = r["id"] in ids_painel
        porque = "" if vai else (barr.get(r["id"]) or dup["repetidas"].get(r["id"]) or FORA_SEM_MOTIVO)
        entrada.append(linha[:-1] + ["SIM" if vai else "NÃO", porque, linha[-1]])
        if vai:
            publicadas.append(linha)
        else:
            chave = (linha[0], linha[1])
            por_ato[chave][porque] += 1
            paginas = f"{r['p0']}" if not r["p1"] or r["p1"] == r["p0"] else f"{r['p0']} a {r['p1']}"
            ato_info.setdefault(chave, [linha[0], linha[1], paginas, linha[12]])
    conferir = [["Data", "Resenha", "Página(s)", "Link do Diário", "Decisões fora do painel", "Por que"]]
    for chave in sorted(por_ato, key=lambda k: (-sum(por_ato[k].values()), k)):
        motivos = "; ".join(f"{n} — {m}" for m, n in por_ato[chave].most_common())
        conferir.append(ato_info[chave] + [sum(por_ato[chave].values()), motivos])
    por_id = {e[CODIGO]: e for e in entrada}
    duplic = [["Situação", "Data", "Resenha", "Página", "Nome", "Matrícula", "Grupo", "Tipo", "Resultado",
               "Classe ou nível anterior", "Classe ou nível novo", "Vai ao painel?", "Por que não vai", "Código da decisão"]]
    for g in dup["grupos"]:
        for i in g["ids"]:
            e = por_id.get(i)
            if e:
                duplic.append([g["tipo"], e[0], e[1], e[3], e[4], e[5], e[6], e[8], e[9], e[10], e[11], e[CODIGO + 1], e[CODIGO + 2], i])
        duplic.append([""] * 14)
    from . import correcao_painel as CP
    banco_cp = Path(dados) / "observatorio.sqlite3"
    suas = [["Código da decisão", "Coluna", "Valor guardado", "Situação"]]
    for did, campos in sorted(CP.correcoes(banco_cp).items()):
        for campo, valor in campos.items():
            suas.append([did, campo, valor.split(":", 1)[-1] if campo in ("Tipo", "Classe ou nível anterior",
                                                                         "Classe ou nível novo") else valor,
                         "vale no painel"])
    for momento, did, campo, valor, motivo in CP.recusadas(banco_cp):
        suas.append([did, campo, valor, f"NÃO aplicada ({momento[:16]}): {motivo}"])
    leia = LEIA_ME + ([["", ""], [CP.MARCA_VERSAO, versao]] if versao else [])
    if retrato is not None:
        retrato.extend(publicadas)
    conteudo = xlsx({
        "Leia-me": leia,
        "Publicada": [COLUNAS] + publicadas,
        "Entrada": [COLUNAS[:-1] + ["Vai ao painel?", "Por que não vai"] + COLUNAS[-1:]] + entrada,
        "Conferir por ato": conferir,
        "Duplicidades e republicações": duplic,
        "Suas correções": suas,
        "Totais": _totais(publicadas),
        "Listas oficiais": _listas(),
    })
    resumo = {"publicadas": len(publicadas), "entrada": len(entrada), "atos_a_conferir": len(conferir) - 1,
              "barradas_pela_checagem": len(barr), "repetidas_fora": len(dup["repetidas"]),
              "grupos_duplicidade": len(dup["grupos"]), "sem_correspondencia": len(ids_painel - {e[CODIGO] for e in entrada})}
    return conteudo, resumo
