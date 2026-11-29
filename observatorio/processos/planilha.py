"""Processos da gerência, alimentados por uma planilha Excel importada todos os dias.

Regras:
- a planilha é ACUMULATIVA: cada processo existe uma única vez (chave = número do processo só com letras e
  algarismos); processo novo é incluído; processo que já existe é atualizado só nos campos preenchidos (célula vazia
  não apaga o que já se sabe); processo que não aparece na planilha de hoje continua guardado;
- toda mudança de campo fica no histórico (valor anterior, valor novo, importação, momento);
- cada importação registra autor, arquivo, SHA-256, contagens e avisos; o mesmo arquivo não é importado duas vezes;
- as colunas são reconhecidas pelo NOME do cabeçalho (com sinônimos, sem acento nem maiúsculas); colunas que o
  sistema não conhece são guardadas como "extras", sem perda;
- os dados ficam em `processos.sqlite3` (pasta privada de dados, fora do Git), separado do banco principal.
Só biblioteca padrão.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import re
import sqlite3
import unicodedata
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ARQUIVO_BANCO = "processos.sqlite3"
LIMITE_ARQUIVO = 15 * 1024 * 1024
LIMITE_DESCOMPACTADO = 200 * 1024 * 1024
LIMITE_LINHAS = 50_000
LINHAS_PARA_ACHAR_CABECALHO = 20

CAMPOS = ("numero", "data_entrada", "servidor", "matricula", "lotacao", "cargo", "assunto", "situacao")
ROTULOS = {"numero": "Processo", "data_entrada": "Data de entrada", "servidor": "Servidor", "matricula": "Matrícula",
           "lotacao": "Lotação", "cargo": "Cargo", "assunto": "Assunto", "situacao": "Situação"}
SINONIMOS = {
    "numero": {"PROCESSO", "NUMERO DO PROCESSO", "NUMERO PROCESSO", "N PROCESSO", "N DO PROCESSO", "NUM PROCESSO",
               "PROCESSO SEI", "NO PROCESSO", "NR PROCESSO", "N PROCESSO SEI"},
    "data_entrada": {"DATA", "DATA ENTRADA", "DATA DE ENTRADA", "ENTRADA", "DATA ABERTURA", "DATA DE ABERTURA",
                     "ABERTURA", "DATA DO PROCESSO", "DATA PROTOCOLO", "DATA DE PROTOCOLO", "DATA CADASTRO",
                     "DATA DE CADASTRO", "DATA DE RECEBIMENTO", "DATA RECEBIMENTO"},
    "servidor": {"SERVIDOR", "NOME", "NOME DO SERVIDOR", "NOME SERVIDOR", "INTERESSADO", "REQUERENTE"},
    "matricula": {"MATRICULA", "MATRICULA DO SERVIDOR", "MAT", "MATR"},
    "lotacao": {"LOTACAO", "ORGAO", "UNIDADE", "SECRETARIA", "ORGAO DE LOTACAO", "LOTACAO DO SERVIDOR"},
    "cargo": {"CARGO", "CARGO DO SERVIDOR", "FUNCAO"},
    "assunto": {"ASSUNTO", "TIPO", "TIPO DE PROCESSO", "OBJETO", "DESCRICAO", "TEMA", "TIPO DO PROCESSO"},
    "situacao": {"SITUACAO", "STATUS", "ETAPA", "ANDAMENTO", "SITUACAO ATUAL"},
}

ESQUEMA = """
CREATE TABLE IF NOT EXISTS importacao (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    momento       TEXT NOT NULL,
    autor         TEXT NOT NULL,
    arquivo       TEXT NOT NULL,
    sha256        TEXT NOT NULL UNIQUE,
    linhas        INTEGER NOT NULL DEFAULT 0,
    novos         INTEGER NOT NULL DEFAULT 0,
    atualizados   INTEGER NOT NULL DEFAULT 0,
    iguais        INTEGER NOT NULL DEFAULT 0,
    recusadas     INTEGER NOT NULL DEFAULT 0,
    repetidas     INTEGER NOT NULL DEFAULT 0,
    colunas       TEXT NOT NULL DEFAULT '{}',
    avisos        TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS processo (
    chave                  TEXT PRIMARY KEY,
    numero                 TEXT NOT NULL,
    data_entrada           TEXT,
    servidor               TEXT,
    matricula              TEXT,
    lotacao                TEXT,
    cargo                  TEXT,
    assunto                TEXT,
    situacao               TEXT,
    extras                 TEXT NOT NULL DEFAULT '{}',
    primeira_importacao_id INTEGER NOT NULL REFERENCES importacao(id),
    ultima_importacao_id   INTEGER NOT NULL REFERENCES importacao(id),
    criado_em              TEXT NOT NULL,
    atualizado_em          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS processo_primeira ON processo (primeira_importacao_id);
CREATE TABLE IF NOT EXISTS processo_historico (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    chave         TEXT NOT NULL,
    importacao_id INTEGER NOT NULL,
    campo         TEXT NOT NULL,
    anterior      TEXT,
    novo          TEXT,
    momento       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS historico_chave ON processo_historico (chave);
"""


class PlanilhaInvalida(ValueError):
    """A planilha não pode ser importada (arquivo ilegível, sem coluna de processo, grande demais...)."""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sem_acento(texto) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(texto or "")) if unicodedata.category(c) != "Mn")


def normalizar_cabecalho(texto) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", sem_acento(texto).upper())).strip()


def chave_do_processo(numero) -> str:
    return re.sub(r"[^0-9A-Z]", "", sem_acento(numero).upper())


def _texto(valor) -> str:
    return re.sub(r"\s+", " ", str(valor if valor is not None else "")).strip()


def normalizar_data(valor) -> tuple[str, bool]:
    """(texto, valida). Datas válidas voltam em ISO (AAAA-MM-DD); o que não for data volta como veio, com valida=False.
    Aceita dd/mm/aaaa, dd-mm-aaaa, dd.mm.aaaa, aaaa-mm-dd (com ou sem hora) e número de série do Excel."""
    t = _texto(valor)
    if not t:
        return "", True
    if re.fullmatch(r"\d{5}(\.\d+)?", t) and 20000 <= float(t) <= 80000:
        return (date(1899, 12, 30) + timedelta(days=int(float(t)))).isoformat(), True
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:\D.*)?$", t)
    if m:
        d, mes, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\D.*)?$", t)
        if not m:
            return t, False
        a, mes, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(a, mes, d).isoformat(), True
    except ValueError:
        return t, False


# --- leitura da planilha ----------------------------------------------------------------------------------------
def ler_linhas(conteudo: bytes, nome_arquivo: str) -> list[list[str]]:
    if not conteudo:
        raise PlanilhaInvalida("o arquivo está vazio")
    if len(conteudo) > LIMITE_ARQUIVO:
        raise PlanilhaInvalida(f"arquivo grande demais (máximo {LIMITE_ARQUIVO // (1024 * 1024)} MB)")
    nome = (nome_arquivo or "").lower()
    if nome.endswith(".csv") or (not zipfile.is_zipfile(io.BytesIO(conteudo)) and not nome.endswith(".xlsx")):
        try:
            texto = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = conteudo.decode("latin-1")
        primeira = next((l for l in texto.splitlines() if l.strip()), "")
        delim = ";" if primeira.count(";") >= max(primeira.count(","), primeira.count("\t")) else ("\t" if primeira.count("\t") > primeira.count(",") else ",")
        return [[_texto(c) for c in linha] for linha in csv.reader(io.StringIO(texto), delimiter=delim)]
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            if sum(i.file_size for i in z.infolist()) > LIMITE_DESCOMPACTADO:
                raise PlanilhaInvalida("planilha com conteúdo grande demais")
        from ..operacao.revisao_planilha import ler_xlsx          # leitor de .xlsx da biblioteca padrão
        return ler_xlsx(io.BytesIO(conteudo))                      # type: ignore[arg-type]
    except PlanilhaInvalida:
        raise
    except Exception:
        raise PlanilhaInvalida("não consegui ler o arquivo; envie uma planilha Excel (.xlsx) ou CSV, sem senha")


def mapear_colunas(cabecalho: list[str]) -> tuple[dict[str, int], list[tuple[int, str]]]:
    """({campo: índice da coluna}, [(índice, nome original) das colunas desconhecidas])."""
    achados: dict[str, int] = {}
    extras: list[tuple[int, str]] = []
    for i, bruto in enumerate(cabecalho):
        nome = normalizar_cabecalho(bruto)
        if not nome:
            continue
        campo = next((c for c, sin in SINONIMOS.items() if nome in sin and c not in achados), None)
        if campo:
            achados[campo] = i
        else:
            extras.append((i, _texto(bruto)[:80]))
    return achados, extras


def _achar_cabecalho(linhas: list[list[str]]) -> int:
    for i, linha in enumerate(linhas[:LINHAS_PARA_ACHAR_CABECALHO]):
        if "numero" in mapear_colunas(linha)[0]:
            return i
    raise PlanilhaInvalida("não encontrei a coluna do número do processo (use um cabeçalho como \"Processo\" ou "
                           "\"Número do processo\" na primeira linha); baixe o modelo no painel")


# --- repositório -------------------------------------------------------------------------------------------------
class Processos:
    def __init__(self, caminho: str | Path):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        with self._con() as con:
            con.executescript(ESQUEMA)

    @contextlib.contextmanager
    def _con(self):
        con = sqlite3.connect(self.caminho, timeout=15)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    # --- importação ---
    def importar(self, conteudo: bytes, nome_arquivo: str, autor: str) -> dict:
        autor = _texto(autor)
        if not autor:
            raise PlanilhaInvalida("informe quem está importando")
        sha = hashlib.sha256(conteudo).hexdigest()
        with self._con() as con:
            ja = con.execute("SELECT id, momento, autor FROM importacao WHERE sha256 = ?", (sha,)).fetchone()
        if ja:
            return {"situacao": "JA_IMPORTADO", "importacao": ja["id"], "momento": ja["momento"],
                    "mensagem": "Este mesmo arquivo já foi importado antes; nada foi alterado."}
        linhas = ler_linhas(conteudo, nome_arquivo)
        posicao = _achar_cabecalho(linhas)
        mapa, extras_cols = mapear_colunas(linhas[posicao])
        dados = linhas[posicao + 1:]
        if len(dados) > LIMITE_LINHAS:
            raise PlanilhaInvalida(f"planilha com mais de {LIMITE_LINHAS} linhas; divida em partes")

        lidos: dict[str, dict] = {}                 # chave -> campos (fusão de linhas repetidas no arquivo)
        recusadas: list[dict] = []
        avisos: list[str] = []
        repetidas = datas_invalidas = linhas_com_dados = 0
        for n, linha in enumerate(dados, start=posicao + 2):
            if not any(_texto(c) for c in linha):
                continue
            linhas_com_dados += 1
            pega = lambda campo: _texto(linha[mapa[campo]]) if campo in mapa and mapa[campo] < len(linha) else ""
            numero = pega("numero")
            chave = chave_do_processo(numero)
            if len(chave) < 4:
                recusadas.append({"linha": n, "motivo": "sem número de processo válido"})
                continue
            campos = {c: pega(c) for c in CAMPOS}
            campos["numero"] = numero[:60]
            campos["data_entrada"], valida = normalizar_data(campos["data_entrada"])
            if not valida:
                datas_invalidas += 1
            campos["matricula"] = campos["matricula"][:30]
            extras = {nome: _texto(linha[i])[:300] for i, nome in extras_cols if i < len(linha) and _texto(linha[i])}
            if chave in lidos:
                repetidas += 1
                anterior = lidos[chave]
                for c in CAMPOS[1:]:
                    campos[c] = campos[c] or anterior["campos"][c]
                campos["numero"] = anterior["campos"]["numero"]
                extras = {**anterior["extras"], **extras}
            lidos[chave] = {"campos": campos, "extras": extras}
        if not lidos:
            raise PlanilhaInvalida("a planilha não tem nenhum processo para importar")
        if datas_invalidas:
            avisos.append(f"{datas_invalidas} linha(s) com data de entrada fora do formato (guardada como veio)")
        if recusadas:
            avisos.append(f"{len(recusadas)} linha(s) sem número de processo válido (ex.: linhas "
                          + ", ".join(str(r["linha"]) for r in recusadas[:10]) + ")")
        if "numero" in mapa and not (mapa.keys() - {"numero"}):
            avisos.append("só a coluna do processo foi reconhecida; confira os nomes das outras colunas")

        agora = _agora()
        novos = atualizados = iguais = 0
        with self._con() as con:
            cur = con.execute("INSERT INTO importacao (momento, autor, arquivo, sha256, linhas, colunas, avisos) "
                              "VALUES (?,?,?,?,?,?,?)",
                              (agora, autor[:120], _texto(nome_arquivo)[:200], sha, linhas_com_dados,
                               json.dumps({"reconhecidas": {ROTULOS[c]: _texto(linhas[posicao][i]) for c, i in mapa.items()},
                                           "extras": [n for _, n in extras_cols]}, ensure_ascii=False),
                               json.dumps(avisos, ensure_ascii=False)))
            imp = cur.lastrowid
            for chave, item in lidos.items():
                campos, extras = item["campos"], item["extras"]
                atual = con.execute("SELECT * FROM processo WHERE chave = ?", (chave,)).fetchone()
                if atual is None:
                    con.execute("INSERT INTO processo (chave, numero, data_entrada, servidor, matricula, lotacao, cargo, assunto, "
                                "situacao, extras, primeira_importacao_id, ultima_importacao_id, criado_em, atualizado_em) "
                                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (chave, campos["numero"], campos["data_entrada"] or None, campos["servidor"] or None,
                                 campos["matricula"] or None, campos["lotacao"] or None, campos["cargo"] or None,
                                 campos["assunto"] or None, campos["situacao"] or None,
                                 json.dumps(extras, ensure_ascii=False), imp, imp, agora, agora))
                    novos += 1
                    continue
                mudancas = {c: (atual[c], campos[c]) for c in CAMPOS[1:] if campos[c] and campos[c] != (atual[c] or "")}
                extras_antigos = json.loads(atual["extras"] or "{}")
                extras_novos = {**extras_antigos, **extras}
                if extras_novos != extras_antigos:
                    mudancas["extras"] = (json.dumps(extras_antigos, ensure_ascii=False), json.dumps(extras_novos, ensure_ascii=False))
                if mudancas:
                    sets = ", ".join(f"{c} = ?" for c in mudancas if c != "extras")
                    valores = [mudancas[c][1] for c in mudancas if c != "extras"]
                    if "extras" in mudancas:
                        sets = (sets + ", " if sets else "") + "extras = ?"
                        valores.append(mudancas["extras"][1])
                    con.execute(f"UPDATE processo SET {sets}, ultima_importacao_id = ?, atualizado_em = ? WHERE chave = ?",
                                (*valores, imp, agora, chave))
                    for campo, (antes, depois) in mudancas.items():
                        con.execute("INSERT INTO processo_historico (chave, importacao_id, campo, anterior, novo, momento) "
                                    "VALUES (?,?,?,?,?,?)", (chave, imp, campo, antes, depois, agora))
                    atualizados += 1
                else:
                    con.execute("UPDATE processo SET ultima_importacao_id = ? WHERE chave = ?", (imp, chave))
                    iguais += 1
            con.execute("UPDATE importacao SET novos = ?, atualizados = ?, iguais = ?, recusadas = ?, repetidas = ? WHERE id = ?",
                        (novos, atualizados, iguais, len(recusadas), repetidas, imp))
            total = con.execute("SELECT COUNT(*) FROM processo").fetchone()[0]
        return {"situacao": "IMPORTADO", "importacao": imp, "momento": agora, "linhas_lidas": linhas_com_dados,
                "novos": novos, "atualizados": atualizados, "sem_mudanca": iguais, "recusadas": len(recusadas),
                "repetidas_no_arquivo": repetidas, "total_acumulado": total, "avisos": avisos,
                "colunas_reconhecidas": [ROTULOS[c] for c in mapa], "colunas_extras": [n for _, n in extras_cols]}

    # --- consulta ---
    def resumo(self, publicados: set[str] | None = None) -> dict:
        with self._con() as con:
            total = con.execute("SELECT COUNT(*) FROM processo").fetchone()[0]
            ultima = con.execute("SELECT * FROM importacao ORDER BY id DESC LIMIT 1").fetchone()
            n_imp = con.execute("SELECT COUNT(*) FROM importacao").fetchone()[0]
            por_situacao = [{"situacao": r[0] or "Sem situação informada", "total": r[1]} for r in con.execute(
                "SELECT situacao, COUNT(*) FROM processo GROUP BY situacao ORDER BY COUNT(*) DESC, situacao LIMIT 12")]
            chaves = [r[0] for r in con.execute("SELECT chave FROM processo")] if publicados is not None else []
        return {
            "total": total, "importacoes": n_imp, "por_situacao": por_situacao,
            "publicados_no_doe": sum(1 for c in chaves if c in publicados) if publicados is not None else None,
            "ultima_importacao": None if ultima is None else {
                "id": ultima["id"], "momento": ultima["momento"], "autor": ultima["autor"], "arquivo": ultima["arquivo"],
                "linhas": ultima["linhas"], "novos": ultima["novos"], "atualizados": ultima["atualizados"],
                "sem_mudanca": ultima["iguais"], "recusadas": ultima["recusadas"], "avisos": json.loads(ultima["avisos"] or "[]")},
        }

    def listar(self, busca: str = "", situacao: str = "", limite: int = 50, deslocamento: int = 0,
               publicados: dict[str, list[dict]] | None = None) -> dict:
        limite = max(1, min(int(limite), 200))
        deslocamento = max(0, int(deslocamento))
        onde, args = [], []
        busca = _texto(busca)[:80]
        if busca:
            like = "%" + busca.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            partes = ["numero LIKE ? ESCAPE '\\'", "servidor LIKE ? ESCAPE '\\'", "matricula LIKE ? ESCAPE '\\'",
                      "assunto LIKE ? ESCAPE '\\'", "lotacao LIKE ? ESCAPE '\\'", "situacao LIKE ? ESCAPE '\\'"]
            args += [like] * 6
            chave = chave_do_processo(busca)
            if len(chave) >= 3:
                partes.append("chave LIKE ?")
                args.append(f"%{chave}%")
            onde.append("(" + " OR ".join(partes) + ")")
        if situacao:
            if situacao == "__sem__":
                onde.append("(situacao IS NULL OR situacao = '')")
            else:
                onde.append("situacao = ?")
                args.append(situacao)
        filtro = (" WHERE " + " AND ".join(onde)) if onde else ""
        with self._con() as con:
            ultima = con.execute("SELECT MAX(id) FROM importacao").fetchone()[0]
            total = con.execute(f"SELECT COUNT(*) FROM processo{filtro}", args).fetchone()[0]
            linhas = con.execute(
                f"SELECT p.*, i.momento AS primeira_em FROM processo p JOIN importacao i ON i.id = p.primeira_importacao_id{filtro} "
                "ORDER BY p.primeira_importacao_id DESC, p.data_entrada DESC, p.numero LIMIT ? OFFSET ?",
                (*args, limite, deslocamento)).fetchall()
        itens = []
        for r in linhas:
            doe = (publicados or {}).get(r["chave"], [])
            itens.append({
                "numero": r["numero"], "data_entrada": r["data_entrada"], "servidor": r["servidor"], "matricula": r["matricula"],
                "lotacao": r["lotacao"], "cargo": r["cargo"], "assunto": r["assunto"], "situacao": r["situacao"],
                "extras": json.loads(r["extras"] or "{}"), "novo": r["primeira_importacao_id"] == ultima,
                "na_planilha_desde": (r["primeira_em"] or "")[:10], "atualizado_em": (r["atualizado_em"] or "")[:10],
                "doe": doe[:5]})
        return {"total_filtrado": total, "limite": limite, "deslocamento": deslocamento, "itens": itens}

    def historico_importacoes(self, limite: int = 30) -> list[dict]:
        with self._con() as con:
            return [{"id": r["id"], "momento": r["momento"], "autor": r["autor"], "arquivo": r["arquivo"], "linhas": r["linhas"],
                     "novos": r["novos"], "atualizados": r["atualizados"], "sem_mudanca": r["iguais"], "recusadas": r["recusadas"]}
                    for r in con.execute("SELECT * FROM importacao ORDER BY id DESC LIMIT ?", (max(1, min(int(limite), 200)),))]


def publicacoes_do_doe(banco) -> dict[str, list[dict]]:
    """Liga cada processo da planilha ao que o Diário Oficial já publicou (decisões vigentes da GEDIV no banco principal)."""
    saida: dict[str, list[dict]] = {}
    consulta = ("SELECT d.processo, a.tipo, a.numero, a.sufixo, a.data_publicacao, d.resultado, d.validacao "
                "FROM decisao d JOIN ato a ON a.id = d.ato_id "
                "WHERE d.vigente = 1 AND a.gerencia = 'GEDIV' AND d.processo IS NOT NULL AND d.validacao <> 'REJEITADO' "
                "ORDER BY a.data_publicacao")
    for r in banco.con.execute(consulta):
        chave = chave_do_processo(r["processo"])
        if chave:
            saida.setdefault(chave, []).append({
                "resenha": f"{str(r['tipo']).title()} {r['numero']}{r['sufixo'] or ''}", "data": r["data_publicacao"],
                "resultado": r["resultado"], "validacao": r["validacao"]})
    return saida


def modelo_xlsx() -> bytes:
    """Planilha-modelo VAZIA (só cabeçalho e instruções): nada de dado de exemplo que possa ser importado sem querer."""
    from ..painel.exportacao import xlsx
    cabecalho = [ROTULOS[c] for c in CAMPOS]
    instrucoes = [
        ["Como usar esta planilha"],
        ["1. Preencha a aba Processos, uma linha por processo. Apague nada do cabeçalho (primeira linha)."],
        ["2. A coluna Processo é obrigatória. As demais são opcionais; coluna vazia não apaga o que já está no painel."],
        ["3. Pode enviar a lista completa todo dia: processo que já existe é atualizado, o novo é incluído, nenhum é duplicado."],
        ["4. Datas: dd/mm/aaaa. Colunas extras com outros nomes também são aceitas e guardadas."],
        ["5. No painel, clique no cartão Processos, em Importar planilha Excel, e confirme seu usuário e senha."],
    ]
    return xlsx({"Processos": [cabecalho], "Instrucoes": instrucoes})
