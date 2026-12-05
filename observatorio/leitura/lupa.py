"""Lupa: conferência estrutural automática de cada decisão lida do DOE-PB (sem revisão humana).

Pedido da responsável (03/12/2026): o robô não depende de ninguém conferir à mão. Ele aprende a "anatomia" da
resenha e só aceita uma leitura quando tudo fecha:

1. Hierarquia do documento: Secretaria de Estado da Administração > DEREH (Diretoria Executiva de Recursos Humanos)
   > GEDIV (Gerência Executiva de Concessão de Direitos e Vantagens, com as variações que aparecem no Diário) >
   resenha nº/ano > expediente > tabela > carimbo (PUBLIQUE-SE / REPUBLICADO). Abono pode vir só com o
   cabeçalho da DEREH: o dado é da GEDIV do mesmo jeito. Vacância é dado da DEREH e NÃO entra (palavras dela, 03/12).
2. Colunas: cada modelo de tabela (layout) tem as suas colunas. A lupa lê a linha da tabela (``trecho``) de novo,
   coluna por coluna, e separa o que a leitura colou (cargo grudado no nome, "Tempo Público Estadual" no nome,
   datas no campo cargo, campos trocados no abono da FUNDAC).
3. Formatos: processo (ex.: SAD-PSE-2026/10693), matrícula (6 a 8 dígitos, mascarada ou não), nome só com letras.
4. Matemática: datas válidas e em ordem; no TS-02 o total de dias tem de bater com o período; classes e níveis da
   progressão na ordem certa; dias com zero lido como letra "o" são consertados.
5. Mesma linha: processo, matrícula e nome têm de estar na MESMA linha da tabela (e não em qualquer ponto da página).

Nada aqui decide regra normativa da GEDIV (AGENTS.md, regra 5): a lupa só confere se a leitura é coerente com o que
o próprio Diário publicou. Uma decisão que não passa fica retida, com o motivo em português.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

# --------------------------------------------------------------------------------------------------- normalização
def norm(texto) -> str:
    """Maiúsculas sem acento e com espaços simples (o OCR erra acentos; a comparação não pode depender deles)."""
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t.upper()).strip()


# --------------------------------------------------------------------------------------------------- hierarquia
SECRETARIA = re.compile(r"SECRETARI[OA]S? DE ESTADO DA ADMINISTRA[CG]AO|\bSEAD\b")
DEREH = re.compile(r"\bDEREH?\b|DIRETORIA EXECUTIVA DE RECURSOS HUMANOS|DIRETOR EXECUTIVO DE RECURSOS HUMANOS")
# Variações reais da GEDIV encontradas nos 579 atos do banco (03/12/2026): "CONC.", "CONCESSAO", sem o "E",
# palavras embaralhadas pela leitura ("GERENCIA EXECUTIVA CONC. DIREITOS VANTAGENS DE DE E") e a sigla.
GEDIV = re.compile(
    r"\bGEDIV\b"
    r"|GER(?:[EÊ]?NCIA|EN\.?|\.)?\s+EXEC(?:UTIVA|\.)?\s+(?:D[EA]\s+)?(?:CONC(?:ESS[AÃ]O|ESS\.?|\.)?)\s*(?:D[EA]\s+)?DIREITOS\s+(?:E\s+)?VANTAGENS"
    r"|GER(?:ENCIA|EN\.?|\.)?\s+EXEC(?:UTIVA|\.)?\s+CONC\.?\s+DIREITOS\s+VANTAGENS"
    r"|(?:CONC(?:ESSAO|\.)|CONCESS)\.?\s+DE\s+DIREITOS\s+(?:E\s+)?VANTAGENS")
RESENHA = re.compile(r"RESENHA\s*N?[O°º.]*\s*:?\s*(\d{1,4})\s*/\s*(\d{4})")
CARIMBO = re.compile(r"PUBLIQUE-?\s?SE|REPUBLICAD[OA]|REPUBLIQUE-?SE|CUMPRA-?SE")


def variantes_gediv(texto: str) -> list[str]:
    return [m.group(0) for m in GEDIV.finditer(norm(texto))]


def conferir_hierarquia(texto_ato: str, eixo: str | None, subcategoria: str | None) -> list[str]:
    """Motivos (em português) que faltam na hierarquia do ato. Lista vazia = hierarquia completa."""
    t = norm(texto_ato)
    motivos = []
    if not RESENHA.search(t):
        motivos.append("cabeçalho sem 'Resenha nº/ano'")
    tem_dereh, tem_gediv, tem_sec = bool(DEREH.search(t)), bool(GEDIV.search(t)), bool(SECRETARIA.search(t))
    if not (tem_dereh or tem_gediv):
        motivos.append("sem DEREH nem GEDIV no cabeçalho")
    # Abono pode vir só sob a DEREH: o dado é da GEDIV (03/12). Vacância é da DEREH e fica fora. Progressão e o resto exigem a GEDIV
    # ou, na falta dela (leitura cortada), a Secretaria + a DEREH.
    if not tem_gediv and subcategoria != "ABONO_PERMANENCIA" and not (tem_sec and tem_dereh):
        motivos.append("GEDIV não encontrada e cabeçalho incompleto")
    return motivos


def ato_completo(texto_ato: str) -> bool:
    """O ato tem fecho (carimbo)? Sem fecho, a resenha pode ter continuado na página/coluna seguinte."""
    return bool(CARIMBO.search(norm(texto_ato)))


# --------------------------------------------------------------------------------------------------- formatos
PROCESSO = re.compile(r"^(?:[A-Z]{2,6}-(?:PSE|PRC|OFI)-(20\d\d)[/-]\d{5})$")
PROCESSO_NO_TEXTO = re.compile(r"[A-Z]{2,6}-(?:PSE|PRC|OFI)-20\d\d\s*[/-]\s*\d{4,6}")
MATRICULA = re.compile(r"^(?:\d{3}[.\s]?[\d*]{3}-?[\d*]|\d{2,4}\*{2,6}|\d{3}\.\*{3}-\*|[\d*]{6,8}|[\d*.]{7,10}-[\d*])$")
NOME = re.compile(r"^[A-Z][A-Z' ]+[A-Z]$")
ROMANOS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def processo_valido(valor, ano_publicacao: int | None = None) -> bool:
    m = PROCESSO.match(norm(valor).replace(" ", ""))
    if not m:
        return False
    return ano_publicacao is None or int(m.group(1)) <= ano_publicacao


def matricula_valida(valor) -> bool:
    """6 a 8 posições (dígitos, ou dígitos + asteriscos da máscara), começando por pelo menos 2 dígitos.
    Aceita os formatos publicados: 1234567, 123.456-7, 123456-7, 646**-*, 161****."""
    v = norm(valor).replace(" ", "")
    if not v or not re.fullmatch(r"[\d*.\-]+", v) or v.count("-") > 1:
        return False
    so = re.sub(r"[.\-]", "", v)
    return 6 <= len(so) <= 8 and bool(re.match(r"\d{2}", so)) and not re.search(r"\d\*+\d", so)


# --------------------------------------------------------------------------------------------------- cargos
# Vocabulário controlado dos cargos (o que o próprio Diário publica nas tabelas de progressão; contagem no banco de
# 03/12/2026). Usado para separar o cargo colado ao nome e para consertar a primeira letra comida pelo recorte
# ("ROFESSOR" -> "PROFESSOR", "ECNICO DMINISTRATIVO" -> "TECNICO ADMINISTRATIVO").
CARGOS = [
    "TECNICO ADMINISTRATIVO", "POLICIAL PENAL", "PROFESSOR DE EDUCACAO BASICA", "PROFESSOR DE EDUCACAO BAS",
    "INVESTIGADOR DE POLICIA CIVIL", "TECNICO DE ENFERMAGEM", "ENFERMEIRO", "AUDITOR FISCAL TRIBUTARIO ESTADUAL",
    "AUDITOR FISCAL TRIBUTARIO EST", "PERITO OFICIAL CRIMINAL", "AGENTE OPERACIONAL DE POLICIA CIVIL",
    "MEDICO VETERINARIO", "MEDICO", "TECNICO EM DEFESA AGROPECUARIA", "DELEGADO DE POLICIA CIVIL", "FISIOTERAPEUTA",
    "ESCRIVAO DE POLICIA CIVIL", "ASSISTENTE SOCIAL", "TECNICO DE NIVEL MEDIO", "TECNICO DE NIVEL SUPERIOR",
    "PERITO OFICIAL MEDICO LEGAL", "FARMACEUTICO", "PSICOLOGO", "AGENTE ADMINISTRATIVO", "PERITO OFICIAL ODONTO LEGAL",
    "FISCAL ESTADUAL AGROPECUARIO", "TECNICO DE LABORATORIO", "PERITO OFICIAL QUIMICO LEGAL", "NUTRICIONISTA",
    "AUDITOR DE CONTAS PUBLICAS", "PAPILOSCOPISTA POLICIAL", "NECROTOMISTA POLICIAL", "DELEGADO DE POLICIA",
    "PERITO OFICIAL", "AGENTE OPERACIONAL DE POLICIA", "ASSISTENTE ADMINISTRATIVO", "BIOQUIMICO", "FONOAUDIOLOGO",
    "ENGENHEIRO", "ATENDENTE", "ARQUIVISTA", "MUSICO", "TECNICO EM COMUNICACAO SOCIAL",
    "AUDITOR FISCAL MERCADORIAS EM TRANSITO", "AGENTE DE ATIVIDADES ADMINISTRATIVAS", "INVESTIGADOR",
    "ECONOMISTA", "PROFESSOR DE ORQUESTRA", "PROF ORQUESTRA", "PROFESSOR", "TECNICO",
]
_PALAVRAS_CARGO = sorted({p for c in CARGOS for p in c.split() if len(p) > 2})
# Palavras que nunca fazem parte de um nome de pessoa nas tabelas (vêm de outras colunas coladas).
PALAVRAS_DE_OUTRAS_COLUNAS = {
    "TEMPO", "PUBLICO", "ESTADUAL", "FEDERAL", "MUNICIPAL", "PRIVADA", "CONVERSAO", "LICENCA", "SEC", "EST",
    "SECRETARIA", "DEFERIDO", "INDEFERIDO", "PARECER", "PROCESSO", "MATRICULA", "LOTACAO", "EDUCACAO", "SAUDE",
}


def _palavra_de_cargo(p: str) -> str | None:
    """A palavra (talvez sem a primeira ou a última letra) é de um cargo? Devolve a palavra consertada."""
    if p in _PALAVRAS_CARGO:
        return p
    if len(p) < 3:
        return None
    for c in _PALAVRAS_CARGO:
        # primeira letra comida pelo recorte da coluna, última cortada, ou as duas
        if c[1:] == p or c[:-1] == p or c[1:-1] == p or (len(p) >= 4 and c.startswith(p) and len(c) - len(p) <= 3):
            return c
    proximas = difflib.get_close_matches(p, _PALAVRAS_CARGO, n=1, cutoff=0.86)
    return proximas[0] if proximas else None


def juntar_letras_espacadas(palavras: list[str]) -> tuple[list[str], bool]:
    """OCR que espaça as letras do cargo: "T E C N IC O" -> "TECNICO", "A D M IN IS TRATIVO" -> "ADMINISTRATIVO".
    Só junta pedaços curtos (até 2 letras, o último pode ser maior) quando o resultado é EXATAMENTE uma palavra de
    cargo conhecida; o resto fica como estava (letras de classe, por exemplo)."""
    out, i, mexeu = [], 0, False
    while i < len(palavras):
        achou = None
        if len(palavras[i]) <= 2:
            for j in range(len(palavras), i + 1, -1):
                pedacos = palavras[i:j]
                if all(len(x) <= 2 for x in pedacos[:-1]) and "".join(pedacos) in _PALAVRAS_CARGO:
                    achou = j
                    break
        if achou:
            out.append("".join(palavras[i:achou]))
            i, mexeu = achou, True
        else:
            out.append(palavras[i])
            i += 1
    return out, mexeu


CONECTIVOS = ("DE", "DA", "DO", "DOS", "DAS", "E")
_ABREV_BASICA = ("AS", "ASS", "BAS", "B", "BA")   # "BÁSICA" cortada pela coluna estreita


def _base(c: str) -> str:
    # "BAS", "B." e "BASICA" são a mesma coisa: o Diário abrevia por falta de espaço na coluna.
    return re.sub(r"\bBAS\b", "BASICA", c)


def consertar_cargo(cargo) -> str | None:
    """Cargo lido -> cargo do vocabulário (ou None se não reconhecer com segurança).

    Cada palavra é consertada (letra comida no começo ou no fim pelo recorte da coluna). Ganha o cargo do vocabulário
    com mais palavras encontradas; só vale se TODAS as palavras significativas do cargo estiverem lá (no máximo uma
    faltando, e nunca a primeira) e não houver empate. Sufixos de classe/nível (III, II) e restos de 1-2 letras saem."""
    palavras = [w for w in re.split(r"[\s|.]+", norm(cargo)) if w and w not in ROMANOS and not re.fullmatch(r"[LI]{2,3}|\d", w)]
    consertadas = []
    for w in palavras:
        if w in _ABREV_BASICA or re.fullmatch(r"BAS[IL]{1,3}", w):
            consertadas.append("BASICA")
            continue
        p = _palavra_de_cargo(w)
        if p:
            consertadas.append(p)
    if not consertadas:
        return None
    lidas = set(_base(" ".join(consertadas)).split())
    candidatos = []
    for c in dict.fromkeys(_base(x) for x in CARGOS):
        sig = [w for w in c.split() if w not in ("DE", "DA", "DO", "EM")]
        achadas = [w for w in sig if w in lidas]
        faltam = len(sig) - len(achadas)
        if sig[0] in lidas and (faltam == 0 or (faltam == 1 and len(sig) >= 3)):
            candidatos.append((len(achadas), -faltam, c))
    if not candidatos:
        return None
    candidatos.sort(reverse=True)
    if len(candidatos) > 1 and candidatos[0][:2] == candidatos[1][:2]:
        return None
    return candidatos[0][2]


def separar_nome_e_cargo(nome, cargo=None) -> tuple[str, str | None, bool]:
    """Tira do fim do nome as palavras que são de cargo (coladas pela leitura). (nome, cargo, mexeu?)
    ``cargo`` é o pedaço do cargo que veio de outro lugar (ex.: a linha seguinte, quando o cargo quebrou)."""
    palavras = [w.strip("*") for w in norm(nome).replace("|", " ").split() if w.strip("*")]
    corte = len(palavras)
    while corte > 2 and (_palavra_de_cargo(palavras[corte - 1]) or palavras[corte - 1] in ("DE", "DA", "EM")
                         or palavras[corte - 1] in _ABREV_BASICA or re.fullmatch(r"BAS[IL]{1,3}", palavras[corte - 1])):
        corte -= 1
    # cargo nenhum começa por "DE"/"DA": o conectivo antes do cargo é do nome ("FERREIRA DE ⏎ PONTES")
    while corte < len(palavras) and palavras[corte] in CONECTIVOS:
        corte += 1
    # só corta se o que sobrou no fim formar um cargo reconhecido
    resto = " ".join(palavras[corte:])
    if corte < len(palavras):
        cargo_lido = consertar_cargo(resto + " " + norm(cargo or ""))
        if cargo_lido:
            return " ".join(palavras[:corte]), cargo_lido, True
    return " ".join(palavras), (consertar_cargo(cargo) if cargo else None), False


def nome_colado(nome, vocabulario) -> str | None:
    """Proposta de nome com duas palavras grudadas pela leitura ("IGORWESLLEY" -> "IGOR WESLLEY"), ou None.
    ``vocabulario``: quantas vezes cada palavra aparece nos nomes do próprio banco. Só propõe quando a palavra quase
    não existe sozinha e as duas metades existem várias vezes. É só PROPOSTA: nomes reais como JOSEMARY também
    caem aqui, por isso quem decide é o segundo motor de OCR, que lê a imagem (ver lupa_confirmacao)."""
    palavras = norm(nome).split()
    mudou = False
    for k, t in enumerate(palavras):
        if len(t) < 7 or vocabulario.get(t, 0) > 1 or _palavra_de_cargo(t) == t:
            continue
        opcoes = sorted(((min(vocabulario.get(t[:i], 0), vocabulario.get(t[i:], 0)), t[:i], t[i:])
                         for i in range(3, len(t) - 2)), reverse=True)
        if opcoes and opcoes[0][0] >= 2:
            palavras[k] = f"{opcoes[0][1]} {opcoes[0][2]}"
            mudou = True
    return " ".join(palavras) if mudou else None


def nome_valido(nome) -> bool:
    n = norm(nome)
    if not NOME.match(n) or len(n.split()) < 2:
        return False
    palavras = set(n.split())
    if palavras & PALAVRAS_DE_OUTRAS_COLUNAS or n.split()[-1] in CONECTIVOS:
        return False
    # nome não termina em palavra de cargo (cargo colado)
    return not _palavra_de_cargo(n.split()[-1]) or n.split()[-1] in ("NETO", "FILHO", "JUNIOR", "SOBRINHO")


# --------------------------------------------------------------------------------------------------- números e datas
def numero(valor) -> int | None:
    """'1.446' -> 1446; 'o' / 'O' lidos no lugar de zero -> 0."""
    v = str(valor or "").strip()
    if re.fullmatch(r"[oO0]", v):
        return 0
    v = v.replace(".", "").replace("o", "0").replace("O", "0")
    return int(v) if v.isdigit() else None


def data_br(valor) -> date | None:
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{4})", str(valor or "").strip())
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


# --------------------------------------------------------------------------------------------------- layouts
@dataclass
class Linha:
    """Uma linha da tabela relida pela lupa, já separada por coluna."""
    layout: str
    campos: dict = field(default_factory=dict)
    consertos: list[str] = field(default_factory=list)
    falhas: list[str] = field(default_factory=list)

    @property
    def aprovada(self) -> bool:
        return not self.falhas


_PROC = r"(?P<processo>[A-Z]{2,6}-(?:PSE|PRC|OFI)-20\d\d\s*[/-]\s*\d{4,6})"
_MAT = r"(?P<matricula>[\d*]{2,4}[.]?[\d*]{0,4}-?[\d*]?)"
_DATA = r"\d{2}/\d{2}/\d{4}"


def layout_de(eixo: str | None, modalidade: str | None, subcategoria: str | None, trecho: str) -> str:
    t = norm(trecho)
    if subcategoria == "ABONO_PERMANENCIA":
        return "ABONO_FUNDAC" if re.match(r"^\d{1,3} [A-Z]", t) and "FDC-" in t else "ABONO_SEAD"
    if eixo == "PROGRESSAO":
        return f"PROGRESSAO_{modalidade or 'SEM_MODALIDADE'}"
    if "CONVERSAO DE LICENCA" in t:
        return "TS-06"
    if "TEMPO PUBLICO" in t or "TEMPO PRIVADO" in t or (subcategoria == "TS-02"):
        return "TS-02"
    return subcategoria or "TS-SEM_SUBCATEGORIA"


def _primeira_linha(trecho: str) -> str:
    """Só a linha da tabela (o resto, depois de ⏎, é a linha seguinte e só entra se for continuação do nome)."""
    return str(trecho or "").split("⏎")[0]


def continuacao_da_tabela(texto: str) -> bool:
    """A linha de baixo só continua o nome/cargo se for linha de tabela: sem minúsculas (o carimbo "Publicado no
    D.O.E. edição do dia..." vem em minúsculas), sem data, sem palavras de carimbo."""
    bruto = str(texto or "")
    if re.search(r"[a-zà-ú]", bruto) or re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", bruto):
        return False
    return not re.search(r"PUBLICAD|REPUBLIC|EDICAO|INCORREC|D\.?O\.?E", norm(bruto))


def reler(layout: str, trecho: str, data_publicacao: str | None = None) -> Linha:
    """Relê a linha da tabela coluna por coluna, conforme o modelo da resenha."""
    linha = Linha(layout)
    bruto = str(trecho or "").replace("|", " ")
    continuacao = bruto.split("⏎")[1] if "⏎" in bruto else ""
    t = norm(_primeira_linha(bruto))
    c = linha.campos
    m_proc = re.search(_PROC, t)
    if m_proc:
        c["processo"] = re.sub(r"\s", "", m_proc.group("processo"))
    if layout.startswith("PROGRESSAO"):
        m = re.search(_PROC + r"\s+(?:" + _MAT + r"\s+)?(?P<resto>.*)$", t)
        if m:
            c["matricula"] = m.group("matricula")
            resto_txt = m.group("resto")
            # Polícia Civil: "... Investigador de Polícia Civil NÍVEL 2 NÍVEL 3"
            m_niv = re.search(r"\bNIVEL\s*(\d{1,2})\s+NIVEL\s*(\d{1,2})\b", resto_txt)
            if m_niv:
                c["nivel_anterior"], c["nivel_atual"] = ROMANOS[int(m_niv.group(1)) - 1], ROMANOS[int(m_niv.group(2)) - 1]
                resto_txt = resto_txt[:m_niv.start()]
            # restos sem letra (sublinhado, colchete, aspas) não são palavra de nome nem de cargo
            resto = [w for w in resto_txt.split() if re.search(r"[A-Z]", w) and re.fullmatch(r"[A-Z'.:-]+", w)]
            # "BASIII" = "BAS" + nível "III" colados
            resto = [("BAS" if re.fullmatch(r"BAS[IL]{1,3}", w) else w) for w in resto]
            resto, espacadas = juntar_letras_espacadas(resto)
            if continuacao and not continuacao_da_tabela(continuacao):
                continuacao = ""
            elif continuacao:
                cont_palavras, esp2 = juntar_letras_espacadas(norm(continuacao).split())
                continuacao, espacadas = " ".join(cont_palavras), espacadas or esp2
            if espacadas:
                linha.consertos.append("letras do cargo espaçadas pela leitura")
            # classes/níveis no fim: letras A-E isoladas ou romanos
            fim = []
            while resto and (re.fullmatch(r"[A-J]|[IVX]{1,4}|[LI]{2,3}|\d", resto[-1])):
                fim.insert(0, resto.pop())
            cargo_cont = " ".join(w for w in norm(continuacao).split() if _palavra_de_cargo(w)) if continuacao else ""
            nome, cargo, mexeu = separar_nome_e_cargo(" ".join(resto), cargo_cont or None)
            if continuacao:
                # nome que quebrou de linha: palavras da linha seguinte que não são de cargo continuam o nome
                cont = [w for w in norm(continuacao).split() if not _palavra_de_cargo(w) and NOME.match(w + "X")]
                if cont and not PROCESSO_NO_TEXTO.search(norm(continuacao)):
                    nome = nome + " " + " ".join(cont)
                    linha.consertos.append("nome continuado na linha seguinte")
                if not cargo:
                    cargo = consertar_cargo(" ".join(w for w in norm(continuacao).split()))
            c["servidor"], c["cargo"] = nome, cargo
            if mexeu:
                linha.consertos.append("cargo separado do nome")
            letras = [x for x in fim if re.fullmatch(r"[A-J]", x)]
            romanos = [x.replace("L", "I") for x in fim if re.fullmatch(r"[IVXL]{1,4}", x)]
            if len(letras) == 2:
                c["classe_anterior"], c["classe_posterior"] = letras
            elif len(letras) == 1:
                # a coluna "classe anterior" veio ilegível ("<l<", "|"): fica só a de destino
                c["classe_posterior"] = letras[0]
            if len(romanos) == 2 and all(r in ROMANOS for r in romanos):
                c["nivel_anterior"], c["nivel_atual"] = romanos
    elif layout in ("TS-01",):
        m = re.search(r"^(?P<lotacao>.*?)\s*" + _PROC + r"\s+(?:\d{1,4}/20\d\d\s+)?" + _MAT
                      + r"\s+(?P<nome>[A-Z' ]+?)\**((?:\s+[\d.oO]+){1,4})?\s*$", t)
        if m:
            c.update(lotacao=m.group("lotacao") or None, matricula=m.group("matricula"), servidor=m.group("nome").strip())
            dias = [numero(x) for x in (m.group(5) or "").split()]
            if dias:
                if any("o" in x.lower() for x in (m.group(5) or "").split()):
                    linha.consertos.append("zero lido como letra 'o'")
                rotulos = ["dias_privada", "dias_federal", "dias_estadual", "dias_municipal"]
                c.update({r: d for r, d in zip(rotulos, dias)})
    elif layout in ("TS-02", "TS-06", "TS-05"):
        m = re.search(r"^(?P<lotacao>.*?)\s*" + _PROC + r"\s+" + _MAT + r"\s+(?P<nome>[A-Z' ]+?)"
                      r"(?:\s+(?P<tipo>TEMPO (?:PUBLICO|PRIVADO)(?: [A-Z]+)?|CONVERSAO DE LICENCA(?: ESPECIAL)?))?"
                      r"(?:\s+(?P<dias1>[\d.]+))?(?:\s+(?P<ini>" + _DATA + r"))?(?:\s+(?P<fim>" + _DATA + r"))?"
                      r"(?:\s+(?P<dias>[\d.]+))?\s*$", t)
        if m:
            c.update(lotacao=m.group("lotacao") or None, matricula=m.group("matricula"), servidor=m.group("nome").strip())
            if m.group("tipo"):
                c["origem_tempo"] = m.group("tipo")
                linha.consertos.append("tipo do tempo separado do nome")
            c["periodo_inicial"], c["periodo_final"] = m.group("ini"), m.group("fim")
            d = m.group("dias") or m.group("dias1")
            c["dias"] = numero(d) if d else None
    elif layout in ("TS-03", "TS-04"):
        m = re.search(_PROC + r"\s+" + _MAT + r"\s+(?P<nome>[A-Z' ]+?)\s+(?P<lotacao>SEC\.?.*|SECRETARIA.*|POLICIA.*|CONTROLADORIA.*)?$", t)
        if m:
            c.update(matricula=m.group("matricula"), servidor=m.group("nome").strip(), lotacao=m.group("lotacao"))
    elif layout == "ABONO_SEAD":
        m = re.search(_PROC + r"\s+(?P<lotacao>SEC\.?[A-Z. ]*?|[A-Z. ]*?)\s+" + _MAT + r"\s+(?P<nome>[A-Z' ]+?)(?:\s+(?P<ato>\d{1,4}/20\d\d|\d{1,4}))?\s*$", t)
        if m:
            c.update(lotacao=m.group("lotacao").strip() or None, matricula=m.group("matricula"),
                     servidor=m.group("nome").strip(), ato_abono=m.group("ato"))
    elif layout == "ABONO_FUNDAC":
        # Nº | NOME | MATRÍCULA | Nº PARECER | PROCESSO | SITUAÇÃO (campos que a leitura trocava de lugar)
        m = re.search(r"^\d{1,3}\s+(?P<nome>[A-Z' ]+?)\s+" + _MAT + r"\s+.*?" + _PROC + r"\s+(?P<sit>DEFERIDO|INDEFERIDO)", t)
        if m:
            c.update(servidor=m.group("nome").strip(), matricula=m.group("matricula"), resultado=m.group("sit"))
            linha.consertos.append("colunas do abono da FUNDAC reordenadas")
    _verificar(linha, t, data_publicacao)
    return linha


def _verificar(linha: Linha, t: str, data_publicacao: str | None) -> None:
    c, f = linha.campos, linha.falhas
    ano = int(data_publicacao[:4]) if data_publicacao else None
    if not processo_valido(c.get("processo"), ano):
        f.append("processo fora do formato")
    if not matricula_valida(c.get("matricula")):
        f.append("matrícula ausente ou fora do formato")
    if not nome_valido(c.get("servidor")):
        f.append("nome ausente ou com palavra de outra coluna")
    # mesma linha: os três têm de estar na linha da tabela
    for campo in ("processo", "matricula"):
        v = c.get(campo)
        if v and norm(v).replace(" ", "") not in t.replace(" ", ""):
            f.append(f"{campo} não está na mesma linha da tabela")
    if linha.layout.startswith("PROGRESSAO") and not c.get("cargo"):
        f.append("cargo não reconhecido")
    if c.get("classe_anterior") and c.get("classe_posterior") and c["classe_anterior"] >= c["classe_posterior"]:
        f.append("classe de destino não é posterior à anterior")
    # Saltos de mais de um nível existem e são publicados assim (o classificador já os mantém); o que não pode é
    # o nível de destino ser igual ou anterior ao de origem.
    if c.get("nivel_anterior") and c.get("nivel_atual") and \
            ROMANOS.index(c["nivel_atual"]) <= ROMANOS.index(c["nivel_anterior"]):
        f.append("nível de destino não é posterior ao anterior")
    if linha.layout == "TS-02":
        ini, fim, dias = data_br(c.get("periodo_inicial")), data_br(c.get("periodo_final")), c.get("dias")
        if not (ini and fim and dias is not None):
            f.append("período ou total de dias não lido")
        elif fim < ini:
            f.append("data final antes da inicial")
        elif abs((fim - ini).days + 1 - dias) > 1:
            f.append(f"total de dias ({dias}) não bate com o período ({(fim - ini).days + 1})")
    if linha.layout in ("TS-05", "TS-06"):
        ini, fim = data_br(c.get("periodo_inicial")), data_br(c.get("periodo_final"))
        if c.get("periodo_inicial") and not ini or c.get("periodo_final") and not fim:
            f.append("data inválida")
        if ini and fim and fim < ini:
            f.append("data final antes da inicial")
    if linha.layout == "TS-01":
        dias = [v for k, v in c.items() if k.startswith("dias_")]
        if any(v is None or v < 0 or v > 20000 for v in dias):
            f.append("dias ilegíveis")
