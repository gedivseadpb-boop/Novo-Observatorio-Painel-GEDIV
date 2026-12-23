"""Mede a PRECISÃO do leitor contra a conferência humana (planilha preenchida pela responsável).

    python -m observatorio.operacao medir-precisao --arquivo duvidas-para-conferir.xlsx --dados C:\\GEDIV\\dados

Lê a aba "corrigida" (colunas Concorda (SIM/NAO) e Correcao_se_NAO no formato "Campo=valor; Campo=valor"). O gabarito
de cada linha é: o valor corrigido (se NAO) ou o valor da própria planilha (se SIM). Compara, campo a campo:
  ANTES = o que o leitor tinha lido quando a planilha foi gerada;  AGORA = o que a base atual contém.
Só lê o banco; não altera nada. Saída no terminal: só contagens (sem nomes). Os detalhes (com nomes, para uso PRIVADO)
vão para <dados>/exportacao/precisao-divergencias.csv.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter
from contextlib import closing
from pathlib import Path

from ..painel.exportacao import csv as _csv
from . import csv_diario as X
from .revisao_planilha import ler_xlsx

CAMPOS = ("Servidor", "Cargo", "Matricula", "Processo", "Nivel/Classe")
_COLUNA_PLANILHA = {"Servidor": "Servidor", "Cargo": "Cargo", "Matricula": "Matricula", "Processo": "Processo",
                    "Nivel/Classe": "Nivel_ou_Classe_Lido"}
_ALIAS = {"NIVEL": "Nivel/Classe", "CLASSE": "Nivel/Classe", "NIVEL/CLASSE": "Nivel/Classe", "MATRICULA": "Matricula",
          "SERVIDOR": "Servidor", "CARGO": "Cargo", "PROCESSO": "Processo",
          # nomes exatos das colunas da planilha mãe (formato da conferência pela extensão, 03/12/2026)
          "NIVEL_OU_CLASSE_LIDO": "Nivel/Classe", "GRUPO": "Grupo", "EIXO": "Eixo", "MODALIDADE": "Modalidade",
          "RESULTADO": "Resultado", "SERVICO_TEMPO": "Servico_Tempo", "RESENHA": "Resenha",
          "DATA_PUBLICACAO": "Data_Publicacao"}


def _norm(v) -> str:
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]", "", t)


def _sem_acento(v: str) -> str:
    return unicodedata.normalize("NFKD", v or "").encode("ascii", "ignore").decode().upper()


def corrigidos(texto: str) -> dict[str, str]:
    """'Cargo=X; Nivel/Classe=A → E' -> {'Cargo': 'X', 'Nivel/Classe': 'A → E'}."""
    saida = {}
    for parte in re.split(r";\s*(?=[A-Za-zÀ-ú/_ ]{2,20}=)", texto or ""):
        if "=" not in parte:
            continue
        k, v = parte.split("=", 1)
        campo = _ALIAS.get(_sem_acento(k).strip().replace(" ", ""))
        if campo:
            saida[campo] = v.strip()
    return saida


def _sem_instrucao(v: str) -> str:
    """A planilha de conferência traz textos de instrução no lugar de um valor vazio, como "(deixar em branco, o ato não
    informa cargo)". Isso é vazio, não um valor: compará-lo com a base vazia dava falsa divergência (03/12/2026)."""
    t = _sem_acento(v or "").upper().strip()
    if t.startswith("(") and ("DEIXAR EM BRANCO" in t or "NAO INFORMA" in t or "EM BRANCO" in t):
        return ""
    return (v or "").strip()


def _equivale(valor: str, gabarito: str, campo: str) -> bool:
    """Igualdade sem acento e pontuação. Em Nível/Classe, se o gabarito traz SÓ a classe de destino ("D"), a leitura
    mais completa ("A → D") também vale: não é erro ler a classe de origem além do que a conferência registrou."""
    if _norm(valor) == _norm(gabarito):
        return True
    if campo == "Nivel/Classe" and re.fullmatch(r"[A-F]|[IVX]{1,4}", gabarito.strip().upper()):
        return bool(re.search(r"→\s*" + re.escape(gabarito.strip().upper()) + r"\s*$", (valor or "").strip().upper()))
    return False


def _nivel(detalhe) -> str:
    try:
        d = json.loads(detalhe or "{}")
    except ValueError:
        return ""
    return " → ".join(str(x) for x in (d.get("classe_anterior") or d.get("nivel_anterior"),
                                       d.get("classe_posterior") or d.get("nivel_atual")) if x)


