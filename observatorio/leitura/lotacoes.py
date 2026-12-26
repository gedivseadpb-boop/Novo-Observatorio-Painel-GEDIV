"""Grafias de lotação que o Diário imprime, vistas nas páginas (24/12/2026).

É lista de APOIO, não lista fechada: lotação que não está aqui fica como foi lida, e célula vazia continua vazia. Serve só para
decidir a célula em que as leituras discordam por uma letra ("SEC.ESTEDUCACAO", "SEC.EST.LEDUCACAO", "SEC.EST.EDUCACAO")."""
from __future__ import annotations

import unicodedata

IMPRESSAS = (
    "SEC.EST. ADMINISTRACAO", "SEC.EST.ADMINISTRACAO", "SEC. DE ESTADO DA CULTURA", "SEC.EST.SAUDE", "SEC.EST.EDUCACAO",
    "SEC.EST.FAZENDA", "SEC.EST.DESENVOLVIMENTO HUMANO", "SEC.EST.INFRA.RECUR. HIDRICOS", "SEC.EST.DESENV.AGROPEC.PESCA",
    "SEC. EST. GOVERNO", "SEC.EST.SEGUR E DEFESA SOCIAL", "SEC.EST.PLAN.ORC.GESTAO", "SEC.EST.ADM. PENITENCIARIA",
    "SEC.EST.COMUNIC.INSTITUCIONAL", "SEC.EST.TUR E DESENV ECONOMICO", "PROCURADORIA GERAL DO ESTADO",
)
MINIMO_DE_LEITURAS = 5


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if not unicodedata.combining(c))


def _sem_letra_repetida_pelo_acento(texto: str) -> str:
    """"EDUCACAÃO" → "EDUCACÃO": o Tesseract às vezes devolve a mesma letra com e sem acento, uma ao lado da outra (358/2026, DOE de
    16/07/2026). Letra dobrada sem acento é grafia e fica."""
    saida = ""
    for c in unicodedata.normalize("NFC", texto):
        if saida and c != saida[-1] and _sem_acento(c) == _sem_acento(saida[-1]):
            saida = saida[:-1] + max(c, saida[-1], key=lambda x: x != _sem_acento(x))
        else:
            saida += c
    return saida


def _a_uma_letra(a: str, b: str) -> bool:
    """Iguais, ou diferentes por uma letra trocada, a mais ou a menos."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return a[i + (len(a) >= len(b)):] == b[i + (len(b) >= len(a)):]


def decidir(leituras: list[str]) -> str | None:
    """A grafia impressa que explica TODAS as leituras, cada uma com no máximo uma letra de diferença. None quando falta leitura,
    quando há mais de uma grafia possível ou quando a maioria leu a mesma coisa (aí vale o voto, e não a lista)."""
    lidas = [_sem_acento(_sem_letra_repetida_pelo_acento(l)) for l in leituras if l]
    if len(lidas) < MINIMO_DE_LEITURAS or max(lidas.count(l) for l in lidas) * 2 > len(lidas):
        return None
    possiveis = [g for g in IMPRESSAS if all(_a_uma_letra(l, g) for l in lidas)]
    outras = {l for l in lidas if l in IMPRESSAS} - set(possiveis)         # "SEC.EST. ADMINISTRACAO" também é grafia do Diário
    return possiveis[0] if len(possiveis) == 1 and not outras else None
