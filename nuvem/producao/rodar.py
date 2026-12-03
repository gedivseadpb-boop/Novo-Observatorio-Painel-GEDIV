"""Leitura 2x por dia na nuvem (GitHub Actions), sem o computador da responsável.

1. baixa do Drive a base do Observatório (nuvem/producao/estado.py); sem base no Drive, só avisa e termina;
2. roda a MESMA rotina do computador (observatorio.operacao.rotina): coleta pela porta de São Paulo, leitura,
   classificação, conferências, planilha do painel, envio ao painel na Cloudflare e descarte dos PDFs;
3. atualiza no Drive a planilha do painel e regrava a base.

O registro é público: mostra só etapas, códigos e contagens. Nada de nomes, matrículas, processos ou PDFs.
Variáveis: GOOGLE_TOKEN (Drive), CLOUDFLARE_API_TOKEN, GEDIV_PORTA_URL e as do GitHub para a identidade da porta.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import estado  # noqa: E402
import migracao
import releitura  # noqa: E402
import reparo  # noqa: E402

PLANILHAS = ("painel-observatorio.csv", "preliminar.json", "situacao-leituras.csv")
SUCESSO, PENDENCIAS = 0, 3


def _conta_cloudflare() -> None:
    """O wrangler precisa saber a conta; ela é descoberta pela chave, sem aparecer no registro."""
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token or os.environ.get("CLOUDFLARE_ACCOUNT_ID"):
        return
    req = urllib.request.Request("https://api.cloudflare.com/client/v4/accounts?per_page=5",
                                 headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=60) as r:
        contas = json.loads(r.read()).get("result") or []
    if len(contas) == 1:
        os.environ["CLOUDFLARE_ACCOUNT_ID"] = contas[0]["id"]


def _atualizar_planilhas(pasta_painel: Path, nomes=PLANILHAS) -> list[str]:
    """Regrava no Drive os arquivos da planilha do painel que já existem lá (criados uma vez pelo computador)."""
    feitos = []
    for nome in nomes:
        local = pasta_painel / nome
        if not local.is_file():
            continue
        q = f"name = '{nome}' and trashed = false and mimeType != 'application/vnd.google-apps.folder'"
        url = estado.API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                                         "includeItemsFromAllDrives": "true"})
        with estado._pedir(url) as r:
            achados = json.loads(r.read()).get("files", [])
        if len(achados) != 1:
            print(f"planilha {nome}: {len(achados)} arquivo(s) com esse nome no Drive; não atualizada", flush=True)
            continue
        tipo = ("application/json" if nome.endswith(".json") else
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if nome.endswith(".xlsx") else "text/csv")
        with estado._pedir(f"{estado.UPLOAD}/{achados[0]['id']}?uploadType=media&supportsAllDrives=true",
                           metodo="PATCH", dados=local.read_bytes(), cabecalhos={"Content-Type": tipo}) as r:
            r.read()
        feitos.append(nome)
    return feitos


RELATORIO_FORA = "linhas-fora-do-painel-conferencia.csv"
PLANILHA_DO_PAINEL = "PAINEL - dados publicados GEDIV.xlsx"
# 03/12/2026, ordem dela: "vai ficar retido até eu ver essa planilha para corrigir". A leitura continua; o envio do
# painel só volta quando ela autorizar (trocar para "1").
PUBLICAR_PAINEL = "0"
_TOTAIS = (("Eixo", "axis"), ("Grupo", "groupLabel"), ("Tipo", "modality"), ("Resultado", "merit"),
           ("Tipo de ato", "actType"))


def _pacote_do_painel(dados: Path) -> dict:
    """Exatamente o pacote que o envio do painel mandaria (com nomes se a tela completa já foi liberada)."""
    from observatorio.nuvem import cloudflare as CF
    try:
        completo = bool(CF._exigir(dados).get("completo_liberado"))
    except Exception:
        completo = False
    if completo:
        return CF.gerar_completo(dados)
    return json.loads((dados / "exportacao" / "preliminar.json").read_text(encoding="utf-8"))


def planilha_do_painel(pacote: dict) -> bytes:
    """Aba Decisoes (uma linha por decisão que iria ao painel) e aba Totais (contagens por eixo, grupo, tipo, resultado,
    tipo de ato e mês). PRIVADA: vai só para o Drive dela."""
    from collections import Counter
    from observatorio.painel.exportacao import xlsx
    linhas = pacote.get("rows") or []
    colunas: list[str] = []
    for r in linhas:
        for k in r:
            if k not in colunas:
                colunas.append(k)
    texto = lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else ("" if v is None else v)  # noqa: E731
    decisoes = [colunas] + [[texto(r.get(c)) for c in colunas] for r in linhas]
    totais = [["Total de decisões que iriam ao painel", len(linhas)], ["", ""]]
    for titulo, chave in _TOTAIS:
        totais.append([titulo, "Decisões"])
        totais += [[str(k or "(vazio)"), n] for k, n in sorted(Counter(r.get(chave) for r in linhas).items(),
                                                                 key=lambda x: (-x[1], str(x[0])))]
        totais.append(["", ""])
    totais.append(["Mês", "Decisões"])
    totais += [[k or "(sem data)", n] for k, n in sorted(Counter((r.get("date") or "")[:7] for r in linhas).items())]
    return xlsx({"Decisoes": decisoes, "Totais": totais})


def _subir_planilha_do_painel(dados: Path) -> int | None:
    pacote = _pacote_do_painel(dados)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / PLANILHA_DO_PAINEL).write_bytes(planilha_do_painel(pacote))
        feitos = _atualizar_planilhas(Path(tmp), (PLANILHA_DO_PAINEL,))
    return len(pacote.get("rows") or []) if feitos else None


def _subir_relatorio_fora_do_painel(dados: Path) -> int | None:
    """Relatório PRIVADO (com nomes) das linhas conferidas que ficaram fora do painel: vai só para o arquivo de mesmo
    nome no Drive dela. No registro público sai apenas a contagem."""
    from observatorio.operacao import gabarito_completo
    from observatorio.painel.exportacao import csv as _csv
    linhas = gabarito_completo.fora_do_painel(dados)
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / RELATORIO_FORA
        local.write_bytes(_csv(linhas))
        feitos = _atualizar_planilhas(Path(tmp), (RELATORIO_FORA,))
    return len(linhas) - 1 if feitos else None


def _fontes_do_gabarito(dados: Path) -> None:
    """De onde vêm as linhas contadas como conferidas: arquivo e aba, com quantos Sim e Não (só números)."""
    from collections import Counter
    from observatorio.operacao import gabarito_completo
    c = gabarito_completo.consolidar(dados, [])
    por = Counter()
    for l in c["linhas"]:
        origem = (l.get("Fonte") or l.get("_arquivo") or "?").replace("\n", " ")[:80]
        por[(origem, l["Resposta"])] += 1
    for (origem, resp), n in sorted(por.items()):
        print(f"FONTE_GABARITO | {origem} | {resp} | {n}", flush=True)


def _contagens(pasta: Path) -> dict:
    with closing(sqlite3.connect(f"file:{(pasta / estado.BANCO).as_posix()}?mode=ro", uri=True)) as con:
        um = lambda sql: int(con.execute(sql).fetchone()[0] or 0)  # noqa: E731
        return {"edicoes": um("SELECT COUNT(*) FROM publicacao WHERE estado = 'BAIXADA'"),
                "ultima_edicao": con.execute("SELECT MAX(data_publicacao) FROM publicacao").fetchone()[0],
                "decisoes_vigentes": um("SELECT COUNT(*) FROM decisao WHERE vigente = 1")}


def _resumo(linhas: list[str]) -> None:
    caminho = os.environ.get("GITHUB_STEP_SUMMARY")
    if caminho:
        with open(caminho, "a", encoding="utf-8") as f:
            f.write("\n".join(linhas) + "\n")


def _isolar_teste() -> None:
    """No teste da nuvem, a planilha mãe e as regras são CÓPIAS de teste: as dela nunca são tocadas."""
    q = "name = 'teste-planilha-mae.xlsx' and trashed = false"
    url = estado.API + "?" + urllib.parse.urlencode({"q": q, "fields": "files(id)", "supportsAllDrives": "true",
                                                     "includeItemsFromAllDrives": "true"})
    with estado._pedir(url) as r:
        achados = json.loads(r.read()).get("files", [])
    if len(achados) != 1:
        raise estado.ErroEstado("cópia de teste da planilha mãe não encontrada; teste parado sem tocar na planilha dela")
    os.environ["GEDIV_BASE_CONFERENCIA_ID"] = achados[0]["id"]
    os.environ["GEDIV_REGRAS_NOME"] = "teste-regras-aprendidas.xlsx"
    os.environ["GEDIV_MINUTOS_EM_USO"] = "0"


def _contagem_do_gabarito(dados: Path) -> None:
    """Só números (nunca nome, matrícula ou nº de resenha): por que o painel não foi enviado."""
    from observatorio.operacao import gabarito_completo
    r = gabarito_completo.verificar(dados, [])
    campos = ("situacao", "linhas_conferidas", "sim", "nao", "sem_correspondencia_na_base", "linhas_com_erro_na_base",
              "erradas_barradas_fora_do_painel", "erradas_que_iriam_ao_painel", "conferidas_sim_que_estao_no_painel",
              "conferidas_nao_que_estao_no_painel", "decisoes_no_painel")
    saida = {k: r.get(k) for k in campos}
    # só o NOME do campo errado (Servidor, Matricula...), sem o nº da resenha nem valor algum
    saida["campos_das_que_iriam"] = sorted({str(k).split("·")[-1].strip() for k in (r.get("onde") or {})})
    print("GABARITO " + json.dumps(saida, ensure_ascii=True), flush=True)


def _aguardando(motivo: str) -> int:
    print(f"AGUARDANDO_BASE: {motivo}. Nada foi feito; a nuvem começa quando a base estiver no Drive.", flush=True)
    _resumo(["## Observatório na nuvem", "", "Aguardando a base no Drive. Nada foi feito."])
    return 0


def principal() -> int:
    _conta_cloudflare()
    if os.environ.get("GEDIV_NUVEM_TESTE") == "1":
        _isolar_teste()
    try:
        situacao = migracao.importar_para_drive()      # base deixada pelo computador na Cloudflare, se houver
    except (migracao.ErroMigracao, estado.ErroEstado) as erro:
        print(f"IMPORTACAO_FALHOU: {erro}", flush=True)
        return 1
    print(f"MIGRACAO: {situacao}", flush=True)
    try:
        info = estado.localizar()
    except estado.ErroEstado as erro:
        return _aguardando(str(erro))
    if estado.e_reserva(info):
        return _aguardando("o arquivo da base no Drive ainda está vazio (reservado)")

    os.environ["GEDIV_SEM_ACERVO"] = "1"
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    with tempfile.TemporaryDirectory() as tmp:
        dados, painel = Path(tmp) / "dados", Path(tmp) / "painel"
        os.environ["GEDIV_PAINEL_DRIVE_DIR"] = str(painel)
        os.environ["GEDIV_PUBLICAR_PAINEL"] = PUBLICAR_PAINEL
        versao = estado.baixar(dados)
        r = reparo.restaurar_lidas(dados)          # edições já lidas que a passagem deixou sem PDF de propósito
        print(f"REPARO: {r['restauradas']} edição(ões) já lidas mantidas; {r['continuam_na_fila']} aguardam releitura",
              flush=True)
        rl = releitura.baixar_lote(dados)           # um lote delas por leitura, pela porta, até a fila acabar
        print(f"RELEITURA: {rl['baixadas']} de {rl['tentadas']} edição(ões) antigas baixadas para reler; "
              f"{rl['na_fila'] - rl['baixadas']} ainda na fila", flush=True)
        antes = _contagens(dados)

        from observatorio.operacao import rotina
        resultado = rotina.executar(dados, hoje=hoje)
        depois = _contagens(dados)

        etapas = [(e["etapa"], e["codigo"], e["situacao"]) for e in resultado["etapas"]]
        for nome, codigo, situacao in etapas:
            print(f"ETAPA | {nome} | {codigo} | {situacao}", flush=True)
        if any(n == "gabarito_completo" and c not in (SUCESSO, None) for n, c, _ in etapas):
            _contagem_do_gabarito(dados)
        try:
            _fontes_do_gabarito(dados)
        except Exception as erro:
            print(f"FONTE_GABARITO: não lido ({type(erro).__name__})", flush=True)
        encerradas = releitura.encerrar_lidas(dados)   # lidas na nuvem: não voltam à fila (o PDF não é guardado)
        print(f"LIDAS_NA_NUVEM: {encerradas} edição(ões) lidas e conferidas sem guardar o PDF", flush=True)
        planilhas = [] if os.environ.get("GEDIV_NUVEM_TESTE") == "1" else _atualizar_planilhas(painel)
        if os.environ.get("GEDIV_NUVEM_TESTE") != "1":
            try:
                n = _subir_planilha_do_painel(dados)
                print(f"PLANILHA_DO_PAINEL: {n if n is not None else 'não atualizada'} decisão(ões) "
                      "(detalhe só no Drive)", flush=True)
            except Exception as erro:
                print(f"PLANILHA_DO_PAINEL: não atualizada ({type(erro).__name__})", flush=True)
            try:
                n = _subir_relatorio_fora_do_painel(dados)
                print(f"FORA_DO_PAINEL: {n if n is not None else 'relatório não atualizado'} linha(s) conferidas "
                      "fora do painel (detalhe só no Drive)", flush=True)
            except Exception as erro:                  # o relatório não pode impedir a base de voltar ao Drive
                print(f"FORA_DO_PAINEL: relatório não atualizado ({type(erro).__name__})", flush=True)
        estado.subir(dados, versao)
        codigo = resultado["codigo_de_saida"]
        info = {"dia": hoje.isoformat(), "janela": resultado["janela"], "codigo": codigo,
                "edicoes_antes": antes["edicoes"], "edicoes_depois": depois["edicoes"],
                "decisoes_antes": antes["decisoes_vigentes"], "decisoes_depois": depois["decisoes_vigentes"],
                "ultima_edicao": depois["ultima_edicao"], "planilhas_atualizadas": planilhas}
        print("RESUMO_NUVEM " + json.dumps(info, ensure_ascii=True), flush=True)
        _resumo(["## Observatório na nuvem", "", "| Etapa | Código | Situação |", "|---|---|---|",
                 *[f"| {n} | {c} | {s} |" for n, c, s in etapas], "",
                 f"Edições: {antes['edicoes']} → {depois['edicoes']}. Decisões: {antes['decisoes_vigentes']} → "
                 f"{depois['decisoes_vigentes']}. Planilhas atualizadas no Drive: {len(planilhas)}."])
    # 0 = tudo certo; 3 = concluído com pendências normais (páginas para conferir). Outro código = falha: o GitHub
    # marca a execução em vermelho e manda e-mail.
    return 0 if codigo in (SUCESSO, PENDENCIAS) else 1


def _principal_com_aviso() -> int:
    """As mensagens destes erros são do próprio programa (sem dados): podem aparecer no registro público."""
    try:
        return principal()
    except (estado.ErroEstado, migracao.ErroMigracao) as erro:
        print(f"FALHOU: {erro}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(_principal_com_aviso())
