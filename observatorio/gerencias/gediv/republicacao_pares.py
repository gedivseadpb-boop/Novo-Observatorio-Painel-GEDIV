"""Republicação × original por PARES COMPLETOS processo+matrícula (bastão de 19/12/2026, caso 022 → 007).

Regras (D-19 e 881ddfd): só o original é decisão; a republicação é EVENTO. Este passo prova o alvo original e
impede que as linhas republicadas contem como decisões novas:

- candidato = ato ORIGINAL da GEDIV citado pelo número no carimbo/evento (sem ser o próprio número da republicação),
  publicado ANTES do evento, com o mesmo eixo, subcategoria e resultado;
- cada linha da republicação precisa achar, 1 para 1, uma linha do original com o MESMO PAR (processo, matrícula)
  normalizado. Processo de uma linha com matrícula de outra (troca entre linhas) NÃO casa. Par incompleto não casa;
- carimbo SEM número e SEM data da original (regra da responsável, 22/12/2026: "tente atribuir as datas da resenha que
  ele está republicando"): procura em TODOS os atos originais anteriores, com as mesmas exigências. Achando um só, a
  republicação herda dele o número e a data, e o fundamento diz que foram atribuídos, não impressos;
- carimbo com a DATA e sem número: só os atos originais publicados naquele dia, com as mesmas exigências;
- só com exatamente UM candidato que case todas as linhas: as decisões da republicação ficam vigente = 0 e
  representada_por = decisão do original; o evento recebe o ato sugerido e o fundamento com a contagem de pares.
  O estado do evento continua SUGERIDO: a validação do vínculo para os cartões segue sendo humana (regra do projeto);
- a republicação que corrige SÓ o nível ou a classe vale (DEC-68, 24/12/2026): a original recebe o valor corrigido e continua contando uma
  vez, no mês da primeira publicação. O valor impresso antes fica guardado em `republicacao_corrigiu` e volta se o vínculo cair;
- o mesmo vale para os dias da averbação (privada, federal, estadual, municipal) e para o nível que a original imprimiu com um sinal que
  não é nível (DEC-71, 25/12/2026: 072 e 506/2026);
- se a republicação trocou a matrícula, o nome ou o processo da linha, os outros dados dela também não valem: a original conta como saiu e a
  diferença fica em `republicacao_em_revisao` (DEC-08, 473/2026);
- se datas, parecer ou nome também forem diferentes, ou se o valor corrigido não for um nível (I a X) ou classe (A a F) válido, a
  original fica marcada (`republicacao_diverge`) e fora do painel até a responsável dizer qual vale;
- a republicação que corrige a MATRÍCULA, o NOME ou o PROCESSO não casa todos os pares (24/12/2026: 212, 232, 259, 427, 473). Ela
  se liga quando número, matéria, resultado e quantidade de linhas são os mesmos, todas as outras linhas casam e a corrigida ainda
  tem um dado em comum com a que sobrou. A original continua valendo e a republicada fica em revisão (DEC-08);
- a data do carimbo pode ser a do EXPEDIENTE da original. Data posterior à própria republicação é impossível: fica registrada, não
  filtra nada, e aí o número tem de ser o mesmo;
- a mesma resenha de novo em outro dia, SEM carimbo e com uma linha corrigida (330/2026), conta uma vez, pela mesma prova;
- sem prova, nada muda além do registro do motivo no fundamento do evento (nada é completado por chute);
- EXCEÇÃO APROVADA (DEC-50, 23/12/2026): a republicação cuja original não foi localizada só conta como decisão se a
  responsável aprovou AQUELE ato, na lista `publicacao/excecoes-republicacao.json`. Não é regra geral. Conta uma vez, na data
  da republicação; o evento continua REPUBLICACAO pendente. A cada rotina a exceção é desfeita, a original é procurada de
  novo e só então a exceção volta: achada a original, ou outra publicação que já conte o mesmo processo, ela cai sozinha.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path


EXCECOES = Path(__file__).resolve().parents[3] / "publicacao" / "excecoes-republicacao.json"
_MARCA = "EXCEÇÃO APROVADA"


def _n(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _num(v) -> str:
    m = re.match(r"\s*0*(\d+)\s*(?:/\s*(\d{4}))?", str(v or ""))
    return f"{int(m.group(1))}/{m.group(2) or ''}" if m else ""


def _pares(con, ato_id) -> list[tuple[str, str, str]]:
    return [(r[0], _n(r[1]), _n(r[2])) for r in con.execute(
        "SELECT id, processo, matricula FROM decisao WHERE ato_id = ? ORDER BY rowid", (ato_id,))]


def _casar(rep, orig) -> dict | None:
    """Casamento 1 para 1 por par completo. Devolve {id_rep: id_orig} ou None."""
    livres = list(orig)
    mapa = {}
    for rid, p, m in rep:
        if not p or not m:
            return None
        achado = next((o for o in livres if o[1] == p and o[2] == m), None)
        if achado is None:
            return None
        livres.remove(achado)
        mapa[rid] = achado[0]
    return mapa


_CORRIGIVEIS = (("processo", "processo"), ("matricula", "matrícula"), ("servidor", "nome"))


def _linhas(con, ato_id) -> list[dict]:
    return [dict(r) for r in con.execute("SELECT * FROM decisao WHERE ato_id = ? ORDER BY rowid", (ato_id,))]


def _mesma_materia(a, b) -> bool:
    return all((a[c] or "") == (b[c] or "") for c in ("tipo", "eixo", "modalidade", "subcategoria", "resultado")
               if c in a.keys() and c in b.keys())


def _casar_corrigida(rep: list[dict], orig: list[dict], minimo: int = 1) -> tuple[dict, list[str]] | None:
    """Casamento 1 para 1 em que no máximo uma linha em cada dez (ou uma só, na tabela pequena) teve a chave corrigida.
    Devolve ({id_rep: id_orig}, campos corrigidos) ou None. `minimo` = linhas que precisam ser idênticas."""
    if not rep or len(rep) != len(orig):
        return None
    chave = lambda d: (_n(d["processo"]), _n(d["matricula"]))
    if any(not chave(d)[1] for d in (*rep, *orig)):
        return None
    livres, sobra, mapa = list(enumerate(orig)), [], {}
    for i, d in enumerate(rep):
        # a linha da mesma posição primeiro: a matrícula impressa duas vezes por engano na original não troca de lugar
        achado = next((x for x in sorted(livres, key=lambda x: x[0] != i) if chave(x[1]) == chave(d)), None)
        if achado is None:
            sobra.append((i, d))
            continue
        livres.remove(achado)
        mapa[d["id"]] = achado[1]["id"]
    if not sobra or len(sobra) > max(1, len(rep) // 10) or len(mapa) < minimo:
        return None
    corrigidos = set()
    for i, d in sobra:
        (p, m), nome = chave(d), _n(d["servidor"])
        pares = [x for x in livres if (p and p == chave(x[1])[0]) or m == chave(x[1])[1] or (nome and nome == _n(x[1]["servidor"]))]
        if not pares and len(sobra) == 1 and livres[0][0] == i and not p and not chave(livres[0][1])[0]:
            # tabela sem processo e sem nome: resta a mesma posição, com o mesmo conteúdo impresso
            a, b = (json.loads(x["detalhe"] or "{}") for x in (d, livres[0][1]))
            iguais = [c for c in _CONTEUDO if a.get(c) not in (None, "") and a.get(c) == b.get(c)]
            if iguais and all(a.get(c) == b.get(c) for c in _CONTEUDO):
                pares = [livres[0]]
        if len(pares) != 1:
            return None
        livres.remove(pares[0])
        o = pares[0][1]
        mapa[d["id"]] = o["id"]
        corrigidos |= {rotulo for c, rotulo in _CORRIGIVEIS if d[c] and o[c] and _n(d[c]) != _n(o[c])}
    return mapa, sorted(corrigidos)


def _e_copia(con, ato_id) -> bool:
    """Ato que já é repetição de outro (o suplemento do mesmo dia): não concorre com a original."""
    return not con.execute("SELECT 1 FROM decisao WHERE ato_id = ? AND representada_por IS NULL", (ato_id,)).fetchone()


def impressao_dos_pares(pares) -> str:
    """Impressão digital dos pares processo+matrícula: a lista de exceções identifica o ato sem guardar dado de ninguém."""
    return hashlib.sha256("\n".join(sorted(f"{_n(p)}|{_n(m)}" for p, m in pares)).encode()).hexdigest()


def _excecoes(arquivo: Path | None) -> list[dict] | None:
    """Atos aprovados pela responsável. Lista ausente ou malfeita (None): nenhuma exceção vale, a rotina segue e avisa."""
    try:
        lista = json.loads(Path(arquivo or EXCECOES).read_text(encoding="utf-8"))["excecoes"]
        return [x for x in lista if str(x.get("decisao") or "").strip()]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _desfazer_excecoes(con) -> None:
    with con:
        for ev in con.execute("SELECT id, ato_id FROM evento WHERE tipo = 'REPUBLICACAO' AND fundamento LIKE ?", (_MARCA + "%",)).fetchall():
            con.execute("UPDATE ato SET natureza = 'REPUBLICACAO' WHERE id = ?", (ev["ato_id"],))
            con.execute("UPDATE evento SET fundamento = NULL WHERE id = ?", (ev["id"],))


def _aplicar_excecoes(con, arquivo: Path | None) -> int:
    """Roda depois da procura da original: só o ato aprovado, ainda sem original, passa a contar."""
    n = 0
    for x in _excecoes(arquivo) or []:
        for ev in con.execute(
                "SELECT e.id, e.ato_id, e.fundamento FROM evento e JOIN ato a ON a.id = e.ato_id WHERE e.tipo = 'REPUBLICACAO' "
                "AND e.estado IN ('PENDENTE_VINCULACAO', 'SUGERIDO') AND e.ato_sugerido_id IS NULL AND a.natureza = 'REPUBLICACAO' "
                "AND a.gerencia = ? AND substr(a.data_publicacao, 1, 10) = ? AND a.numero = ?",
                (x.get("gerencia"), x.get("data"), x.get("numero"))).fetchall():
            pares = [(p, m) for _, p, m in _pares(con, ev["ato_id"])]
            if len(pares) != x.get("linhas") or impressao_dos_pares(pares) != x.get("pares_sha256"):
                continue
            ja_contados = {_n(r[0]) for r in con.execute(
                "SELECT d.processo FROM decisao d JOIN ato a ON a.id = d.ato_id WHERE a.natureza = 'ORIGINAL' AND d.vigente = 1 "
                "AND a.id <> ?", (ev["ato_id"],))}
            with con:
                if ja_contados & {p for p, _ in pares}:
                    con.execute("UPDATE evento SET fundamento = ? WHERE id = ?",
                                (f"exceção {x['decisao']} NÃO aplicada: outra publicação já conta um destes processos; conferir",
                                 ev["id"]))
                    continue
                con.execute("UPDATE ato SET natureza = 'ORIGINAL' WHERE id = ?", (ev["ato_id"],))
                con.execute("UPDATE evento SET fundamento = ? WHERE id = ?",
                            (f"{_MARCA} ({x['decisao']}): republicação sem original localizada, contada uma vez na data dela por "
                             f"decisão da responsável; {ev['fundamento'] or ''}".rstrip("; "), ev["id"]))
            n += 1
    return n


_CONTEUDO = ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior", "dias", "dias_privada", "dias_federal", "dias_estadual", "dias_municipal", "periodo_inicial", "periodo_final", "parecer", "ato_abono")


_VALE_A_CORRIGIDA = {**dict.fromkeys(("nivel_anterior", "nivel_atual"), re.compile("I{1,3}|IV|VI{0,3}|IX|X")),
                     **dict.fromkeys(("classe_anterior", "classe_posterior"), re.compile("[A-F]")),      # DEC-68
                     **dict.fromkeys(("dias_privada", "dias_federal", "dias_estadual", "dias_municipal"), re.compile(r"\d{1,3}(?:\.\d{3})+|\d{1,5}"))}      # DEC-71
_SEM_SENTIDO = re.compile(r"leitura sem sentido depois do cargo", re.I)      # "0" no lugar do nível (506/2026, DOE de 11/09/2026)


def _como_impressa(det: dict) -> dict:
    """O detalhe da original como o Diário imprimiu da primeira vez, sem a correção da DEC-68."""
    det = dict(det)
    det.pop("republicacao_em_revisao", None)
    for c, v in ((det.pop("republicacao_corrigiu", None) or {}).get("antes") or {}).items():
        det[c] = v
        if v is None:
            det.pop(c)
    return det


def _sem_nivel_na_original(det: dict) -> bool:
    return any(_SEM_SENTIDO.search(p) for p in det.get("pendencias") or [])


def _diferencas(con, rid, oid) -> list[str]:
    """Campos que a republicação traz diferentes da original (ela corrige uma incorreção). Campo vazio de um lado não conta."""
    linhas = {r["id"]: r for r in con.execute("SELECT id, servidor, detalhe FROM decisao WHERE id IN (?, ?)", (rid, oid))}
    a, b = (_como_impressa(json.loads(linhas[i]["detalhe"] or "{}")) for i in (rid, oid))
    # zero impresso é valor (072/2026: municipal 0 → 314); só o campo não lido é que não conta
    difere = [c for c in _CONTEUDO if a.get(c) not in (None, "") and b.get(c) not in (None, "") and _n(str(a[c])) != _n(str(b[c]))]
    # DEC-71: a original imprimiu no lugar do nível algo que não é nível, e a republicação trouxe o nível
    if _sem_nivel_na_original(b):
        difere += [c for c in ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior")
                   if b.get(c) in (None, "") and _VALE_A_CORRIGIDA[c].fullmatch(str(a.get(c) or ""))]
    # CC-15: o Parecer do Abono se chama `parecer` quando a grade do PDF provou e `ato_abono` quando não; é o mesmo dado impresso
    pa, pb = (x.get("parecer") or x.get("ato_abono") for x in (a, b))
    if pa and pb and _n(pa) != _n(pb) and not {"parecer", "ato_abono"} & set(difere):
        difere.append("parecer")
    if linhas[rid]["servidor"] and linhas[oid]["servidor"] and _n(linhas[rid]["servidor"]) != _n(linhas[oid]["servidor"]):
        difere.append("servidor")
    return difere


def _outra_identidade(con, rid, oid) -> bool:
    a, b = (con.execute("SELECT processo, matricula, servidor FROM decisao WHERE id = ?", (i,)).fetchone() for i in (rid, oid))
    return any(x and y and _n(x) != _n(y) for x, y in zip(a, b))


def _marcar(con, oid, valor, rid=None, identidade=False) -> bool:
    """Grava na original o que a republicação mudou; sem `valor`, desfaz. Devolve se a linha corrigida passou a valer (DEC-68 e DEC-71).
    ``identidade``: a republicação trocou a matrícula, o nome ou o processo desta linha. Aí vale a original como saiu, e a outra fica em revisão (DEC-08)."""
    antes = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (oid,)).fetchone()[0] or "{}")
    det = _como_impressa(antes)
    det.pop("republicacao_diverge", None)
    corrigida = False
    if valor and identidade:
        det["republicacao_em_revisao"] = valor
    elif valor and rid:
        novo = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (rid,)).fetchone()[0] or "{}")
        corrigida = all(c in _VALE_A_CORRIGIDA and _VALE_A_CORRIGIDA[c].fullmatch(str(novo.get(c) or "")) for c in valor)
        if corrigida:
            sem_sentido = [p for p in det.get("pendencias") or [] if _SEM_SENTIDO.search(p)] if any(det.get(c) in (None, "") for c in valor) else []
            det["republicacao_corrigiu"] = {"antes": {**{c: det.get(c) for c in valor}, **({"pendencias": det["pendencias"]} if sem_sentido else {})}, "por": rid}
            det.update({c: novo[c] for c in valor})
            if sem_sentido:
                det["pendencias"] = [p for p in det["pendencias"] if p not in sem_sentido]
                if not det["pendencias"]:
                    det.pop("pendencias")
    if valor and not corrigida and not identidade:
        det["republicacao_diverge"] = valor
    if det != antes:
        con.execute("UPDATE decisao SET detalhe = ? WHERE id = ?", (json.dumps(det, ensure_ascii=False), oid))
    return corrigida


def _marcar_copias_sem_carimbo(con) -> tuple[int, int]:
    """A mesma resenha publicada de novo em outro dia, sem carimbo reconhecido, já é contada uma vez só pela base (a cópia
    aponta para a primeira). Se a cópia CORRIGIU a linha (352/2026: A→E em 02/07, A→C em 03/07), vale a regra da republicação
    (DEC-68). Devolve (retidas, corrigidas)."""
    if not {"representada_por", "ato_id"} <= {r[1] for r in con.execute("PRAGMA table_info(decisao)")}:
        return 0, 0
    n = corrigidas = 0
    with con:
        for r in con.execute(
                "SELECT c.id AS copia, o.id AS original FROM decisao c JOIN ato ac ON ac.id = c.ato_id JOIN decisao o ON o.id = c.representada_por "
                "JOIN ato ao ON ao.id = o.ato_id WHERE ac.natureza = 'ORIGINAL' AND ao.natureza = 'ORIGINAL' AND c.vigente = 0 "
                "AND ac.data_publicacao > ao.data_publicacao").fetchall():
            difere = _diferencas(con, r["copia"], r["original"])
            if difere:
                ja = json.loads(con.execute("SELECT detalhe FROM decisao WHERE id = ?", (r["original"],)).fetchone()[0] or "{}")
                valeu = _marcar(con, r["original"], sorted({*difere, *(ja.get("republicacao_diverge") or [])}), r["copia"])
                corrigidas += valeu
                n += not valeu
    return n, corrigidas


def _copias_corrigidas(con) -> int:
    """A mesma resenha em outro dia, sem carimbo, com uma linha corrigida (330/2026: 11/06 e 17/06). As idênticas a base já junta
    pelo processo; a tabela sem processo impresso ficava de fora e contava duas vezes."""
    n = 0
    colunas = {r[1] for r in con.execute("PRAGMA table_info(ato)")}
    if not {"tipo", "modalidade"} <= colunas:
        return 0
    for r in con.execute(
            "SELECT o.id AS o, c.id AS c FROM ato o JOIN ato c ON c.gerencia = o.gerencia AND c.numero = o.numero "
            "AND c.data_publicacao > o.data_publicacao WHERE o.natureza = 'ORIGINAL' AND c.natureza = 'ORIGINAL' AND o.tipo = 'RESENHA' "
            "ORDER BY o.data_publicacao, c.data_publicacao, o.id, c.id").fetchall():
        a, b = (con.execute("SELECT * FROM ato WHERE id = ?", (i,)).fetchone() for i in (r["o"], r["c"]))
        orig, rep = _linhas(con, r["o"]), _linhas(con, r["c"])
        if not _mesma_materia(a, b) or any(not d["vigente"] for d in (*orig, *rep)):
            continue
        achado = _casar_corrigida(rep, orig, minimo=3)
        if achado:
            with con:
                for rid, oid in achado[0].items():
                    con.execute("UPDATE decisao SET vigente = 0, representada_por = ? WHERE id = ?", (oid, rid))
            n += 1
    return n


def vincular(banco: Path, excecoes: Path | None = None) -> dict:
    con = sqlite3.connect(banco)
    con.row_factory = sqlite3.Row
    res = {"eventos_examinados": 0, "vinculados_por_pares": 0, "decisoes_republicadas_nao_contadas": 0,
           "datas_atribuidas": 0, "conteudo_diferente": 0, "valores_corrigidos": 0, "vinculados_por_correcao": 0, "copias_corrigidas": 0, "sem_prova": [], "excecoes_aplicadas": 0}
    try:
        _desfazer_excecoes(con)
        eventos = con.execute("SELECT * FROM evento WHERE tipo = 'REPUBLICACAO' AND ato_id IS NOT NULL "
                              "AND estado IN ('PENDENTE_VINCULACAO', 'SUGERIDO')").fetchall()
        for ev in eventos:
            res["eventos_examinados"] += 1
            rep_ato = con.execute("SELECT * FROM ato WHERE id = ?", (ev["ato_id"],)).fetchone()
            if rep_ato is None or rep_ato["natureza"] != "REPUBLICACAO":
                continue
            proprio = _num(rep_ato["numero"])
            citadas = {_num(x) for x in json.loads(ev["resenhas_citadas"] or "[]")} - {proprio, ""}
            impressa = json.loads(ev["publicacoes_citadas"] or "[]") if "publicacoes_citadas" in ev.keys() else []
            sem_referencia = not citadas and not impressa
            impossivel = bool(impressa) and all(d >= str(rep_ato["data_publicacao"])[:10] for d in impressa)
            rep = _pares(con, rep_ato["id"])
            candidatos, compativeis = [], []
            for o in con.execute(
                    "SELECT * FROM ato WHERE gerencia = ? AND natureza = 'ORIGINAL' AND data_publicacao < ? "
                    "AND COALESCE(eixo,'') = COALESCE(?,'') AND COALESCE(subcategoria,'') = COALESCE(?,'') "
                    "AND COALESCE(resultado,'') = COALESCE(?,'')",
                    (rep_ato["gerencia"], rep_ato["data_publicacao"], rep_ato["eixo"], rep_ato["subcategoria"],
                     rep_ato["resultado"])):
                if citadas and _num(o["numero"]) not in citadas:
                    continue
                datas = {str(o[c])[:10] for c in ("data_publicacao", "data_expediente") if c in o.keys() and o[c]}
                mesmo_numero = bool(proprio) and _num(o["numero"]) == proprio
                if not citadas and impressa and not (mesmo_numero if impossivel else datas & set(impressa)):
                    continue            # carimbo só com a data: vale a original publicada naquele dia (ou com aquele expediente)
                if (citadas or mesmo_numero) and _mesma_materia(o, rep_ato):
                    compativeis.append(o)
                mapa = _casar(rep, _pares(con, o["id"]))
                if mapa:
                    candidatos.append((o, mapa))
            corrigidos = []
            if not candidatos:
                for o in compativeis:
                    achado = _casar_corrigida(_linhas(con, rep_ato["id"]), _linhas(con, o["id"]))
                    if achado:
                        candidatos.append((o, achado[0]))
                        corrigidos = achado[1]
            if len(candidatos) > 1:
                candidatos = [x for x in candidatos if not _e_copia(con, x[0]["id"])] or candidatos
            if len(candidatos) != 1 or not rep:
                motivo = (("carimbo sem número e sem data; nenhuma publicação anterior da base tem os mesmos pares "
                           "processo+matrícula" if sem_referencia else
                           "nenhum original citado casa todos os pares processo+matrícula") if not candidatos
                          else f"{len(candidatos)} originais casam; vínculo ambíguo")
                res["sem_prova"].append({"evento": ev["id"], "motivo": motivo})
                with con:      # 20/12/2026: a recusa fica registrada no evento (antes só ia para o resumo)
                    # o vínculo que valia e deixou de valer é desfeito: a linha volta a contar (e a marca sai da original)
                    for r in con.execute("SELECT id, representada_por FROM decisao WHERE ato_id = ? AND representada_por IS NOT NULL", (rep_ato["id"],)).fetchall():
                        if con.execute("SELECT 1 FROM decisao WHERE id = ?", (r["representada_por"],)).fetchone():
                            _marcar(con, r["representada_por"], None)
                        con.execute("UPDATE decisao SET vigente = 1, representada_por = NULL WHERE id = ?", (r["id"],))
                    con.execute("UPDATE evento SET ato_sugerido_id = NULL, fundamento = ? WHERE id = ?",
                                (f"RECUSADO pelo pareamento: {motivo}", ev["id"]))
                continue
            orig, mapa = candidatos[0]
            mudou = corrigidas = 0
            with con:
                for rid, oid in mapa.items():
                    con.execute("UPDATE decisao SET vigente = 0, representada_por = ? WHERE id = ?", (oid, rid))
                    # DEC-08: nome corrigido junto com a chave não tira a original do painel; nível, classe e dias continuam retendo
                    difere = [c for c in _diferencas(con, rid, oid) if not (corrigidos and c == "servidor")]
                    outra = bool(corrigidos) and _outra_identidade(con, rid, oid)
                    valeu = _marcar(con, oid, difere, rid, outra)
                    corrigidas += valeu
                    mudou += bool(difere) and not valeu and not outra
                fund = (f"{len(mapa)}/{len(rep)} pares processo+matrícula idênticos ao original {orig['numero']} de "
                        f"{str(orig['data_publicacao'])[:10]} (casamento 1 para 1; trocas entre linhas não casam); "
                        "republicação não cria decisão nova")
                if corrigidos:
                    fund = (f"mesma resenha do original {orig['numero']} de {str(orig['data_publicacao'])[:10]}, com correção de {' e '.join(corrigidos)} "
                            f"em linha(s) da republicação; as demais das {len(mapa)} linhas são idênticas. A original continua "
                            "valendo e a republicada fica em revisão (DEC-08); republicação não cria decisão nova")
                if impossivel:
                    fund += f"; ATENÇÃO: o carimbo traz data impossível ({', '.join(impressa)}), guardada como impressa"
                if mudou:
                    fund += f"; ATENÇÃO: {mudou} linha(s) com conteúdo diferente da original, retidas até a responsável dizer qual vale"
                if corrigidas:
                    fund += f"; {corrigidas} linha(s) com nível, classe ou dias corrigidos: vale o valor da republicação (DEC-68 e DEC-71)"
                if sem_referencia:
                    fund += ("; número e data da original ATRIBUÍDOS por este casamento, porque o carimbo saiu sem eles")
                con.execute("UPDATE evento SET ato_sugerido_id = ?, estado = 'SUGERIDO', fundamento = ? WHERE id = ?",
                            (orig["id"], fund, ev["id"]))
            res["vinculados_por_correcao" if corrigidos else "vinculados_por_pares"] += 1
            res["conteudo_diferente"] += mudou
            res["valores_corrigidos"] += corrigidas
            res["datas_atribuidas"] += int(sem_referencia)
            res["decisoes_republicadas_nao_contadas"] += len(mapa)
        res["copias_corrigidas"] = _copias_corrigidas(con)
        retidas, corrigidas = _marcar_copias_sem_carimbo(con)
        res["conteudo_diferente"] += retidas
        res["valores_corrigidos"] += corrigidas
        res["excecoes_aplicadas"] = _aplicar_excecoes(con, excecoes)
        res["lista_de_excecoes_ilegivel"] = _excecoes(excecoes) is None
    finally:
        con.close()
    return res


def principal(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Vincula republicações ao original por pares processo+matrícula")
    ap.add_argument("--dados", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(vincular(Path(a.dados) / "observatorio.sqlite3"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
