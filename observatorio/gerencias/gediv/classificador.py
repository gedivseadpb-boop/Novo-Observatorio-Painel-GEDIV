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

from collections import Counter
import difflib
import hashlib
import re
from dataclasses import dataclass, field

from ...leitura.lotacoes import IMPRESSAS
from . import catalogo as C
from . import exclusoes as EX

# Número do processo/documento. O separador antes do número final é "/" (SAD-PSE-2099/00000) ou, em ofícios
# da Polícia Civil, "-" (SDS-OFI-AAAA-NNNNN, DOE 07/11/2026): ambos aceitos e guardados COMO PUBLICADOS.
# O número pode sair com letras coladas no fim ("SAD-PSE-2026/90001SA", 458/2026): o número é o que está impresso antes delas.
PAT_PROCESSO = re.compile(r"\b([A-Z]{2,6})\s*-\s*(PSE|PRC|OFI)\s*-\s*(\d{4})\s*([/-])\s*(\d{3,9})(?:\b|(?=[A-Z]{1,3}\s))")
# Sufixo da série: "/DEREH", "-GS" e também entre parênteses, "/(DEREH/GS" (09/01/2026, Resenha 014 do Secretário).
# A barra pode sair impressa em dobro ("358//2026", DOE de 16/07/2026).
PAT_RESENHA = re.compile(r"\bRESENHA\s*(?:N(?:[O°.]|0(?=[\s.:°]))*)?\s*[:;]?\s*(\d{1,5})\s*/{1,2}\s*(20\d{2})((?:\s*[-/]\s*\(?\s*[A-Z]{2,10}\s*\)?)*)")
# Etapa 05.3.4: a portaria também é reconhecida quando, antes do número, só há nomes de unidades na mesma linha
# ("GERENCIA EXECUTIVA ... PORTARIA Nº 12/2026-GEDIV"); o sufixo (-GEDIV, -DEREH) é guardado como na resenha.
PAT_PORTARIA_LIVRE = re.compile(r"\bPORTARIA\s+N(?:[O°.]|0(?=[\s.:°]))*\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})((?:\s*[-/]\s*[A-Z]{2,10})*)")
# Título de bloco de mérito numa resenha mista ("DEFERIDOS:", "PROCESSOS INDEFERIDOS").
PAT_TITULO_MERITO = re.compile(r"^\W*(?:(?:PROCESSOS?|REQUERIMENTOS?|PEDIDOS?)\s+)?(IN)?DEFERID[OA]S?\b\W*(?:\([^)]*\))?\W*$")
PAT_TRACO_DA_GRADE = re.compile(r"(?:^|\s)[|¦│┃]+(?=\s|$)")
MARCA_AMBIGUA = "[LINHA DE TABELA SEM ATRIBUICAO SEGURA]"   # pagina.MARCA_AMBIGUA, já normalizada
PAT_EXPEDIENTE = re.compile(r"EXPEDIENTE(?:\s+DO\s+DIA)?\s*[:;]?\s*(\d{2})[-/.](\d{2})[-/.](20\d{2})")
# Etapa 05.3.5: o "E" de "DIREITOS E VANTAGENS" pode faltar na leitura por OCR (letra isolada); a expressão continua
# sendo a da GEDIV e, sobretudo, NÃO pode ser tomada por "outra gerência" (resenha 578/2026, DOE de 07/11/2026).
PAT_GEDIV = re.compile(r"GER(?:ENCIA|\.)\s+EXEC(?:UTIVA|\.)\s+(?:D[EA]\s+)?CONC(?:ESSAO|\.)?\s*(?:D[EA]\s+)?"
                       r"DIREITOS\s+(?:E\s+)?VANTAGENS|\bGEDIV\b")
# O OCR de cabeçalho em imagem também pode quebrar a última palavra ("DIREITOS INTAGENS", Resenha 018/2025, DOE de
# 09/01/2026, p. 24). O nome é julgado pelo cabeçalho inteiro: com "CONC. DE DIREITOS" e a DEREH no mesmo cabeçalho, uma
# palavra a até 2 letras de VANTAGENS ainda é a GEDIV (o ato segue a regra normal e leva o aviso). Com "CONC" no nome e
# nada disso, a gerência é INCERTA e o ato vai para revisão: nunca é excluído em silêncio.
PAT_GEDIV_NOME_QUEBRADO = re.compile(r"GER(?:ENCIA|\.)\s+EXEC(?:UTIVA|\.)\s+(?:D[EA]\s+)?CONC(?:ESSAO|\.)?\s*(?:D[EA]\s+)?"
                                     r"DIREITOS\s+(?:E\s+)?([A-Z]{4,12})\b")
PAT_GEDIV_INCERTA = re.compile(r"GER(?:ENCIA|\.)\s+EXEC(?:UTIVA|\.)\s+(?:D[EA]\s+)?CONC(?:ESSAO|\.|\b)")


def _distancia(a: str, b: str) -> int:
    ant = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        atual = [i]
        for j, y in enumerate(b, 1):
            atual.append(min(ant[j] + 1, atual[j - 1] + 1, ant[j - 1] + (x != y)))
        ant = atual
    return ant[-1]


def gerencia_gediv(texto_normalizado: str):
    """(achado, lida_com_erro_de_ocr): a GEDIV pelo nome exato, ou pelo nome com a última palavra quebrada pelo OCR
    (só com a DEREH no mesmo texto). (None, False) quando o nome não é o da GEDIV."""
    achado = PAT_GEDIV.search(texto_normalizado)
    if achado:
        return achado, False
    quebrado = PAT_GEDIV_NOME_QUEBRADO.search(texto_normalizado)
    if quebrado and quebrado.group(1) != "VANTAGENS" and _distancia(quebrado.group(1), "VANTAGENS") <= 2 \
            and PAT_DEREH.search(texto_normalizado):
        return quebrado, True
    return None, False


# Matéria provada no próprio ato excluído por outra gerência (cessão, redistribuição, retorno ao órgão de origem): vai
# junto da exclusão, para que ela não dependa só da sigla (bastão da Dot, 20/12/2026). Sem matéria reconhecida, fica dito.
MATERIAS_OUTRA_GERENCIA = (("cessão", re.compile(r"\bCESS(?:AO|OES)\b|\bCEDER\b|\bCEDID[OA]S?\b|\bA\s+DISPOSICAO\b")),
                           ("redistribuição", re.compile(r"REDISTRIBU")),
                           ("retorno ao órgão de origem",
                            re.compile(r"RETORN\w*\s+AOS?\s+(?:RESPECTIVOS?\s+)?ORGAOS?\s+DE\s+ORIGEM")))


def materia_da_outra_gerencia(texto_normalizado: str) -> str:
    achadas = [nome for nome, padrao in MATERIAS_OUTRA_GERENCIA if padrao.search(texto_normalizado)]
    return "matéria: " + ", ".join(achadas) if achadas else "matéria não identificada no ato; conferir"


PAT_OUTRA_GERENCIA = re.compile(r"GER(?:ENCIA|\.)\s+(?:EXECUTIVA|EXEC\.|OPERACIONAL|OPER\.)\s+(?!.{0,40}DIREITOS\s+(?:E\s+)?VANTAGENS)")
PAT_DEREH = re.compile(r"\bDEREH\b|DIRETORI?A?\s+EXECUTIV[OA]\s+DE\s+RECURSOS\s+HUMANOS")
PAT_CABECALHO_UNIDADE = re.compile(r"^(?:SECRETARIA\s+DE\s+ESTADO|DIRETORIA\s+EXECUTIVA|GER(?:ENCIA|\.)\s+(?:EXEC|OPER)|GOVERNO\s+DO\s+ESTADO)")
PAT_OUTRA_SECRETARIA = re.compile(
    r"^(?:O\s+)?SECRETARI[AO]\s+DE\s+ESTADO\s+D[AEO]S?\s+(?!ADMINISTRACAO\b)"
    r"|^(?:CASA\s+CIVIL|PROCURADORIA\s+GERAL|CONTROLADORIA\s+GERAL|DEFENSORIA\s+PUBLICA"
    r"|TRIBUNAL\s+DE\s+(?:JUSTICA|CONTAS)|MINISTERIO\s+PUBLICO|ASSEMBLEIA\s+LEGISLATIVA)\b"
)
# Linha de tabela que começa pela lotação ("PROCURADORIA GERAL DO ESTADO SAD-PSE-2099/00000 9999999 NOME"): o nome do
# órgão, ali, é o conteúdo da coluna Lotação e não o cabeçalho de outro órgão (105/2026, DOE de 24/02/2026).
PAT_LOTACAO_COM_PROCESSO = re.compile(r"^[A-Z][A-Z .-]{2,59}\s" + PAT_PROCESSO.pattern + r"\s+(?:\d{3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8})\s+[A-Z]")
PAT_PORTARIA_VIZINHA = re.compile(r"^\W*PORTARIA\s+N[O°.]*\s*:?\s*\d{1,5}\b|\bESTA\s+PORTARIA\s+ENTRA\s+EM\s+VIGOR\b")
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
# Uma palavra da linha de cima pode cair no meio da expressão ("PROGRESSAO MARCO , FUNCIONAL HORIZONTAL", 278/2026, DOE de
# 12/05/2026: 12 decisões): aceita uma só, e apenas quando a modalidade vem logo depois.
PAT_PROGRESSAO = re.compile(r"PROGRESSAO[\s,.;:|-]+FUNCIONAL|PROGRESSAO[\s,.;:|-]+(?:HORIZONTAL|VERTICAL)"
                            r"|PROGRESSAO[\s,.;:|-]+[A-Z]{1,12}[\s,.;:|-]+FUNCIONAL[\s,.;:|-]+(?:HORIZONTAL|VERTICAL)")
# O título cortado na borda da tabela ou da figura ("PROGRESSÃO FUNCIONA!", "PROGRESSA UNCIONAL", "Processos de FUNCIONAL
# VERTICAL"; 330, 526, 547 e 548/2026): só com a modalidade logo depois. Sem isto a resenha inteira saía calada.
PAT_PROGRESSAO_CORTADA = re.compile(r"\bPROGRESSA\W*[O0]?\W+F?UNCIONA[LI1!|]?\W+(?:HORIZONTAL|VERTICAL)\b"
                                    r"|\b(?:PROCESSOS?|REQUERIMENTOS?|PEDIDOS?)\s+DE\s+F?UNCIONA[LI1!|]?\W+(?:HORIZONTAL|VERTICAL)\b")
# Referência à publicação do ato ORIGINAL dentro de uma retificação, republicação ou "sem efeito":
# "publicado no D.O.E. edição do dia 28/07/1999" (DOE 10/11/2026, Portaria 008/2026-DEREH).
PAT_PUBLICACAO_CITADA = re.compile(r"PUBLICAD[OA]S?\s+NO\s+D\.?\s*O\.?\s*E?\.?\s*(?:,\s*)?(?:EDICAO\s+)?(?:DO\s+DIA\s+|DE\s+)?"
                                   r"(\d{2})[/.](\d{2})[/.](\d{4})")
# Processo antigo citado nesses atos, no formato "999.999-9" — só quando precedido da palavra PROCESSO
# (o mesmo formato é usado para matrículas).
PAT_PROCESSO_ANTIGO = re.compile(r"PROCESSO\s+(?:N[O°.]*\s*)?(\d{2,3}\.\d{3}-\d)\b")
PAT_REF_RESENHA = re.compile(r"RESENHA\s*(?:N(?:[O°.]|0(?=[\s.:°]))*)?\s*[:;]?\s*(\d{1,5})\s*/{1,2}\s*(20\d{2})")