def _numero_resenha(texto: str) -> str:
    m = re.search(r"(\d{1,5})\s*/\s*(20\d{2})", texto or "")
    return f"{int(m.group(1))}/{m.group(2)}" if m else ""


# Nomes das colunas na amostra de conferência (D-39) equivalentes aos da planilha de dúvidas.
_SINONIMOS = {"Resenha": ("Resenha_Ano",), "Concorda (SIM/NAO)": ("Confere? (Sim/Não)", "Confere? (Sim/Nao)"),
              "Correcao_se_NAO": ("Observação", "OBSERVAÇÃO", "Observacao")}


_PAT_REF_RESENHA = re.compile(r"RESENHA\s*(?:N[O°.]*)?\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})")


def _diagnostico_resenha(banco: Path, ids: list[str]) -> list[dict]:
    """Para a linha errada só no nº da resenha: onde estão os cabeçalhos de resenha na página, em relação ao processo.
    Só números de resenha e de página; nenhum dado pessoal."""
    from .concordancia import _codigo, _maiusculo
    saida = []
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for i in sorted(ids):
            r = con.execute("SELECT a.numero, a.tipo, a.natureza, a.pagina, a.pagina_final, d.pagina, d.processo, "
                            "g.texto, g.metodo FROM decisao d JOIN ato a ON a.id = d.ato_id "
                            "LEFT JOIN pagina g ON g.sha256 = d.sha256 AND g.numero = d.pagina WHERE d.id = ?", (i,)).fetchone()
            if not r:
                continue
            texto = _maiusculo(r[7] or "")
            alvo = _codigo(r[6] or "")
            compacto, mapa = [], []
            for pos, c in enumerate(texto):
                if c.isalnum():
                    compacto.append(c); mapa.append(pos)
            k = "".join(compacto).find(alvo) if alvo else -1
            pos_proc = mapa[k] if k >= 0 else None
            cab = [(f"{int(m.group(1))}/{m.group(2)}", m.start()) for m in _PAT_REF_RESENHA.finditer(texto)]
            saida.append({
                "resenha_gravada": _numero_resenha(r[0]), "tipo_ato": r[1], "natureza": r[2],
                "pagina_do_ato": f"{r[3]}-{r[4]}", "pagina_da_linha": r[5], "leitura_da_pagina": r[8],
                "processo_achado_na_pagina": pos_proc is not None,
                "resenhas_citadas_antes_do_processo": [n for n, p in cab if pos_proc is not None and p < pos_proc],
                "resenhas_citadas_depois_do_processo": [n for n, p in cab if pos_proc is None or p > pos_proc]})
    return saida


