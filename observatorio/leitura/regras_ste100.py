"""Motor determinístico de regras de leitura e validação no padrão ASD-STE100 (GEDIV/SEAD-PB).

Princípios ASD-STE100 aplicados ao domínio GEDIV:
- Uma regra por verificação, sem ambiguidade.
- Vocabulário fechado para Eixos, Subeixos/Modalidades, Classes, Níveis, Grupos e Resultados.
- Zero invenção ou preenchimento por suposição: qualquer lacuna ou conflito retorna RETER
  com código de motivo auditável.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata


EIXOS_VALIDOS = ("Progressão Funcional", "Tempo de Serviço/Contribuição")

SUBEIXOS_PROGRESSAO = ("Progressão Vertical", "Progressão Horizontal")

SUBEIXOS_TEMPO_SERVICO = (
    "Anotação de Tempo de Serviço/Contribuição",
    "Desaverbação de Tempo de Serviço",
    "Licença para Tratar de Interesses Particulares",
    "Desistência de Licença de Interesse Particular",
    "Licença Especial",
    "Conversão de Licença Especial em Tempo de Serviço",
    "Conversão de Férias",
    "Abono de Permanência",
)

CLASSES_VERTICAIS = ("A", "B", "C", "D", "E", "F")
NIVEIS_HORIZONTAIS = ("I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")

GRUPOS_PCCR: dict[str, str] = {
    "MAG": "Magistério",
    "SSA": "Saúde",
    "GAJ": "Polícia Penal / Apoio Judiciário",
    "FAP": "Fiscalização Agropecuária",
    "AST": "Técnicos Administrativos",
    "ANS": "Nível Superior",
    "ESP": "Grupo Especial",
    "DPS": "Divulgação e Promoção",
    "SFT": "Servidores Fiscais Tributários",
    "OSPB": "Orquestra Sinfônica",
    "GPC": "Polícia Civil",
    "SEI": "Informática",
    "SAT": "Área Tecnológica",
    "ACI": "Auditoria e Controle Interno",
    "PPGG": "Políticas Públicas e Gestão Governamental",
    "INT": "Interpa",
}

RESULTADOS_VALIDOS = ("Deferido", "Indeferido")

ROTULOS_PROIBIDOS = {
    "nao informado",
    "outros",
    "outro",
    "nao lido",
    "desconhecido",
    "indefinido",
    "(deixar em branco)",
}

MATRICULA_COLADA_NO_NOME_RE = re.compile(r"(?:^|\s)(?:\d{3}\.\d{3}-\d|\d{5,6}-\d|\d{6,8})(?=\s|$|[,;/\-])")

ORGAO_NO_NOME_RE = re.compile(
    r"(?:\b(?:SECRETARIA|SEC\.?\s*EST(?:ADO)?|DIRETORIA|GER[ÊE]NCIA|FUNDA[ÇC][ÃA]O|"
    r"INSTITUTO|AUTARQUIA|POL[ÍI]CIA\s+(?:CIVIL|MILITAR|PENAL)|CORPO\s+DE\s+BOMBEIROS|"
    r"PROCURADORIA|CONTROLADORIA|GOVERNO\s+DO\s+ESTADO|DEPARTAMENTO|SUPERINTEND[ÊE]NCIA|"
    r"HOSPITAL\s+(?:GERAL|REGIONAL|ESTADUAL)|PENITENCI[ÁA]RIA|PRES[ÍI]DIO|ESCOLA\s+ESTADUAL)\b|"
    r"^(?:SEAD|SES|SEE|SEAP|SEFAZ|SEDH|SECTIES|SEINFRA|DEREH|GEDIV|CGE|PBPREV|DETRAN|CODATA|CEHAP|INTERPA)$)",
    re.IGNORECASE,
)

EXCLUSOES_ESCOPO_RE = re.compile(
    r"\b(?:VAC[ÂA]NCIA|LICEN[ÇC]A\s+(?:M[ÉE]DICA|PARA\s+TRATAMENTO\s+DE\s+SA[ÚU]DE)|"
    r"CONVERS[ÃA]O\s+EM\s+PEC[ÚU]NIA|REDU[ÇC][ÃA]O\s+DE\s+CARGA\s+HOR[ÁA]RIA)\b",
    re.IGNORECASE,
)


def _norm(texto: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", s).strip().lower()


def normalizar_eixo(valor: str | None) -> str | None:
    n = _norm(valor)
    if n in ("progressao", "progressao funcional"):
        return "Progressão Funcional"
    if n in ("tempo", "tempo de servico", "tempo de servico/contribuicao"):
        return "Tempo de Serviço/Contribuição"
    return None


def normalizar_subeixo(eixo: str | None, valor: str | None) -> str | None:
    n = _norm(valor)
    if not n or n in ROTULOS_PROIBIDOS:
        return None
    if eixo == "Progressão Funcional":
        if "vertical" in n:
            return "Progressão Vertical"
        if "horizontal" in n:
            return "Progressão Horizontal"
        return None
    if eixo == "Tempo de Serviço/Contribuição":
        if "pecunia" in n:
            return None
        mapa = {
            "anotacao de tempo de servico/contribuicao": "Anotação de Tempo de Serviço/Contribuição",
            "anotacao de tempo de servico": "Anotação de Tempo de Serviço/Contribuição",
            "desaverbacao": "Desaverbação de Tempo de Serviço",
            "desaverbacao de tempo de servico": "Desaverbação de Tempo de Serviço",
            "licenca para tratar de interesses particulares": "Licença para Tratar de Interesses Particulares",
            "desistencia de licenca de interesse particular": "Desistência de Licença de Interesse Particular",
            "desistencia de licenca para tratar de interesses particulares": "Desistência de Licença de Interesse Particular",
            "licenca especial": "Licença Especial",
            "conversao de licenca especial em tempo de servico": "Conversão de Licença Especial em Tempo de Serviço",
            "conversao de ferias": "Conversão de Férias",
            "abono de permanencia": "Abono de Permanência",
        }
        return mapa.get(n)
    return None


def normalizar_grupo(valor: str | None) -> str | None:
    if not valor:
        return None
    s = str(valor).strip()
    if _norm(s) in ROTULOS_PROIBIDOS:
        return None
    sigla = s.split("·")[0].strip().upper()
    if sigla in GRUPOS_PCCR:
        return sigla
    return None


def normalizar_classe(valor: str | None) -> str | None:
    if not valor:
        return None
    s = str(valor).strip().upper()
    m = re.fullmatch(r"(?:CLASSE\s+)?([A-F])", s)
    return m.group(1) if m else None


def normalizar_nivel(valor: str | None) -> str | None:
    if not valor:
        return None
    s = str(valor).strip().upper()
    m = re.fullmatch(r"(?:N[ÍI]VEL\s+)?([IVX]{1,4})", s)
    if m and m.group(1) in NIVEIS_HORIZONTAIS:
        return m.group(1)
    return None


def normalizar_resultado(valor: str | None) -> str | None:
    n = _norm(valor)
    if "indefer" in n:
        return "Indeferido"
    if "defer" in n:
        return "Deferido"
    return None


@dataclass(frozen=True)
class DecisaoEntrada:
    eixo: str | None
    subeixo: str | None
    resultado: str | None
    grupo: str | None = None
    valor_anterior: str | None = None
    valor_novo: str | None = None
    orgao_emissor: str | None = None
    vinculo_gediv_comprovado: bool = True
    texto_ato: str = ""
    nome: str | None = None
    matricula: str | None = None
    data: str | None = None
    resenha: str | None = None
    exigir_identificacao: bool = False


@dataclass
class ResultadoValidacaoSTE100:
    status: str  # "APROVADO", "RETER", "EXCLUIR"
    eixo: str | None = None
    subeixo: str | None = None
    grupo: str | None = None
    resultado: str | None = None
    anterior: str | None = None
    novo: str | None = None
    motivos: list[str] = field(default_factory=list)


def validar_decisao_ste100(dec: DecisaoEntrada) -> ResultadoValidacaoSTE100:
    """Valida uma decisão segundo o protocolo controlado ASD-STE100 da GEDIV."""
    # Regra 1: Exclusões obrigatórias de escopo
    if EXCLUSOES_ESCOPO_RE.search(dec.texto_ato or "") or EXCLUSOES_ESCOPO_RE.search(dec.subeixo or ""):
        return ResultadoValidacaoSTE100(
            status="EXCLUIR",
            motivos=["FORA_ESCOPO_GEDIV: vacância, licença médica/saúde, pecúnia ou carga horária"],
        )

    # Regra 2: Hierarquia SEAD -> DEREH -> GEDIV
    if not dec.vinculo_gediv_comprovado:
        return ResultadoValidacaoSTE100(
            status="RETER",
            motivos=["VINCULO_GEDIV_NAO_COMPROVADO: confirmar atribuição na cadeia SEAD -> DEREH -> GEDIV"],
        )

    motivos: list[str] = []
    if dec.exigir_identificacao:
        if not dec.nome or not str(dec.nome).strip() or _norm(dec.nome) in ROTULOS_PROIBIDOS:
            motivos.append("NOME_AUSENTE")
        else:
            if MATRICULA_COLADA_NO_NOME_RE.search(str(dec.nome)):
                motivos.append("MATRICULA_COLADA_NO_NOME")
            if ORGAO_NO_NOME_RE.search(str(dec.nome).strip()):
                motivos.append("ORGAO_OU_SECRETARIA_NO_NOME")
        if not dec.matricula or not str(dec.matricula).strip() or _norm(dec.matricula) in ROTULOS_PROIBIDOS:
            motivos.append("MATRICULA_AUSENTE")
    eixo = normalizar_eixo(dec.eixo)
    if not eixo:
        motivos.append("EIXO_INVALIDO_OU_AUSENTE")

    subeixo = normalizar_subeixo(eixo, dec.subeixo) if eixo else None
    if not subeixo:
        motivos.append("SUBEIXO_OU_MODALIDADE_FORA_CATALOGO")

    resultado = normalizar_resultado(dec.resultado)
    if not resultado:
        motivos.append("RESULTADO_INVALIDO_OU_AUSENTE")

    grupo: str | None = None
    anterior: str | None = None
    novo: str | None = None

    if eixo == "Progressão Funcional":
        grupo = normalizar_grupo(dec.grupo)
        if not grupo:
            motivos.append("GRUPO_PCCR_AUSENTE_OU_NAO_HOMOLOGADO")

        if subeixo == "Progressão Vertical":
            anterior = normalizar_classe(dec.valor_anterior)
            novo = normalizar_classe(dec.valor_novo)
            # Impede intercambiar nível romano no lugar de classe
            if dec.valor_anterior and not anterior and normalizar_nivel(dec.valor_anterior):
                motivos.append("TROCA_CLASSE_POR_NIVEL_ANTERIOR")
            if dec.valor_novo and not novo and normalizar_nivel(dec.valor_novo):
                motivos.append("TROCA_CLASSE_POR_NIVEL_NOVO")
            if resultado == "Deferido":
                if not anterior:
                    motivos.append("CLASSE_ANTERIOR_NAO_LIDA_A_F")
                if not novo:
                    motivos.append("CLASSE_NOVA_NAO_LIDA_A_F")

        elif subeixo == "Progressão Horizontal":
            anterior = normalizar_nivel(dec.valor_anterior)
            novo = normalizar_nivel(dec.valor_novo)
            # Impede intercambiar classe letra no lugar de nível
            if dec.valor_anterior and not anterior and normalizar_classe(dec.valor_anterior):
                motivos.append("TROCA_NIVEL_POR_CLASSE_ANTERIOR")
            if dec.valor_novo and not novo and normalizar_classe(dec.valor_novo):
                motivos.append("TROCA_NIVEL_POR_CLASSE_NOVA")
            if resultado == "Deferido":
                if not anterior:
                    motivos.append("NIVEL_ANTERIOR_NAO_LIDO_I_X")
                if not novo:
                    motivos.append("NIVEL_NOVO_NAO_LIDO_I_X")

    elif eixo == "Tempo de Serviço/Contribuição":
        # No Tempo de Serviço o Diário não traz grupo nem classe/nível; aceitar grupo vazio
        grupo = normalizar_grupo(dec.grupo) if dec.grupo else None

    if motivos:
        return ResultadoValidacaoSTE100(
            status="RETER",
            eixo=eixo,
            subeixo=subeixo,
            grupo=grupo,
            resultado=resultado,
            anterior=anterior,
            novo=novo,
            motivos=motivos,
        )

    return ResultadoValidacaoSTE100(
        status="APROVADO",
        eixo=eixo,
        subeixo=subeixo,
        grupo=grupo,
        resultado=resultado,
        anterior=anterior,
        novo=novo,
        motivos=[],
    )


# Regra adicional (05/12/2026): separação limpa de Nome, Matrícula (pontuada, com hífen ou só dígitos) e Cargo opcional.
MATRICULA_COLADA_RE = re.compile(
    r"(?:^|\s)(\d{3}\.\d{3}-\d|\d{5,6}-\d|\d{6,8})(?=\s|$|[,;/\-])"
)
CARGOS_CONHECIDOS_RE = re.compile(
    r"(?:\s*[-–/|,]\s*|\s+)("
    r"T[ÉE]C(?:NICO)?\.?\s*ADM(?:INISTRATIVO)?|"
    r"PROFESSOR(?:A)?(?:\s+DE\s+EDUCA[ÇC][ÃA]O\s+B[ÁA]SICA)?|"
    r"AGENTE\s+(?:PENITENCI[ÁA]RIO|DE\s+SEGURAN[ÇC]A\s+PENITENCI[ÁA]RIA|ADMINISTRATIVO)|"
    r"POLICIAL\s+PENAL|"
    r"AUXILIAR\s+(?:ADMINISTRATIVO|DE\s+SERVI[ÇC]OS)|"
    r"ENFERMEIR[OA]|T[ÉE]CNICO\s+DE\s+ENFERMAGEM|M[ÉE]DIC[OA]|"
    r"AUDITOR(?:A)?\s+FISCAL|ANALISTA\s+[A-ZÀ-Ú\s]{3,30}"
    r")\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class IdentificacaoServidor:
    nome: str
    matricula: str | None = None
    cargo: str | None = None


def separar_nome_matricula_cargo(texto_bruto: str | None) -> IdentificacaoServidor:
    """Separa nome, matrícula (pontuada, com hífen ou só dígitos) e cargo opcional.

    Cargo ausente retorna None sem gerar erro, pois a maioria das resenhas não publica cargo.
    """
    s = re.sub(r"\s+", " ", str(texto_bruto or "")).strip()
    if not s:
        return IdentificacaoServidor(nome="", matricula=None, cargo=None)

    matricula: str | None = None
    m_mat = MATRICULA_COLADA_RE.search(s)
    if m_mat:
        matricula = m_mat.group(1).strip()
        s = (s[: m_mat.start()] + " " + s[m_mat.end() :]).strip()
        s = re.sub(r"\s+", " ", s).strip(" -–/|,")

    cargo: str | None = None
    m_cargo = CARGOS_CONHECIDOS_RE.search(s)
    if m_cargo:
        cargo = re.sub(r"\s+", " ", m_cargo.group(1)).strip()
        s = s[: m_cargo.start()].strip(" -–/|,")

    return IdentificacaoServidor(nome=s, matricula=matricula, cargo=cargo)


def _norm_matricula_chave(mat: str | None) -> str:
    return re.sub(r"[^0-9]", "", str(mat or ""))


def validar_lote_painel_ste100(
    decisoes: list[DecisaoEntrada],
) -> tuple[list[tuple[DecisaoEntrada, ResultadoValidacaoSTE100]], list[tuple[DecisaoEntrada, ResultadoValidacaoSTE100]]]:
    """Valida um lote completo antes de subir para o Painel Unificado e Excel.

    Aplica todas as regras ASD-STE100 + trava obrigatória de Nome, Matrícula e
    bloqueio de duplicata exata na mesma resenha (data + resenha + matrícula + subeixo).
    Retorna `(aprovadas, retidas_ou_excluidas)`.
    """
    aprovadas: list[tuple[DecisaoEntrada, ResultadoValidacaoSTE100]] = []
    retidas: list[tuple[DecisaoEntrada, ResultadoValidacaoSTE100]] = []
    chaves_vistas: set[tuple[str, str, str, str]] = set()

    for dec in decisoes:
        dec_check = DecisaoEntrada(
            eixo=dec.eixo,
            subeixo=dec.subeixo,
            resultado=dec.resultado,
            grupo=dec.grupo,
            valor_anterior=dec.valor_anterior,
            valor_novo=dec.valor_novo,
            orgao_emissor=dec.orgao_emissor,
            vinculo_gediv_comprovado=dec.vinculo_gediv_comprovado,
            texto_ato=dec.texto_ato,
            nome=dec.nome,
            matricula=dec.matricula,
            data=dec.data,
            resenha=dec.resenha,
            exigir_identificacao=True,
        )
        res = validar_decisao_ste100(dec_check)
        if res.status != "APROVADO":
            retidas.append((dec, res))
            continue

        chave = (
            str(dec.data or "")[:10],
            str(dec.resenha or "").strip().lower(),
            _norm_matricula_chave(dec.matricula),
            str(res.subeixo or ""),
        )
        if chave[2] and chave in chaves_vistas:
            retidas.append(
                (
                    dec,
                    ResultadoValidacaoSTE100(
                        status="RETER",
                        eixo=res.eixo,
                        subeixo=res.subeixo,
                        grupo=res.grupo,
                        resultado=res.resultado,
                        anterior=res.anterior,
                        novo=res.novo,
                        motivos=["DUPLICATA_EXATA_MESMA_RESENHA"],
                    ),
                )
            )
            continue
        if chave[2]:
            chaves_vistas.add(chave)
        aprovadas.append((dec, res))

    return aprovadas, retidas