_ALTERACOES = (
    (C.SEM_EFEITO, re.compile(r"TORN(?:A|AR|OU|O|AD[AO]S?)\s+SEM\s+EFEITO")),
    # Tolera as trocas de letra do OCR e todas as flexões de "republicação" (D-19 / D-28, 29/11/2026).
    (C.REPUBLICACAO, re.compile(r"REPUB[LI1]{1,3}CA(?:D[AO]S?|C(?:AO|OES)|NDO|R|-SE)\b")),
    (C.RETIFICACAO, re.compile(r"RETIFICA|ONDE\s+SE\s+LE\b|\bLEIA-SE\b")),
    (C.CORRECAO, re.compile(r"\bCORRECAO\b|\bCORRIG")),
)
_CARGOS = (r"TECNIC|PROFESSOR|POLICIAL|FISCAL|AUDITOR|AGENTE|ANALISTA|AUXILIAR|ASSISTENT|ENFERMEIR|MEDIC[OA]|"
           r"PSICOLOG|MOTORISTA|DELEGAD|ESCRIVA|PERITO|MUSICO|FARMACEUT|FISIOTERAP|FONOAUDIOLOG|NUTRICIONISTA|"
           r"ODONTOLOG|BIOQUIMIC|ATENDENTE|ENGENHEIR|ADVOGAD|CONTADOR|ADMINISTRADOR|ARQUIVISTA|BIBLIOTECARI|"
           r"PEDAGOG|REGENTE|SUPERVISOR|ORIENTADOR|INSPETOR|VIGILANTE|DIGITADOR|PROGRAMADOR|GESTOR|ESPECIALISTA|"
           r"INVESTIGADOR|PAPILOSCOPIST|COMISSARI|NECROTOMIST|ASSESSOR|ASSESS\s+P\s+ASS\b|CIRURGIAO|BIOLOG|ECONOMISTA|ESTATISTIC|SOCIOLOG|"
           r"JORNALISTA|ARQUITET|GEOLOG|ZOOTECNISTA|AGRONOM|TERAPEUTA|DESENHISTA|TOPOGRAF|ELETRICISTA|TELEFONISTA|"
           r"RECEPCIONISTA|PESQUISADOR|PSIQUIATRA|SANITARISTA|VETERINARI|"
           # 04 e 05/12/2026 (581, 608, 609 e 612): cargos raros e um impresso com erro ("PEIRTO"), que ficavam grudados no nome.
           r"REPORTER|CONTRABAIXISTA|RELACOES\s+PUBLICAS|OPER\s+FOTOCOPIADORA|PEIRTO|"
           # 24/12/2026 (202, 249, 280, 314 e 315/2026): músicos da Orquestra Sinfônica. "PRIM" e "SEG" estão na coluna do cargo.
           r"PRIM\s+VIOLINISTA|SEG\s+VIOLINISTA|VIOLINISTA|VIOLISTA|VIOLONCELISTA|CLARINETISTA|FAGOTISTA|OBOISTA|FLAUTISTA|"
           r"TROMPISTA|TROMPETISTA|TROMBONISTA|TUBISTA|PERCUSSIONISTA|TIMPANISTA|PIANISTA|HARPISTA|LUTHIER|PUBLICITARI")
# Etapa 05.3.5 — cargo com a PRIMEIRA LETRA faltando ("ROFESSOR"): o OCR de tabela corta a letra encostada na borda da
# célula (resenha 570/2026, 07/11/2026). Só é procurado quando nenhum cargo foi reconhecido, nunca nas duas primeiras
# palavras (que são do nome), e a decisão fica sinalizada. O texto é guardado como lido: a letra não é reposta.
PAT_CARGO_SEM_INICIAL = re.compile(r"(?<=\s)(?:" + "|".join(sorted({t[1:] for t in _CARGOS.replace("MEDIC[OA]", "MEDICO|MEDICA").split("|")
                                                                       if len(t) >= 6}, key=len, reverse=True)) + r")[A-Z]*\b")
MAX_PALAVRAS_NOME = 8          # acima disto, sem cargo separado, o "nome" provavelmente traz o cargo junto
PAT_NOME = re.compile(r"^([A-Z][A-Z .'-]{4,80}?)\s*(?=\*|\d|$|\s(?:" + _CARGOS + r"|PRESTACAO\s+DE\s+SERVICO|SEC\.|SEC\s+EST|SECRETARIA\b))")

MAX_LINHAS_RESENHA = 600
MAX_LINHAS_PORTARIA = 30
PAT_PALAVRA_PARTIDA = re.compile(r"(?<=[A-Z]{2})- (?=[A-Z]{2})")
EXPRESSO, NAO_EXPRESSO = "EXPRESSO", "NAO_EXPRESSO"


@dataclass
class Linha:
    pagina: int
    texto: str
    norm: str
    continua_apos_quebra: bool = False    # 1ª linha depois do quadro do expediente: a grade continua em outra coluna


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


# Quadro do expediente do jornal (A União), impresso no meio de uma coluna: começa em "GOVERNO DO ESTADO" com a
# empresa de comunicação logo abaixo e termina na frase da LGPD. É mobiliário da página: não encerra o ato que ele corta
# (DOE de 07/01/2026, p. 2: a grade da Resenha 009/2026 continua no alto da coluna direita).
PAT_QUADRO_INICIO = re.compile(r"^GOVERNO\s+DO\s+ESTADO\W*$")
PAT_QUADRO_EMPRESA = re.compile(r"COMUNICACAO\s+INSTITUCIONAL|EMPRESA\s+PARAIBANA\s+DE\s+COMUNICACAO")
PAT_QUADRO_FIM = re.compile(r"\bLGPD\b")
LIMITE_QUADRO = 40


def _quadro_do_expediente(normas: list[str]) -> set[int]:
    """Índices das linhas do quadro do expediente do jornal. Só reconhece o quadro com início, empresa e fim da LGPD
    presentes; na falta de qualquer um, nada é tirado."""
    fora: set[int] = set()
    i = 0
    while i < len(normas):
        if PAT_QUADRO_INICIO.match(normas[i]) and any(PAT_QUADRO_EMPRESA.search(n) for n in normas[i + 1:i + 4]):
            fim = next((j for j in range(i + 1, min(len(normas), i + LIMITE_QUADRO)) if PAT_QUADRO_FIM.search(normas[j])), None)
            if fim is not None:
                fora.update(range(i, fim + 1))
                i = fim + 1
                continue
        i += 1
    return fora


# Linha impressa letra a letra ("S A D - P S E - 2 0 9 9 / 9 0 0 0 1 ... 9 0 1 0 0 0 1 N O M E"): o processo e a
# matrícula são reunidos porque têm tamanho fixo. O nome não: sem os espaços originais não se sabe onde cada palavra acaba.
PAT_PROCESSO_ESPACADO = re.compile(r"(?<![A-Z0-9.])S ?A ?D ?- ?P ?S ?E ?- ?((?:\d ?){4})/ ?(\d(?: ?\d){4})(?= |$)")
PAT_MATRICULA_ESPACADA = re.compile(r"(?<![\d/.-])(?<!\d )(\d(?: \d){5,6}(?: ?- ?\d)?)(?= [A-Z])")
MARCA_ESPACADA = "§ESPACADA§"


# Coluna estreita (587/2026, DOE de 05/12/2026): "SAD-PSE- LOTACAO MATRICULA NOME" numa linha e "2026/90001" na de baixo, às vezes
# com os algarismos espaçados ("20 2 6 / 9 00 0 1") e seguido do que mais desceu ("2026/90001 CASTRO").
PAT_PROCESSO_ABERTO = re.compile(r"\b[A-Z]{2,6}-(?:PSE|PRC)-(?=\s+\S)")
PAT_NUMERO_QUE_DESCEU = re.compile(r"(2 ?0 ?\d ?\d) ?/ ?(\d(?: ?\d){4})(?=\s|$)")


# Outros cortes da mesma coluna: só a sigla em cima ("SAD- LOTACAO MATRICULA NOME" e "PSE-2026/90001", 473/2026, DOE de 10/09/2026)
# e o fim da lotação antes do número ("SEC.EST.ADM. SAD-PSE- MATRICULA" e "PENITENCIARIA 2026/90001", 396/2026, DOE de 19/08/2026).
PAT_SIGLA_ABERTA = re.compile(r"(?:^|(?<=\s))[A-Z]{2,6}-(?=\s+(?!(?:PSE|PRC|OFI)\b)\S)")
PAT_TIPO_QUE_DESCEU = re.compile(r"((?:PSE|PRC)-20\d{2}/\d{5})(?=\s|$)")
PAT_LOTACAO_E_NUMERO_QUE_DESCERAM = re.compile(r"([A-Z][A-Z. ]{2,40}?) (20\d{2}/\d{5})$")
# "SAD-PSE- 20 2 6 / 9 00 0 1 9000011 NOME": só o número do processo saiu com os algarismos espaçados.
PAT_NUMERO_ESPACADO = re.compile(r"\b([A-Z]{2,6}-(?:PSE|PRC)-) ?(2 ?0 ?\d ?\d) ?/ ?(\d(?: ?\d){4})(?= \d{6,7}\b| [A-Z]|$)")
# "SAD-PSE2026/90001" e "SADPSE-2026/90001": falta um traço, e a linha inteira sumia (o caso real é a Portaria 345/2026, DOE de 14/05/2026).
# Sigla colada só vale para SAD-PSE; sem a barra o número fica como está, porque não se sabe onde o ano acaba.
PAT_PROCESSO_SEM_TRACO = re.compile(r"\b(?:SAD-?(?=PSE)|([A-Z]{2,6}-)(?=PSE|PRC|OFI))(PSE|PRC|OFI)-?(?=20\d{2}/\d{3,9}\b)")


def _reunir_processo_quebrado(anterior: Linha | None, pagina: int, limpa: str, norm: str) -> str | None:
    """Completa em `anterior` o processo partido em duas linhas e devolve o resto da linha de baixo; None se não for o caso."""
    if not anterior or anterior.pagina != pagina or PAT_PROCESSO.search(anterior.norm):
        return None
    tipo = PAT_TIPO_QUE_DESCEU.match(norm)
    siglas = PAT_SIGLA_ABERTA.findall(anterior.norm) if tipo else []
    if len(siglas) == 1 and PAT_MATRICULA_LINHA.search(anterior.norm):
        completar = lambda t: re.sub(rf"(^|\s){re.escape(siglas[0])}(?=\s)", lambda m: f"{m.group(1)}{siglas[0]}{tipo.group(1)}", t, count=1, flags=re.I)
        anterior.norm, anterior.texto = completar(anterior.norm), completar(anterior.texto)
        return limpa[tipo.end():].strip()
    desceram = PAT_LOTACAO_E_NUMERO_QUE_DESCERAM.fullmatch(norm)
    aberto = PAT_PROCESSO_ABERTO.search(anterior.norm) if desceram else None
    if aberto and re.match(r"SEC[. ]", anterior.norm) and PAT_MATRICULA_LINHA.search(anterior.norm, aberto.end()):
        for campo in ("norm", "texto"):
            setattr(anterior, campo, re.sub(re.escape(aberto.group(0)), f"{desceram.group(1)} {aberto.group(0)}{desceram.group(2)}",
                                            getattr(anterior, campo), count=1, flags=re.I))
        return ""
    numero = PAT_NUMERO_QUE_DESCEU.match(norm)
    if not numero:
        return None
    abertos = PAT_PROCESSO_ABERTO.findall(anterior.norm)
    if len(abertos) != 1 or not PAT_MATRICULA_LINHA.search(anterior.norm):
        return None
    completo = f"{abertos[0]}{numero.group(1).replace(' ', '')}/{numero.group(2).replace(' ', '')}"
    anterior.norm = anterior.norm.replace(abertos[0], completo, 1)
    anterior.texto = re.sub(re.escape(abertos[0]), completo, anterior.texto, count=1, flags=re.I)
    return limpa[numero.end():].strip()


def _reunir_linha_espacada(norm: str) -> str:
    m = PAT_PROCESSO_ESPACADO.search(norm)
    if not m or not re.match(r"S A D", m.group(0)):
        return norm
    processo = f"SAD-PSE-{m.group(1).replace(' ', '')}/{m.group(2).replace(' ', '')}"
    cauda = PAT_MATRICULA_ESPACADA.sub(lambda x: x.group(1).replace(" ", ""), norm[m.end():], count=1)
    return f"{norm[:m.start()]}{processo} {MARCA_ESPACADA}{cauda}"


# O PDF grava "lnvestigador", com L minúsculo no lugar do I maiúsculo (382/2026, DOE de 09/07/2026). Nenhuma palavra começa assim.
_L_DE_INVESTIGADOR = re.compile(r"\bl(?=nvestigador)", re.I)

# "PAULO II" que o OCR escreve "PAULO Il" (333/2026, DOE de 11/06/2026) e virava "PAULO IL" nas maiúsculas. Só depois de uma palavra em
# maiúsculas e antes de outra palavra; o "l" minúsculo prova que é haste: "IL" e "LI", em maiúsculas, ficam como foram lidos.
_ROMANO_NO_NOME = re.compile(r"(?<=[A-ZÀ-Ú]{2} )(?=I*l)[Il]{2,3}(?= [A-ZÀ-Ú][A-Za-zÀ-ú])")


PAT_CABECALHO_DOBRADO = re.compile(r"\b(?:RESENHA\s+RESENHA|EXPEDIENTE\s+EXPEDIENTE)\b", re.I)


def _sem_palavras_dobradas(linha: str) -> str:
    """"RESENHA RESENHA Nº Nº 408/2026 408/2026": o cabeçalho foi lido duas vezes, palavra por palavra (DOE de 19/08/2026)."""
    dobra = PAT_CABECALHO_DOBRADO.search(linha)
    if not dobra:
        return linha
    palavras = linha[dobra.start():].split()
    unicas, i = [], 0
    while i < len(palavras):
        unicas.append(palavras[i])
        i += 2 if palavras[i:i + 1] == palavras[i + 1:i + 2] else 1
    return linha[:dobra.start()] + " ".join(unicas)


