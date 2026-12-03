"""Classificação GEDIV do texto de uma edição, em duas camadas.

Camada institucional: delimita cada ato (resenha ou portaria) e verifica se ele demonstra
vínculo com a GEDIV. Somente depois vem a camada temática: eixo, modalidade ou subcategoria,
condição, grupo, resultado e alteração de publicação.

Princípios (Especificação V3 e registro de decisões do projeto):
- palavra-chave é gatilho, não prova: tudo o que sai daqui é CANDIDATO, pendente de conferência humana;
- menção apenas à DEREH não comprova GEDIV: o ato fica com vínculo NAO_EXPRESSO, sinalizado;
- ato de outra gerência é descartado, mesmo com tema parecido;
- o que está ausente ou ambíguo fica "não informado", nunca é preenchido;
- resenha, decisão e processo são unidades distintas; republicação não vira decisão nova.

A entrada é o texto de cada página já reconstruído coluna a coluna pela leitura.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from . import catalogo as C
from . import exclusoes as EX

# Número do processo/documento. O separador antes do número final é "/" (SAD-PSE-2026/12345) ou, em ofícios
# da Polícia Civil, "-" (SDS-OFI-AAAA-NNNNN, DOE 07/11/2026): ambos aceitos e guardados COMO PUBLICADOS.
PAT_PROCESSO = re.compile(r"\b([A-Z]{2,6})\s*-\s*(PSE|PRC|OFI)\s*-\s*(\d{4})\s*([/-])\s*(\d{3,9})\b")
PAT_RESENHA = re.compile(r"\bRESENHA\s*(?:N[O°.]*)?\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})((?:\s*[-/]\s*[A-Z]{2,10})*)")
PAT_PORTARIA = re.compile(r"^PORTARIA\s+N[O°.]*\s*(\d{1,5})\s*/\s*(20\d{2})")
# Etapa 05.3.4: a portaria também é reconhecida quando, antes do número, só há nomes de unidades na mesma linha
# ("GERENCIA EXECUTIVA ... PORTARIA Nº 12/2026-GEDIV"); o sufixo (-GEDIV, -DEREH) é guardado como na resenha.
PAT_PORTARIA_LIVRE = re.compile(r"\bPORTARIA\s+N[O°.]*\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})((?:\s*[-/]\s*[A-Z]{2,10})*)")
# Processo publicado com grafia que não fecha o padrão ("SAD-PSE-2O26/12345", "SAD-PSE-2026/"): a linha é uma
# decisão, mas o número não é reconstituído.
PAT_PROCESSO_SUSPEITO = re.compile(r"\b[A-Z0-9]{2,6}\s*-\s*(?:PSE|PRC|OFI)\s*-\s*[\dA-Z/ .-]{0,14}")
# Título de bloco de mérito numa resenha mista ("DEFERIDOS:", "PROCESSOS INDEFERIDOS").
PAT_TITULO_MERITO = re.compile(r"^\W*(?:(?:PROCESSOS?|REQUERIMENTOS?|PEDIDOS?)\s+)?(IN)?DEFERID[OA]S?\b\W*(?:\([^)]*\))?\W*$")
PAT_TRACO_DA_GRADE = re.compile(r"(?:^|\s)[|¦│┃]+(?=\s|$)")
MARCA_AMBIGUA = "[LINHA DE TABELA SEM ATRIBUICAO SEGURA]"   # pagina.MARCA_AMBIGUA, já normalizada
PAT_EXPEDIENTE = re.compile(r"EXPEDIENTE(?:\s+DO\s+DIA)?\s*:?\s*(\d{2})[-/.](\d{2})[-/.](20\d{2})")
# Etapa 05.3.5: o "E" de "DIREITOS E VANTAGENS" pode faltar na leitura por OCR (letra isolada); a expressão continua
# sendo a da GEDIV e, sobretudo, NÃO pode ser tomada por "outra gerência" (resenha 578/2026, DOE de 07/11/2026).
PAT_GEDIV = re.compile(r"GER(?:ENCIA|\.)\s+EXEC(?:UTIVA|\.)\s+(?:D[EA]\s+)?CONC(?:ESSAO|\.)?\s*(?:D[EA]\s+)?"
                       r"DIREITOS\s+(?:E\s+)?VANTAGENS|\bGEDIV\b")
PAT_OUTRA_GERENCIA = re.compile(r"GER(?:ENCIA|\.)\s+(?:EXECUTIVA|EXEC\.|OPERACIONAL|OPER\.)\s+(?!.{0,40}DIREITOS\s+(?:E\s+)?VANTAGENS)")
PAT_DEREH = re.compile(r"\bDEREH\b|DIRETORI?A?\s+EXECUTIV[OA]\s+DE\s+RECURSOS\s+HUMANOS")
PAT_CABECALHO_UNIDADE = re.compile(r"^(?:SECRETARIA\s+DE\s+ESTADO|DIRETORIA\s+EXECUTIVA|GER(?:ENCIA|\.)\s+(?:EXEC|OPER)|GOVERNO\s+DO\s+ESTADO)")
PAT_OUTRA_SECRETARIA = re.compile(
    r"^(?:O\s+)?SECRETARI[AO]\s+DE\s+ESTADO\s+D[AEO]S?\s+(?!ADMINISTRACAO\b(?!\s+PENITENCIARIA))"
    r"|^(?:CASA\s+CIVIL|PROCURADORIA\s+GERAL|CONTROLADORIA\s+GERAL|DEFENSORIA\s+PUBLICA"
    r"|TRIBUNAL\s+DE\s+(?:JUSTICA|CONTAS)|MINISTERIO\s+PUBLICO|ASSEMBLEIA\s+LEGISLATIVA)\b"
)
PAT_PORTARIA_VIZINHA = re.compile(r"^\W*PORTARIA\s+N[O°.]*\s*:?\s*\d{1,5}\b|\bESTA\s+PORTARIA\s+ENTRA\s+EM\s+VIGOR\b")
# "...por delegação de competência constante na / Portaria nº 2374/GS, datada de 18/07/88": a linha quebrada pela largura
# da coluna começa com "Portaria nº", mas é CITAÇÃO no preâmbulo, não o início de uma portaria vizinha (achado real:
# 16 resenhas da GEDIV, de 06/05 a 12/11/2026, cortadas ali e jogadas em "Outras publicações").
PAT_FIM_DE_CITACAO = re.compile(r"\b(?:NA|DA|A|NO|DO|DE|PELA|PELO|CONFORME|CONSTANTE|E|COM|EM|SEGUNDO|VIA)\W*$")
PAT_PORTARIA_CITADA = re.compile(r"^\W*PORTARIA\s+N[O°.]*\s*:?\s*\d{1,5}\s*/\s*[A-Z]{1,10}\b(?!\s*/?\s*20\d{2})\W*(?:DATADA|DE\s+\d)")


def _portaria_vizinha(linhas: list[Linha], j: int) -> bool:
    """A linha j abre (ou encerra) uma portaria vizinha, e não apenas cita uma portaria no meio de uma frase."""
    n = linhas[j].norm
    if not PAT_PORTARIA_VIZINHA.search(n):
        return False
    if re.match(r"^\W*PORTARIA", n) and (PAT_PORTARIA_CITADA.match(n)
                                         or (j and PAT_FIM_DE_CITACAO.search(linhas[j - 1].norm))):
        return False
    return True


PAT_BORDA_GRADE = re.compile(r"[|¦│┃\[\]!]+")
PAT_PUBLIQUE = re.compile(r"^\W*PUBLIQUE-?\s?SE")
PAT_MOBILIARIO = re.compile(r"^(?:\d{1,3}\s+)?JOAO\s+PESSOA\s*-\s*[\w-]+\s*,\s*\d{1,2}\s+DE\s+\w+\s+DE\s+20\d{2}"
                            r"(?:\s+DIARIO\s+OFICIAL)?(?:\s+\d{1,3})?$|^DIARIO\s+OFICIAL\s+JOAO\s+PESSOA\b.{0,60}$")
PAT_MERITO = re.compile(r"\b(IN)?DEFER(?:I(?:U|R|D[AO]S?|MOS|MENTO)|E)\b")
PAT_MERITO_NEGADO = re.compile(r"\b(?:NAO|SEM)\s+DEFER(?:I(?:U|R|D[AO]S?|MOS|MENTO)|E)\b")
# Expressões com letras espaçadas ("Q U E D E F E R IU", "I N D E F E R I U"), exigindo:
# - espaço interno (texto justificado letra a letra),
# - terminação verbal/nominal inequívoca (DEFERIU/DEFERIR/DEFERIDO(S)/DEFERIDA(S)/DEFERIMOS/DEFERIMENTO),
# - guarda explícita contra negações ("N A O D E F E R I U", "S E M D E F E R I M E N T O") e prefixos espúrios.
PAT_MERITO_ESPACADO = re.compile(
    r"(?<![A-Z])(?:(?P<neg>(?:N\s*A\s*O|S\s*E\s*M)\s+)|(?P<in>I\s*N\s*)|(?P<pref>(?:R\s*E|C\s*O\s*N|P\s*R\s*E|I\s*N\s*D\s*I)\s+))?"
    r"(?P<corpo>D\s*E\s*F\s*E\s*R\s*I\s*(?:U|R|D\s*[AO](?:\s*S)?|M\s*O\s*S|M\s*E\s*N\s*T\s*O))"
    r"(?![A-Z])"
)
PAT_MATRICULA = re.compile(r"(?<![\w/.-])(\d{3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8})(?![\w/-])")
# Tolera pontuação perdida no meio pela extração do PDF ("PROGRESSÃO , FUNCIONAL VERTICAL", resenha 415/2026).
PAT_PROGRESSAO = re.compile(r"PROGRESSAO[\s,.;:|-]+FUNCIONAL|PROGRESSAO[\s,.;:|-]+(?:HORIZONTAL|VERTICAL)")
# Referência à publicação do ato ORIGINAL dentro de uma retificação, republicação ou "sem efeito":
# "publicado no D.O.E. edição do dia 28/07/1999" (DOE 10/11/2026, Portaria 008/2026-DEREH).
PAT_PUBLICACAO_CITADA = re.compile(r"PUBLICAD[OA]S?\s+NO\s+D\.?\s*O\.?\s*E?\.?\s*(?:,\s*)?(?:EDICAO\s+)?(?:DO\s+DIA\s+|DE\s+)?"
                                   r"(\d{2})[/.](\d{2})[/.](\d{4})")
# Processo antigo citado nesses atos, no formato "999.999-9" — só quando precedido da palavra PROCESSO
# (o mesmo formato é usado para matrículas).
PAT_PROCESSO_ANTIGO = re.compile(r"PROCESSO\s+(?:N[O°.]*\s*)?(\d{2,3}\.\d{3}-\d)\b")
PAT_REF_RESENHA = re.compile(r"RESENHA\s*(?:N[O°.]*)?\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})")

_ALTERACOES = (
    (C.SEM_EFEITO, re.compile(r"TORN(?:A|AR|OU|O|AD[AO]S?)\s+SEM\s+EFEITO")),
    # Tolera as trocas de letra do OCR e todas as flexões de "republicação" (D-19 / D-28, 29/11/2026).
    (C.REPUBLICACAO, re.compile(r"REPUB[LI1]{1,3}CA(?:D[AO]S?|C(?:AO|OES)|NDO|R|-SE)\b")),
    (C.RETIFICACAO, re.compile(r"RETIFICA|ONDE\s+SE\s+LE\b|\bLEIA-SE\b")),
    (C.CORRECAO, re.compile(r"\bCORRECAO\b|\bCORRIG")),
)
_CARGOS = (r"TECNIC|PROFESSOR|POLICIAL|FISCAL|AUDITOR|AGENTE|ANALISTA|AUXILIAR|ASSISTENTE|ENFERMEIR|MEDIC[OA]|"
           r"PSICOLOG|MOTORISTA|DELEGAD|ESCRIVA|PERITO|MUSICO|FARMACEUT|FISIOTERAP|FONOAUDIOLOG|NUTRICIONISTA|"
           r"ODONTOLOG|BIOQUIMIC|ATENDENTE|ENGENHEIR|ADVOGAD|CONTADOR|ADMINISTRADOR|ARQUIVISTA|BIBLIOTECARI|"
           r"PEDAGOG|REGENTE|SUPERVISOR|ORIENTADOR|INSPETOR|VIGILANTE|DIGITADOR|PROGRAMADOR|GESTOR|ESPECIALISTA|"
           r"INVESTIGADOR|PAPILOSCOPIST|COMISSARI|NECROTOMIST|ASSESSOR")
# Etapa 05.3.5 — cargo com a PRIMEIRA LETRA faltando ("ROFESSOR"): o OCR de tabela corta a letra encostada na borda da
# célula (resenha 570/2026, 07/11/2026). Só é procurado quando nenhum cargo foi reconhecido, nunca nas duas primeiras
# palavras (que são do nome), e a decisão fica sinalizada. O texto é guardado como lido: a letra não é reposta.
PAT_CARGO_SEM_INICIAL = re.compile(r"(?<=\s)(?:" + "|".join(sorted({t[1:] for t in _CARGOS.replace("MEDIC[OA]", "MEDICO|MEDICA").split("|")
                                                                       if len(t) >= 6}, key=len, reverse=True)) + r")[A-Z]*\b")
MAX_PALAVRAS_NOME = 8          # acima disto, sem cargo separado, o "nome" provavelmente traz o cargo junto
PAT_NOME = re.compile(r"^([A-Z][A-Z .'-]{4,80}?)\s*(?=\*|\d|$|\s(?:" + _CARGOS + r"|PRESTACAO\s+DE\s+SERVICO|SEC\.|SECRETARIA\b))")

MAX_LINHAS_RESENHA = 600
MAX_LINHAS_PORTARIA = 30
EXPRESSO, NAO_EXPRESSO = "EXPRESSO", "NAO_EXPRESSO"


@dataclass
class Linha:
    pagina: int
    texto: str
    norm: str


@dataclass
class Ato:
    id: str
    tipo: str                      # RESENHA | PORTARIA
    numero: str | None
    sufixo: str | None
    pagina: int
    pagina_final: int
    data_expediente: str | None
    vinculo: str
    expressao_vinculo: str | None
    natureza: str
    eixo: str | None
    modalidade: str | None
    condicao: str | None
    grupo: str | None
    grupo_expressao: str | None
    subcategoria: str | None
    resultado: str
    texto: str
    pendencias: list[str] = field(default_factory=list)


@dataclass
class Decisao:
    id: str
    ato_id: str
    pagina: int
    processo: str | None           # None: decisão sem processo reconhecido (Etapa 05.3.4), nunca um número presumido
    servidor: str | None
    matricula: str | None
    lotacao: str | None
    cargo: str | None
    detalhe: dict
    resultado: str
    trecho: str


@dataclass
class Evento:
    id: str
    ato_id: str | None
    tipo: str
    subtipo: str | None
    pagina: int
    modificador: str | None
    resenhas_citadas: list[str]
    processos_citados: list[str]
    vinculo: str
    texto: str
    publicacoes_citadas: list[str] = field(default_factory=list)   # datas (AAAA-MM-DD) de edições do DOE citadas no ato


@dataclass
class Outra:
    id: str
    tipo: str
    pagina: int
    titulo: str
    vinculo: str
    trecho: str


@dataclass
class ForaEscopo:
    """Ato reconhecido e EXCLUÍDO do escopo GEDIV (licença-saúde, vacância, outra gerência). Registro privado."""
    id: str
    tipo: str
    numero: str | None
    pagina: int
    titulo: str
    motivo: str
    expressao: str
    vinculo: str


@dataclass
class Resultado:
    atos: list[Ato] = field(default_factory=list)
    decisoes: list[Decisao] = field(default_factory=list)
    eventos: list[Evento] = field(default_factory=list)
    outras: list[Outra] = field(default_factory=list)
    fora_escopo: list[ForaEscopo] = field(default_factory=list)
    pendencias: list[str] = field(default_factory=list)
    descartados: int = 0           # atos de outras unidades, não atribuídos à GEDIV


def _id(*partes) -> str:
    return hashlib.sha256("|".join(str(p) for p in partes).encode("utf-8")).hexdigest()[:20]


# "NIVELI", "NIVELZ", "NIVEL 3" lidos pelo OCR, mas NÃO a escolaridade do cargo ("TECNICO DE NIVEL MEDIO").
PAT_NIVEL_LIDO_COM_FALHA = re.compile(r"(?:^|\s)NIVE[L1I](?!\S*\s*(?:MEDIO|SUPERIOR|FUNDAMENTAL|ELEMENTAR|BASICO)\b)\S*")
_AGNOMES = {"NETO", "NETA", "FILHO", "FILHA", "JUNIOR", "SOBRINHO", "SOBRINHA", "SEGUNDO", "TERCEIRO"}
PAT_PROCESSO_SEM_NUMERO = re.compile(r"\b([A-Z]{2,6}\s*-\s*(?:PSE|PRC|OFI)\s*-)(?=\s|$)")
PAT_PROCESSO_SEM_NUMERO_TEXTO = re.compile(r"\b([A-Za-z]{2,6}\s*-\s*(?:PSE|PRC|OFI|pse|prc|ofi)\s*-)(?=\s|$)")
PAT_NUMERO_DO_PROCESSO_NA_LINHA = re.compile(r"^(20\d{2})\s*/\s*(\d{3,9})\b")


def _linhas(paginas) -> list[Linha]:
    saida = []
    for numero, texto in paginas:
        for bruta in (texto or "").split("\n"):
            limpa = re.sub(r"\s+", " ", C.limpar(bruta)).strip()
            if not limpa:
                continue
            norm = C.normalizar(limpa)
            if PAT_MOBILIARIO.match(norm):          # cabeçalho ou rodapé corrido da página
                continue
            anterior = saida[-1] if saida else None
            if anterior and ((re.search(r"(?:RESENHA|PORTARIA\s+N[O°.]*)\s*(?:N[O°.]*)?\s*:?$", anterior.norm)
                              and re.match(r"\d{1,5}\s*/\s*20\d{2}", norm))
                             or (re.fullmatch(r"(?:.*\s)?PORTARIA", anterior.norm) and re.match(r"N[O°.]+\s*\d{1,5}\s*/\s*20\d{2}", norm))):
                # cabeçalho quebrado pela largura da coluna: "RESENHA Nº" (ou "PORTARIA", "PORTARIA Nº") numa linha e o
                # número na seguinte
                anterior.texto, anterior.norm = f"{anterior.texto} {limpa}", f"{anterior.norm} {norm}"
                continue
            if anterior and len(PAT_PROCESSO_SEM_NUMERO.findall(anterior.norm)) == 1:
                resto_num = PAT_NUMERO_DO_PROCESSO_NA_LINHA.match(norm)
                if resto_num:
                    # Número do processo quebrado pela largura da coluna: "SAD-PSE- SEC.EST.FAZENDA 1473891 NOME 220/2026"
                    # e, na linha de baixo, "2026/17550" (DOE 02/09/2026, Resenha 437/2026: 16 abonos perdidos).
                    numero_proc = f"{resto_num.group(1)}/{resto_num.group(2)}"
                    anterior.norm = PAT_PROCESSO_SEM_NUMERO.sub(lambda m: m.group(1) + numero_proc, anterior.norm, count=1)
                    anterior.texto = PAT_PROCESSO_SEM_NUMERO_TEXTO.sub(lambda m: m.group(1) + numero_proc, anterior.texto, count=1)
                    sobra = norm[resto_num.end():].strip()
                    if not sobra:
                        continue
                    sobra_texto = re.sub(r"^\S+\s*/\s*\S+\s*", "", limpa).strip() or sobra
                    saida.append(Linha(numero, sobra_texto, sobra))   # o que vinha ao lado (fim do nome, da lotação)
                    continue
            if (anterior and anterior.pagina == numero and re.fullmatch(r"SECRETARIA\s+DE\s+ESTADO", anterior.norm)
                    and re.match(r"D[AEO]S?\s+[A-Z]", norm)):
                # nome da secretaria quebrado em duas linhas no alto da coluna ("Secretaria de Estado" / "da Administração
                # Penitenciária", DOE 19/08/2026, p. 5): unido, para que o cabeçalho de outra unidade encerre o ato anterior
                anterior.texto, anterior.norm = f"{anterior.texto} {limpa}", f"{anterior.norm} {norm}"
                continue
            saida.append(Linha(numero, limpa, norm))
    return saida


def _resenha_no_cabecalho(norm: str):
    """A linha abre uma resenha (e não apenas cita uma) quando, antes do número, só há nomes de unidades."""
    achado = PAT_RESENHA.search(norm)
    if not achado:
        return None
    antes = re.sub(r"N[O°.]*\s*DA\s*$", "", norm[:achado.start()]).strip()
    return achado if len(antes) < 90 and re.fullmatch(r"[A-Z .]*", antes) else None


def _portaria_no_cabecalho(norm: str):
    """A linha abre uma portaria: no início, ou depois apenas de nomes de unidades (nunca numa citação)."""
    achado = PAT_PORTARIA_LIVRE.search(norm)
    if not achado:
        return None
    antes = norm[:achado.start()].strip()
    if not antes:
        return achado
    return achado if len(antes) < 120 and re.fullmatch(r"[A-Z .-]*", antes) and PAT_CABECALHO_UNIDADE.match(antes) else None


def _inicios(linhas: list[Linha]) -> list[tuple[int, str, int]]:
    """(índice inicial já recuado aos cabeçalhos, tipo, índice da linha que identifica o ato)."""
    inicios, limite = [], 0
    for i, linha in enumerate(linhas):
        tipo = "RESENHA" if _resenha_no_cabecalho(linha.norm) else "PORTARIA" if _portaria_no_cabecalho(linha.norm) else None
        if PAT_PUBLIQUE.match(linha.norm):
            limite = i + 1
        if not tipo:
            continue
        inicio = i
        while (inicio > limite and i - inicio < 3 and len(linhas[inicio - 1].norm) < 110
               and PAT_CABECALHO_UNIDADE.match(linhas[inicio - 1].norm) and not PAT_PROCESSO.search(linhas[inicio - 1].norm)
               and not PAT_OUTRA_SECRETARIA.match(linhas[inicio - 1].norm)):
            inicio -= 1
        if inicios and tipo == "RESENHA" and _continuacao_repetida(linhas, inicios[-1], i):
            continue                     # o mesmo cabeçalho repetido na continuação: não é um ato novo
        inicios.append((inicio, tipo, i))
        limite = i + 1
    return inicios


def _chave_do_cabecalho(norm: str) -> tuple[str, str] | None:
    achado = _resenha_no_cabecalho(norm)
    return (f"{int(achado.group(1))}/{achado.group(2)}", re.sub(r"\s+", "", achado.group(3))) if achado else None


def _continuacao_repetida(linhas: list[Linha], anterior: tuple[int, str, int], i: int) -> bool:
    """Etapa 05.3.4: resenha que continua em outra página ou coluna com o cabeçalho repetido ("RESENHA Nº 12/2026
    (continuação)"). É o MESMO ato quando o número e o sufixo são iguais, o ato anterior não foi encerrado
    (nenhum "Publique-se" entre os dois) e a repetição está em outra página ou se declara continuação."""
    _, tipo_anterior, marco = anterior
    if tipo_anterior != "RESENHA" or _chave_do_cabecalho(linhas[marco].norm) != _chave_do_cabecalho(linhas[i].norm):
        return False
    if any(PAT_PUBLIQUE.match(l.norm) for l in linhas[marco + 1:i]):
        return False
    if re.search(r"REPUBLICA|RETIFICA|SEM\s+EFEITO", " ".join(l.norm for l in linhas[i:i + 3])):
        return False                     # alteração do ato publicada com o mesmo número: é outro ato
    return linhas[i].pagina != linhas[marco].pagina or "CONTINUA" in linhas[i].norm


def _fim(linhas: list[Linha], inicio: int, marco: int, proximo: int, tipo: str) -> tuple[int, str | None]:
    """Fim (exclusivo) do ato e eventual pendência de delimitação."""
    teto = MAX_LINHAS_RESENHA if tipo == "RESENHA" else MAX_LINHAS_PORTARIA
    ja_teve_processo = False
    for j in range(marco + 1, min(proximo, marco + 1 + teto)):
        n = linhas[j].norm
        if PAT_PUBLIQUE.match(n):
            return j + 1, None
        if PAT_OUTRA_SECRETARIA.match(n):
            return j, None
        if tipo == "RESENHA" and _chave_do_cabecalho(n) == _chave_do_cabecalho(linhas[marco].norm):
            continue                     # cabeçalho do próprio ato repetido na continuação (ver _continuacao_repetida)
        if tipo == "RESENHA" and j > marco + 1 and _portaria_vizinha(linhas, j):
            return j, None
        if tipo == "RESENHA" and ja_teve_processo and re.search(r"\bNO\s+USO\s+DAS?\s+ATRIBUICOES\b", n):
            return j, None
        if tipo == "RESENHA" and ja_teve_processo and re.match(r"^\W*REPUB[LI1]{1,3}CA(?:D[AO]S?|C(?:AO|OES)|NDO|R|-SE)\b", n):
            return j + 1, None
        # Cabeçalho de outra unidade no meio do texto (por exemplo, com o número da resenha ilegível):
        # o ato termina ali, para que linhas alheias nunca sejam atribuídas à GEDIV.
        if j > marco + 2 and (n.startswith("SECRETARIA DE ESTADO DA ADMINISTRACAO")
                              or (PAT_OUTRA_GERENCIA.match(n) and not PAT_GEDIV.search(n))):
            return j, "o ato foi encerrado em um cabeçalho de outra unidade; conferir se não há linhas faltando"
        if PAT_PROCESSO.search(n) or PAT_LINHA_SEM_PROCESSO.match(n):
            ja_teve_processo = True
    if proximo - marco - 1 > teto:
        return marco + 1 + teto, f"ato sem término reconhecido em {teto} linhas; alcance a conferir"
    return proximo, None


def _cauda_do_ato(linhas: list[Linha], fim: int, proximo: int, limite: int = 6) -> str:
    """Linhas LOGO ABAIXO do ato (depois do "Publique-se" ou da assinatura), onde o DOE imprime o carimbo
    "Publicado no D.O.E. edição do dia ... / REPUBLICAR POR INCORREÇÃO". Só até o próximo ato e nunca atravessa o cabeçalho
    de outra unidade: o leitor se limita à seção da GEDIV (D-19, 29/11/2026)."""
    saida = []
    for j in range(fim, min(proximo, fim + limite, len(linhas))):
        n = linhas[j].norm
        if (PAT_OUTRA_SECRETARIA.match(n) or _resenha_no_cabecalho(n) or _portaria_no_cabecalho(n)
                or _portaria_vizinha(linhas, j)
                or n.startswith(("GOVERNO DO", "SECRETARIA DE ESTADO"))
                or (PAT_OUTRA_GERENCIA.match(n) and not PAT_GEDIV.search(n))):
            break
        saida.append(n)
    return " ".join(saida)


def _natureza_ato(norm: str, regiao: str) -> tuple[str, str | None]:
    """Como `_natureza`, mas a REPUBLICAÇÃO só vale no cabeçalho do ato ou LOGO ABAIXO da tabela (`regiao`); mencionar
    "republicar" no meio do texto não republica nada. As demais alterações seguem o texto inteiro."""
    for tipo, padrao in _ALTERACOES:
        if padrao.search(regiao if tipo == C.REPUBLICACAO else norm):
            if tipo == C.REPUBLICACAO:
                if re.search(r"POR\s+[IL1]NCORRE", regiao):
                    return tipo, "POR_INCORRECAO"
                if re.search(r"PARA\s+CORRE[CC]AO|PARA\s+CORRIGIR", regiao):
                    return tipo, "PARA_CORRECAO"
            return tipo, None
    return C.ORIGINAL, None


def _continuidade_duvidosa(corpo: list[Linha], pendencia_de_fim: str | None) -> str | None:
    """Motivo de dúvida na continuidade de um ato que atravessa página ou coluna; None quando ela está demonstrada:
    o ato termina em "Publique-se" e tem linhas de processo na primeira e na última página (ou o cabeçalho foi
    repetido na continuação)."""
    if pendencia_de_fim:
        return "término do ato não reconhecido com segurança"
    if not PAT_PUBLIQUE.match(corpo[-1].norm):
        return "o ato não termina em Publique-se"
    primeira, ultima = corpo[0].pagina, corpo[-1].pagina
    repetido = sum(bool(_resenha_no_cabecalho(l.norm)) for l in corpo) > 1
    com_processo = {l.pagina for l in corpo if PAT_PROCESSO.search(l.norm)}
    if repetido or (primeira in com_processo and ultima in com_processo):
        return None
    paginas_sem = sorted({primeira, ultima} - com_processo)
    return "sem linhas de processo na página " + ", ".join(map(str, paginas_sem))


def _merito(norm: str) -> str:
    negados = {m.end() for m in PAT_MERITO_NEGADO.finditer(norm)}
    achados = set()
    teve_negacao = bool(negados)
    for m in PAT_MERITO.finditer(norm):
        if not m.group(1) and m.end() in negados:
            continue
        achados.add(bool(m.group(1)))
    if not achados and not teve_negacao:
        for m in PAT_MERITO_ESPACADO.finditer(norm):
            trecho = m.group(0)
            if " " not in trecho:
                continue
            if m.group("pref"):
                continue
            if m.group("neg"):
                teve_negacao = True
                continue
            achados.add(bool(m.group("in")))
    if teve_negacao and achados == {False}:
        return "NAO_INFORMADO"
    if achados == {False}:
        return "DEFERIDO"
    return "INDEFERIDO" if achados == {True} else "NAO_INFORMADO"


def _natureza(norm: str) -> tuple[str, str | None]:
    for tipo, padrao in _ALTERACOES:
        if padrao.search(norm):
            if tipo == C.REPUBLICACAO:
                if re.search(r"POR\s+[IL1]NCORRE", norm):
                    return tipo, "POR_INCORRECAO"
                if re.search(r"PARA\s+CORRE[CC]AO|PARA\s+CORRIGIR", norm):
                    return tipo, "PARA_CORRECAO"
            return tipo, None
    return C.ORIGINAL, None


_MESES = {"JANEIRO": 1, "FEVEREIRO": 2, "MARCO": 3, "ABRIL": 4, "MAIO": 5, "JUNHO": 6, "JULHO": 7, "AGOSTO": 8,
          "SETEMBRO": 9, "OUTUBRO": 10, "NOVEMBRO": 11, "DEZEMBRO": 12}
PAT_ORIGINAL_NUMERICA = re.compile(r"\b(?:EDI\w{2,4}|DIARIO\s+OFICIAL|D\.?\s?O\.?\s?E\.?)\s+DO\s+DIA\s*:?\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(20\d{2})")
# Carimbo "Publicado no D.O.E. edição do dia ..." / "Publicado no Diário Oficial do dia ..." LOGO ABAIXO da tabela.
PAT_CARIMBO_PUBLICADO = re.compile(r"\bPUBLICAD[OA]\s+NO\s+(?:D\.?\s?O\.?\s?E\b|DIARIO\s+OFICIAL)")
PAT_ORIGINAL_EXTENSA = re.compile(r"\bD\.?\s?O\.?\s?\w?\.?\s*(?:E\s+)?DE\s+(\d{1,2})\s+DE\s+([A-Z]{4,9})\s+DE\s+(20\d{2})")


def _data_original(norm: str) -> str | None:
    """Data da publicação ORIGINAL, tirada do carimbo da republicação: "Publicado no D.O.E edição do dia: 11/04/2026"
    ou "Publicado no D.O.E de 09 de janeiro de 2026". ISO (AAAA-MM-DD) ou None. Só vale para atos republicados."""
    achados = list(PAT_ORIGINAL_NUMERICA.finditer(norm))
    m = achados[-1] if achados else None          # o carimbo fica no fim do ato
    if m:
        dia, mes, ano = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = PAT_ORIGINAL_EXTENSA.search(norm)
        if not m or m.group(2) not in _MESES:
            return None
        dia, mes, ano = int(m.group(1)), _MESES[m.group(2)], int(m.group(3))
    return f"{ano:04d}-{mes:02d}-{dia:02d}" if 1 <= dia <= 31 and 1 <= mes <= 12 else None


def _processo(achado) -> str:
    return f"{achado.group(1)}-{achado.group(2)}-{achado.group(3)}{achado.group(4)}{achado.group(5)}"


_CONECTIVOS = {"DE", "DA", "DO", "DOS", "DAS", "E"}
# Palavras que só aparecem na continuação do CARGO quando a célula quebra em duas linhas
# ("TECNICO" / "ADMINISTRATIVO"). O que vier antes delas, na linha de baixo, é continuação do NOME.
_CONTINUACAO_DE_CARGO = {"ADMINISTRATIVO", "ADMINISTRATIVA", "PENAL", "AGROPECUARIO", "AGROPECUARIA", "ESTADUAL", "EST", "FISCAL",
                         "TRIBUTARIO", "TRIBUTARIA", "ENFERMAGEM", "EDUCACAO", "BAS", "BASICA", "SUPERIOR", "MEDIO", "NIVEL",
                         "SAUDE", "LABORATORIO", "ESPECIALIZADO", "ESPECIALIZADA", "JUDICIARIO", "CIVIL", "DE", "EM", "I", "II", "III"}
# Começa numa letra isolada, segue com pedaços de 1–2 letras e termina no resto da palavra:
# "T E C N IC O", "A D M IN IS TRATIVO". Um conectivo de nome ("DE", "DO") nunca inicia a sequência.
PAT_LETRAS_ESPACADAS = re.compile(r"(?<![A-Z])[A-Z] (?:[A-Z]{1,2} ){2,}[A-Z]+\b")


def _juntar_letras_espacadas(texto: str) -> str:
    """ "T E C N IC O" (texto justificado letra a letra no PDF) volta a ser "TECNICO"."""
    return PAT_LETRAS_ESPACADAS.sub(lambda m: m.group(0).replace(" ", ""), texto)
PAT_MOBILIARIO_COLADO = re.compile(r"\s*DIARIO\s+OFICIAL\s+JOAO\s+PESSOA\b.*$|\s*\d*\s*JOAO\s+PESSOA\s*-\s*[\w-]+\s*,.*$")


_CLASSES = "ABCDEF"
_ROMANOS = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}
PAT_CLASSES = re.compile(r"(?:^|\s)([A-Z])\s+([A-Z])$")
PAT_CLASSES_COLADAS = re.compile(r"\s([A-Z])([A-Z])$")
# D-19: a coluna "Classe" é uma LETRA (A–F). O OCR lê a letra grande como "<", "«", "aa", "ee"...; a classe de destino
# (última letra isolada) continua legível. A classe anterior só é guardada quando legível: nunca é presumida.
_RUIDO_UM = r"(?:[^\sA-Z0-9]\S*|(?P<dupla>[A-Z])(?P=dupla)|[A-Z]{1,2}[^\sA-Z0-9]\S*)"
_RUIDO_DOIS = r"(?:[^\sA-Z0-9]\S*|[A-Z]{1,2}[^\sA-Z0-9]\S*)"
PAT_CLASSE_DESTINO_ISOLADA = re.compile(
    r"(?:^|\s)(?:(?P<ruido>" + _RUIDO_UM + r"(?:\s+" + _RUIDO_DOIS + r")?)\s+)?(?P<dest>[A-F])$"
)
PAT_NIVEIS_ROMANOS = re.compile(r"(?:^|\s)([IVX]{1,4})\s+([IVX]{1,4})$")
PAT_NIVEIS_NUMERADOS = re.compile(r"(?:^|\s)(NIVEL\s*\d{1,2})\s+(NIVEL\s*\d{1,2})$")
# Progressão HORIZONTAL (mudança de NÍVEL dentro da mesma classe; a VERTICAL muda de CLASSE). Na Polícia Civil o DOE
# publica "NÍVEL 1 NÍVEL 2" (Lei 12.455/2022: 5 níveis, I a V, um por vez). Em tabela dentro de imagem o OCR troca o
# algarismo por letra parecida (DOE 05/09/2026: "NÍVELI NÍVELZ" = 1 → 2, "NÍVEL4 NÍVELS" = 4 → 5).
PAT_NIVEIS_OCR = re.compile(r"(?:^|\s)NIVE[L1I]\s*(?:[-,.=]\s*)?([0-9IZSL])\s+(?:[-,.=]\s+)?NIVE[L1I]\s*(?:[-,.=]\s*)?([0-9IZSL])$")
_DIGITO_DO_OCR = {"I": 1, "L": 1, "Z": 2, "S": 5}
# Matriz de cada PCCR (Portal PCCR da Paraíba, base conferida em 01/12/2026, e as leis-base): Progressão HORIZONTAL muda
# o NÍVEL na mesma classe; VERTICAL muda a CLASSE (mantendo o nível; na Polícia Civil volta ao nível I da classe seguinte).
# Quando o grupo tem subgrupos de tamanhos diferentes, vale o MAIOR (nenhum caso legítimo é marcado). Nível ou classe
# acima do último da matriz não existe: vai para conferir. GPC: 5 classes (4ª a Especial) x I-V (Lei 12.455/2022);
# GAJ: A-E x I-VII (Lei 11.359/2019); MAG: A-E x I-IX (Lei 13.258/2024); AST: A-F x I-VII; ACI: A-G x I-VII.
NIVEL_MAXIMO_POR_GRUPO = {"GPC": 5, "GAJ": 7, "MAG": 9, "AST": 7, "SSA": 7, "SFT": 7, "ANS": 7, "OSPB": 7, "SAT": 7,
                          "ACI": 7, "CEHAP": 7, "DPS": 7, "FAP": 7, "INT": 7, "PPGG": 7, "SEI": 7}
CLASSE_MAXIMA_POR_GRUPO = {"GAJ": "E", "MAG": "E", "AST": "F", "SSA": "D", "SFT": "E", "ANS": "E", "OSPB": "E", "SAT": "E",
                           "ACI": "G", "CEHAP": "C", "DPS": "C", "FAP": "E", "INT": "E", "PPGG": "E", "SEI": "C"}


def _limpar_bordas(texto: str) -> str:
    return re.sub(r"\s+", " ", PAT_BORDA_GRADE.sub(" ", texto)).strip()


def _eh_continuacao_de_cargo(palavra: str) -> bool:
    return palavra in _CONTINUACAO_DE_CARGO or palavra.startswith(
        ("ADMINISTRAT", "TRIBUTARI", "AGROPECUARI", "ENFERMAG", "ESPECIALIZAD", "CONTABILID", "LABORATORI")
    )


_PRENOMES_COLAVEIS = {
    "MARIA", "JOAO", "JOSE", "ANA", "ANNA", "JOANA", "JOANNA", "ANDREA", "ANDREIA", "JULIANA", "HELOISA", "IGOR",
    "PAULO", "PAULA", "PEDRO", "CARLOS", "LUIZ", "LUIS", "MARCOS", "ANTONIO", "FRANCISCO", "FRANCISCA", "ERIKA",
    "ERICA", "CAMILA", "FERNANDA", "FERNANDO", "PATRICIA", "ADRIANA", "ADRIANO", "DANIELA", "DANIELLA", "DANIEL",
    "GABRIELA", "GABRIEL", "RAFAELA", "RAFAEL", "BRUNA", "BRUNO", "LUCIANA", "LUCIANO", "RENATA", "RENATO",
    "ROBERTO", "ROBERTA", "CLAUDIA", "CLAUDIO", "MARCIA", "MARCIO", "SANDRA", "SERGIO", "RICARDO", "RODRIGO",
    "EDUARDO", "THIAGO", "TIAGO", "VITOR", "VICTOR", "JORGE", "CESAR", "VERA", "RITA", "ROSA",
}
_SEGUNDOS_NOMES_COLAVEIS = {
    "CAROLINA", "CLARA", "PAULA", "PAULO", "KARLA", "CARLA", "LUISA", "LUIZA", "EDUARDA", "EDUARDO", "FERNANDA",
    "FERNANDO", "BEATRIZ", "CECILIA", "HELENA", "VITORIA", "GABRIELA", "GABRIEL", "RAFAELA", "RAFAEL", "JULIA",
    "LETICIA", "CRISTINA", "APARECIDA", "SOCORRO", "FATIMA", "AUXILIADORA", "CONCEICAO", "TEREZA", "TERESA",
    "LUCIA", "REGINA", "RITA", "ROSA", "JOSE", "JOAO", "CARLOS", "PEDRO", "HENRIQUE", "MIGUEL", "LUCAS", "MATEUS",
    "MATHEUS", "FELIPE", "FILIPE", "GUILHERME", "GUSTAVO", "ROBERTO", "ROBERTA", "RICARDO", "RODRIGO", "ANTONIO",
    "FRANCISCO", "CESAR", "AUGUSTO", "AFONSO", "ALBERTO", "ALEXANDRE", "ANDRE", "WESLEY", "WESLLEY", "WILSON",
    "WILLIAMS", "WILLIAM", "WALLACE", "JUNIOR", "FILHO", "NETO", "SOBRINHO", "SILVA", "SANTOS", "SOUZA", "SOUSA",
    "OLIVEIRA", "PEREIRA", "LIMA", "COSTA", "FERREIRA", "RODRIGUES", "ALMEIDA", "NASCIMENTO", "CARVALHO", "GOMES",
    "MARTINS", "ARAUJO", "MELO", "MELLO", "BARBOSA", "RIBEIRO", "ALVES", "MONTEIRO", "MENDES", "BARROS", "FREITAS",
    "PINTO", "MOURA", "CAVALCANTE", "CAVALCANTI", "DIAS", "CASTRO", "CAMPOS", "CARDOSO", "TEIXEIRA", "ROCHA",
    "MOREIRA", "CORREIA", "CORREA", "VIEIRA", "MEDEIROS", "DANTAS", "NOBREGA", "LUCENA", "FARIAS", "BATISTA",
    "LOPES", "SOARES", "MIRANDA", "MACEDO", "GUEDES", "BRITO", "RAMOS", "NUNES", "BEZERRA", "ANDRADE", "TAVARES",
    "LEITE", "MACHADO", "BORGES", "MORAIS", "MORAES", "DUARTE", "SANTANA", "AGUIAR", "PONTES", "LINS", "XAVIER",
    "FONSECA", "PESSOA", "VILAR", "FEITOSA", "MARINHO",
}
_NOMES_UNICOS_PRESERVADOS = {
    "ANABELA", "ANALICE", "ANALIA", "ANAMARIA", "MARIALVA", "MARIANGELA", "JOSEFA", "JOSEFINA", "JOSEMAR", "JOSEMIR",
    "JOSEILDO", "JOSEILDA", "JOSEVALDO", "JOSELIA", "JOSELIO", "ROSANGELA", "ROSELANGE", "ELISANGELA", "ELIZANGELA",
    "MARISETE", "FRANCIMARIA", "ALBEMARIA", "LINDOMARIA", "DULCEMARIA", "ROSEMARIA", "MARILENE", "MARIVALDO", "MARIZELIA",
}
PAT_RUIDO_APOS_NOME = re.compile(r"\s+X[I1LTX]{2,4}$")
PAT_RUIDO_FIM_CARGO = re.compile(r"(?:\s+(?:(?:NE|EN)[EIMNRTDL]{2,}|[^\sA-Z0-9]\S*|[A-Z]{1,2}[^\sA-Z0-9]\S*|N(?:\s+P)?))+$")
PAT_MATRICULA_LINHA = re.compile(
    r"(?<![\d/.-])(?!(?<=[A-Z]-))"
    r"(?=[0-9O.]*\d[0-9O.]*\d[0-9O.]*\d[0-9O.]*\d)"
    r"((?<![A-Z])[0-9O]{3}\.[0-9O]{3}-[0-9OX]|(?:\d[0-9O]{2})\.[0-9O]{3}-[0-9OX]"
    r"|(?<![A-Z])[0-9O]{5,7}-[0-9OX]|\d[0-9O]{4,6}-[0-9OX]"
    r"|(?<![A-Z])[0-9O]{6,8}(?![A-Z])|\d[0-9O]{5,7}(?![A-Z])|\d{6,8})"
    r"(?![\d/.-])"
)
PAT_ORGAO_LOTACAO = re.compile(
    r"^(?:SEC\.|SECRETARIA\b|FUND(?:ACAO|\.)|INST(?:ITUTO|\.)|AUTARQUIA\b|CASA\s+CIVIL\b|"
    r"PROCURADORIA\b|CONTROLADORIA\b|DEFENSORIA\b|SUPERINTENDENCIA\b|DIRETORIA\b|DEPARTAMENTO\b|"
    r"UNIVERSIDADE\b|HOSPITAL\b|POLICIA\b|CORPO\s+DE\s+BOMBEIROS\b|GABINETE\b|COMPANHIA\b|AGENCIA\b|"
    r"DETRAN\b|PBPREV\b|EMPAER\b|SUPLAN\b|AESA\b|AGEVISA\b|FUNAD\b|LOTEP\b|CODATA\b|JUCEP\b|"
    r"FAPESQ\b|IDEME\b|PBTUR\b|CAGEPA\b|DOCAS\b|UFPB\b|UEPB\b)"
)
PAT_PROSA_APOS_PROCESSO = re.compile(
    r"^\s*,?\s*(?:QUE\s+TRAMITA\b|E\s+OS\s+CONEXOS\b|ESTA\s+PORTARIA\s+ENTRA\s+EM\s+VIGOR\b|EM\s+TRAMITACAO\b)"
)
PAT_PROSA_ANTES_PROCESSO = re.compile(
    r"\b(?:ATRAVES|AUTOS|TERMOS|CONTIDO|REFERENTE)\s+(?:AO|DO|NO)\s+PROCESSO\s*(?:N[O°.]*)?\s*$"
)
PAT_RODAPE_TABELA = re.compile(
    r"^\W*(?:TOTAL\s+DE\s+(?:PROCESSOS|SERVIDORES|REGISTROS)|TOTAL\s*:|ASSINADO\s+ELETRONICAMENTE|"
    r"DIRETOR\s+EXECUTIVO\s+DE\s+RECURSOS\s+HUMANOS|GERENTE\s+EXECUTIV[OA])\b"
)


def _normalizar_matricula_lida(valor: str) -> str:
    if valor.endswith("-X"):
        return valor[:-2].replace("O", "0") + "-X"
    return valor.replace("O", "0")


def _separar_nomes_colados(servidor: str | None) -> str | None:
    if not servidor:
        return servidor
    partes = []
    for p in servidor.split():
        separado = None
        if len(p) >= 8 and p not in _NOMES_UNICOS_PRESERVADOS:
            for k in range(min(9, len(p) - 4), 2, -1):
                if p[:k] in _PRENOMES_COLAVEIS and p[k:] in _SEGUNDOS_NOMES_COLAVEIS:
                    separado = f"{p[:k]} {p[k:]}"
                    break
        partes.append(separado or p)
    return " ".join(partes)


def _limpar_servidor(servidor: str | None) -> str | None:
    if not servidor:
        return None
    limpo = PAT_RUIDO_APOS_NOME.sub("", servidor).strip(" .-")
    return _separar_nomes_colados(limpo) or None


def _limpar_cargo(cargo: str | None) -> str | None:
    if not cargo:
        return None
    limpo = PAT_RUIDO_FIM_CARGO.sub("", cargo).strip(" .-")
    return limpo or None


def _posicao(valor: str, ordem) -> int | None:
    """Posição ordinal do valor publicado: letra na sequência A–F, algarismo romano ou "NÍVEL n"."""
    if isinstance(ordem, str):
        return ordem.find(valor) + 1 or None
    numero = re.search(r"\d+", valor)
    return int(numero.group(0)) if numero else ordem.get(valor)


_ROMANO_POR_NUMERO = {n: r for r, n in _ROMANOS.items()}


def _nivel_em_romano(valor: str) -> str:
    """D-22 (29/11/2026): a Progressão Horizontal aparece em algarismos romanos. "NIVEL 4" = "IV" (1 a 10); o que já é
    romano, ou não tem equivalente, fica como foi lido."""
    m = re.fullmatch(r"NIVEL\s*(\d{1,2})", valor.strip())
    return _ROMANO_POR_NUMERO.get(int(m.group(1)), valor) if m else valor


def _observar_evolucao(anterior: str, posterior: str, ordem) -> list[str]:
    """Observações sobre a evolução PUBLICADA. Nunca altera o valor: salto (A→E), regressão ou valor fora da
    faixa ficam registrados como foram lidos, para conferência."""
    a, p = _posicao(anterior, ordem), _posicao(posterior, ordem)
    if a is None or p is None:
        return [f"valor fora da faixa esperada ({anterior} → {posterior}); mantido como publicado"]
    if ordem is _CLASSES and p != a:
        # Regra da GEDIV (03/12/2026): na VERTICAL a pessoa vai de uma classe para QUALQUER outra, conforme o curso ou a
        # titulação ("do A para o B, do A para o C, do C para o B"). Salto e volta não são erro.
        return []
    if p <= a:
        return [f"evolução sem avanço ({anterior} → {posterior}); mantida como publicada, conferir no PDF"]
    if p - a > 1:
        return [f"salto de {p - a} posições ({anterior} → {posterior}); mantido como publicado"]
    return []


def _evolucao(cauda: str, eixo, modalidade, subcategoria) -> tuple[str, dict]:
    """Dados expressamente publicados no fim da linha: classe (Progressão VERTICAL, letras A–F), nível (Progressão
    HORIZONTAL, algarismos romanos ou "NÍVEL n") e dias/períodos (Tempo de Serviço).
    Devolve (o que sobrou antes desses dados, detalhe). Nada é deduzido nem corrigido: classe e nível ficam em
    campos distintos, com o valor como publicado; formato trocado (nível numa vertical, classe numa horizontal),
    salto ou regressão geram observação, nunca conversão."""
    cauda = re.sub(r"\s+", " ", re.sub(r"[$%*|¦│┃\[\]!]+", " ", cauda)).strip()
    if eixo == C.PROGRESSAO:
        classes = PAT_CLASSES.search(cauda)
        niveis = PAT_NIVEIS_NUMERADOS.search(cauda) or PAT_NIVEIS_ROMANOS.search(cauda)
        if modalidade == C.VERTICAL:
            if classes and (classes.group(1) in _CLASSES or classes.group(2) in _CLASSES) and not (niveis and niveis.start() <= classes.start()):
                a, p = classes.group(1), classes.group(2)
                detalhe = {"classe_anterior": a, "classe_posterior": p}
                observacoes = _observar_evolucao(a, p, _CLASSES)
                return cauda[:classes.start()].strip(), {**detalhe, **({"observacoes": observacoes} if observacoes else {})}
            m = PAT_CLASSES_COLADAS.search(cauda)
            # Coladas, as DUAS letras precisam ser classes: "PROFESSOR DE EDUCACAO AS" é o fim de "BAS" (cargo) com o
            # B perdido no OCR, não "A → S" (conferência 03/12/2026, Resenha 165/2026 e vizinhas).
            if m and m.group(1) in _CLASSES and m.group(2) in _CLASSES and not niveis:
                return cauda[:m.start()].strip(), {"classe_anterior": m.group(1), "classe_posterior": m.group(2),
                                                   "observacao": f"classes lidas coladas: {m.group(1)}{m.group(2)}"}
            if niveis:
                return cauda[:niveis.start()].strip(), {"evolucao_lida": f"{niveis.group(1)} {niveis.group(2)}",
                                                        "observacoes": ["progressão VERTICAL publicada com níveis, não classes; "
                                                                        "não convertido, conferir no PDF"]}
            iso = PAT_CLASSE_DESTINO_ISOLADA.search(cauda)
            if iso and cauda[:iso.start()].strip():
                lido = f" (OCR leu '{iso.group('ruido')}')" if iso.group("ruido") else ""
                return cauda[:iso.start()].strip(), {"classe_posterior": iso.group("dest"), "classe_anterior_nao_lida": True,
                                                     "observacoes": [f"classe anterior não lida{lido}; classe de destino {iso.group('dest')}; conferir no PDF"]}
        elif modalidade == C.HORIZONTAL:
            if niveis:
                # "NÍVEL3" e "NÍVEL 3" (o OCR às vezes perde o espaço) são a mesma grafia: guardada como "NIVEL 3".
                bruto = tuple(re.sub(r"^NIVEL\s*", "NIVEL ", v) for v in (niveis.group(1), niveis.group(2)))
                a, p = (_nivel_em_romano(v) for v in bruto)
                detalhe = {"nivel_anterior": a, "nivel_atual": p}
                if (a, p) != bruto:
                    detalhe["nivel_publicado"] = f"{bruto[0]} → {bruto[1]}"        # o texto como saiu no DOE
                observacoes = _observar_evolucao(a, p, _ROMANOS)
                return cauda[:niveis.start()].strip(), {**detalhe, **({"observacoes": observacoes} if observacoes else {})}
            ocr = PAT_NIVEIS_OCR.search(cauda)
            if ocr:
                # Só aceita a troca letra→algarismo quando o resultado é o nível SEGUINTE (n → n+1, 1 a 10), que é como a
                # progressão horizontal anda; qualquer outra leitura ("NÍVEL3 NÍVELS", "NÍVEL?") continua para conferir.
                lido = [int(g) if g.isdigit() else _DIGITO_DO_OCR[g] for g in ocr.groups()]
                if 1 <= lido[0] <= 10 and lido[1] == lido[0] + 1:
                    a, p = (_ROMANO_POR_NUMERO[n] for n in lido)
                    return cauda[:ocr.start()].strip(), {
                        "nivel_anterior": a, "nivel_atual": p, "nivel_publicado": f"NIVEL {lido[0]} → NIVEL {lido[1]}",
                        "observacoes": [f"algarismo lido pelo OCR como letra ('{ocr.group(0).strip()}'); "
                                        f"confirmado por ser o nível seguinte"]}
            if classes and classes.group(1) in _CLASSES and classes.group(2) in _CLASSES:
                return cauda[:classes.start()].strip(), {"evolucao_lida": f"{classes.group(1)} {classes.group(2)}",
                                                         "observacoes": ["progressão HORIZONTAL publicada com classes, não níveis; "
                                                                         "não convertido, conferir no PDF"]}
        return cauda, {}
    m = re.search(
        r"(?=[\dO]*\d)([0-9O]{1,4})\s+([0-3O][0-9O]/[01O][0-9O]/(?:19|2[0O])[0-9O]{2})\s+([0-3O][0-9O]/[01O][0-9O]/(?:19|2[0O])[0-9O]{2})",
        cauda,
    )
    if m:
        return cauda[:m.start()].strip(), {
            "dias": int(m.group(1).replace("O", "0")),
            "periodo_inicial": m.group(2).replace("O", "0"),
            "periodo_final": m.group(3).replace("O", "0"),
        }
    if subcategoria == "TS-01":
        m = re.search(r"([0-9O.]+)\s+([0-9O.]+)\s+([0-9O.]+)\s+([0-9O.]+)$", cauda)
        if m and any(any(c.isdigit() for c in g) for g in m.groups()):
            dias = [int(v.replace("O", "0").replace(".", "")) for v in m.groups()]
            return cauda[:m.start()].strip(), dict(zip(("dias_privada", "dias_federal", "dias_estadual", "dias_municipal"), dias))
    if subcategoria == "ABONO_PERMANENCIA":
        m = re.search(r"(?:^|\s)(\d{1,5}/20\d{2})$", cauda)
        if m:
            return cauda[:m.start()].strip(), {"ato_abono": m.group(1)}
    return cauda, {}


@dataclass
class _Marco:
    """Onde começa uma decisão numa linha do ato: pelo processo reconhecido ou, sem ele, pela matrícula."""
    inicio: int
    fim: int
    processo: str | None
    lido: str | None = None        # grafia publicada de um processo que não fecha o padrão


# Linha de tabela sem processo reconhecido (Etapa 05.3.4): começa (opcionalmente depois de um processo com grafia
# defeituosa) pela matrícula e segue com o nome. A decisão é registrada com o processo AUSENTE, nunca presumido.
PAT_LINHA_SEM_PROCESSO = re.compile(r"^(?P<lido>[A-Z0-9]{2,6}\s*-\s*(?:PSE|PRC|OFI)\b\S*\s+)?"
                                    r"(?P<mat>\d{3}\.\d{3}-\d|\d{5,7}-\d)\s+(?=[A-Z][A-Z .'-]{4,})")


PAT_CABECALHO_NOME_ANTES_DO_PROCESSO = re.compile(r"^\W*N[O°º]?\W*\s+NOME\s+MATRICULA\b.*\bPROCESSO\b")
PAT_LINHA_NOME_ANTES_DO_PROCESSO = re.compile(
    r"^(?:(?:IN)?DEFERID[OA]S?\s+)?(?:\d{1,3}\s+)?(?P<nome>[A-Z][A-Z .'-]{4,80}?)\s+"
    r"(?P<mat>\d{3}\.(?:\d{3}|\*{3})-[\dX*]|\d{5,7}-[\dX]|\d{2,3}\*{3,5}(?:-\*)?|\d{6,8})"
    r"(?:\s+(?P<parecer>PARECER\b.*))?$")


def _nivel_na_ordem_do_cabecalho(detalhe: dict) -> dict:
    """Cabeçalho "Atual Ant.": o primeiro nível lido é o atual. Troca os dois campos e refaz as observações; o texto
    como saiu no DOE fica em "nivel_publicado"."""
    lido_1, lido_2 = detalhe["nivel_anterior"], detalhe["nivel_atual"]
    novo = {k: v for k, v in detalhe.items() if k not in ("nivel_anterior", "nivel_atual", "observacoes")}
    novo["nivel_anterior"], novo["nivel_atual"] = lido_2, lido_1
    novo.setdefault("nivel_publicado", f"{lido_1} {lido_2}")
    observacoes = _observar_evolucao(lido_2, lido_1, _ROMANOS)
    observacoes.append("cabeçalho da tabela publica o nível atual antes do anterior; lido na ordem do cabeçalho")
    novo["observacoes"] = observacoes
    return novo


def _marcos_da_linha(norm: str) -> list[_Marco]:
    marcos = [
        _Marco(m.start(), m.end(), _processo(m))
        for m in PAT_PROCESSO.finditer(norm)
        if not PAT_PROSA_APOS_PROCESSO.match(norm[m.end():]) and not PAT_PROSA_ANTES_PROCESSO.search(norm[:m.start()])
    ]
    if marcos:
        return marcos
    sem = PAT_LINHA_SEM_PROCESSO.match(norm)
    if sem:
        lido = sem.group("lido").strip() if sem.group("lido") else None
        return [_Marco(0, sem.start("mat"), None, lido)]
    return []


def _titulo_de_merito(norm: str) -> str | None:
    achado = PAT_TITULO_MERITO.match(norm)
    return ("INDEFERIDO" if achado.group(1) else "DEFERIDO") if achado else None


def _decisoes(ato: Ato, corpo: list[Linha], chave_arquivo: str) -> list[Decisao]:
    marcos = [(i, m) for i, linha in enumerate(corpo) if i > 0 or not _resenha_no_cabecalho(linha.norm)
              for m in _marcos_da_linha(linha.norm)]
    # Linhas sem processo só contam DEPOIS da primeira linha com processo, ou num ato sem nenhum processo
    # reconhecido (assim o texto corrido do preâmbulo nunca vira decisão).
    primeira_com_processo = next((i for i, m in marcos if m.processo), None)
    marcos = [(i, m) for i, m in marcos if m.processo or primeira_com_processo is None or i > primeira_com_processo]
    # Mérito por bloco (Etapa 05.3.4): numa resenha mista, "DEFERIDOS:" / "INDEFERIDOS:" valem para as linhas abaixo
    # até o próximo título; a decisão nunca herda o resultado de outro bloco nem o do ato inteiro misto.
    bloco, titulos = {}, {}
    atual = None
    for i, linha in enumerate(corpo):
        titulo = _titulo_de_merito(linha.norm)
        if titulo:
            atual = titulos[i] = titulo
        bloco[i] = atual
    preambulo_tabela = " ".join(l.norm for l in corpo[:marcos[0][0]]) if marcos else ""
    misto = PAT_MERITO.search(preambulo_tabela) and ato.resultado == "NAO_INFORMADO"
    # Conferência 03/12/2026: há resenhas de Progressão Horizontal cujo cabeçalho publica "Atual" ANTES de "Ant."
    # (Resenha 506/2026: "... Cargo Atual Ant." e a linha "II I" = de I para II). Só o cabeçalho da tabela (as duas
    # linhas logo acima da primeira decisão) decide a ordem; o texto corrido do preâmbulo nunca.
    cabecalho_tabela = " ".join(l.norm for l in corpo[max(0, marcos[0][0] - 2):marcos[0][0] + 1]) if marcos else ""
    nivel_atual_primeiro = (ato.eixo == C.PROGRESSAO and ato.modalidade == C.HORIZONTAL
                            and re.search(r"\bATUAL\b[^A-Z]{0,6}(?:NIV\w*[^A-Z]{0,4})?\bANT\b", cabecalho_tabela))
    # Conferência 03/12/2026: listas de Abono de Permanência da FUNDAC ("Nº NOME MATRÍCULA Nº PARECER/PROCESSO
    # SITUAÇÃO"). O processo vem DEPOIS do nome; sem isto o nome ficava vazio ou com a palavra "DEFERIDO".
    linha_cabecalho_nome_antes = next((k for k, l in enumerate(corpo[:marcos[0][0] + 1])
                                       if PAT_CABECALHO_NOME_ANTES_DO_PROCESSO.search(l.norm)), None) if marcos else None
    decisoes, repeticoes = [], {}
    for n, (i, achado) in enumerate(marcos):
        linha = corpo[i]
        proxima_linha = marcos[n + 1][0] if n + 1 < len(marcos) else len(corpo)
        mesma_linha = n + 1 < len(marcos) and marcos[n + 1][0] == i
        primeira = linha.norm[achado.fim:marcos[n + 1][1].inicio if mesma_linha else None]
        primeira = re.sub(r"\s+", " ", PAT_MOBILIARIO_COLADO.sub("", primeira)).strip()
        continuacao, ambigua = [], False
        for j in range(i + 1, proxima_linha if not mesma_linha else i + 1):
            if MARCA_AMBIGUA in corpo[j].norm:
                ambigua = True          # fragmento que a leitura não soube atribuir: não é colado a esta pessoa
                break
            if (len(continuacao) >= 4 or PAT_PUBLIQUE.match(corpo[j].norm) or PAT_CABECALHO_UNIDADE.match(corpo[j].norm)
                    or PAT_RODAPE_TABELA.match(corpo[j].norm) or PAT_PORTARIA_VIZINHA.search(corpo[j].norm)
                    or re.match(r"^\W*(?:REPUBLICAD|PUBLICAD)", corpo[j].norm) or j in titulos):
                break
            continuacao.append(corpo[j].norm)
        nome_antes = None
        if linha_cabecalho_nome_antes is not None:
            inicio_bloco = marcos[n - 1][0] + 1 if n else linha_cabecalho_nome_antes + 1
            if n and marcos[n - 1][0] == i:
                inicio_bloco = i
            pedacos = [corpo[k].norm for k in range(inicio_bloco, i)]
            inicio_na_linha = marcos[n - 1][1].fim if n and marcos[n - 1][0] == i else 0
            pedacos.append(linha.norm[inicio_na_linha:achado.inicio])
            nome_antes = PAT_LINHA_NOME_ANTES_DO_PROCESSO.match(re.sub(r"\s+", " ", " ".join(pedacos)).strip())
            continuacao = []            # a linha de baixo já é a próxima pessoa
        acima_ambigua = i > 0 and MARCA_AMBIGUA in corpo[i - 1].norm
        antes = linha.norm[:achado.inicio].strip() if not (n and marcos[n - 1][0] == i) else ""
        lotacao = antes if 3 <= len(antes) <= 60 and not PAT_MERITO.search(antes) and "PROCESSO" not in antes else None

        # A linha do processo é lida primeiro; as linhas de continuação (células quebradas) só completam o que faltar.
        matricula = servidor = cargo = separacao_duvidosa = None
        detalhe: dict = {}
        resto = _limpar_bordas(primeira if primeira else " ".join(continuacao))
        usou_continuacao = not primeira and bool(continuacao)
        m = PAT_MATRICULA_LINHA.search(resto)
        if m:
            antes_mat = resto[:m.start()].strip(" .,-")
            depois_mat = resto[m.end():].strip(" .,-")
            if m.start() < 12:
                matricula = _normalizar_matricula_lida(m.group(1))
                if antes_mat and not lotacao and re.fullmatch(r"[A-Z.]{2,10}", antes_mat):
                    lotacao = antes_mat
                resto = depois_mat
            elif PAT_ORGAO_LOTACAO.match(antes_mat) and len(antes_mat) <= 60:
                if not lotacao:
                    lotacao = antes_mat
                matricula = _normalizar_matricula_lida(m.group(1))
                resto = depois_mat
        resto, detalhe = _evolucao(resto, ato.eixo, ato.modalidade, ato.subcategoria)
        # Etapa 05.3.5: traço vertical da grade da tabela lido como caractere ("| NOME") não faz parte do nome. Sem
        # isto, nome e cargo ficavam vazios em todas as linhas da tabela (resenha 570/2026, DOE de 07/11/2026).
        resto = _limpar_bordas(PAT_TRACO_DA_GRADE.sub(" ", resto))
        resto = re.sub(r"^[\s.,;:/\-«»<>'\"`´~^]+", "", resto)
        resto = _juntar_letras_espacadas(resto)
        nome = PAT_NOME.match(resto)
        if nome:
            servidor = _limpar_servidor(nome.group(1))
            cauda = resto[nome.end():].strip()
            lot = re.match(r"^(SEC\.[A-Z. ]{3,50}|SECRETARIA [A-Z ]{3,60})$", cauda)
            if lot and not lotacao:
                lotacao = lot.group(1).strip()
            else:
                cargo = _limpar_cargo(cauda)
            if cargo is None and not lot and servidor:
                sem_inicial = next((m for m in PAT_CARGO_SEM_INICIAL.finditer(servidor) if len(servidor[:m.start()].split()) >= 2), None)
                if sem_inicial:
                    servidor, cargo = _limpar_servidor(servidor[:sem_inicial.start()]), _limpar_cargo(servidor[sem_inicial.start():])
                    separacao_duvidosa = "cargo reconhecido com a primeira letra faltando na leitura; guardado como lido, conferir no PDF"
                elif len(servidor.split()) > MAX_PALAVRAS_NOME:
                    separacao_duvidosa = f"nome com {len(servidor.split())} palavras e nenhum cargo separado; o cargo pode estar junto, conferir no PDF"
        if continuacao and not usou_continuacao:
            cont0 = _limpar_bordas(continuacao[0])
            if not matricula:
                m_cont = PAT_MATRICULA_LINHA.search(cont0)
                if m_cont and m_cont.start() < 12:
                    matricula = _normalizar_matricula_lida(m_cont.group(1))
                    cont0 = cont0[m_cont.end():].strip(" .,-")
            if not detalhe:                               # classe, nível ou dias podem ter ficado na linha seguinte
                cont0_sem_ev, detalhe = _evolucao(" ".join([resto, cont0]).strip(), ato.eixo, ato.modalidade, ato.subcategoria)
                if detalhe:
                    prefixo_resto = f"{resto} " if resto else ""
                    cont0 = cont0_sem_ev[len(prefixo_resto):].strip() if cont0_sem_ev.startswith(prefixo_resto) else _evolucao(cont0, ato.eixo, ato.modalidade, ato.subcategoria)[0]
            else:
                cont0, _ = _evolucao(cont0, ato.eixo, ato.modalidade, ato.subcategoria)
            abaixo = _juntar_letras_espacadas(cont0).split()
            corte = len(abaixo)
            while corte and _eh_continuacao_de_cargo(abaixo[corte - 1]):
                corte -= 1
            if servidor and cargo and 0 < corte < len(abaixo) and all(re.fullmatch(r"[A-Z'.-]+", p) for p in abaixo[:corte]):
                # "NOME ... DOS | TECNICO | A E" na linha do processo e "SANTOS ADMINISTRATIVO" na de baixo
                servidor = _limpar_servidor(f"{servidor} {' '.join(abaixo[:corte])}")
                cargo = _limpar_cargo(f"{cargo} {' '.join(abaixo[corte:])}")
            elif servidor and cargo and corte == 0:
                cargo = _limpar_cargo(f"{cargo} {' '.join(abaixo)}")
            elif servidor and len(abaixo) == 1 and abaixo[0] in _AGNOMES and servidor.split()[-1] not in _AGNOMES:
                servidor = _limpar_servidor(f"{servidor} {abaixo[0]}")       # "... DE OLIVEIRA" + "NETO" que desceu de linha
            elif servidor and servidor.split()[-1] in _CONECTIVOS and abaixo:
                servidor = _limpar_servidor(f"{servidor} {abaixo[0]}")       # "... DOS" + sobrenome que desceu de linha
            # Etapa 05.3.5: vale para os dois eixos. Em tabela que a leitura não reconheceu pela geometria (nenhuma
            # linha com três células), a linha de baixo chega aqui solta; a decisão fica sinalizada para conferência.
            detalhe = {**detalhe, "linha_quebrada": "nome e cargo podem continuar na linha seguinte; conferir no PDF"
                       if ato.eixo == C.PROGRESSAO else "há texto na linha seguinte que pode pertencer a esta decisão; conferir no PDF"}
        if linha_cabecalho_nome_antes is not None:
            if nome_antes:
                servidor = _limpar_servidor(nome_antes.group("nome"))
                matricula = _normalizar_matricula_lida(nome_antes.group("mat")) if "*" not in nome_antes.group("mat") else nome_antes.group("mat")
                parecer = re.sub(r"\s*/\s*", "/", (nome_antes.group("parecer") or "").strip())
                detalhe = {k: v for k, v in detalhe.items() if k != "linha_quebrada"}
                if parecer:
                    detalhe["parecer"] = parecer
            else:
                servidor = matricula = None
                separacao_duvidosa = "lista com o nome antes do processo e linha fora do padrão; nome e matrícula não lidos, conferir no PDF"
            cargo = lotacao = None
        # Conferência 03/12/2026 (Resenha 455/2026, DOE 19/08): célula do nome centralizada na linha da tabela, com o
        # nome partido por hífen ACIMA da linha do processo ("ERICO DJAN CORTE DE ALEN-") e o fim ABAIXO dela ("CAR").
        # Só o hífen no fim da linha de cima garante que a palavra continua embaixo; sem ele nada é juntado.
        nome_partido = None
        if (not servidor and linha_cabecalho_nome_antes is None and i > 0 and continuacao
                and not (n and marcos[n - 1][0] >= i - 1)):
            acima = _limpar_bordas(corpo[i - 1].norm).strip()
            abaixo_nome = _limpar_bordas(continuacao[0]).strip()
            if (re.fullmatch(r"[A-Z][A-Z .']{3,80}[A-Z]-", acima) and re.fullmatch(r"[A-Z]{2,20}", abaixo_nome)
                    and not re.search(r"\b(?:PROCESSO|NOME|MATRICULA|CARGO|LOTACAO|PARECER|DESPACHO)\b", acima)):
                nome_partido = servidor = _limpar_servidor(acima[:-1] + abaixo_nome)
                detalhe = {k: v for k, v in detalhe.items() if k != "linha_quebrada"}
        if nivel_atual_primeiro and "nivel_anterior" in detalhe:
            detalhe = _nivel_na_ordem_do_cabecalho(detalhe)
        nivel_ilegivel = None
        if ato.eixo == C.PROGRESSAO and not any(k in detalhe for k in ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior")):
            # DOE 05/09/2026, p. 4 (tabelas em figura): "NIVELI NIVELZ", "NIVEL? NIVEL3". O nível foi publicado, mas o OCR
            # trocou dígitos por letras. Nada é adivinhado: o resto sai do cargo e do nome, e a decisão fica para conferir.
            for campo in ("cargo", "servidor"):
                valor = cargo if campo == "cargo" else servidor
                achado_nivel = PAT_NIVEL_LIDO_COM_FALHA.search(valor or "")
                if achado_nivel:
                    nivel_ilegivel = (nivel_ilegivel or "") + valor[achado_nivel.start():].strip() + " "
                    limpo = valor[:achado_nivel.start()].strip() or None
                    if campo == "cargo":
                        cargo = _limpar_cargo(limpo) if limpo else None
                    else:
                        servidor = _limpar_servidor(limpo) if limpo else None
        pendencias = []
        maximo = NIVEL_MAXIMO_POR_GRUPO.get(ato.grupo or "")
        if maximo and any(_ROMANOS.get(detalhe.get(k) or "", 0) > maximo for k in ("nivel_anterior", "nivel_atual")):
            pendencias.append(f"nível acima do último do PCCR do grupo {ato.grupo} ({_ROMANO_POR_NUMERO[maximo]}); conferir no PDF")
        if ato.modalidade == C.HORIZONTAL and detalhe.get("nivel_anterior") in _ROMANOS and detalhe.get("nivel_atual") in _ROMANOS \
                and _ROMANOS[detalhe["nivel_atual"]] != _ROMANOS[detalhe["nivel_anterior"]] + 1:
            # Regra da GEDIV (03/12/2026): "os níveis só vão de 1 para 2 na progressão horizontal" (um nível por vez).
            pendencias.append(f"progressão horizontal sobe um nível por vez, mas foi lido {detalhe['nivel_anterior']} → "
                              f"{detalhe['nivel_atual']}; conferir no PDF")
        ultima_classe = CLASSE_MAXIMA_POR_GRUPO.get(ato.grupo or "")
        if ultima_classe and any(len(detalhe.get(k) or "") == 1 and detalhe[k] > ultima_classe
                                 for k in ("classe_anterior", "classe_posterior")):
            pendencias.append(f"classe acima da última do PCCR do grupo {ato.grupo} ({ultima_classe}); conferir no PDF")
        if nivel_ilegivel:
            pendencias.append(f"nível publicado, mas lido com falha (\"{nivel_ilegivel.strip()[:40]}\"); conferir no PDF")
        if nome_partido:
            pendencias.append("nome lido em duas linhas, acima e abaixo da linha do processo (palavra partida por hífen); conferir no PDF")
        if achado.processo is None:
            pendencias.append("processo não reconhecido na linha; registrado como ausente, sem número presumido"
                              + (f" (grafia publicada: {achado.lido})" if achado.lido else ""))
        if separacao_duvidosa:
            pendencias.append(separacao_duvidosa)
        if ambigua or acima_ambigua:
            pendencias.append("linha de tabela vizinha sem atribuição segura; nome, cargo ou evolução podem estar incompletos")
        texto_da_linha = " ".join([primeira] + continuacao)
        proprio = _merito(texto_da_linha) if PAT_MERITO.search(texto_da_linha) else None
        resultado = proprio or bloco.get(i) or ato.resultado
        if not proprio and not bloco.get(i) and misto:
            pendencias.append("resultado misto no ato (deferimento e indeferimento); resultado desta decisão não identificado")
        if proprio is None and bloco.get(i):
            detalhe = {**detalhe, "resultado_do_bloco": bloco[i]}
        processo = achado.processo
        anterior = decisoes[-1] if decisoes else None
        if (anterior and anterior.pagina != linha.pagina and anterior.processo == processo and anterior.matricula == matricula
                and anterior.servidor == servidor and (processo or matricula)):
            # A mesma linha repetida no alto da página seguinte (continuação): contada uma vez.
            anterior.detalhe.setdefault("pendencias", []).append(
                f"linha repetida na continuação (p. {linha.pagina}); contada uma vez, conferir no PDF")
            continue
        if pendencias:
            detalhe = {**detalhe, "pendencias": pendencias}
        chave = processo or f"SEM_PROCESSO:{matricula or ''}"
        ordem = repeticoes[chave] = repeticoes.get(chave, 0) + 1
        trecho = " ⏎ ".join(l.texto for l in corpo[i:i + 1 + len(continuacao)])[:400]
        decisoes.append(Decisao(_id(chave_arquivo, ato.id, chave if processo is None else processo, ordem), ato.id, linha.pagina,
                                processo, servidor, matricula, lotacao, cargo, detalhe, resultado, trecho))
    if ato.eixo == C.PROGRESSAO and decisoes:
        # Se a maior parte das linhas do ato traz a evolução (nível ou classe), a linha que veio sem ela perdeu-a na leitura.
        campos = ("nivel_anterior", "nivel_atual", "classe_anterior", "classe_posterior")
        com_evolucao = sum(any(k in d.detalhe for k in campos) for d in decisoes)
        if com_evolucao * 2 >= len(decisoes):
            for d in decisoes:
                if not any(k in d.detalhe for k in campos) and not any("nível publicado" in p for p in d.detalhe.get("pendencias", [])):
                    d.detalhe = {**d.detalhe, "pendencias": [*d.detalhe.get("pendencias", []),
                                 "evolução (nível ou classe) não lida nesta linha, embora o ato a publique; conferir no PDF"]}
    return decisoes


PAT_PROGRESSAO_COMPACTA = re.compile(r"PROGRESSAO(?:FUNCIONAL|HORIZONTAL|VERTICAL)")


def _variantes_do_preambulo(preambulo: str) -> list[tuple[str, str]]:
    """Formas do preâmbulo em que o ASSUNTO é procurado, nesta ordem (a primeira que identificar um eixo vale):
    1. o texto como foi lido;
    2. com letras espaçadas reunidas ("D E S A V E R B A Ç Ã O" — DOE 04/11/2026, resenha 543);
    3. compacto, sem espaços ("LICENÇAPARATRATAR" — palavras coladas pela extração, DOE 04/11/2026, resenha 540)."""
    juntado = _juntar_letras_espacadas(preambulo)
    variantes = [("original", preambulo)]
    if juntado != preambulo:
        variantes.append(("letras_reunidas", juntado))
    variantes.append(("compacto", C.compactar(preambulo)))
    return variantes


def _tema(preambulo: str) -> dict:
    tema = dict(eixo=None, modalidade=None, condicao=None, grupo=None, grupo_expressao=None, subcategoria=None,
                candidato=None, pendencias=[])
    incompleto = None
    for forma, texto in _variantes_do_preambulo(preambulo):
        compacto = forma == "compacto"
        if (PAT_PROGRESSAO_COMPACTA if compacto else PAT_PROGRESSAO).search(texto):
            return _tema_progressao(tema, preambulo, texto, forma)
        sub, pendencia = C.avaliar_subcategoria(texto, compacto=compacto)
        if sub:
            tema["eixo"], tema["subcategoria"] = C.TEMPO, sub
            if forma != "original":
                tema["pendencias"].append(f"assunto identificado com texto reconstituído ({forma}); conferir a leitura no PDF")
            return tema
        incompleto = incompleto or pendencia
    if incompleto:
        # Assunto específico sem o seu requisito (TS-04 sem interesses particulares, TS-06 sem tempo de serviço): o ato
        # é de Tempo de Serviço, o assunto fica em branco para a gerência; nunca vai para o assunto genérico vizinho.
        tema["eixo"] = C.TEMPO
        tema["pendencias"].append(incompleto)
        return tema
    for nome, padrao in C.CONCEITOS_CANDIDATOS:
        if re.search(padrao, preambulo):
            tema["candidato"] = nome
            break
    return tema


def _tema_progressao(tema: dict, preambulo: str, texto: str, forma: str) -> dict:
    """Progressão Funcional. A modalidade é procurada no texto em que o eixo foi achado; grupo e condição,
    no preâmbulo como foi lido (os padrões de grupo dependem dos limites de palavra)."""
    tema["eixo"] = C.PROGRESSAO
    if forma != "original":
        tema["pendencias"].append(f"assunto identificado com texto reconstituído ({forma}); conferir a leitura no PDF")
    h, v = "HORIZONTAL" in texto, "VERTICAL" in texto
    if h != v:
        tema["modalidade"] = C.HORIZONTAL if h else C.VERTICAL
    else:
        tema["pendencias"].append("modalidade da progressão não identificada de forma inequívoca")
    tema["condicao"] = C.identificar_condicao(preambulo)
    # Etapa 05.3.4: dois grupos no mesmo ato não são resolvidos pela ordem dos padrões (ver catalogo.avaliar_grupo).
    tema["grupo"], tema["grupo_expressao"], pendencia = C.avaliar_grupo(preambulo)
    if not tema["grupo"]:
        tema["pendencias"].append(pendencia or "grupo do PCCR não informado ou não reconhecido")
    return tema


def classificar(paginas, chave_arquivo: str = "") -> Resultado:
    """paginas: sequência de (número da página, texto). chave_arquivo: SHA-256 do PDF, para ids estáveis."""
    linhas = _linhas(paginas)
    resultado = Resultado()
    ids_usados: dict[str, int] = {}
    inicios = _inicios(linhas)
    cobertas: set[int] = set()            # linhas dentro de resenhas/portarias: "Lei nº ..." ali é citação, não ato normativo
    for n, (inicio, tipo, marco) in enumerate(inicios):
        proximo = inicios[n + 1][0] if n + 1 < len(inicios) else len(linhas)
        fim, pendencia = _fim(linhas, inicio, marco, proximo, tipo)
        cobertas.update(range(inicio, fim))
        corpo = linhas[inicio:fim]
        norm = " ".join(l.norm for l in corpo)
        cabecalho = _resenha_no_cabecalho(linhas[marco].norm) if tipo == "RESENHA" else _portaria_no_cabecalho(linhas[marco].norm)
        numero = f"{int(cabecalho.group(1))}/{cabecalho.group(2)}"
        sufixo = re.sub(r"\s+", "", cabecalho.group(3)) or None

        gediv = PAT_GEDIV.search(norm)
        outra_sigla = bool(sufixo and re.search(r"[-/](?!DEREH\b|GS\b|SEAD\b|SAD\b|GEDIV\b)[A-Z]{3,10}", sufixo))
        primeiro = PAT_PROCESSO.search(norm)
        preambulo = norm[:primeiro.start()] if primeiro else norm[:1500]
        tema = _tema(preambulo)
        cauda = _cauda_do_ato(linhas, fim, proximo)
        regiao = " ".join([preambulo[:300], *(l.norm for l in corpo[-8:]), cauda])      # título do ato + logo abaixo da tabela
        natureza, subtipo = _natureza_ato(norm, regiao)
        pagina = linhas[marco].pagina
        titulo = f"{'Resenha' if tipo == 'RESENHA' else 'Portaria'} nº {numero}"

        def excluir(motivo: str, expressao: str, vinculo_ato: str) -> None:
            resultado.fora_escopo.append(ForaEscopo(_id(chave_arquivo, "FORA_ESCOPO", tipo, numero, pagina), tipo, numero, pagina,
                                                    titulo, motivo, expressao[:120], vinculo_ato))

        if not gediv:
            dereh = PAT_DEREH.search(norm)
            outra_gerencia = outra_sigla or PAT_OUTRA_GERENCIA.search(norm)
            if outra_gerencia or not dereh:
                if tema["eixo"]:
                    resultado.descartados += 1
                if outra_gerencia and dereh:
                    # Ato da estrutura da SEAD/DEREH atribuído a outra gerência: registrado para não reaparecer.
                    expressao = sufixo if outra_sigla else PAT_OUTRA_GERENCIA.search(norm).group(0)
                    excluir(EX.OUTRA_GERENCIA, expressao, NAO_EXPRESSO)
                continue
            if not tema["eixo"]:
                exclusao = EX.motivo_de_exclusao(preambulo)
                if exclusao:                              # licença-saúde ou vacância sob a DEREH
                    excluir(*exclusao, NAO_EXPRESSO)
                    continue
            if tipo == "PORTARIA" and natureza == C.ORIGINAL:
                pass                                      # portaria da DEREH: vai para "Outras publicações" (abaixo)
            elif not tema["eixo"] and natureza == C.ORIGINAL:
                continue                                  # ato da DEREH sem tema dos dois eixos: fora do escopo
            elif not tema["eixo"] and not (PAT_PROGRESSAO.search(norm) or C.identificar_subcategoria(norm)):
                continue
        vinculo = EXPRESSO if gediv else NAO_EXPRESSO
        trecho = " ".join(l.texto for l in corpo)

        if not tema["eixo"]:
            exclusao = EX.motivo_de_exclusao(preambulo)
            if exclusao:                                  # licença-saúde ou vacância, mesmo com a GEDIV no cabeçalho
                excluir(*exclusao, vinculo)
                continue

        if tipo == "PORTARIA" and natureza == C.ORIGINAL:
            # Etapa 05.3.4: toda portaria relacionada (GEDIV expressa, ou só DEREH) tem destino: "Outras publicações".
            # Portaria com assunto de um dos eixos NÃO vira decisão de progressão ou de tempo: o assunto vai no título,
            # como indício, para a gerência.
            assunto = (f" — assunto: {C.EIXOS[tema['eixo']]} (indício; não convertida em decisão)" if tema["eixo"]
                       else f" — {tema['candidato']} (conceito candidato)" if tema["candidato"] else "")
            if PAT_PORTARIA_DE_NATUREZA_NORMATIVA.search(preambulo) and not primeiro:
                # Portaria sem processo e com redação de norma geral: pode ser ato normativo. Não é excluída
                # automaticamente nem vira resultado; fica marcada para a revisão humana decidir.
                assunto += " — possível ato normativo; exige revisão humana"
            resultado.outras.append(Outra(_id(chave_arquivo, "PORTARIA", numero, pagina), "PORTARIA", pagina,
                                          titulo + (f" {sufixo}" if sufixo else "") + assunto, vinculo, trecho[:600]))
            continue
        if not tema["eixo"] and natureza == C.ORIGINAL:
            # GEDIV comprovada, tema fora dos dois eixos: página "Outras publicações".
            chave = "TEMA_FORA_DOS_EIXOS"
            rotulo = titulo + (f" — {tema['candidato']} (conceito candidato)" if tema["candidato"] else "")
            resultado.outras.append(Outra(_id(chave_arquivo, chave, numero, pagina), chave, pagina, rotulo, vinculo, trecho[:600]))
            continue

        expediente = PAT_EXPEDIENTE.search(norm)
        id_ato_base = _id(chave_arquivo, tipo, numero, natureza, pagina)
        ocorrencia_ato = ids_usados[id_ato_base] = ids_usados.get(id_ato_base, 0) + 1
        id_ato = id_ato_base if ocorrencia_ato == 1 else _id(chave_arquivo, tipo, numero, natureza, pagina, ocorrencia_ato)
        ato = Ato(
            id=id_ato, tipo=tipo, numero=numero, sufixo=sufixo, pagina=pagina,
            pagina_final=corpo[-1].pagina, vinculo=vinculo, expressao_vinculo=gediv.group(0) if gediv else None,
            data_expediente=f"{expediente.group(3)}-{expediente.group(2)}-{expediente.group(1)}" if expediente else None,
            natureza=natureza, eixo=tema["eixo"], modalidade=tema["modalidade"], condicao=tema["condicao"],
            grupo=tema["grupo"], grupo_expressao=tema["grupo_expressao"], subcategoria=tema["subcategoria"],
            resultado=_merito(preambulo), texto=trecho[:6000], pendencias=list(tema["pendencias"]),
        )
        if natureza == C.REPUBLICACAO:
            original = _data_original(regiao)
            rotulo = {"POR_INCORRECAO": "republicado por incorreção", "PARA_CORRECAO": "republicado para correção"}.get(subtipo, "republicação")
            ato.pendencias.append(f"{rotulo}" + (f"; publicação original em {original}" if original else "; publicação original: N/A (data não identificada)"))
        elif PAT_CARIMBO_PUBLICADO.search(" ".join([*(l.norm for l in corpo[-8:]), cauda])):
            # Conferência 03/12/2026 (Resenha 352/2026): o carimbo de publicação anterior apareceu abaixo da tabela,
            # mas a palavra "republicado" se perdeu no OCR. Não se presume republicação: marca para conferir.
            original = _data_original(regiao)
            ato.pendencias.append("carimbo de publicação anterior abaixo da tabela"
                                  + (f" (publicado em {original})" if original else "")
                                  + " sem a palavra 'republicado'; pode ser republicação, conferir no PDF")
        if ocorrencia_ato > 1:
            ato.pendencias.append("cabeçalho do ato repetido na mesma página; instâncias reconciliadas, conferir no PDF")
        if pendencia:
            ato.pendencias.append(pendencia)
        if vinculo == NAO_EXPRESSO:
            ato.pendencias.append("vínculo com a GEDIV não expresso no ato (apenas DEREH); confirmar no PDF")
        if ato.pagina_final != ato.pagina:
            duvida = _continuidade_duvidosa(corpo, pendencia)
            if duvida:
                ato.pendencias.append(f"ato continua até a página {ato.pagina_final}; continuidade duvidosa ({duvida}); conferir")
        if ato.resultado == "NAO_INFORMADO" and natureza == C.ORIGINAL:
            ato.pendencias.append("resultado (deferido/indeferido) não identificado no preâmbulo")

        if natureza != C.ORIGINAL:
            citadas = sorted({f"{int(a)}/{b}" for a, b in PAT_REF_RESENHA.findall(norm)} - ({numero} if tipo == "RESENHA" and natureza != C.REPUBLICACAO else set()))
            processos = sorted({_processo(m) for m in PAT_PROCESSO.finditer(norm)} | set(PAT_PROCESSO_ANTIGO.findall(norm)))
            publicacoes = sorted({f"{a}-{m}-{d}" for d, m, a in PAT_PUBLICACAO_CITADA.findall(norm)})
            id_ev_base = _id(chave_arquivo, "EVENTO", natureza, tipo, numero, pagina)
            oc_ev = ids_usados[id_ev_base] = ids_usados.get(id_ev_base, 0) + 1
            id_ev = id_ev_base if oc_ev == 1 else _id(chave_arquivo, "EVENTO", natureza, tipo, numero, pagina, oc_ev)
            resultado.eventos.append(Evento(id_ev, ato.id, natureza, subtipo,
                                            pagina, titulo, citadas, processos, vinculo, trecho[:2000], publicacoes))
            if subtipo == "POR_INCORRECAO":
                orig_marcador = _data_original(regiao)
                resultado.outras.append(Outra(_id(chave_arquivo, "REPUB", numero, pagina), "REPUBLICADO_POR_INCORRECAO", pagina,
                                              titulo + " — republicada por incorreção"
                                              + (f" (publicação original em {orig_marcador[8:]}/{orig_marcador[5:7]}/{orig_marcador[:4]})"
                                                 if orig_marcador else " (publicação original: N/A)"),
                                              vinculo, trecho[:600]))
        if tipo == "RESENHA" and ato.eixo:
            decisoes = _decisoes(ato, corpo, chave_arquivo)
            if ato.eixo == C.PROGRESSAO and decisoes:
                cargos_ato = [d.cargo for d in decisoes if d.cargo]
                if cargos_ato:
                    novo_grp, nova_exp, nova_pend = C.avaliar_grupo(preambulo, cargos=cargos_ato)
                    if (novo_grp, nova_exp) != (ato.grupo, ato.grupo_expressao):
                        ato.grupo, ato.grupo_expressao = novo_grp, nova_exp
                        ato.pendencias = [
                            p for p in ato.pendencias
                            if "grupo" not in p.lower() and "tec. adm" not in p.lower() and "stf" not in p.lower()
                        ]
                        if not ato.grupo:
                            ato.pendencias.append(nova_pend or "grupo do PCCR não informado ou não reconhecido")
            if not decisoes:
                ato.pendencias.append("nenhum processo extraído neste ato; exige revisão")
            sem_processo = sum(d.processo is None for d in decisoes)
            if sem_processo:
                ato.pendencias.append(f"{sem_processo} decisão(ões) sem processo reconhecido; registradas sem número, para revisão")
            if any(MARCA_AMBIGUA in l.norm for l in corpo):
                ato.pendencias.append("linha de tabela sem atribuição segura a uma pessoa; conferir no PDF")
            if any("resultado misto" in " ".join(d.detalhe.get("pendencias", [])) for d in decisoes):
                ato.pendencias.append("resultado misto (deferimento e indeferimento) sem indicação por linha; conferir")
            resultado.decisoes += decisoes
            resultado.atos.append(ato)
        elif natureza != C.ORIGINAL:
            resultado.atos.append(ato)

    _atos_normativos(linhas, cobertas, chave_arquivo, resultado)
    return resultado


# Tipo do ato no CABEÇALHO (início da linha, texto normalizado). A ordem importa: "LEI COMPLEMENTAR" antes de "LEI".
PAT_CABECALHO_NORMATIVO = re.compile(
    r"^(?P<tipo>LEI\s+COMPLEMENTAR|LEI|DECRETO(?:-LEI)?|MEDIDA\s+PROVISORIA|ATO\s+NORMATIVO|INSTRUCAO\s+NORMATIVA"
    r"|RESOLUCAO\s+NORMATIVA|PORTARIA\s+NORMATIVA)\b\s*(?:N[O°.]*\s*(?P<numero>\d[\d.]*(?:\s*/\s*\d{2,4})?))?")
_TIPOS_COM_NUMERO_OBRIGATORIO = {"LEI", "LEI COMPLEMENTAR", "DECRETO", "DECRETO-LEI", "MEDIDA PROVISORIA"}
PAT_RELACIONADO_A_PESSOAL = re.compile(
    r"SERVIDOR(?:ES)?\s+PUBLIC|PLANO\s+DE\s+CARGOS|PCCR|PROGRESSAO\s+FUNCIONAL|TEMPO\s+DE\s+(?:SERVICO|CONTRIBUICAO)"
    r"|LICENCA\s+ESPECIAL|ABONO\s+DE\s+PERMANENCIA|ADICIONAL\s+POR\s+TEMPO|QUINQUENIO|ANUENIO")
# Redação de norma geral numa portaria (sem processo individual): só marca para revisão, nunca exclui sozinha.
PAT_PORTARIA_DE_NATUREZA_NORMATIVA = re.compile(
    r"\bESTABELECE\s+(?:AS\s+)?(?:NORMAS|DIRETRIZES|PROCEDIMENTOS|CRITERIOS)|\bREGULAMENTA\b|\bREGIMENTO\s+INTERNO\b"
    r"|DISPOE\s+SOBRE\s+(?:AS\s+|OS\s+)?(?:NORMAS|DIRETRIZES|PROCEDIMENTOS|CRITERIOS)")


def _atos_normativos(linhas: list[Linha], cobertas: set[int], chave_arquivo: str, resultado: Resultado) -> None:
    """Exclusão obrigatória de atos normativos (exclusoes.ATO_NORMATIVO).

    Antes desta regra, leis e atos normativos relacionados a pessoal iam para "Outras publicações" (tipos ATO_NORMATIVO
    e ALTERACAO_LEI). Agora nunca entram em resultados, "Outras publicações" nem indicadores. Os relacionados à
    SEAD/DEREH/GEDIV ou a pessoal ficam registrados na tabela privada `fora_escopo`, com o cabeçalho que comprova o tipo,
    para rastreabilidade. Cabeçalho dentro do texto de uma resenha/portaria é citação e é ignorado: o ato individual
    que cita uma lei é preservado.
    """
    vistos = set()
    for i, linha in enumerate(linhas):
        if i in cobertas:
            continue
        cabecalho = PAT_CABECALHO_NORMATIVO.match(linha.norm)
        if not cabecalho:
            continue
        tipo = re.sub(r"\s+", " ", cabecalho.group("tipo"))
        numero = re.sub(r"\s+", "", cabecalho.group("numero")) if cabecalho.group("numero") else None
        if tipo in _TIPOS_COM_NUMERO_OBRIGATORIO and not numero:
            continue                                  # "Lei" solta no início da linha não é cabeçalho de ato
        janela = " ".join(l.norm for l in linhas[i:i + 10])
        gediv = PAT_GEDIV.search(janela)
        if not (gediv or PAT_DEREH.search(janela) or PAT_RELACIONADO_A_PESSOAL.search(janela)):
            continue
        chave = (tipo, numero, linha.pagina)
        if chave in vistos:
            continue
        vistos.add(chave)
        resultado.fora_escopo.append(ForaEscopo(
            _id(chave_arquivo, "FORA_ESCOPO", "NORMATIVO", tipo, numero, linha.pagina, linha.norm[:60]),
            tipo.replace(" ", "_"), numero, linha.pagina, linha.texto[:160], EX.ATO_NORMATIVO, linha.texto[:120],
            EXPRESSO if gediv else NAO_EXPRESSO))
