"""Rotina diária multiplataforma (Windows, Linux, macOS): o equivalente em Python de deploy_autonomo/rodar_diario.sh.

Reproduz o que comprovadamente funcionou em 18/11/2026: coleta feita A PARTIR DO BRASIL (computador da responsável ou
rede da SEAD), direto da fonte oficial. Etapas, cada uma com código de saída registrado:

  1. coleta da janela recente (dias_recuo) na A União;
  2. reverificação delimitada das publicações já baixadas (F-03);
  3. leitura (texto + OCR em português) e classificação GEDIV; releitura das células e Outras Licenças;
  4. candidato a snapshot público (a promoção continua sendo ato humano auditado, F-04);
  5. backup cifrado, quando a frase-senha estiver configurada (GEDIV_BACKUP_CHAVE ou GEDIV_BACKUP_CHAVE_ARQUIVO).

Uma trava de arquivo impede duas execuções simultâneas. O resumo de cada execução fica em <dados>/rotina/AAAAMMDD-HHMMSS.json
(sem dados pessoais). Fonte inacessível (código 4) interrompe só a coleta; as demais etapas seguem com o que já existe.
"""
from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import saida

HORARIOS_PADRAO = ("09:04", "14:04")          # America/Sao_Paulo; minuto 04 evita o pico do minuto zero
NOME_TAREFA = "ObservatorioGEDIV-Coleta"
ATRASO_LOGON_MIN = 5
MAX_DIAS_BLOCO = 30                           # coletar-intervalo recusa intervalos > 31 dias


def _blocos_de_coleta(inicio: date, fim: date, max_dias: int = MAX_DIAS_BLOCO) -> list[tuple[date, date]]:
    if inicio > fim:
        return [(fim, fim)]
    blocos: list[tuple[date, date]] = []
    atual = inicio
    while atual <= fim:
        limite = min(fim, atual + timedelta(days=max_dias - 1))
        blocos.append((atual, limite))
        atual = limite + timedelta(days=1)
    return blocos


def janela_por_cobertura(pasta: Path, fontes: tuple[str, ...], hoje: date, dias_recuo: int = 3) -> date:
    """Descobre o início da coleta usando a cobertura: volta até o dia seguinte ao último dia COMPLETO
    (no mínimo `dias_recuo` dias antes de `hoje`), para recuperar todas as lacunas se o PC ficou desligado."""
    padrao = hoje - timedelta(days=dias_recuo)
    banco_path = pasta / "observatorio.sqlite3"
    if not banco_path.is_file() or banco_path.stat().st_size == 0:
        return padrao
    try:
        from . import aquisicao
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(f"file:{banco_path.resolve().as_posix()}?mode=ro", uri=True)) as con:
            row = con.execute("SELECT MIN(data_publicacao) FROM publicacao WHERE data_publicacao IS NOT NULL").fetchone()
        inicio_busca = date.fromisoformat(row[0][:10]) if row and row[0] else date(hoje.year, 1, 1)
        if inicio_busca > hoje:
            return padrao
        manifesto = aquisicao.cobertura(str(pasta), list(fontes), inicio_busca, hoje)
        completos = [
            date.fromisoformat(d["data"])
            for d in (manifesto.get("dias") or [])
            if d.get("estado") == "COMPLETO" and d.get("data")
        ]
        if not completos:
            return padrao
        ultimo_completo = max(completos)
        retomada = ultimo_completo + timedelta(days=1)
        return min(padrao, retomada)
    except Exception:
        return padrao


class RotinaEmAndamento(RuntimeError):
    pass