def _linhas(paginas) -> list[Linha]:
    saida = []
    for numero, texto in paginas:
        brutas = [_L_DE_INVESTIGADOR.sub("I", re.sub(r"\s+", " ", C.limpar(b)).strip()) for b in (texto or "").split("\n")]
        brutas = [_ROMANO_NO_NOME.sub(lambda m: "I" * len(m[0]), b) for b in brutas]
        quadro = _quadro_do_expediente([C.normalizar(b) for b in brutas])
        depois_do_quadro = False
        for k, limpa in enumerate(brutas):
            if k in quadro:                         # quadro do expediente do jornal
                depois_do_quadro = True
                continue
            if not limpa:
                continue
            limpa = _sem_palavras_dobradas(limpa)
            norm = C.normalizar(limpa)
            if PAT_MOBILIARIO.match(norm):          # cabeçalho ou rodapé corrido da página
                continue
            anterior = saida[-1] if saida else None
            if anterior and ((re.search(r"(?:RESENHA|PORTARIA\s+N[O°.]*)\s*(?:N[O°.]*)?\s*[:;]?$", anterior.norm)
                              and re.match(r"\d{1,5}\s*/\s*20\d{2}", norm))
                             or (re.fullmatch(r"(?:.*\s)?PORTARIA", anterior.norm) and re.match(r"N[O°.]+\s*\d{1,5}\s*/\s*20\d{2}", norm))):
                # cabeçalho quebrado pela largura da coluna: "RESENHA Nº" (ou "PORTARIA", "PORTARIA Nº") numa linha e o
                # número na seguinte
                anterior.texto, anterior.norm = f"{anterior.texto} {limpa}", f"{anterior.norm} {norm}"
                continue
            norm = PAT_NUMERO_ESPACADO.sub(lambda m: m.group(1) + m.group(2).replace(" ", "") + "/" + m.group(3).replace(" ", ""), norm)
            norm = PAT_PROCESSO_SEM_TRACO.sub(lambda m: f"{m.group(1) or 'SAD-'}{m.group(2)}-", norm)
            resto = _reunir_processo_quebrado(anterior, numero, limpa, norm)
            if resto is not None:
                if not resto:
                    continue
                limpa, norm = resto, C.normalizar(resto)
            saida.append(Linha(numero, limpa, _reunir_linha_espacada(norm), depois_do_quadro))
            depois_do_quadro = False
    return saida


# C33 (26/12/2026): o número da resenha pode sair impresso com erro ("4", "4-2027", "4/27", "4/2.027", "REZENHA Nº : 4/2027"). Sem reconhecer
# o cabeçalho, a resenha de tempo de serviço sumia calada; sem o "Publique-se" antes dela, as linhas entravam na resenha anterior, com o tipo e
# o resultado da outra. Todo cabeçalho de resenha traz a data do expediente (1.005 de 1.005 em 2026, a no máximo duas linhas do número): onde
# ela aparece no bloco da Administração sem um número reconhecido por perto, há uma resenha ali.
PAT_EXPEDIENTE_NA_FRENTE = re.compile(r"EXPEDIENTE(?:\s+DO\s+DIA)?\s*[:;]?\s*\d{2}[-/.]\d{2}[-/.]20\d{2}\W*$")
PAT_ROTULO_DO_NUMERO = re.compile(r"\bN(?:[O°.]|0(?=[\s.:°]))*\s*[:;]?\s*(?=\d)")
PAT_NUMERO_LEGIVEL = re.compile(r"(\d{1,5})(?![0-9A-Z])(?:\s*[^0-9A-Z\s]{0,2}\s*([12][0-9O.]{1,5}|\d{2})(?![0-9A-Z.]))?")
PAT_NUMERO_CONTINUA = re.compile(r"\s*[-/.,]?\s*\d")        # "45 9-2027": o número saiu partido e "45" seria outra resenha
SEM_NUMERO = 0                                               # só dentro do cabeçalho normalizado; no ato vai NUMERO_ILEGIVEL
NUMERO_ILEGIVEL = "s/n"


def _numero_impresso(resto: str, ano: str) -> tuple[int, int]:
    """(número, onde ele acaba em `resto`). O número só vale inteiro e limpo: "4S" não é 4. Sem número legível, SEM_NUMERO."""
    rotulo = re.match(r"\W*(?:DE\s+)?(?:N\b[O°.\s]*|NO\b[O°.\s]*|N0(?=[\s.:°])[°.\s]*)?\W*", resto)
    corpo = resto[rotulo.end():]
    colado = re.match(rf"(\d{{1,4}}){ano}(?!\d)", corpo)                 # "42027": faltou a barra
    if colado:
        return int(colado[1]), rotulo.end() + colado.end()
    achado = PAT_NUMERO_LEGIVEL.match(corpo) if not re.search(r"/\s*$", rotulo[0]) else None
    if achado and not PAT_NUMERO_CONTINUA.match(corpo[achado.end():]):
        return int(achado[1]), rotulo.end() + achado.end()
    lixo = re.match(r"(?:S\s*/\s*N\b|[0-9A-Z]{0,6}\s*/?\s*20\d{2}(?!\d))?", corpo)
    return SEM_NUMERO, rotulo.end() + lixo.end()


def _palavra_resenha(norma: str):
    """A palavra RESENHA, mesmo com até duas letras erradas ("REZENHA", "ESENHA"), quando antes dela só há nomes de unidades."""
    for m in re.finditer(r"[A-Z]{5,9}", norma):
        if _distancia(m[0], "RESENHA") <= 2 and re.fullmatch(r"[A-Z .]*", PAT_EXPEDIENTE_NA_FRENTE.sub("", norma[:m.start()])):
            return m
    return None


def numeros_no_padrao(normas: list[str], ja_reconhecido=None) -> dict[int, str]:
    """{linha: a linha com o número da resenha no padrão N/AAAA}, só para cabeçalho impresso com erro. O ano é o da data do expediente.
    `ja_reconhecido(linhas próximas)` diz se quem chama já lê o número ali; sem ele, vale a regra do classificador."""
    saida: dict[int, str] = {}
    for j, linha in enumerate(normas):
        data = PAT_EXPEDIENTE.search(linha)
        if not data:
            continue
        antes = linha[:data.start()].strip()
        if not re.search(r"EXPEDIENTE\s+DO\s+DIA", data[0]) and not PAT_CABECALHO_UNIDADE.match(antes):
            continue                        # só "Expediente : data", sem o "do dia", vale quando sai na linha do nome da unidade
        if antes and not PAT_CABECALHO_UNIDADE.match(antes) and not _palavra_resenha(antes) and not PAT_ROTULO_DO_NUMERO.match(antes):
            continue                        # "facultado o expediente do dia 24/12/2027": é prosa, não cabeçalho
        perto = [k for k in (j, j - 1, j + 1, j - 2, j + 2) if 0 <= k < len(normas)]
        if ja_reconhecido:
            if ja_reconhecido([normas[k] for k in sorted(perto)]):
                continue
        elif any(m and not re.match(r"\d", m.string[m.end(2):]) for m in (_resenha_no_cabecalho(saida.get(k, normas[k])) for k in perto)):
            continue
        if not any(PAT_DEREH.search(normas[k]) or PAT_EMISSOR_SEAD.search(normas[k]) or gerencia_gediv(normas[k])[0] for k in perto):
            continue
        alvo = _onde_esta_o_numero(normas, perto)
        k, inicio, fim = alvo or (j, 0, 0)
        numero, acaba = _numero_impresso(normas[k][fim:], data[3]) if alvo else (SEM_NUMERO, 0)
        saida[k] = f"{normas[k][:inicio]}RESENHA NO : {numero}/{data[3]} {normas[k][fim + acaba:].lstrip()}".rstrip()
    return saida


def _onde_esta_o_numero(normas: list[str], perto: list[int]) -> tuple[int, int, int] | None:
    """(linha, começo, fim) da palavra RESENHA, mesmo com letra errada, ou do rótulo "Nº :" quando a palavra não saiu."""
    for k in perto:
        m = _palavra_resenha(normas[k])
        if m:
            return k, m.start(), m.end()
    for k in perto:
        m = PAT_ROTULO_DO_NUMERO.search(normas[k])
        if m and re.fullmatch(r"[A-Z .]*", normas[k][:m.start()]) and not re.search(r"PORTARIA|PROCESSO|LEI|DECRETO", normas[k][:m.start()]):
            return k, m.start(), m.start()
    return None


def com_numeros_no_padrao(texto: str, padrao: re.Pattern = PAT_REF_RESENHA) -> str:
    """O texto da página com os números de resenha no padrão, para os outros leitores verem o mesmo número que o classificador. Só mexe onde o
    `padrao` de quem chama não acha número nenhum por perto, nem partido em duas linhas."""
    linhas = texto.split("\n")
    todas = [C.normalizar(re.sub(r"\s+", " ", l)).strip() for l in linhas]
    cheias = [k for k, norma in enumerate(todas) if norma]          # a linha em branco não afasta o número da data do expediente
    for k, corrigida in numeros_no_padrao([todas[i] for i in cheias], lambda perto: bool(padrao.search("\n".join(perto)))).items():
        if not re.search(rf"RESENHA NO : {SEM_NUMERO}/", corrigida):
            linhas[cheias[k]] = corrigida
    return "\n".join(linhas)


PAT_DATA_INTEIRA = re.compile(r"(?<!\d)(\d{2})[-/.](\d{2})[-/.](20\d{2})(?!\d)")
PAT_SO_CABECALHO = re.compile(r"(?:RESENHA\s*(?:N[O°.]*)?\s*[:;]?\s*\d{1,5}\s*/{1,2}\s*20\d{2}(?:\s*[-/]\s*\(?\s*[A-Z]{1,10}\)?)*|[A-Z .:;])*")


def _data_do_expediente(linhas: list[Linha], marco: int, fim: int, norm: str) -> str | None:
    """Data do expediente (AAAA-MM-DD). Em geral vem colada à palavra; em dez resenhas de 2026 saiu na linha de cima, ao lado do nome da
    secretaria, ou embaralhada com o da diretoria. Aí só vale se o cabeçalho traz a palavra Expediente e uma única data inteira."""
    colada = PAT_EXPEDIENTE.search(norm)
    if colada:
        return f"{colada[3]}-{colada[2]}-{colada[1]}"

    def do_cabecalho(k: int) -> str | None:
        """A linha sem as datas, quando só tem nome de unidade, "Expediente" e o número da resenha."""
        sem_data = PAT_DATA_INTEIRA.sub(" ", linhas[k].norm).strip()
        proprio = PAT_CABECALHO_UNIDADE.match(sem_data) or re.search(r"EXPEDIENTE|^ADMINISTRACAO\b", sem_data) or not sem_data
        return sem_data if k == marco or proprio and PAT_SO_CABECALHO.fullmatch(sem_data) else None

    topo = [marco]
    for passo in (-1, 1):
        k = marco + passo
        while 0 <= k < min(len(linhas), fim) and abs(k - marco) <= 3 and do_cabecalho(k) is not None \
                and not _resenha_no_cabecalho(linhas[k].norm):
            topo.append(k)
            k += passo
    datas = {m.groups() for k in topo for m in PAT_DATA_INTEIRA.finditer(linhas[k].norm)}
    if len(datas) != 1 or not any("EXPEDIENTE" in linhas[k].norm for k in topo):
        return None
    dia, mes, ano = datas.pop()
    return f"{ano}-{mes}-{dia}"


def _sufixo_do_cabecalho(bruto: str | None) -> str | None:
    """Sufixo da série como impresso, sem espaços nem parênteses ("/(DEREH/GS" → "/DEREH/GS"); vazio vira None."""
    return re.sub(r"[\s()]+", "", bruto or "") or None


def _resenha_no_cabecalho(norm: str):
    """A linha abre uma resenha (e não apenas cita uma) quando, antes do número, só há nomes de unidades."""
    achado = PAT_RESENHA.search(norm)
    if not achado:
        return None
    antes = re.sub(r"N[O°.]*\s*DA\s*$", "", PAT_EXPEDIENTE_NA_FRENTE.sub("", norm[:achado.start()])).strip()
    if PAT_CABECALHO_UNIDADE.match(antes):
        antes = PAT_DATA_INTEIRA.sub("", antes).strip()          # "DIRETORIA EXECUTIVA ... 05-01-2027 RESENHA Nº": a data caiu na frente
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
    if _resenha_no_cabecalho(linhas[i].norm).group(1) == str(SEM_NUMERO):
        return False                     # dois cabeçalhos sem número legível não são "o mesmo número"
    if any(PAT_PUBLIQUE.match(l.norm) for l in linhas[marco + 1:i]):
        return False
    if re.search(r"REPUBLICA|RETIFICA|SEM\s+EFEITO", " ".join(l.norm for l in linhas[i:i + 3])):
        return False                     # alteração do ato publicada com o mesmo número: é outro ato
    return linhas[i].pagina != linhas[marco].pagina or "CONTINUA" in linhas[i].norm


