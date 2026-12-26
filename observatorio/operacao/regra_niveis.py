"""Regra dos níveis da responsável.

03/12/2026 (D-56): "Os níveis só vão de 1 para 2 na progressão horizontal", com a GAJ como única exceção.
24/12/2026 (D-58), revista por ela: "eu não sei se é só a Polícia Penal que pode pular, não" e "é para todos".

Hoje: subir um nível vale. Pular nível PARA CIMA (ex.: II → IV) vale em qualquer grupo quando outra leitura da página concorda
nos dois níveis e nenhuma discorda. Voltar ou ficar no mesmo nível é leitura a conferir: fica fora do painel até ela marcar SIM.
A vertical não entra aqui: qualquer classe para outra diferente é válida.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
# A GAJ já pulava nível sem a segunda leitura (D-56). Continua assim, para não segurar o que hoje passa.
GRUPOS_SEM_SEGUNDA_LEITURA = {"GAJ"}
MOTIVO = "progressão horizontal só sobe de nível; a leitura achou {de} → {para}"
MOTIVO_PULO = "pulo de nível ({de} → {para}): falta outra leitura da página concordar nos dois níveis"


def _numero(v) -> int | None:
    t = str(v or "").strip().upper()
    if t.isdigit():
        return int(t)
    return ROMANOS.get(t)


def salto_irregular(nivel_anterior, nivel_atual) -> bool:
    """Volta ou fica no mesmo nível."""
    a, p = _numero(nivel_anterior), _numero(nivel_atual)
    return a is not None and p is not None and p <= a


def pulo_para_cima(nivel_anterior, nivel_atual) -> bool:
    a, p = _numero(nivel_anterior), _numero(nivel_atual)
    return a is not None and p is not None and p - a > 1


# Como o OCR costuma escrever os algarismos romanos. Só entra forma que não se confunde com outro nível.
_ESCRITAS = {
    "I": ("I", "l", "1"), "II": ("II", "Il", "lI", "ll", '"', "n", "u"), "III": ("III", "HI", "IH", "Hl", "lH", "HH"),
    "IV": ("IV", "Iv", "lV", "lv", "mv"), "V": ("V", "v"), "VI": ("VI", "Vi", "Vl", "vi", "vl"),
    "VII": ("VII", "Vil", "vil", "Vll", "VIl", "vii", "Vii"),
}
_LIDO = {forma: nivel for nivel, formas in _ESCRITAS.items() for forma in formas}


def niveis_na_linha(texto: str, matricula: str) -> tuple[str, str] | None:
    """(nível anterior, nível novo) impressos no fim da linha daquela matrícula; None se a leitura não mostra os dois."""
    digitos = re.sub(r"\D", "", matricula or "")
    if len(digitos) < 5:
        return None
    alvo = re.compile(r"(?<!\d)" + r"[.\- ]?".join(digitos) + r"(?!\d)")
    achados = set()
    for linha in (texto or "").splitlines():
        m = alvo.search(linha)
        if not m:
            continue
        partes = [p for p in re.split(r"[\s|]+", linha[m.end():]) if p.strip("-—–_.,:;")]
        if len(partes) >= 2 and partes[-2] in _LIDO and partes[-1] in _LIDO:
            achados.add((_LIDO[partes[-2]], _LIDO[partes[-1]]))
    return achados.pop() if len(achados) == 1 else None


def leituras_concordam(nivel_anterior, nivel_atual, vistos) -> bool:
    """Pelo menos uma leitura independente viu os mesmos dois níveis e nenhuma viu outros."""
    if not isinstance(vistos, dict) or not vistos:
        return False
    alvo = (_numero(nivel_anterior), _numero(nivel_atual))
    viu = lambda n: isinstance(vistos.get(n), (list, tuple)) and len(vistos[n]) == 2 and (_numero(vistos[n][0]), _numero(vistos[n][1])) == alvo
    # A própria célula, medida na imagem (24/12/2026, 274/2026): o OCR da página inteira troca "III" por "I" em letra pequena. A célula
    # vale contra ele quando o texto do PDF ou o outro método de leitura da célula também viu. Texto do PDF diferente sempre segura.
    texto = [n for n in ("pypdf", "pdfium", "pdftotext") if n in vistos]
    if viu("celula") and all(viu(n) for n in texto) and (texto or viu("celula_ocr")):
        return True
    # Fonte com letras trocadas (24/12/2026): a chave aprendida nas OUTRAS linhas da tabela conta as letras gravadas no PDF, uma a uma.
    # Vale contra o OCR, que junta ou perde hastes ("HI", "I" no lugar de "III"); texto do PDF legível e diferente sempre segura.
    if viu("chave_da_fonte") and all(viu(n) for n in texto):
        return True
    return all(isinstance(v, (list, tuple)) and len(v) == 2 and (_numero(v[0]), _numero(v[1])) == alvo for v in vistos.values())


def saltos_horizontais(banco_caminho: str | Path) -> dict[str, tuple[str, str]]:
    """{id da decisão: (nível anterior, nível novo)} das horizontais deferidas que voltam ou ficam no mesmo nível.
    Sem a base, devolve vazio."""
    banco = Path(banco_caminho)
    if not banco.is_file():
        return {}
    saida: dict[str, tuple[str, str]] = {}
    with closing(sqlite3.connect(f"file:{banco.as_posix()}?mode=ro", uri=True)) as con:
        for did, detalhe in con.execute(
                "SELECT d.id, d.detalhe FROM decisao d JOIN ato a ON a.id = d.ato_id "
                "WHERE d.vigente = 1 AND a.modalidade = 'HORIZONTAL' AND d.resultado = 'DEFERIDO'"):
            try:
                det = json.loads(detalhe or "{}")
            except ValueError:
                continue
            if not isinstance(det, dict):
                continue
            de, para = det.get("nivel_anterior"), det.get("nivel_atual")
            if salto_irregular(de, para):
                saida[did] = (str(de), str(para))
    return saida