def medir(arquivo, dados, so_divergentes: bool = False):
    """Com ``so_divergentes=True`` devolve só o conjunto de ids de decisões vigentes que NÃO batem com a conferência
    (usado pela trava do painel; não consulta a conferência das leituras, para não haver ciclo)."""
    banco = Path(dados) / "observatorio.sqlite3"
    linhas = ler_xlsx(Path(arquivo), aba="corrigida")
    if not linhas or "Concorda (SIM/NAO)" not in [h.strip() for h in linhas[0]]:     # amostra: mesma estrutura, aba "Amostra"
        linhas = ler_xlsx(Path(arquivo), aba="Amostra")
    if not linhas:
        return {"situacao": "PLANILHA_VAZIA"}
    cab = [h.strip() for h in linhas[0]]
    ix = {c: i for i, c in enumerate(cab) if c}
    for nome, sinonimos in _SINONIMOS.items():       # amostra D-39 ("-CERTO"): Resenha_Ano, Confere? (Sim/Não), Observação
        if nome not in ix:
            achado = next((s for s in sinonimos if s in ix), None)
            if achado is not None:
                ix[nome] = ix[achado]
    for exigida in ("ID_Decisao", "Resenha", "Concorda (SIM/NAO)"):
        if exigida not in ix:
            return {"situacao": "COLUNA_AUSENTE", "coluna": exigida}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        atual = con.execute("SELECT d.id, d.processo, d.servidor, d.matricula, d.cargo, d.detalhe, a.numero, d.pagina "
                            "FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE d.vigente = 1").fetchall()
    por_id = {r[0]: r for r in atual}
    por_chave = {}
    for r in atual:
        por_chave.setdefault((_numero_resenha(r[6]), _norm(r[1])), r)

    def pegar(linha, nome):
        i = ix.get(nome)
        return (linha[i] if i is not None and i < len(linha) else "").strip()

    atuais = X._linhas(banco)
    dup = X._duplicadas(atuais)
    nivel_de = {r["id"]: X.confianca(r, dup) for r in atuais}
    por_confianca: dict[str, list[bool]] = {"ALTA": [], "BAIXA": []}
    ok_antes, ok_agora, total = Counter(), Counter(), Counter()
    respostas = Counter()
    sem_correspondencia = regressoes = 0
    falsas = Counter()
    sem_valor = Counter()
    ids_sem_valor: set[str] = set()
    onde_sem_valor: dict[str, set[str]] = {}
    divergencias = []
    for l in linhas[1:]:
        resp = pegar(l, "Concorda (SIM/NAO)").upper()
        resp = {"NÃO": "NAO"}.get(resp, resp)
        if resp not in ("SIM", "NAO"):
            continue
        respostas[resp] += 1
        reg = por_id.get(pegar(l, "ID_Decisao")) or por_chave.get((_numero_resenha(pegar(l, "Resenha")), _norm(pegar(l, "Processo"))))
        if resp == "NAO" and "NAO E SERVIDOR" in _sem_acento(pegar(l, "Correcao_se_NAO")).replace("  ", " "):
            falsas["conferidas"] += 1                     # a linha nunca devia ter virado decisão
            if reg is not None:
                falsas["ainda_na_base"] += 1
                divergencias.append([pegar(l, "Resenha"), pegar(l, "Data_Publicacao"), reg[7], "Linha falsa (não é servidor)",
                                     reg[2] or "", "(não deveria existir)", "ainda na base", reg[0]])
            continue
        if reg is None:
            sem_correspondencia += 1
            continue
        corr = corrigidos(pegar(l, "Correcao_se_NAO")) if resp == "NAO" else {}
        if resp == "NAO" and not corr:
            # "Não" sem o valor certo no formato Campo=valor: sabemos QUE havia erro, não QUAL o valor correto.
            # Não entra no acerto por campo (não há gabarito); fica contado à parte para não esconder o erro.
            sem_valor[pegar(l, "Campo errado") or "(campo não informado)"] += 1
            ids_sem_valor.add(reg[0])
            onde_sem_valor.setdefault(reg[0], set()).add(
                f"{_numero_resenha(pegar(l, 'Resenha'))} · {pegar(l, 'Campo errado') or '(campo não informado)'}")
            por_confianca[nivel_de.get(reg[0], "BAIXA")].append(False)
            continue
        linha_ok = True
        valores_atuais = {"Servidor": reg[2], "Cargo": reg[4], "Matricula": reg[3], "Processo": reg[1], "Nivel/Classe": _nivel(reg[5])}
        for campo in CAMPOS:
            antigo = _sem_instrucao(pegar(l, _COLUNA_PLANILHA[campo]))
            gabarito = _sem_instrucao(corr.get(campo, antigo))
            if not gabarito:
                continue
            total[campo] += 1
            a_ok = _equivale(antigo, gabarito, campo)
            n_ok = _equivale(valores_atuais[campo], gabarito, campo)
            ok_antes[campo] += a_ok
            ok_agora[campo] += n_ok
            linha_ok = linha_ok and n_ok
            if a_ok and not n_ok:
                regressoes += 1
            if not n_ok:
                divergencias.append([pegar(l, "Resenha"), pegar(l, "Data_Publicacao"), reg[7], campo, valores_atuais[campo] or "",
                                     gabarito, "REGRESSÃO (antes certo)" if a_ok else "ainda errado", reg[0]])
        por_confianca[nivel_de.get(reg[0], "BAIXA")].append(linha_ok)
    ids_errados = {d[7] for d in divergencias if d[7]} | ids_sem_valor
    if so_divergentes == "detalhes":            # para o relatório PRIVADO da responsável (vai só ao Drive dela)
        return {"divergencias": divergencias, "sem_valor": {i: sorted(v) for i, v in onde_sem_valor.items()}}
    if so_divergentes:
        return ids_errados
    # Erro 0 (D-42): o que importa é se alguma linha errada passaria pela trava do painel (consenso das leituras).
    from . import concordancia
    confirmadas = concordancia.confirmadas(banco)
    if confirmadas is None:
        trava = {"situacao": "CONFERENCIA_DAS_LEITURAS_AINDA_NAO_RODOU"}
    else:
        passariam = ids_errados & confirmadas
        # Onde está o erro que passaria (só nº da resenha e nome do campo; nenhum dado pessoal).
        onde = Counter(f"{_numero_resenha(d[0])} · {d[3]}" for d in divergencias if d[7] in passariam)
        for i in passariam:
            onde.update(onde_sem_valor.get(i, ()))
        trava = {"confirmadas_na_base_que_vao_ao_painel": len(confirmadas),
                 "linhas_com_erro": len(ids_errados), "iriam_ao_painel": len(passariam),
                 "barradas_pela_trava": len(ids_errados - confirmadas),
                 "iriam_ao_painel_onde": dict(sorted(onde.items()))}
        simuladas = concordancia.confirmadas_simuladas(banco)
        passariam_sim = ids_errados & simuladas
        onde_sim = Counter(f"{_numero_resenha(d[0])} · {d[3]}" for d in divergencias if d[7] in passariam_sim)
        for i in passariam_sim:
            onde_sim.update(onde_sem_valor.get(i, ()))
        trava["simulacao_sem_ocr_psm6"] = {
            "confirmadas_na_base_hoje": len(confirmadas), "confirmadas_na_base_simulado": len(simuladas),
            "iriam_ao_painel": len(passariam_sim), "iriam_ao_painel_onde": dict(sorted(onde_sim.items()))}
        so_nome = concordancia.confirmadas_simuladas(banco, {"servidor": ("ocr_psm6",)})
        passariam_nome = ids_errados & so_nome
        onde_nome = Counter(f"{_numero_resenha(d[0])} · {d[3]}" for d in divergencias if d[7] in passariam_nome)
        for i in passariam_nome:
            onde_nome.update(onde_sem_valor.get(i, ()))
        trava["simulacao_psm6_so_nao_vota_no_nome"] = {
            "confirmadas_na_base_simulado": len(so_nome), "iriam_ao_painel": len(passariam_nome),
            "iriam_ao_painel_onde": dict(sorted(onde_nome.items()))}
        trava["diagnostico_resenha"] = _diagnostico_resenha(banco, [i for i in ids_sem_valor if i in so_nome | simuladas | confirmadas])
    por_resenha = Counter(f"{_numero_resenha(d[0])} · {d[3]}" for d in divergencias)
    padroes = Counter(f"lido: {d[4] or '(vazio)'} | certo: {d[5]}" for d in divergencias if d[3] == "Nivel/Classe")
    pct = lambda a, t: round(100 * a / t, 1) if t else None
    pasta = Path(dados) / "exportacao"
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "precisao-divergencias.csv"
    try:
        arq.write_bytes(_csv([["Resenha", "Data", "Pagina", "Campo", "Valor_atual_na_base", "Valor_correto_da_conferencia",
                               "Situacao", "ID_Decisao"]] + divergencias))
    except PermissionError:
        arq = pasta / "precisao-divergencias-novo.csv"
        arq.write_bytes(_csv([["Resenha", "Data", "Pagina", "Campo", "Valor_atual_na_base", "Valor_correto_da_conferencia",
                               "Situacao", "ID_Decisao"]] + divergencias))
    return {"situacao": "MEDIDO", "linhas_conferidas": sum(respostas.values()), "respostas": dict(respostas),
            "sem_correspondencia_na_base": sem_correspondencia, "regressoes": regressoes,
            "linhas_falsas_nao_e_servidor": {"conferidas": falsas["conferidas"], "ainda_na_base": falsas["ainda_na_base"]},
            "precisao_por_campo": {c: {"campos_conferidos": total[c], "acerto_antes_%": pct(ok_antes[c], total[c]),
                                       "acerto_agora_%": pct(ok_agora[c], total[c])} for c in CAMPOS},
            "nao_sem_valor_correto_por_campo": dict(sem_valor),
            "trava_do_painel": trava,
            "divergencias_ainda_abertas": len(divergencias), "detalhes_privados": str(arq),
            "linhas_100pct_corretas_por_confianca": {
                n: {"linhas_conferidas": len(v), "100%_corretas_%": pct(sum(v), len(v))} for n, v in por_confianca.items()},
            "divergencias_por_resenha_e_campo": dict(por_resenha.most_common(15)),
            "nivel_classe_padroes_de_erro": dict(padroes.most_common(15))}