# "por delegação de competência constante na" + quebra de linha + "Portaria nº 2374/GS, datada de 18/07/88": a portaria
# citada no preâmbulo não é o cabeçalho de uma portaria vizinha. Sem isto a resenha acabava no meio da frase e saía sem
# tema (013/2026 e 019/2026 do DOE de 13/01/2026; a 019 sumia sem pendência).
PAT_FIM_DE_FRASE_CITANDO = re.compile(r"\b(?:NA|NO|PELA|PELO|DA|DO|DE|COM\s+A|CONFORME|CONSTANTE)\s*$")


PAT_SIGLA_COM_LETRA_ESPURIA = re.compile(r"(?<=[-/])[Il1|](?=(?:DEREH|GEDIV|SEAD)\b)")
# "/DEREHIGS": a barra entre duas siglas conhecidas lida como letra (337/2026, DOE 11/06/2026).
PAT_BARRA_LIDA_COMO_LETRA = re.compile(r"(?<=DEREH|GEDIV)[Il1|](?=(?:GS|SEAD|DEREH)\b)|(?<=SEAD)[Il1|](?=(?:GS|DEREH)\b)")


PAT_ATO_NORMATIVO_COM_DATA = re.compile(
    r"^(?:RESOLUCAO|LEI|LEI\s+COMPLEMENTAR|DECRETO|INSTRUCAO\s+NORMATIVA)\s+N[O°º.]*\s*\d{1,5}\s*,?\s*"
    r"DE\s+\d{1,2}\s+DE\s+[A-Z]+\s+DE\s+20\d{2}")


def _citacao_quebrada(anterior: str, linha: str) -> bool:
    return bool(PAT_FIM_DE_FRASE_CITANDO.search(anterior)) and not re.search(r"ESTA\s+PORTARIA\s+ENTRA\s+EM\s+VIGOR", linha)


def _tabela_depois_do_fecho(linhas: list[Linha], j: int, proximo: int) -> int | None:
    """"PUBLIQUE-SE" impresso ANTES da tabela (115/2026, DOE de 04/03/2026). Só vale quando a linha seguinte é o título
    das colunas; vai até a última linha seguida com processo. Devolve o fim (exclusivo) ou None."""
    k = j + 1
    if k >= proximo or not all(re.search(rf"\b{c}\b", linhas[k].norm) for c in ("PROCESSO", "MATRICULA", "NOME")):
        return None
    fim = k + 1
    while fim < proximo and PAT_PROCESSO.search(linhas[fim].norm):
        fim += 1
    return fim if fim > k + 1 else None


# Depois da tabela, um novo "O Diretor ..., resolve DEFERIR os processos" é de outra resenha que saiu sem cabeçalho: sem parar ali, as linhas
# dele herdavam o assunto e o resultado da primeira.
PAT_SEGUNDO_DESPACHO = re.compile(r"\bRESOLVEU?\s+(?:IN)?DEFERIR\b")
SEGUNDO_DESPACHO = "segundo despacho dentro da mesma resenha; as linhas dele ficam de fora até conferir no PDF"
PAT_ABRE_PREAMBULO = re.compile(r"^(?:OS?\s+)?(?:DIRETORA?|SECRETARI[OA])\b")


def _fim(linhas: list[Linha], inicio: int, marco: int, proximo: int, tipo: str) -> tuple[int, str | None]:
    """Fim (exclusivo) do ato e eventual pendência de delimitação."""
    teto = MAX_LINHAS_RESENHA if tipo == "RESENHA" else MAX_LINHAS_PORTARIA
    ja_teve_processo = False
    for j in range(marco + 1, min(proximo, marco + 1 + teto)):
        n = linhas[j].norm
        if PAT_PUBLIQUE.match(n):
            depois = _tabela_depois_do_fecho(linhas, j, proximo) if tipo == "RESENHA" and not ja_teve_processo else None
            if depois:
                return depois, "a tabela foi impressa depois do PUBLIQUE-SE; conferir no PDF se ela é desta resenha"
            return j + 1, None
        if PAT_OUTRA_SECRETARIA.match(n) and not PAT_LOTACAO_COM_PROCESSO.match(n):
            return j, None
        if tipo == "RESENHA" and _chave_do_cabecalho(n) == _chave_do_cabecalho(linhas[marco].norm):
            continue                     # cabeçalho do próprio ato repetido na continuação (ver _continuacao_repetida)
        if tipo == "RESENHA" and j > marco + 1 and PAT_PORTARIA_VIZINHA.search(n) and not _citacao_quebrada(linhas[j - 1].norm, n):
            return j, None
        if tipo == "RESENHA" and ja_teve_processo and re.search(r"\bNO\s+USO\s+DAS?\s+ATRIBUICOES\b", n):
            return j, None
        if (tipo == "RESENHA" and ja_teve_processo and PAT_ATO_NORMATIVO_COM_DATA.match(n)
                and not _citacao_quebrada(linhas[j - 1].norm, n)):
            return j, "a resenha termina em um ato normativo datado; conferir se não há linhas faltando"
        if tipo == "RESENHA" and ja_teve_processo and PAT_SEGUNDO_DESPACHO.search(n):
            abre = next((k for k in range(j, max(marco, j - 4), -1) if PAT_ABRE_PREAMBULO.match(linhas[k].norm)), j)
            return abre, SEGUNDO_DESPACHO
        if tipo == "RESENHA" and ja_teve_processo and re.match(r"^\W*REPUB[LI1]{1,3}CA(?:D[AO]S?|C(?:AO|OES)|NDO|R|-SE)\b", n):
            return j + 1, None
        # Cabeçalho de outra unidade no meio do texto (por exemplo, com o número da resenha ilegível):
        # o ato termina ali, para que linhas alheias nunca sejam atribuídas à GEDIV.
        if j > marco + 2 and (n.startswith("SECRETARIA DE ESTADO DA ADMINISTRACAO")
                              or (PAT_OUTRA_GERENCIA.match(n) and not PAT_GEDIV.search(n))):
            return j, "o ato foi encerrado em um cabeçalho de outra unidade; conferir se não há linhas faltando"
        if PAT_PROCESSO.search(n) or PAT_LINHA_SEM_PROCESSO.match(n) or PAT_LINHA_NUMERO_SEM_BARRA.match(n):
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
                or PAT_PORTARIA_VIZINHA.search(n)
                or PAT_ATO_NORMATIVO_COM_DATA.match(n)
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
PAT_ORIGINAL_NUMERICA = re.compile(r"\bEDI\w{2,4}\s+DO\s+DIA\s*:?\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(20\d{2})")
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
_SUFIXOS_DE_NOME = {"NETO", "NETA", "FILHO", "FILHA", "JUNIOR", "SOBRINHO", "SOBRINHA"}
# Palavras que só aparecem na continuação do CARGO quando a célula quebra em duas linhas
# ("TECNICO" / "ADMINISTRATIVO"). O que vier antes delas, na linha de baixo, é continuação do NOME.
_CONTINUACAO_DE_CARGO = {"ADMINISTRATIVO", "ADMINISTRATIVA", "PENAL", "AGROPECUARIO", "AGROPECUARIA", "ESTADUAL", "EST", "FISCAL",
                         "TRIBUTARIO", "TRIBUTARIA", "ENFERMAGEM", "EDUCACAO", "BAS", "BASICA", "SUPERIOR", "MEDIO", "NIVEL",
                         "SAUDE", "ORQUESTRA", "LABORATORIO", "ESPECIALIZADO", "ESPECIALIZADA", "JUDICIARIO", "CIVIL", "DE", "EM", "I", "II", "III"}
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
# "B CC": a letra única da última célula lida em dobro ("Cc"); o destino é C e a origem continua sendo B (066, 07/02/2026).
PAT_CLASSE_DESTINO_DOBRADA = re.compile(r"\s([A-F])\s+([A-F])\2$")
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
    "ANABELA", "ANACARLA", "ANALICE", "ANALIA", "ANAMARIA", "MARIALVA", "MARIANGELA", "JOSEFA", "JOSEFINA", "JOSEMAR", "JOSEMIR",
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
PAT_LOTACAO_COLADA = re.compile(
    r"^SEC[. ]?EST(?=(?:EDUCACAO|SAUDE|FAZENDA|SEGUR|ADM|ADMINISTRACAO|PLAN|COMUNIC|GOVERNO|DESENV|DESENVOLVIMENTO|INFRA)\b)")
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


# Traço longo, espaço junto do traço ou ponto no lugar dele ("620.868 -1", DOE de 16/09/2026; "167.023.9", 14/10/2026): sem
# isto a linha perdia o último dígito, o nome e o cargo. Só com UM algarismo depois do traço e um nome em seguida.
PAT_TRACO_DA_MATRICULA = re.compile(r"(?<![\w/.-])(?:(\d{3}\.\d{3}|\d{5,7})(?: ?[‐‑‒–—−] ?| -|- | - )|(\d{3}\.\d{3})\.)(\d)(?=\s+[A-Z]{2})")
# Ponto, barra ou espaço fora do lugar ("90.000-1", "900001/1", "900 001-1", "900001.1"): a linha entrava sem matrícula e sem nome.
PAT_MATRICULA_FORA_DO_PADRAO = re.compile(r"(?<![\w/.-])(?:(\d{2})\.(\d{3})-|(\d{3}) (\d{3})-|(\d{5,7})[/.])(\d)(?=\s+[A-Z]{2})")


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
            # A letra "A" encosta na seguinte e o PDF perde o espaço ("FULANAAPARECIDA", 043/2026, DOE 05/02/2026)
            m = None if separado else re.fullmatch(r"([A-Z]{4,}[^AEIOU]A)(A[A-Z]{4,})", p)
            if m:
                separado = f"{m.group(1)} {m.group(2)}"
        partes.append(separado or p)
    return " ".join(partes)


def _lotacao_e_nome(texto: str | None) -> tuple[str, str] | None:
    """"SEC.EST.SAUDE NOME SOBRENOME" → (lotação, nome). Só com lotação da lista impressa e nome de duas palavras ou mais."""
    grafia = next((g for g in sorted(IMPRESSAS, key=len, reverse=True) if (texto or "").startswith(g + " ")), None)
    nome = texto[len(grafia) + 1:].strip() if grafia else ""
    return (grafia, nome) if len(nome.split()) >= 2 and re.fullmatch(r"[A-Z][A-Z .'-]{4,80}", nome) else None


def _limpar_servidor(servidor: str | None) -> str | None:
    if not servidor:
        return None
    limpo = PAT_RUIDO_APOS_NOME.sub("", servidor).strip(" .-")
    return _separar_nomes_colados(limpo) or None