def _processo_vivo(pid: int) -> bool:
    """True se o processo existe. Em dúvida, considera vivo (não remove trava alheia)."""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        h = kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            codigo = ctypes.c_ulong()
            return bool(kernel32.GetExitCodeProcess(h, ctypes.byref(codigo))) and codigo.value == 259   # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _trava_orfa(caminho: Path) -> bool:
    """Órfã: a execução que a criou não existe mais (ex.: janela fechada no meio, achado de 25/11/2026) ou tem > 6 h."""
    try:
        if (datetime.now().timestamp() - caminho.stat().st_mtime) > 6 * 3600:
            return True
        pid = int(caminho.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return False
    return not _processo_vivo(pid)


def _trava(pasta: Path):
    """Trava simples e portável: criação exclusiva de arquivo. Trava órfã (processo encerrado ou > 6 h) é recuperada."""
    caminho = pasta / ".rotina.lock"
    try:
        if caminho.exists() and _trava_orfa(caminho):
            caminho.unlink()
        fd = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except FileExistsError:
        raise RotinaEmAndamento(f"outra execução em andamento ({caminho})") from None
    return caminho


_ULTIMA_SAIDA: list[str] = [""]               # relatório impresso pelo último comando (para registrar o motivo do aviso)


def _cli(argumentos: list[str]) -> int:
    from .__main__ import main
    texto = io.StringIO()
    try:
        with redirect_stdout(texto):              # a saída detalhada de cada comando não polui o log da rotina
            try:
                return int(main(argumentos) or 0)
            except SystemExit as e:               # erros de uso do argparse
                return int(e.code or saida.USO_INCORRETO)
    finally:
        _ULTIMA_SAIDA[0] = texto.getvalue()


def motivos_do_aviso(texto: str) -> list[str]:
    """Por que uma etapa terminou com aviso, a partir do relatório que ela imprimiu (02/12/2026).
    Guarda só frases de contagem e situação, nunca nome, matrícula, processo ou endereço."""
    inicio = texto.find("{")
    if inicio < 0:
        return []
    try:
        rel, _ = json.JSONDecoder().raw_decode(texto[inicio:])
    except ValueError:
        return []
    if not isinstance(rel, dict):
        return []
    motivos: list[str] = []
    resultado = rel.get("resultado")
    if isinstance(resultado, dict) and isinstance(resultado.get("motivos"), list):
        motivos += [str(m) for m in resultado["motivos"]]
    if isinstance(rel.get("fontes"), dict):
        from ..coleta.coletor import motivos_pendencia
        try:
            motivos += motivos_pendencia(rel)
        except (KeyError, TypeError, AttributeError):
            motivos.append("coleta com pendência (detalhe não lido)")
    if rel.get("recusadas"):
        n = rel["recusadas"]
        motivos.append(f"{len(n) if isinstance(n, list) else n} linha(s) da planilha de revisão recusada(s)")
    return [m[:200] for m in motivos[:10]]


def executar(dados: str | Path, *, fontes=("auniao",), dias_recuo: int = 3, reverificar_dias: int = 1,
             limite_reverificacao: int = 6, backup_dir: str | Path | None = None, hoje: date | None = None) -> dict:
    pasta = Path(dados)
    pasta.mkdir(parents=True, exist_ok=True)
    hoje = hoje or date.today()
    trava = _trava(pasta)
    etapas: list[dict] = []
    try:
        def etapa(nome, argumentos):
            _ULTIMA_SAIDA[0] = ""
            codigo = _cli(argumentos)
            texto = _ULTIMA_SAIDA[0]
            registro_etapa = {"etapa": nome, "codigo": codigo, "situacao": saida.NOMES.get(codigo, str(codigo))}
            if codigo not in (None, saida.SUCESSO):
                registro_etapa["motivos"] = motivos_do_aviso(texto)
            etapas.append(registro_etapa)
            return codigo

        fonte_args = [x for f in fontes for x in ("--fonte", f)]
        inicio_data = janela_por_cobertura(pasta, fontes, hoje, dias_recuo=dias_recuo)
        inicio = inicio_data.isoformat()
        blocos = _blocos_de_coleta(inicio_data, hoje)
        rc_coleta = saida.SUCESSO
        for idx, (b_ini, b_fim) in enumerate(blocos, 1):
            nome_etapa = "coleta" if len(blocos) == 1 else f"coleta_bloco_{idx}"
            rc_bloco = etapa(nome_etapa, ["coletar-intervalo", *fonte_args, "--inicio", b_ini.isoformat(),
                                          "--fim", b_fim.isoformat(), "--dados", str(pasta)])
            if rc_bloco != saida.SUCESSO:
                rc_coleta = rc_bloco
                if rc_bloco in (saida.FALHA, saida.NAO_EXECUTADO):
                    break
        if reverificar_dias > 0 and rc_coleta == saida.SUCESSO:
            etapa("reverificacao", ["coletar-intervalo", "--reverificar", *fonte_args,
                                    "--inicio", (hoje - timedelta(days=reverificar_dias)).isoformat(),
                                    "--fim", hoje.isoformat(), "--limite", str(limite_reverificacao), "--dados", str(pasta)])
        if (pasta / "observatorio.sqlite3").is_file():
            # 03/12/2026: a planilha mãe de conferência fica no Drive; é o gabarito (SIM/NAO dela) desta coleta
            etapa("planilha_mae_do_drive", ["baixar-base-conferencia", "--dados", str(pasta)])
            # 03/12/2026, ajuste único: matrículas cortadas completadas pelos PDFs (v2) entram na planilha mãe,
            # só em linhas ainda sem resposta; sobe junto pela regra dos 30 minutos
            etapa("matriculas_completadas", ["completar-matriculas", "--dados", str(pasta)])
            etapa("aplicar_revisao", ["aplicar-revisao", "--dados", str(pasta)])
            # C32: faltou ferramenta de leitura, o robô não lê pela metade: a edição fica na fila e é lida inteira quando a ferramenta voltar
            pronto = etapa("ferramentas_de_leitura", ["conferir-ambiente", "--dados", str(pasta)]) != saida.FALHA

            def leitura(nome, *argumentos):
                if pronto:
                    etapa(nome, [*argumentos, "--dados", str(pasta)])
                else:
                    etapas.append({"etapa": nome, "codigo": None, "situacao": "ADIADA", "motivos": ["faltou ferramenta de leitura"]})
            leitura("leitura_e_classificacao", "executar")
            # 22/12/2026: republicação por pares e releitura do que ficou vazio, com o PDF ainda aqui; o que já foi relido volta
            # da memória (`releituras.json`), porque a reclassificação apaga o detalhe
            leitura("releitura_das_celulas", "reler-celulas")
            # CC-02: licença maternidade e paternidade, em tabela própria (não entram no total da GEDIV), com o PDF ainda aqui
            leitura("outras_licencas", "outras-licencas")
            # PLA-48: a mesma decisão lida pelo ID da coluna, com o PDF ainda aqui; completa célula cortada e avisa o que não bate
            leitura("conferencia_por_coluna", "conferir-colunas")
            etapa("candidato_snapshot", ["gerar-candidato-snapshot", "--dados", str(pasta)])
            etapa("exportacao_csv", ["exportar-csv", "--dados", str(pasta)])
            etapa("gerar_revisao", ["gerar-revisao", "--dados", str(pasta)])
            # leitura múltipla com votação e reanálise automática (02/12/2026: sem revisão manual); a trava do painel
            # só deixa passar o que teve consenso
            leitura("leitura_multipla", "conferir-leituras")
            leitura("avisos_por_coluna", "conferir-colunas", "--rever-avisos")
            leitura("cobertura", "conferir-cobertura")          # C24, na rotina desde a C32: ficou algo impresso sem destino?
            leitura("reanalise", "reanalisar")
            # 03/12/2026: o que ela conferiu vence uma releitura pior da mesma página (vazio, nome cortado, dígito a mais)
            etapa("restaurar_conferidos", ["restaurar-conferidos", "--dados", str(pasta)])
            # 03/12/2026: o que ela mudou na planilha do painel vale por último (é a palavra mais nova dela)
            etapa("correcoes_do_painel", ["aplicar-correcoes-painel", "--dados", str(pasta)])
            etapa("estabilidade", ["conferir-estabilidade", "--dados", str(pasta)])          # C33: algo já lido mudou sozinho de ontem para hoje?
            # 03/12/2026: a base oficial de conferência é a planilha mãe no Drive; a coleta só ACRESCENTA as decisões
            # novas no fim (nunca mexe no que ela preencheu, nem na OBSERVAÇÃO).
            etapa("base_de_conferencia", ["atualizar-base-conferencia", "--dados", str(pasta)])
            # aprendizado: 20 SIM sem NAO dispensam o padrão; a mesma correção 3x vira regra; placar mensal
            etapa("aprendizado", ["aprender", "--dados", str(pasta)])
            etapa("planilha_mae_para_o_drive", ["subir-base-conferencia", "--dados", str(pasta)])
            painel_dir = (os.environ.get("GEDIV_PAINEL_DRIVE_DIR") or "").strip()
            from ..nuvem import cloudflare as _nuvem
            na_nuvem = _nuvem.configurado(pasta)           # D-47: painel com login na Cloudflare
            if painel_dir or na_nuvem:                      # planilha do painel (Drive institucional e/ou nuvem)
                rc_painel = etapa("planilha_do_painel", ["exportar-painel", "--dados", str(pasta),
                                                         "--saida", painel_dir or str(pasta / "painel")])
                if na_nuvem:
                    # erro 0 contra TODAS as linhas que ela conferiu; senão o painel anterior continua no ar
                    rc_gabarito = etapa("gabarito_completo", ["verificar-gabarito", "--dados", str(pasta)]) \
                        if rc_painel == saida.SUCESSO else None
                    retido = os.environ.get("GEDIV_PUBLICAR_PAINEL", "1") == "0"
                    if retido:                    # 03/12/2026, ordem dela: o painel fica retido até ela conferir a
                        etapas.append({"etapa": "painel_na_nuvem", "codigo": None, "situacao": "RETIDO",  # planilha
                                       "motivos": ["publicação automática desligada pela responsável; "
                                                   "o painel no ar continua como está"]})
                    elif rc_painel == saida.SUCESSO and rc_gabarito == saida.SUCESSO:
                        etapa("painel_na_nuvem", ["enviar-nuvem", "--dados", str(pasta)])
                    elif rc_painel == saida.SUCESSO:
                        etapas.append({"etapa": "painel_na_nuvem", "codigo": None, "situacao": "NAO_ENVIADO",
                                       "motivos": ["a comparação com o gabarito completo não deu erro 0; "
                                                   "o painel anterior continua no ar"]})
                    else:
                        etapas.append({"etapa": "painel_na_nuvem", "codigo": None, "situacao": "NAO_ENVIADO",
                                       "motivos": ["planilha do painel não foi gerada; o painel anterior continua no ar"]})
            if os.environ.get("GEDIV_SEM_ACERVO") == "1":   # não guardar os diários: apaga o PDF já lido e classificado
                etapa("descartar_pdfs", ["descartar-pdfs", "--dados", str(pasta)])
            if os.environ.get("GEDIV_BACKUP_CHAVE") or os.environ.get("GEDIV_BACKUP_CHAVE_ARQUIVO"):
                destino_bak = Path(backup_dir or pasta.parent / "backups")
                args_bak = ["backup", "--leve", "--dados", str(pasta), "--saida", str(destino_bak), "--retencao"]
                drive_dir = (os.environ.get("GEDIV_BACKUP_DRIVE_DIR") or "").strip()
                if drive_dir:
                    args_bak += ["--drive-dir", drive_dir]
                if os.environ.get("GEDIV_BACKUP_RETENCAO_SIMULAR") == "1":
                    args_bak.append("--simular")
                etapa("backup_cifrado", args_bak)
                if os.environ.get("GEDIV_BACKUP_COMPLETO_SEMANAL") == "1":
                    from . import backup as _bak
                    if _bak.precisa_completo_semanal(destino_bak):
                        args_comp = ["backup", "--completo", "--dados", str(pasta), "--saida", str(destino_bak)]
                        if drive_dir:
                            args_comp += ["--drive-dir", drive_dir]
                        etapa("backup_completo_semanal", args_comp)
            else:
                etapas.append({"etapa": "backup_cifrado", "codigo": None, "situacao": "NAO_CONFIGURADO"})
    finally:
        trava.unlink(missing_ok=True)
    aceitos = (None, saida.SUCESSO, saida.CONCLUIDO_COM_PENDENCIAS)
    falhas_posteriores = [e for e in etapas if not e["etapa"].startswith("coleta") and e["codigo"] not in aceitos]
    if falhas_posteriores:
        codigo = saida.FALHA
    elif rc_coleta not in (saida.SUCESSO, saida.CONCLUIDO_COM_PENDENCIAS):
        codigo = rc_coleta                       # 4 = fonte inacessível/recusada; 1 = falha da coleta
    elif any(e["codigo"] == saida.CONCLUIDO_COM_PENDENCIAS for e in etapas):
        codigo = saida.CONCLUIDO_COM_PENDENCIAS
    else:
        codigo = saida.SUCESSO
    resumo = {"inicio_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "dados": str(pasta),
              "janela": {"inicio": inicio, "fim": hoje.isoformat()}, "etapas": etapas, "codigo_de_saida": codigo}
    registro = pasta / "rotina"
    registro.mkdir(exist_ok=True)
    (registro / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}.json").write_text(
        json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8")
    return resumo


def script_windows(dados: str | Path, python: str | None = None, repositorio: str | Path | None = None) -> str:
    """Conteúdo do .cmd chamado pelo Agendador (o /TR do schtasks aceita no máximo 261 caracteres)."""
    python = python or sys.executable
    repositorio = Path(repositorio or Path(__file__).resolve().parents[2])
    return (f'@echo off\r\ncd /d "{repositorio}"\r\n'
            f'"{python}" -m observatorio.operacao rotina-diaria --dados "{dados}" >> "{Path(dados) / "rotina" / "agendador.log"}" 2>&1\r\n')


def acao_oculta_windows(dados: str | Path, python: str | None = None, repositorio: str | Path | None = None) -> str:
    """Ação da tarefa agendada SEM janela de console: pythonw.exe + scripts/gediv_rotina_windows.pyw.

    Achado de 25/11/2026: com o .cmd, a tarefa abre uma janela preta; fechá-la encerra a coleta no meio
    (código 0xC000013A, "Último resultado" -1073741510). Com pythonw não há janela para fechar.
    """
    import ntpath                               # regras de caminho do Windows, também nos testes em Linux
    python = str(python or sys.executable)
    pythonw = (ntpath.join(ntpath.dirname(python), "pythonw.exe")
               if ntpath.basename(python).lower() == "python.exe" else python)
    repositorio = str(repositorio or Path(__file__).resolve().parents[2])
    lancador = ntpath.join(repositorio, "scripts", "gediv_rotina_windows.pyw")
    return f'"{pythonw}" "{lancador}" --dados "{dados}"'


def comandos_agendamento_windows(script: str | Path, horarios=HORARIOS_PADRAO) -> list[list[str]]:
    """Uma tarefa diária por horário, com o usuário atual. Computador desligado no horário: a próxima execução recupera a
    janela, porque a coleta sempre recua alguns dias."""
    acao = str(script) if str(script).startswith('"') else f'"{script}"'    # aceita um caminho ou uma ação já pronta
    return [["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", h, "/TN", f"{NOME_TAREFA}-{h.replace(':', '')}",
             "/TR", acao] for h in horarios]


def xml_tarefa_windows(
    executavel: str,
    argumentos: str,
    horario: str | None = None,
    *,
    ao_logon: bool = False,
    atraso_logon_min: int = ATRASO_LOGON_MIN,
) -> str:
    """XML oficial do Agendador de Tarefas do Windows (v1.2):
    - StartWhenAvailable = true (executa assim que possível após um horário perdido);
    - MultipleInstancesPolicy = IgnoreNew (evita concorrência junto com .rotina.lock);
    - DisallowStartIfOnBatteries = false (também roda em notebook na bateria);
    - gatilho diário por horário e/ou gatilho ao fazer logon com atraso de 5 minutos (PT5M).
    """
    from xml.sax.saxutils import escape
    gatilhos = []
    if horario:
        gatilhos.append(
            "    <CalendarTrigger>\n"
            f"      <StartBoundary>2026-01-01T{escape(horario)}:00</StartBoundary>\n"
            "      <Enabled>true</Enabled>\n"
            "      <ScheduleByDay>\n"
            "        <DaysInterval>1</DaysInterval>\n"
            "      </ScheduleByDay>\n"
            "    </CalendarTrigger>"
        )
    if ao_logon:
        gatilhos.append(
            "    <LogonTrigger>\n"
            f"      <Delay>PT{int(atraso_logon_min)}M</Delay>\n"
            "      <Enabled>true</Enabled>\n"
            "    </LogonTrigger>"
        )
    if not gatilhos:
        raise ValueError("informe horario e/ou ao_logon=True")
    return (
        '<?xml version="1.0" encoding="UTF-16"?>\r\n'
        '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
        "  <Triggers>\r\n"
        + "\r\n".join(gatilhos).replace("\n", "\r\n") + "\r\n"
        "  </Triggers>\r\n"
        "  <Settings>\r\n"
        "    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n"
        "    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n"
        "    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n"
        "    <AllowHardTerminate>true</AllowHardTerminate>\r\n"
        "    <StartWhenAvailable>true</StartWhenAvailable>\r\n"
        "    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n"
        "    <Enabled>true</Enabled>\r\n"
        "    <Hidden>false</Hidden>\r\n"
        "  </Settings>\r\n"
        '  <Actions Context="Author">\r\n'
        "    <Exec>\r\n"
        f"      <Command>{escape(executavel)}</Command>\r\n"
        f"      <Arguments>{escape(argumentos)}</Arguments>\r\n"
        "    </Exec>\r\n"
        "  </Actions>\r\n"
        "</Task>\r\n"
    )


def plano_agendamento_windows(
    dados: str | Path,
    python: str | None = None,
    repositorio: str | Path | None = None,
    horarios=HORARIOS_PADRAO,
    atraso_logon_min: int = ATRASO_LOGON_MIN,
) -> list[dict]:
    """Plano completo de tarefas do Windows via XML: horários diários + gatilho extra ao fazer logon (+5 min),
    todos com StartWhenAvailable=true e execução silenciosa (pythonw.exe)."""
    import ntpath
    py = str(python or sys.executable)
    pythonw = (ntpath.join(ntpath.dirname(py), "pythonw.exe")
               if ntpath.basename(py).lower() == "python.exe" else py)
    repo = str(repositorio or Path(__file__).resolve().parents[2])
    lancador = ntpath.join(repo, "scripts", "gediv_rotina_windows.pyw")
    argumentos = f'"{lancador}" --dados "{dados}"'
    pasta_xml = Path(dados) / "rotina"
    plano: list[dict] = []
    for h in horarios:
        nome = f"{NOME_TAREFA}-{h.replace(':', '')}"
        arq_xml = pasta_xml / f"{nome}.xml"
        plano.append({
            "tarefa": nome,
            "gatilho": f"diário às {h} (StartWhenAvailable=true)",
            "xml_arquivo": str(arq_xml),
            "xml": xml_tarefa_windows(pythonw, argumentos, horario=h),
            "comando": ["schtasks", "/Create", "/F", "/TN", nome, "/XML", str(arq_xml)],
        })
    nome_logon = f"{NOME_TAREFA}-Logon"
    arq_logon = pasta_xml / f"{nome_logon}.xml"
    plano.append({
        "tarefa": nome_logon,
        "gatilho": f"ao fazer logon com atraso de {int(atraso_logon_min)} min (StartWhenAvailable=true)",
        "xml_arquivo": str(arq_logon),
        "xml": xml_tarefa_windows(pythonw, argumentos, ao_logon=True, atraso_logon_min=atraso_logon_min),
        "comando": ["schtasks", "/Create", "/F", "/TN", nome_logon, "/XML", str(arq_logon)],
    })
    return plano
