"""Outras licenças (regra da responsável, 18/12/2026): licença maternidade e licença paternidade.

A GEDIV publica essas licenças no DOE dentro de resenhas que também trazem licenças de saúde, mas elas não são de
responsabilidade da GEDIV. Por isso:
- ficam numa contagem própria ("Outras licenças"), separada dos atos da GEDIV;
- não entram no total da GEDIV, não criam subeixo de Tempo de Serviço e não se misturam com saúde, prorrogação de
  saúde, saúde de familiar ou Licença Especial;
- a classificação segue o SUBTÍTULO FÍSICO de cada bloco ("Tipo de Licença => Licença Maternidade"), nunca o cabeçalho
  geral da resenha;
- campos (secretaria, regime, dias, início, término) só são guardados quando impressos na própria linha; datas de início
  e término não substituem a data do Diário.

Entrada: as páginas já lidas e gravadas na base (tabela `pagina`). Saída: tabela `outra_licenca`. Linhas com o subtítulo
certo mas sem a parte final impressa reconhecível (regime, dias e datas) ficam com situação PENDENTE_DE_LEITURA, sem
valores presumidos. Nada aqui altera atos, decisões ou exclusões já gravados.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ...nucleo.banco import normalizar_texto
from .classificador import PAT_GEDIV

SUBTIPOS = ("MATERNIDADE", "PATERNIDADE")

# "Nº da Resenha : 004/2026" ou "RESENHA Nº : 004/2026"
PAT_RESENHA = re.compile(r"(?:N[O°º.]*\s*DA\s+RESENHA|RESENHA\s+N[O°º.]*)\s*:?\s*(\d{1,5})\s*/\s*(20\d{2})")
PAT_SUBTITULO = re.compile(r"^\W*TIPO\s+DE\s+LICEN[CÇ]A\s*=?>?\s*(.*)$")
# Parte final de uma linha da grade: regime, dias e as duas datas, como impressos.
# O regime aparece como sigla (RPPS/RGPS) ou por extenso (ESTATUTARIO, PRESTADOR, COMISSIONADO...), sempre literal.
PAT_CAUDA = re.compile(r"\b(RPPS|RGPS|CLT|ESTATUTARI[OA]|PRESTADOR(?:A)?|COMISSIONAD[OA]|CELETISTA|EFETIV[OA]|CONTRATAD[OA])"
                       r"\s+(\d{1,3})\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s*$")
PAT_MATRICULA = re.compile(r"(?<![\w/.-])(\d{3}\.\d{3}-\d|\d{2,3}\.\d{3}-\d|\d{5,7}-\d|\d{6,8})(?![\w/-])")
PAT_FIM_DO_ATO = re.compile(r"^\W*PUBLIQUE-?\s*SE\b")
# Fim do bloco: cabeçalho de outra secretaria (inclusive quebrado em duas linhas: "Secretaria de Estado" / "da Saúde"),
# portaria, "O SECRETÁRIO..." ou "RESOLVE" — texto corrido de outro ato, não linha da grade.
PAT_OUTRA_SECAO = re.compile(r"^(?:SECRETARIA\s+DE\s+ESTADO(?!\s+DA\s+ADMINISTRACAO)\b|PORTARIA\b|O\s+SECRETARI[OA]\b|RESOLVE\b)")


def subtipo_do_subtitulo(resto_normalizado: str) -> str | None:
    """MATERNIDADE / PATERNIDADE pelo próprio subtítulo; qualquer outro tipo (saúde, prorrogação, familiar,
    especial) devolve None. "MATERNIDADE (180 DIAS)" é variação de rótulo: não se deduz dias individuais dele."""
    t = resto_normalizado
    if re.search(r"\bSAUDE\b|PRORROGA|FAMILIAR|ESPECIAL|TRATAMENTO", t):
        return None
    if re.search(r"\bMATERNIDADE\b", t):
        return "MATERNIDADE"
    if re.search(r"\bPATERNIDADE\b", t):
        return "PATERNIDADE"
    return None


@dataclass
class OutraLicenca:
    id: str
    sha256: str
    data_publicacao: str
    pagina: int
    resenha: str | None
    subtipo: str
    rotulo_publicado: str
    situacao: str                      # LIDA | PENDENTE_DE_LEITURA
    regime: str | None = None
    dias: str | None = None
    inicio: str | None = None
    termino: str | None = None
    matricula: str | None = None
    texto: str = ""                    # linha impressa (privada; não sai em relatório público)
    pendencias: list = field(default_factory=list)


def extrair(paginas: list[tuple[int, str]], sha256: str, data_publicacao: str) -> list[OutraLicenca]:
    """paginas: (número, texto já reconstruído pela leitura). Só considera blocos de resenha da GEDIV."""
    saida: list[OutraLicenca] = []
    resenha, gediv, subtipo, rotulo = None, False, None, ""
    contagem: dict[str, int] = {}
    for numero, texto in paginas:
        linhas = (texto or "").split("\n")
        for i, bruta in enumerate(linhas):
            n = normalizar_texto(bruta)
            if not n:
                continue
            m = PAT_RESENHA.search(n)
            if m:
                resenha = f"{int(m.group(1)):03d}/{m.group(2)}"
                janela = " ".join(normalizar_texto(x) for x in linhas[i:i + 4])
                gediv, subtipo, rotulo = bool(PAT_GEDIV.search(janela)), None, ""
                continue
            mat = PAT_MATRICULA.search(n)
            cauda = PAT_CAUDA.search(n)
            # A 1ª coluna da grade também começa com "SECRETARIA DE ESTADO DA ..." (órgão do servidor): só é cabeçalho de
            # outra seção a linha sem matrícula e sem a parte final da grade.
            if PAT_FIM_DO_ATO.match(n) or (PAT_OUTRA_SECAO.match(n) and not mat and not cauda):
                resenha, gediv, subtipo, rotulo = None, False, None, ""
                continue
            s = PAT_SUBTITULO.match(n)
            if s:
                subtipo = subtipo_do_subtitulo(s.group(1)) if gediv else None
                rotulo = bruta.strip()
                continue
            if not (gediv and subtipo):
                continue
            if not mat and not cauda:
                continue                              # cabeçalho de coluna ou texto que não é linha da grade
            chave = f"{sha256}|{numero}|{resenha}|{subtipo}|{(mat.group(1) if mat else '')}"
            contagem[chave] = contagem.get(chave, 0) + 1
            ident = hashlib.sha256(f"{chave}|{contagem[chave]}".encode()).hexdigest()[:24]
            item = OutraLicenca(id=ident, sha256=sha256, data_publicacao=data_publicacao, pagina=numero, resenha=resenha,
                                subtipo=subtipo, rotulo_publicado=rotulo, situacao="LIDA" if cauda else "PENDENTE_DE_LEITURA",
                                matricula=mat.group(1) if mat else None, texto=bruta.strip()[:300])
            if cauda:
                item.regime, item.dias, item.inicio, item.termino = cauda.groups()
            else:
                item.pendencias.append("regime, dias e datas não reconhecidos na mesma linha; conferir no PDF")
            if not mat:
                item.pendencias.append("matrícula não reconhecida na linha; conferir no PDF")
            saida.append(item)
    return saida


ESQUEMA = """CREATE TABLE IF NOT EXISTS outra_licenca (
    id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, data_publicacao TEXT NOT NULL, pagina INTEGER NOT NULL, resenha TEXT,
    subtipo TEXT NOT NULL, rotulo_publicado TEXT, situacao TEXT NOT NULL, regime TEXT, dias TEXT, inicio TEXT,
    termino TEXT, matricula TEXT, texto TEXT, pendencias TEXT)"""


def gravar(banco: Path) -> dict:
    """Reprocessa todas as edições lidas da base e regrava a tabela outra_licenca (idempotente)."""
    con = sqlite3.connect(banco)
    try:
        con.execute(ESQUEMA)
        con.execute("DELETE FROM outra_licenca")
        pubs = con.execute("SELECT DISTINCT p.sha256, substr(p.data_publicacao, 1, 10) FROM publicacao p "
                           "JOIN pagina g ON g.sha256 = p.sha256 ORDER BY 2, 1").fetchall()
        total, por = 0, {}
        for sha, data in pubs:
            paginas = con.execute("SELECT numero, texto FROM pagina WHERE sha256 = ? ORDER BY numero", (sha,)).fetchall()
            for it in extrair(paginas, sha, data):
                d = asdict(it)
                d["pendencias"] = json.dumps(d["pendencias"], ensure_ascii=False)
                con.execute(f"INSERT INTO outra_licenca ({', '.join(d)}) VALUES ({', '.join('?' * len(d))})", list(d.values()))
                total += 1
                por[it.subtipo] = por.get(it.subtipo, 0) + 1
        con.commit()
        return {"linhas": total, "por_subtipo": por, "edicoes_examinadas": len(pubs)}
    finally:
        con.close()


def principal(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Outras licenças (maternidade/paternidade), contagem separada da GEDIV")
    ap.add_argument("--dados", required=True, help="pasta com observatorio.sqlite3")
    a = ap.parse_args(argv)
    print(json.dumps(gravar(Path(a.dados) / "observatorio.sqlite3"), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(principal())