_VOCABULARIO_DE_CARGO = set("""TECNICO TECNICA PROFESSOR PROFESSORA POLICIAL FISCAL AUDITOR AUDITORA AGENTE ANALISTA AUXILIAR
ASSISTENTE ENFERMEIRO ENFERMEIRA MEDICO MEDICA PSICOLOGO PSICOLOGA MOTORISTA DELEGADO DELEGADA ESCRIVAO ESCRIVA PERITO PERITA MUSICO
FARMACEUTICO FARMACEUTICA FISIOTERAPEUTA FONOAUDIOLOGO FONOAUDIOLOGA NUTRICIONISTA ODONTOLOGO ODONTOLOGA BIOQUIMICO BIOQUIMICA
ATENDENTE ENGENHEIRO ENGENHEIRA ADVOGADO ADVOGADA CONTADOR CONTADORA ADMINISTRADOR ARQUIVISTA BIBLIOTECARIO BIBLIOTECARIA PEDAGOGO
PEDAGOGA REGENTE SUPERVISOR ORIENTADOR INSPETOR VIGILANTE DIGITADOR PROGRAMADOR GESTOR ESPECIALISTA INVESTIGADOR PAPILOSCOPISTA
COMISSARIO NECROTOMISTA ASSESSOR ADMINISTRATIVO ADMINISTRATIVA PENAL EDUCACAO BASICA POLICIA CIVIL MILITAR TRIBUTARIO ESTADUAL
OPERACIONAL OFICIAL CRIMINAL VETERINARIO VETERINARIA DEFESA AGROPECUARIO AGROPECUARIA SOCIAL ENFERMAGEM MEDIO SUPERIOR LEGAL ODONTO
QUIMICO LABORATORIO CONTAS PUBLICAS PUBLICO PERICIA COMUNICACAO SERVICO SERVICOS GERAIS PRESTACAO ORQUESTRA MERCADORIAS SAUDE AMBIENTAL
CONTABILIDADE INFORMATICA RADIOLOGIA NUTRICAO HIGIENE DENTAL BUCAL ADMINISTRACAO JUDICIARIO ESPECIALIZADO ESPECIALIZADA FISCALIZACAO
TRANSITO CULTURAL ATIVIDADE ATIVIDADES PLANEJAMENTO ORCAMENTO FINANCAS PENITENCIARIO SEGURANCA ESCOLAR ENSINO JURIDICO JURIDICA
CIRURGIAO DENTISTA BIOLOGO ECONOMISTA ESTATISTICO SOCIOLOGO JORNALISTA ARQUITETO GEOLOGO ZOOTECNISTA AGRONOMO TERAPEUTA OCUPACIONAL
DESENHISTA TOPOGRAFO MECANICO ELETRICISTA TELEFONISTA RECEPCIONISTA SECRETARIO SECRETARIA APOIO MAGISTERIO EXTENSAO RURAL PESQUISADOR
MOTOCICLISTA COZINHEIRO MERENDEIRA PORTEIRO SERVENTE PSIQUIATRA ANESTESISTA PEDIATRA CLINICO GERAL TRABALHO SANITARIO SANITARISTA
VIOLINISTA VIOLISTA VIOLONCELISTA CLARINETISTA FAGOTISTA OBOISTA FLAUTISTA TROMPISTA TROMPETISTA TROMBONISTA TUBISTA PERCUSSIONISTA
TIMPANISTA PIANISTA HARPISTA LUTHIER PUBLICITARIO PUBLICITARIA
REPORTER CONTRABAIXISTA RELACOES ASSESS ASS EDUCACIONAIS OPER FOTOCOPIADORA MUSICA PEIRTO INSTRUTOR TRADUTOR INTERPRETE MAESTRO EXECUTIVO GOVERNAMENTAL ASSISTENCIA REABILITACAO GESTAO""".split())
_CURTAS_DE_CARGO = {"BAS", "EST", "ATIV", "DE", "DA", "DO", "DOS", "DAS", "EM", "E", "ADM", "AUX", "TEC", "PROF"}
PAT_COMECO_DE_CARGO = re.compile(r"^(?:" + _CARGOS + r"|PRESTACAO\b)")
PAT_CARGO_ADIVINHADO = re.compile(r"\*{2,}|\d{3}\.\d{3}-\d|\d{6,}")


PAT_RODAPE_NO_CARGO = re.compile(r"\s+(?:(?:RE)?PUBLICAD[OA]\b|GOVERNO\s+D[OE]\b|GOVERNADOR\b|FUNDACAO\s+CENTRO\b).*$")


def _palavra_de_cargo(palavra: str) -> bool:
    if palavra in _CURTAS_DE_CARGO or palavra in _VOCABULARIO_DE_CARGO:
        return True
    p = re.sub(r"[^A-Z]", "", palavra)
    if re.fullmatch(r"BAS(?:I{1,3}|L{1,3})", p):
        return True
    if len(p) > 8 and any(len(v) >= 6 and p.startswith(v) for v in _VOCABULARIO_DE_CARGO):
        return True                                        # palavras coladas ("TECNICOEM"): ficam como lidas
    # Tolera letra trocada, cortada ou palavra abreviada ("ADMINISTRAT", "DMINISTRATIVO"), nunca sigla curta de ruído.
    return len(p) >= 5 and (any(v.startswith(p) for v in _VOCABULARIO_DE_CARGO)
                            or bool(difflib.get_close_matches(p, _VOCABULARIO_DE_CARGO, n=1, cutoff=0.82)))


def _separar_sobra_do_cargo(cargo: str | None) -> tuple[str | None, str | None]:
    """(cargo, sobra). A leitura de uma célula estreita (níveis em algarismo romano) devolve letras sem sentido coladas ao
    cargo: "MEDICO O G W". A sobra sai do cargo e vai para conferência; nenhum nível é adivinhado a partir dela."""
    if not cargo:
        return cargo, None
    if PAT_CARGO_ADIVINHADO.search(cargo):
        return None, "mais de uma pessoa na mesma célula"
    original = cargo
    cargo = re.sub(r"\bBAS(I{2,3})$", r"BAS \1", cargo)       # "BASI" pode ser "BASICA" cortada: não muda
    cargo = PAT_RODAPE_NO_CARGO.sub("", cargo).strip()     # rodapé da resenha ou da página que desceu junto com a linha
    palavras = cargo.split()
    corte = len(palavras)
    while corte:
        p, anterior = palavras[corte - 1], palavras[corte - 2] if corte > 1 else ""
        if p in ("I", "II", "III", "IV") and (anterior in ("BAS", "BASICA", "EDUCACAO") or anterior == p == "I"):
            break                                          # "PROFESSOR DE EDUCACAO BAS III": o algarismo é do título do cargo
        if anterior in ("DE", "DA", "DO", "DOS", "DAS", "EM") and corte > 2 and re.fullmatch(r"[A-Z]{4,}", p) and p != "NIVEL":
            break                                          # complemento do título ("ANALISTA DE SISTEMAS"), mesmo fora da lista
        if _palavra_de_cargo(p) and p not in _CONECTIVOS and p != "EM":
            break
        corte -= 1
    limpo, sobra = " ".join(palavras[:corte]), " ".join(palavras[corte:])
    if not limpo:
        return None, original
    if not PAT_COMECO_DE_CARGO.match(limpo) and not PAT_CARGO_SEM_INICIAL.match(" " + limpo, 1) and not _palavra_de_cargo(limpo.split()[0]):
        return None, original
    return limpo, sobra or None


def _devolver_inicial_do_cargo(servidor: str | None, cargo: str | None) -> tuple[str | None, str | None]:
    """"FULANA FICTICIA LIMA P | ROFESSOR DE EDUCACAO BAS I I I": a borda da célula separou a inicial do cargo e as letras do
    algarismo. Só junta quando a inicial completa uma palavra conhecida de cargo; fora disso, nada muda."""
    if cargo:
        cargo = re.sub(r"\b(BAS|BASICA) I I( I)?$", lambda m: f"{m.group(1)} II{'I' if m.group(2) else ''}", cargo)
    if servidor and cargo:
        nomes, primeira = servidor.split(), cargo.split()[0]
        if len(nomes) >= 3 and len(nomes[-1]) == 1 and primeira not in _VOCABULARIO_DE_CARGO \
                and nomes[-1] + primeira in _VOCABULARIO_DE_CARGO:
            return " ".join(nomes[:-1]), nomes[-1] + cargo
    return servidor, cargo


def _complemento_bas(cargo: str | None, abaixo: str) -> str | None:
    """Cargo com o "BAS II/III" que desceu de linha e foi lido em pedaços ("B AS II I"). Só quando a linha de baixo é apenas
    isso e o cargo termina em "PROFESSOR DE EDUCACAO"; fora disso, None (114/2026, DOE de 06/03/2026, p. 4)."""
    bas = re.fullmatch(r"BAS(I{2,3})", re.sub(r"\s+", "", abaixo))
    return f"{cargo} BAS {bas.group(1)}" if bas and cargo and re.search(r"\bPROFESSOR DE EDUCACAO$", cargo) else None


def _ponto_da_lotacao(lotacao: str | None) -> str | None:
    """"SEC.ESTEDUCACAO" -> "SEC.EST.EDUCACAO": devolve o ponto que a leitura perdeu, só antes de secretaria conhecida
    (137/2026, DOE de 07/03/2026, p. 26). O texto como lido continua no trecho da decisão."""
    return PAT_LOTACAO_COLADA.sub("SEC.EST.", lotacao) if lotacao else lotacao


def _fim_da_lotacao(lotacao: str | None, abaixo: list[str]) -> tuple[str | None, list[str]]:
    """"SEC.EST.DESENVOLVIMENTO" + "HUMANO ..." na linha de baixo: a célula da lotação vem antes da do nome, e o pedaço só entra se
    completar uma grafia que o Diário imprime (437/2026, DOE de 02/09/2026). O que sobra continua sendo do nome, ou de ninguém."""
    base = _ponto_da_lotacao(lotacao)
    for n in range(len(abaixo), 0, -1) if base else ():
        if " ".join([base, *abaixo[:n]]) in IMPRESSAS:
            return " ".join([base, *abaixo[:n]]), abaixo[n:]
    return lotacao, abaixo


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
    if p <= a:
        return [f"evolução sem avanço ({anterior} → {posterior}); mantida como publicada, conferir no PDF"]
    if p - a > 1:
        return [f"salto de {p - a} posições ({anterior} → {posterior}); mantido como publicado"]
    return []


_DATA_LIDA = r"[0-3O][0-9O]/[01O][0-9O]/(?:19|2[0O])[0-9O]{2}"
PAT_DATAS_E_TOTAL = re.compile(rf"(?:^|\s)(?P<ini>{_DATA_LIDA})\s+(?P<fim>{_DATA_LIDA})\s+(?P<total>(?=[\dO.]*\d)[\dO]{{1,3}}\.[\dO]{{3}}|(?=[\dO]*\d)[\dO]{{1,5}})$")
PAT_PARECER_FIM = re.compile(r"(?:^|\s)((?=\S*\d)[A-Z]{2,}[A-Z0-9.-]*/[A-Z0-9./-]+)$")
PAT_ORIGEM_DO_TEMPO = re.compile(r"(?:^|\s)(TEMPO\s+(?:DE\s+SERVICO\s+)?(?:PUBLICO|PRIVADO)(?:\s+(?:ESTADUAL|FEDERAL|MUNICIPAL))?|"
                                 r"(?:EMPRESA|INICIATIVA)\s+PRIVADA|SERVICO\s+MILITAR|CONVERSAO\s+DE\s+(?:LICENCA(?:\s+ESPECIAL)?|FERIAS))$")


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
            m = PAT_CLASSE_DESTINO_DOBRADA.search(cauda)
            if m and not niveis:
                observacoes = _observar_evolucao(m.group(1), m.group(2), _CLASSES)
                return cauda[:m.start()].strip(), {"classe_anterior": m.group(1), "classe_posterior": m.group(2),
                                                   "observacao": f"classe de destino lida dobrada: {m.group(2) * 2}",
                                                   **({"observacoes": observacoes} if observacoes else {})}
            m = PAT_CLASSES_COLADAS.search(cauda)
            if m and (m.group(1) in _CLASSES or m.group(2) in _CLASSES) and not niveis:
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
            if classes and classes.group(1) in _CLASSES and classes.group(2) in _CLASSES:
                return cauda[:classes.start()].strip(), {"evolucao_lida": f"{classes.group(1)} {classes.group(2)}",
                                                         "observacoes": ["progressão HORIZONTAL publicada com classes, não níveis; "
                                                                         "não convertido, conferir no PDF"]}
        return cauda, {}
    extra = {}
    if eixo == C.TEMPO:
        # Colunas "Origem do tempo | Data Início | Data Final | Total Dias" (resenhas 25, 32 e 260/2026): o total vem DEPOIS
        # das datas, e antes delas pode vir a origem do tempo ou o parecer.
        m = PAT_DATAS_E_TOTAL.search(cauda)
        if m:
            antes = cauda[:m.start()].strip()
            extra = {"dias": int(m.group("total").replace("O", "0").replace(".", "")),
                     "periodo_inicial": m.group("ini").replace("O", "0"), "periodo_final": m.group("fim").replace("O", "0")}
            parecer = PAT_PARECER_FIM.search(antes)
            if parecer:
                extra["parecer"], antes = parecer.group(1), antes[:parecer.start()].strip()
            origem = PAT_ORIGEM_DO_TEMPO.search(antes)
            if origem:
                extra["origem_tempo"], antes = origem.group(1), antes[:origem.start()].strip()
            return antes, extra
    m = re.search(
        r"(?:^|(?<=\s))(?=[\dO]*\d)([0-9O]{1,4})\s+([0-3O][0-9O]/[01O][0-9O]/(?:19|2[0O])[0-9O]{2})\s+([0-3O][0-9O]/[01O][0-9O]/(?:19|2[0O])[0-9O]{2})",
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
        if m and all(re.search(r"[0-9O]", g) for g in m.groups()) and any(any(c.isdigit() for c in g) for g in m.groups()):
            dias = [int(v.replace("O", "0").replace(".", "")) for v in m.groups()]
            return cauda[:m.start()].strip(), dict(zip(("dias_privada", "dias_federal", "dias_estadual", "dias_municipal"), dias))
        # Menos de quatro números lidos: não dá para saber de qual coluna é cada um. Saem do nome e do cargo, e vão para conferência.
        m = re.search(r"((?:\s+(?:\d{1,3}(?:\.\d{3})|\d{1,5}|O))+)$", cauda)
        if m and re.search(r"\d", m.group(1)):
            lidos = [v.replace("O", "0") for v in m.group(1).split()]
            return cauda[:m.start()].strip(), {"observacoes": [
                f"dias lidos ({' | '.join(lidos)}) sem a coluna de cada um (Privada, Federal, Estadual, Municipal); conferir no PDF"]}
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
# 23/12/2026: vale também o processo antigo só com números ("99999999-9"), seguido da matrícula (076/2026, DOE de 05/02/2026).
PAT_LINHA_SEM_PROCESSO = re.compile(r"^(?P<lido>[A-Z0-9]{2,6}\s*-\s*(?:PSE|PRC|OFI)\b\S*\s+|\d{8}-\d\s+)?"
                                    r"(?P<mat>\d{3}\.\d{3}-\d|\d{5,7}-\d)\s+(?=[A-Z][A-Z .'-]{4,})")
# Número impresso sem a barra e matrícula sem traço ("SDS-OFI-202699999 9999999 NOME", 382/2026, DOE de 09/07/2026: 17
# decisões). Matrícula sem traço só vale aqui, logo depois do número; sozinha, um número qualquer do texto não é decisão.
PAT_LINHA_NUMERO_SEM_BARRA = re.compile(r"^(?P<lido>[A-Z]{2,6}\s*-\s*(?:PSE|PRC|OFI)\s*-\s*20\d{5,11})\s+"
                                        r"(?P<mat>\d{6,8})\s+(?=[A-Z][A-Z .'-]{4,})")
# Processo impresso e não lido ("? 999999-9 NOME", "? ? NOME", 459/2026, DOE de 03/09/2026: onze linhas sumiam sem aviso). A linha existe:
# entra incompleta e fica retida. Só vale com palavra de verdade depois, para que o ruído de uma figura não vire decisão.
ILEGIVEL = "?"
PAT_LINHA_ILEGIVEL = re.compile(r"^\?\s+(?=(?:\d{3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8}|\?)\s+(?:\?\s+)?[A-Z][A-Z.'-]*\s+[A-Z][A-Z .'-]{4,})")


def _marcos_da_linha(norm: str) -> list[_Marco]:
    marcos = [
        _Marco(m.start(), m.end(), _processo(m))
        for m in PAT_PROCESSO.finditer(norm)
        if not PAT_PROSA_APOS_PROCESSO.match(norm[m.end():]) and not PAT_PROSA_ANTES_PROCESSO.search(norm[:m.start()])
    ]
    if marcos:
        return marcos
    sem = PAT_LINHA_SEM_PROCESSO.match(norm) or PAT_LINHA_NUMERO_SEM_BARRA.match(norm)
    if sem:
        lido = sem.group("lido").strip() if sem.group("lido") else None
        return [_Marco(0, sem.start("mat"), None, lido)]
    ilegivel = PAT_LINHA_ILEGIVEL.match(norm)
    if ilegivel:
        return [_Marco(0, ilegivel.end(), None, ILEGIVEL)]
    return []


PAT_MATRICULA_NO_CABECALHO = re.compile(r"\bMATR[IÍ1L]CU[LI1]A\b", re.I)
PAT_ROTULO_PROCESSO = re.compile(r"^(?:N\s*[º°O]\.?\s*)?(?:D[OE]\s+)?PROCESSO$", re.I)
PAT_ROTULO_DOCUMENTO = re.compile(r"^(?:N\s*[º°O0]\.?\s*)?(?:D[OE]\s+)?DOCUMENTO$", re.I)
PAT_ROTULO_DOCUMENTO_MISTO = re.compile(r"^(?:N\s*[º°O0]\.?\s*)?(?:D[OE]\s+)?DOCUMENTO\b.{0,28}\bPROCESSO\b", re.I)
PAT_PROCESSO_NUMERICO = re.compile(r"\d{6,9}-\d")
PAT_PRAZO = re.compile(r"\bpelo\s+prazo\s+de\s+((?:até\s+)?\d{1,3}\s*(?:\([^)]{2,40}\)\s*)?(?:anos?|m[eê]s(?:es)?|dias?))\b", re.I)
PAT_PARECER_NO_CABECALHO = re.compile(r"\bPROCESSO\b.*\bPARECER\s+MATR[IÍ1L]CU[LI1]A\b", re.I)
PAT_CELULA_PARECER = re.compile(r"^(?:N[RO°º]?\.?\s*)?(\d{1,5}/20\d{2})\s+(?=\d)")
PAT_DOCUMENTO_LITERAL = re.compile(PAT_PROCESSO.pattern, re.I)



def _cabecalho_da_grade(corpo: list[Linha], i: int) -> str | None:
    """Cabeçalho (com "Matrícula") mais próximo acima da linha `i`, no mesmo ato."""
    return next((l.texto for l in reversed(corpo[:i])
                 if PAT_MATRICULA_NO_CABECALHO.search(l.texto) and not PAT_MATRICULA.search(l.texto)), None)


def _rotulo_da_primeira_coluna(corpo: list[Linha], i: int) -> str | None:
    """Rótulo impresso da coluna à esquerda de "Matrícula" no cabeçalho da grade que governa a linha `i`: o cabeçalho
    mais próximo acima dela, no mesmo ato. Sem cabeçalho acima, None."""
    cabecalho = _cabecalho_da_grade(corpo, i)
    if cabecalho is None:
        return None
    return re.sub(r"\s+", " ", cabecalho[:PAT_MATRICULA_NO_CABECALHO.search(cabecalho).start()]).strip(" |¦│┃")


# Título de outro órgão logo abaixo da tabela, em minúsculas ("Fundação Centro Integrado de", 402/2026, DOE de 25/07/2026). As células
# das resenhas trazem nome e lotação em maiúsculas.
PAT_TITULO_DE_ORGAO = re.compile(r"\s*(?:Funda[çc][ãa]o|Instituto|Companhia|Empresa|Universidade|Ag[êe]ncia|Secretaria|Departamento)\s+[A-ZÀ-Ý]?[a-zà-ÿ]")


def _titulo_de_merito(norm: str) -> str | None:
    achado = PAT_TITULO_MERITO.match(norm)
    return ("INDEFERIDO" if achado.group(1) else "DEFERIDO") if achado else None


def _decisoes(ato: Ato, corpo: list[Linha], chave_arquivo: str) -> list[Decisao]:
    marcos = [(i, m) for i, linha in enumerate(corpo) if i > 0 or not _resenha_no_cabecalho(linha.norm)
              for m in _marcos_da_linha(linha.norm)]
    # Linhas sem processo só contam DEPOIS da primeira linha com processo, ou num ato sem nenhum processo
    # reconhecido (assim o texto corrido do preâmbulo nunca vira decisão).
    primeira_com_processo = next((i for i, m in marcos if m.processo), None)
    # A linha com o processo ilegível vale depois de outra linha da tabela ou logo abaixo do cabeçalho das colunas.
    inicio_da_tabela = min((i for i, m in marcos if m.lido != ILEGIVEL and (m.processo or primeira_com_processo is None)), default=len(corpo))
    marcos = [(i, m) for i, m in marcos if i > inicio_da_tabela or (_cabecalho_da_grade(corpo, i) if m.lido == ILEGIVEL else
                                                                   m.processo or primeira_com_processo is None)]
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
    # Prazo escrito no texto do ato (066/2026, DOE de 03/02/2026): literal, só na licença de interesses particulares.
    achado_prazo = PAT_PRAZO.search(" ".join(l.texto for l in corpo[:marcos[0][0]])) if marcos and ato.subcategoria == "TS-03" else None
    prazo = achado_prazo.group(1) if achado_prazo else None
    decisoes, repeticoes = [], {}
    ultima_ancora = None
    for n, (i, achado) in enumerate(marcos):
        linha = corpo[i]
        proxima_linha = marcos[n + 1][0] if n + 1 < len(marcos) else len(corpo)
        mesma_linha = n + 1 < len(marcos) and marcos[n + 1][0] == i
        primeira = linha.norm[achado.fim:marcos[n + 1][1].inicio if mesma_linha else None]
        espacada = MARCA_ESPACADA in primeira
        primeira = re.sub(r"\s+", " ", PAT_MOBILIARIO_COLADO.sub("", primeira.replace(MARCA_ESPACADA, ""))).strip()
        continuacao, ambigua = [], False
        for j in range(i + 1, proxima_linha if not mesma_linha else i + 1):
            if MARCA_AMBIGUA in corpo[j].norm:
                ambigua = True          # fragmento que a leitura não soube atribuir: não é colado a esta pessoa
                break
            if (len(continuacao) >= 4 or PAT_PUBLIQUE.match(corpo[j].norm) or PAT_CABECALHO_UNIDADE.match(corpo[j].norm)
                    or PAT_RODAPE_TABELA.match(corpo[j].norm) or PAT_PORTARIA_VIZINHA.search(corpo[j].norm)
                    or re.match(r"^\W*(?:REPUBLICAD|PUBLICAD)", corpo[j].norm) or j in titulos or PAT_TITULO_DE_ORGAO.match(corpo[j].texto)):
                break
            if ato.eixo == C.TEMPO and re.fullmatch(r"\W*[A-Z]?\W*", corpo[j].norm):
                continue                # letra solta é sujeira da imagem, não continuação (067/2026, DOE de 03/02/2026)
            continuacao.append(corpo[j].norm)
        acima_ambigua = i > 0 and MARCA_AMBIGUA in corpo[i - 1].norm
        antes = linha.norm[:achado.inicio].strip() if not (n and marcos[n - 1][0] == i) else ""
        lotacao = antes if 3 <= len(antes) <= 60 and not PAT_MERITO.search(antes) and "PROCESSO" not in antes else None

        # A linha do processo é lida primeiro; as linhas de continuação (células quebradas) só completam o que faltar.
        matricula = servidor = cargo = separacao_duvidosa = None
        matricula_ilegivel = False
        detalhe: dict = {}
        resto = _limpar_bordas(primeira if primeira else " ".join(continuacao))
        resto = PAT_TRACO_DA_MATRICULA.sub(lambda t: f"{t.group(1) or t.group(2)}-{t.group(3)}", resto, count=1)
        if not PAT_MATRICULA_LINHA.search(resto):
            resto = PAT_MATRICULA_FORA_DO_PADRAO.sub(lambda t: f"{''.join(x for x in t.groups()[:5] if x)}-{t.group(6)}", resto, count=1)
        usou_continuacao = not primeira and bool(continuacao)
        # Coluna "Nº Parecer" impressa entre o processo e a matrícula (108/2026, DOE de 25/02/2026): só com o rótulo no cabeçalho.
        parecer = PAT_CELULA_PARECER.match(resto)
        if parecer and PAT_PARECER_NO_CABECALHO.search(_cabecalho_da_grade(corpo, i) or ""):
            resto = resto[parecer.end():]
        else:
            parecer = None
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
        elif re.match(r"\? [A-Z]{2}", resto):
            resto = resto[2:]           # matrícula impressa e não lida: o nome e o cargo, legíveis, não se perdem com ela
            matricula_ilegivel = True
        resto, detalhe = _evolucao(resto, ato.eixo, ato.modalidade, ato.subcategoria)
        if parecer:
            detalhe = {**detalhe, "parecer": parecer.group(1)}
        # Etapa 05.3.5: traço vertical da grade da tabela lido como caractere ("| NOME") não faz parte do nome. Sem
        # isto, nome e cargo ficavam vazios em todas as linhas da tabela (resenha 570/2026, DOE de 07/11/2026).
        resto = _limpar_bordas(PAT_TRACO_DA_GRADE.sub(" ", resto))
        resto = re.sub(r"^[\s.,;:/\-«»<>'\"`´~^]+", "", resto)
        resto = _juntar_letras_espacadas(resto)
        # 22/12/2026 (089 de 10/02/2026, p. 5): "RAFAEL ... CORDEIRO ?": a última célula (lotação) não foi lida com segurança e o
        # "?" solto no fim fazia perder também o nome, que estava legível. O nome entra; a lotação fica pendente, sem palpite.
        lotacao_ilegivel = cargo_ilegivel = False
        if ato.eixo == C.PROGRESSAO:
            # O mesmo com a célula do cargo (594/2026, DOE de 04/12/2026: 14 nomes legíveis saíam vazios).
            sem_marca = re.sub(r"(?<=[A-Z]{2}) \?$", "", resto)
            if sem_marca != resto and "?" not in sem_marca and len(sem_marca.split()) >= 2 and PAT_NOME.fullmatch(sem_marca):
                resto, cargo_ilegivel = sem_marca, True
        if ato.eixo == C.TEMPO:
            sem_marca = re.sub(r"(?<=[A-Z]{2}) \?$", "", resto)
            if sem_marca != resto and "?" not in sem_marca and len(sem_marca.split()) >= 2 and PAT_NOME.fullmatch(sem_marca):
                resto, lotacao_ilegivel = sem_marca, not lotacao
        nome = PAT_NOME.match(resto)
        if nome:
            servidor = _limpar_servidor(nome.group(1))
            cauda = resto[nome.end():].strip()
            lot = re.match(r"^(SEC(?:\.|\s+EST)[A-Z. ]{3,50}|SECRETARIA [A-Z ]{3,60})$", cauda)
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
            if ato.eixo == C.TEMPO:
                lotacao, abaixo = _fim_da_lotacao(lotacao, abaixo)
            corte = len(abaixo)
            while corte and _eh_continuacao_de_cargo(abaixo[corte - 1]):
                corte -= 1
            com_bas = _complemento_bas(cargo, continuacao[0])        # linha inteira: _evolucao toma o "II I" por nível
            if com_bas:
                cargo = com_bas
            elif servidor and cargo and 0 < corte < len(abaixo) and all(re.fullmatch(r"[A-Z'.-]+", p) for p in abaixo[:corte]):
                # "NOME ... DOS | TECNICO | A E" na linha do processo e "SANTOS ADMINISTRATIVO" na de baixo
                servidor = _limpar_servidor(f"{servidor} {' '.join(abaixo[:corte])}")
                cargo = _limpar_cargo(f"{cargo} {' '.join(abaixo[corte:])}")
            elif servidor and cargo and corte == 0:
                cargo = _limpar_cargo(f"{cargo} {' '.join(abaixo)}")
            elif servidor and servidor.split()[-1] in _CONECTIVOS and abaixo:
                sufixo = abaixo[1] if len(abaixo) == 2 and abaixo[1] in _SUFIXOS_DE_NOME else ""
                servidor = _limpar_servidor(f"{servidor} {abaixo[0]} {sufixo}".strip())       # "... DOS" + sobrenome que desceu de linha
            elif servidor and len(abaixo) == 1 and abaixo[0] in _SUFIXOS_DE_NOME and servidor.split()[-1] not in _SUFIXOS_DE_NOME:
                servidor = _limpar_servidor(f"{servidor} {abaixo[0]}")       # sozinho na linha de baixo, só pode ser do nome
            # Etapa 05.3.5: vale para os dois eixos. Em tabela que a leitura não reconheceu pela geometria (nenhuma
            # linha com três células), a linha de baixo chega aqui solta; a decisão fica sinalizada para conferência.
            detalhe = {**detalhe, "linha_quebrada": "nome e cargo podem continuar na linha seguinte; conferir no PDF"
                       if ato.eixo == C.PROGRESSAO else "há texto na linha seguinte que pode pertencer a esta decisão; conferir no PDF"}
        nome_com_lotacao = False
        if ato.eixo == C.TEMPO:
            # A matrícula veio depois do nome (o nome ficava dentro da lotação) ou a lotação veio antes do nome (ia para o nome).
            trocado = _lotacao_e_nome(lotacao) if not servidor else _lotacao_e_nome(servidor) if not lotacao else None
            if trocado:
                lotacao, servidor = trocado[0], _limpar_servidor(trocado[1])
            nome_com_lotacao = bool(re.match(r"SEC(?:\.|\s+EST|RETARIA\b)", servidor or ""))
        lotacao = _ponto_da_lotacao(lotacao)
        pendencias = ["lotação impressa e não lida com segurança; conferir no PDF"] if lotacao_ilegivel else []
        if nome_com_lotacao:
            pendencias.append("lotação lida na coluna do nome; conferir no PDF")
        if matricula_ilegivel and not matricula:
            pendencias.append("matrícula impressa e não lida com segurança; conferir no PDF")
        if espacada:
            # Sem os espaços originais, separar o nome em palavras seria adivinhar: fica vazio, para completar pelo PDF.
            servidor = cargo = None
            m_esp = PAT_MATRICULA_LINHA.search(primeira) if not matricula else None
            matricula = _normalizar_matricula_lida(m_esp.group(1)) if m_esp else matricula
            pendencias.append("linha impressa letra a letra; processo e matrícula reunidos, nome a completar pelo PDF")
        if ato.eixo == C.TEMPO and cargo and re.search(r"(?:^|\s)\?(?:\s|$)", cargo):
            # Célula de dias ou de período não lida ("350 ? 22/12/2002", 597/2026, DOE de 05/12/2026): não é cargo.
            pendencias.append(f"dias ou período impressos e não lidos com segurança ({cargo}); conferir no PDF")
            cargo = None
        if ato.eixo == C.PROGRESSAO:
            servidor, cargo = _devolver_inicial_do_cargo(servidor, cargo)
            cargo, sobra = _separar_sobra_do_cargo(cargo)
            # O cargo é a última coluna: palavra inteira depois dele é do próprio cargo, mesmo fora do vocabulário (196/2026, DOE de
            # 08/04/2026). Com coluna de nível ou classe à direita, continua sendo sobra a conferir.
            if cargo and sobra and all(re.fullmatch(r"[A-Z]{4,}", p) and p != "NIVEL" for p in sobra.split()) \
                    and re.search(r"\bCARGO\s*$", _cabecalho_da_grade(corpo, i) or "", re.I):
                cargo, sobra = f"{cargo} {sobra}", None
            if sobra:
                pendencias.append(f"cargo não separado com segurança ({sobra}); conferir no PDF" if cargo is None
                                  else f"leitura sem sentido depois do cargo ({sobra}); classe ou nível a conferir no PDF")
            elif cargo_ilegivel:
                pendencias.append("cargo impresso e não lido com segurança; conferir no PDF")
            elif servidor and not cargo and not separacao_duvidosa and re.search(r"\bCARGO\b", _cabecalho_da_grade(corpo, i) or "", re.I):
                pendencias.append("a tabela tem a coluna Cargo e nenhum cargo foi separado do nome; conferir no PDF")
        processo = achado.processo
        # O padrão de dígitos não decide a semântica da célula. Só muda quando
        # há rótulo próprio no bloco, literal no início e matrícula na mesma linha.
        if processo and achado.inicio == 0:
            rotulo = _rotulo_da_primeira_coluna(corpo, i) or ""
            documento = PAT_ROTULO_DOCUMENTO.fullmatch(rotulo)
            misto_doc_processo = PAT_ROTULO_DOCUMENTO_MISTO.match(rotulo)
            literal = PAT_DOCUMENTO_LITERAL.match(linha.texto)
            mat_na_linha = PAT_MATRICULA_LINHA.match(primeira)
            if ((documento or misto_doc_processo) and literal and mat_na_linha
                    and matricula and _normalizar_matricula_lida(mat_na_linha.group(1)) == matricula):
                processo = None
                if documento:
                    detalhe["numero_documento_impresso"] = literal.group(0)
                    pendencias.append("Nº do Documento é impresso nesta grade; Processo não publicado")
                else:
                    pendencias.append("rótulos Documento e Processo sem separação espacial segura; Processo em revisão")
        elif not processo and achado.lido and PAT_PROCESSO_NUMERICO.fullmatch(achado.lido) \
                and PAT_ROTULO_PROCESSO.fullmatch(_rotulo_da_primeira_coluna(corpo, i) or ""):
            # Número antigo na coluna Processo (076/2026, DOE de 05/02/2026): guardado como impresso, sem virar processo.
            detalhe["processo_impresso"] = dict(texto=achado.lido, pagina=linha.pagina, origem="coluna Processo da mesma linha",
                                                situacao="numeração anterior ao PBDOC", uso="somente conferência")
        documento_sem_barra = (achado.processo is None and achado.lido and re.search(r"-20\d{5,11}$", achado.lido)
                               and PAT_ROTULO_DOCUMENTO.fullmatch(_rotulo_da_primeira_coluna(corpo, i) or ""))
        if documento_sem_barra:
            detalhe["numero_documento_impresso"] = achado.lido
            pendencias.append("Nº do Documento é impresso nesta grade; Processo não publicado")
        elif achado.processo is None:
            pendencias.append("processo não reconhecido na linha; registrado como ausente, sem número presumido"
                              + (f" (grafia publicada: {achado.lido})" if achado.lido not in (None, ILEGIVEL) else ""))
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
        anterior = decisoes[-1] if decisoes else None
        if (anterior and (anterior.pagina != linha.pagina or linha.continua_apos_quebra) and ultima_ancora == achado.processo
                and anterior.matricula == matricula and anterior.servidor == servidor and (achado.processo or matricula)):
            # A mesma linha repetida no alto da página ou da coluna seguinte (continuação): contada uma vez.
            onde = f"p. {linha.pagina}" + (", coluna seguinte ao quadro do expediente" if linha.continua_apos_quebra else "")
            anterior.detalhe.setdefault("pendencias", []).append(
                f"linha repetida na continuação ({onde}); contada uma vez, conferir no PDF")
            continue
        if prazo:
            detalhe = {**detalhe, "prazo_publicado": prazo}
        if pendencias:
            detalhe = {**detalhe, "pendencias": pendencias}
        chave = achado.processo or f"SEM_PROCESSO:{matricula or ''}"
        ordem = repeticoes[chave] = repeticoes.get(chave, 0) + 1
        trecho = " ⏎ ".join(l.texto for l in corpo[i:i + 1 + len(continuacao)])[:400]
        decisoes.append(Decisao(_id(chave_arquivo, ato.id, chave if processo is None else processo, ordem), ato.id, linha.pagina,
                                processo, servidor, matricula, lotacao, cargo, detalhe, resultado, trecho))
        ultima_ancora = achado.processo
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
    if PAT_PROGRESSAO_CORTADA.search(preambulo):
        return _tema_progressao(tema, preambulo, preambulo, "título cortado")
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


# Declaração de quem emite o ato, não mera menção à lotação nem citação de parecer.
_ISSUER_FUNDAC = re.compile(
    r"^[OA]\s+(?:DIRETO[RA]+[ -]+)?PRESIDENTE\s+DA\s+FUNDACAO\s+"
    r"(?:(?:DO|DE)\s+)?DESENVOLVIMENTO\s+DA\s+CRIANCA\s+E\s+DO\s+ADOLESCENTE\b"
)



PAT_TITULO_DE_SECRETARIA = re.compile(r"^\W*SECRETARIA\s+DE\s+ESTADO\b[\s.:-]*(.*)$")
PAT_SEAD = re.compile(r"^D?A?\s*ADMINISTRACAO\b(?!\s+PENITENCIARIA)")
PAT_EMISSOR_SEAD = re.compile(r"SECRETARI[OA]\s+DE\s+ESTADO\s+DA\s+ADMINISTRACAO\b(?!\s+PENITENCIARIA)")


def _no_bloco_da_administracao(linhas, marco: int, fim: int, tipo: str, tem_processo: bool) -> bool:
    """O ato traz a Secretaria de Estado da Administração como emissora ou, sendo resenha, está sob o título dela no Diário."""
    if (tipo == "RESENHA" or tem_processo) and PAT_EMISSOR_SEAD.search(" ".join(l.norm for l in linhas[marco:min(fim, marco + 6)])):
        return True
    if tipo != "RESENHA":
        return False
    for j in range(marco, -1, -1):
        titulo = PAT_TITULO_DE_SECRETARIA.match(linhas[j].norm)
        if titulo:
            nome = titulo.group(1) or (linhas[j + 1].norm if j + 1 < len(linhas) else "")
            if re.match(r"D[AEO]S?\b", nome):
                return bool(PAT_SEAD.match(nome))
    return False


PAT_FIM_COM_EVOLUCAO = re.compile(r"\s(?:[A-F?]\s+[A-F?]|[IVX]{1,4}\s+[IVX]{1,4}|NIVEL\s*\d\s+NIVEL\s*\d)$")


def _linhas_de_evolucao(linhas: list[Linha]) -> list[int]:
    """Linhas de tabela de progressão: processo, matrícula e, no fim, a classe ou o nível anterior e o novo."""
    return [i for i, l in enumerate(linhas)
            if PAT_FIM_COM_EVOLUCAO.search(l.norm) and PAT_PROCESSO.search(l.norm) and PAT_MATRICULA.search(l.norm)]


PAT_ABRE_DECISAO = re.compile(r"\b(?:IN)?DEFER(?:IU|IR)\b")


def _alarme_de_tabela_perdida(linhas: list[Linha], aproveitadas: set[int], chave_arquivo: str, resultado: Resultado) -> None:
    """Rede de segurança: tabela de progressão no bloco da Administração que não virou decisão fica registrada para revisão,
    com a página; nunca some calada (571/2026, DOE de 10/11/2026: a tabela veio sem o título da resenha). Desde a C33 vale também para
    "resolve DEFERIR os processos de ..." com assunto da GEDIV: tempo de serviço, abono e progressão indeferida, que não têm classe no fim."""
    perdidas: dict[int, int] = {}
    for i in _linhas_de_evolucao(linhas):
        if i not in aproveitadas and _no_bloco_da_administracao(linhas, i, i, "RESENHA", True):
            perdidas[linhas[i].pagina] = perdidas.get(linhas[i].pagina, 0) + 1
    for pagina, quantas in perdidas.items():
        resultado.fora_escopo.append(ForaEscopo(
            _id(chave_arquivo, "FORA_ESCOPO", "TABELA_PERDIDA", pagina), "RESENHA", "s/n", pagina, "Tabela de progressão sem resenha reconhecida",
            EX.GERENCIA_INCERTA, f"{quantas} linha(s) de progressão sem título de resenha: analisar o caso", NAO_EXPRESSO))
    sem_titulo = {linhas[i].pagina for i, l in enumerate(linhas)
                  if i not in aproveitadas and l.pagina not in perdidas and PAT_ABRE_DECISAO.search(l.norm)
                  and _tema(" ".join(x.norm for x in linhas[i:i + 4]))["eixo"] and _no_bloco_da_administracao(linhas, i, i, "RESENHA", True)}
    for pagina in sorted(sem_titulo):
        resultado.fora_escopo.append(ForaEscopo(
            _id(chave_arquivo, "FORA_ESCOPO", "ASSUNTO_SEM_RESENHA", pagina), "RESENHA", "s/n", pagina, "Assunto da GEDIV sem resenha reconhecida",
            EX.GERENCIA_INCERTA, "deferimento ou indeferimento sem título de resenha: analisar o caso", NAO_EXPRESSO))


def classificar(paginas, chave_arquivo: str = "", *, pdf_evidencia=None) -> Resultado:
    """paginas: sequência de (número da página, texto). chave_arquivo: SHA-256 do PDF, para ids estáveis."""
    if pdf_evidencia is not None:
        paginas = list(paginas)
    linhas = _linhas(paginas)
    for i, corrigida in numeros_no_padrao([l.norm for l in linhas]).items():
        linhas[i].norm = corrigida          # `texto` continua como está impresso; o ato leva o aviso
    resultado = Resultado()
    ids_usados: dict[str, int] = {}
    inicios = _inicios(linhas)
    aproveitadas: set[int] = set()        # linhas de atos que viraram resultado ou registro com motivo
    cobertas: set[int] = set()            # linhas dentro de resenhas/portarias: "Lei nº ..." ali é citação, não ato normativo
    for n, (inicio, tipo, marco) in enumerate(inicios):
        proximo = inicios[n + 1][0] if n + 1 < len(inicios) else len(linhas)
        fim, pendencia = _fim(linhas, inicio, marco, proximo, tipo)
        cobertas.update(range(inicio, fim))
        corpo = linhas[inicio:fim]
        norm = " ".join(l.norm for l in corpo)
        if tipo == "PORTARIA":
            # Texto corrido parte a palavra no fim da linha ("PROGRESSAO FUN- CIONAL", portaria 006/2026-DEREH, DOE de 28/08/2026):
            # sem juntar, o assunto não era reconhecido e o "sem efeito" sumia sem aviso.
            norm = PAT_PALAVRA_PARTIDA.sub("", norm)
        cabecalho = _resenha_no_cabecalho(linhas[marco].norm) if tipo == "RESENHA" else _portaria_no_cabecalho(linhas[marco].norm)
        numero = f"{int(cabecalho.group(1))}/{cabecalho.group(2)}" if int(cabecalho.group(1)) != SEM_NUMERO else NUMERO_ILEGIVEL
        sufixo = _sufixo_do_cabecalho(cabecalho.group(3))
        sigla_corrigida = False
        if sufixo:
            # OCR de página em imagem pode ler a barra como uma letra a mais ("/IDEREH"): não é outra gerência.
            # A sigla é corrigida e o ato leva pendência; nunca é descartado em silêncio (334/2026, DOE 11/06/2026).
            corrigido = PAT_BARRA_LIDA_COMO_LETRA.sub("/", PAT_SIGLA_COM_LETRA_ESPURIA.sub("", sufixo))
            sigla_corrigida = corrigido != sufixo
            if sigla_corrigida:
                norm = norm.replace(sufixo, corrigido, 1) if sufixo in norm else f"{norm} {corrigido}"
                sufixo = corrigido

        gediv, gerencia_por_ocr = gerencia_gediv(norm)
        if gediv and pendencia == SEGUNDO_DESPACHO:
            resultado.fora_escopo.append(ForaEscopo(
                _id(chave_arquivo, "FORA_ESCOPO", "SEGUNDO_DESPACHO", numero, linhas[min(fim, len(linhas) - 1)].pagina, n), "RESENHA", NUMERO_ILEGIVEL,
                linhas[min(fim, len(linhas) - 1)].pagina, f"Despacho sem título depois da resenha {numero}", EX.GERENCIA_INCERTA,
                "deferimento ou indeferimento sem título de resenha: analisar o caso", NAO_EXPRESSO))
        outra_sigla = bool(sufixo and re.search(r"[-/](?!DEREH\b|GS\b|SEAD\b|SAD\b|GEDIV\b)[A-Z]{3,10}", sufixo))
        primeiro = PAT_PROCESSO.search(norm)
        preambulo = norm[:primeiro.start()] if primeiro else norm[:1500]
        tema = _tema(preambulo)
        cauda = _cauda_do_ato(linhas, fim, proximo)
        regiao = " ".join([preambulo[:300], *(l.norm for l in corpo[-8:]), cauda])      # título do ato + logo abaixo da tabela
        natureza, subtipo = _natureza_ato(norm, regiao)
        pagina = linhas[marco].pagina
        impresso_fora_do_padrao = tipo == "RESENHA" and not _resenha_no_cabecalho(C.normalizar(linhas[marco].texto))
        titulo = f"{'Resenha' if tipo == 'RESENHA' else 'Portaria'} nº {numero}"

        def excluir(motivo: str, expressao: str, vinculo_ato: str) -> None:
            aproveitadas.update(range(inicio, fim))
            aviso = " | gerência lida com erro de OCR; reconhecida pelo cabeçalho inteiro" if gerencia_por_ocr else ""
            resultado.fora_escopo.append(ForaEscopo(_id(chave_arquivo, "FORA_ESCOPO", tipo, numero, pagina), tipo, numero, pagina,
                                                    titulo, motivo, expressao[:120 - len(aviso)] + aviso, vinculo_ato))

        if not tema["eixo"] and tipo == "RESENHA" and natureza == C.ORIGINAL and not outra_sigla and _linhas_de_evolucao(corpo) \
                and not PAT_OUTRA_GERENCIA.search(norm) and _no_bloco_da_administracao(linhas, marco, fim, tipo, bool(primeiro)):
            excluir(EX.GERENCIA_INCERTA, "tabela de progressão sem o assunto reconhecido: analisar o caso", NAO_EXPRESSO)

        # Confirme a declaração no começo do próprio ato, na página do título.
        abertura = [l.norm for l in linhas[marco + 1:min(fim, marco + 6)] if l.pagina == pagina]
        emissor_externo = next((m for n in range(min(3, len(abertura)))
                                if (m := _ISSUER_FUNDAC.match(" ".join(abertura[n:])))), None)
        if emissor_externo:
            excluir(EX.OUTRO_ORGAO, emissor_externo.group(), NAO_EXPRESSO)
            continue

        if not gediv:
            dereh = PAT_DEREH.search(norm)
            incerta = not outra_sigla and PAT_GEDIV_INCERTA.search(norm)
            if incerta:
                excluir(EX.GERENCIA_INCERTA, incerta.group(0), NAO_EXPRESSO)     # para revisão, com página e motivo
                continue
            outra_gerencia = outra_sigla or PAT_OUTRA_GERENCIA.search(norm)
            if outra_gerencia or not dereh:
                if tema["eixo"]:
                    resultado.descartados += 1
                    if not dereh and _no_bloco_da_administracao(linhas, marco, fim, tipo, bool(primeiro)):
                        excluir(EX.GERENCIA_INCERTA, "bloco da Administração, sem a gerência no cabeçalho: analisar o caso", NAO_EXPRESSO)
                if outra_gerencia and dereh:
                    # Ato da estrutura da SEAD/DEREH atribuído a outra gerência: registrado para não reaparecer.
                    expressao = sufixo if outra_sigla else PAT_OUTRA_GERENCIA.search(norm).group(0)
                    excluir(EX.OUTRA_GERENCIA, f"{expressao} | {materia_da_outra_gerencia(norm)}", NAO_EXPRESSO)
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
        aproveitadas.update(range(inicio, fim))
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

        id_ato_base = _id(chave_arquivo, tipo, numero, natureza, pagina)
        ocorrencia_ato = ids_usados[id_ato_base] = ids_usados.get(id_ato_base, 0) + 1
        id_ato = id_ato_base if ocorrencia_ato == 1 else _id(chave_arquivo, tipo, numero, natureza, pagina, ocorrencia_ato)
        ato = Ato(
            id=id_ato, tipo=tipo, numero=numero, sufixo=sufixo, pagina=pagina,
            pagina_final=corpo[-1].pagina, vinculo=vinculo, expressao_vinculo=gediv.group(0) if gediv else None,
            data_expediente=_data_do_expediente(linhas, marco, fim, norm),
            natureza=natureza, eixo=tema["eixo"], modalidade=tema["modalidade"], condicao=tema["condicao"],
            grupo=tema["grupo"], grupo_expressao=tema["grupo_expressao"], subcategoria=tema["subcategoria"],
            resultado=_merito(preambulo), texto=trecho[:6000], pendencias=list(tema["pendencias"]),
        )
        if natureza == C.REPUBLICACAO:
            original = _data_original(regiao)
            rotulo = {"POR_INCORRECAO": "republicado por incorreção", "PARA_CORRECAO": "republicado para correção"}.get(subtipo, "republicação")
            ato.pendencias.append(f"{rotulo}" + (f"; publicação original em {original}" if original else "; publicação original: N/A (data não identificada)"))
        if impresso_fora_do_padrao:
            impresso = linhas[marco].texto.strip()[:90]
            ato.pendencias.append(
                f'número da resenha não reconhecido no cabeçalho ("{impresso}"); conferir no PDF' if numero == NUMERO_ILEGIVEL else
                f'número da resenha impresso fora do padrão ("{impresso}"); lido como {numero}, com o ano da data do expediente')
        if tipo == "RESENHA" and natureza == C.ORIGINAL and not ato.data_expediente:
            ato.pendencias.append("data do expediente não lida no cabeçalho (cortada ou não impressa); o campo fica vazio")
        if ocorrencia_ato > 1 and numero != NUMERO_ILEGIVEL:
            ato.pendencias.append("cabeçalho do ato repetido na mesma página; instâncias reconciliadas, conferir no PDF")
        if pendencia:
            ato.pendencias.append(pendencia)
        if sigla_corrigida:
            ato.pendencias.append("sigla do cabeçalho lida com um caractere a mais (leitura por imagem); conferir no PDF")
        if gerencia_por_ocr:
            ato.pendencias.append("nome da gerência lido com erro de OCR; reconhecido pelo cabeçalho inteiro; conferir no PDF")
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
            # O carimbo sai depois do fecho (na cauda) ou, sem "Publique-se", no fim do próprio ato (072/2026, DOE de
            # 05/02/2026). Só aceitar uma data inequívoca, com o marcador próprio de republicação ("REPUBLICADO"/"REPUBLICAR").
            carimbo = cauda if re.search(r"\bREPUBLICA(?:D[OA]|R) POR INCORRECAO\b", cauda) else regiao
            if (natureza == C.REPUBLICACAO and subtipo == "POR_INCORRECAO" and not publicacoes
                    and re.search(r"\bPUBLICAD[OA] NO D[.0OE ]+EDICAO DO DIA", carimbo)
                    and len(PAT_ORIGINAL_NUMERICA.findall(carimbo)) == 1
                    and re.search(r"\bREPUBLICA(?:D[OA]|R) POR INCORRECAO\b", carimbo)
                    and original and original == _data_original(carimbo)):
                publicacoes = [original]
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
            if natureza == C.REPUBLICACAO:
                # Descontar apenas as ocorrências identificadas como Documento na grade.
                documentos = Counter(d.detalhe["numero_documento_impresso"] for d in decisoes
                                     if d.detalhe.get("numero_documento_impresso"))
                if documentos:
                    ocorrencias = Counter(_processo(m) for m in PAT_PROCESSO.finditer(norm))
                    evento = resultado.eventos[-1]
                    evento.processos_citados = [p for p in evento.processos_citados
                                                if p not in documentos or ocorrencias[p] > documentos[p]]
            resultado.decisoes += decisoes
            resultado.atos.append(ato)
        elif natureza != C.ORIGINAL:
            resultado.atos.append(ato)

    _alarme_de_tabela_perdida(linhas, aproveitadas, chave_arquivo, resultado)
    _atos_normativos(linhas, cobertas, chave_arquivo, resultado)
    if pdf_evidencia is not None:
        from .evidencia_grade import registrar
        registrar(resultado, paginas, chave_arquivo, pdf_evidencia)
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
