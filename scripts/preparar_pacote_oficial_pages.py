"""Pacote OFICIAL do Painel Unificado GEDIV para o GitHub Pages (domínio próprio), sem nenhum dado fictício.

Enquanto não houver dados oficiais aprovados (coleta real comprovada, cobertura validada e conferência da GEDIV),
o pacote publica o estado "Dados oficiais em validação":

- interface aprovada (`observatorio/web/unificado/index.html`, Delicadeza Visual, 240 cores) com as 7 abas, filtros e
  navegação preservados;
- indicadores, gráficos e tabelas INDISPONÍVEIS (nunca zero: zero só pode aparecer com cobertura validada e ausência
  de ocorrências comprovada, o que este pacote não tem);
- nenhum registro, nenhum dado pessoal, nenhum PDF, banco, backup ou credencial; funções que exigem servidor mostram
  aviso.

A validação é fechada: qualquer arquivo fora da lista, marca de carga fictícia (FICTICIO, SAD-PSE-2099, matrícula 950.,
dados-sinteticos), registro, dado pessoal ou credencial reprova o pacote antes da publicação.

A demonstração sintética continua em `scripts/preparar_previa_github_pages.py`, só para testes e homologação local.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
HTML_ORIGEM = RAIZ / "observatorio" / "web" / "unificado" / "index.html"
PALETA_JSON = RAIZ / "observatorio" / "web" / "unificado" / "paleta-aprovada.json"
# Dados PRELIMINARES autorizados (D-16): se o arquivo existir, o site mostra os agregados com aviso visível.
PRELIMINAR_JSON = RAIZ / "publicacao" / "preliminar.json"
# Dados PÚBLICOS com nome e parte da matrícula (D-37): só entra no repositório depois do "pode publicar" da responsável.
# Se existir, tem precedência sobre o preliminar.
PUBLICO_JSON = RAIZ / "publicacao" / "publico.json"
sys.path.insert(0, str(RAIZ))

ESTADO_ARQUIVO = "estado-publicacao.json"
PERMITIDOS = {".nojekyll", "index.html", ESTADO_ARQUIVO}
PERMITIDOS_COM_DOMINIO = PERMITIDOS | {"CNAME"}
TITULO_AVISO = "Dados oficiais em validação"
TEXTO_AVISO = ("Indicadores, gráficos e tabelas ficam indisponíveis até a publicação de dados aprovados do "
               "Diário Oficial do Estado da Paraíba, coletados, conferidos e homologados pela GEDIV.")
TEXTO_INDISPONIVEL = "Indisponível · dados oficiais em validação"

# Marcas de carga fictícia ou de demonstração: nenhuma pode aparecer no pacote oficial
MARCAS_FICTICIAS = (
    (re.compile(r"FICT[IÍ]CI", re.I), "nome ou texto fictício"),
    (re.compile(r"SAD-PSE-2099"), "processo sintético (2099)"),
    (re.compile(r"\b950\.\d{3}-\d\b"), "matrícula sintética (950.xxx-x)"),
    (re.compile(r"dados-sinteticos", re.I), "arquivo de dados sintéticos"),
    (re.compile(r"avisoDemonstracao|GEDIV_STATIC_DEMO|modoDemonstracaoEstatica"), "modo demonstração"),
    (re.compile(r"Demonstra[cç][aã]o com dados fict", re.I), "faixa da demonstração"),
)
# Dados pessoais, credenciais e caminhos privados
MARCAS_PRIVADAS = (
    (re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), "CPF"),
    (re.compile(r"SAD-PSE-20[0-9]{2}/\d+"), "número de processo"),
    (re.compile(r"\b\d{5,6}-\d\b"), "matrícula"),
    (re.compile(r"(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gho_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})"), "token"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "chave privada"),
    (re.compile(r"(PreviaGediv2026!|previa\.gediv|SenhaAdm#|SenhaGer1#)"), "senha de teste"),
    (re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+", re.I), "caminho local do Windows"),
    (re.compile(r"/api/pdf/"), "rota de PDF privado"),
    (re.compile(r"\.(sqlite3?|db|gedivbak)\b"), "banco ou backup"),
)
EXTENSOES_PROIBIDAS = {".pdf", ".sqlite", ".sqlite3", ".db", ".gedivbak", ".env", ".csv", ".xlsx", ".zip", ".key", ".pem"}

ESTILO = """<style id="estiloValidacao">
#avisoValidacao{background:var(--navy);color:var(--white);border-bottom:4px solid var(--orange);padding:12px max(16px,4vw);font:16px/1.45 system-ui,sans-serif;text-align:center}
#avisoValidacao strong{display:block;font-size:18px;font-weight:800}
#avisoValidacao span{display:block;font-size:14px;opacity:.92;margin-top:2px}
body.estado-validacao #connectionBar,body.estado-validacao #receivedSummaryBar,body.estado-validacao .pending-card,body.estado-validacao .download-main,body.estado-validacao #downloadMenu,body.estado-validacao #coverageOpen,body.estado-validacao #full,body.estado-validacao #toggleZeroGroups,body.estado-validacao .table-pager,body.estado-validacao .table-toolbar{display:none!important}
body.estado-validacao .svc-count,body.estado-validacao .qty,body.estado-validacao .pending-number{visibility:hidden}
body.estado-validacao #kpis .kpi{position:relative;cursor:default}
body.estado-validacao #kpis .kpi .val,body.estado-validacao #kpis .kpi .sub,body.estado-validacao #kpis .kpi .marker{visibility:hidden}
body.estado-validacao #kpis .kpi::after{content:"Indisponível";position:absolute;left:14px;right:14px;bottom:14px;font-weight:700;font-size:14px;color:var(--muted)}
body.estado-validacao #reportRoot .card{position:relative;min-height:140px}
body.estado-validacao #reportRoot .card>:not(.card-heading),body.estado-validacao #reportRoot .card-heading>:not(div),body.estado-validacao #reportRoot .card-heading>div>:not(h3){visibility:hidden}
body.estado-validacao #reportRoot .card::after{content:"Indisponível · dados oficiais em validação";position:absolute;left:16px;right:16px;top:64px;bottom:16px;min-height:56px;display:flex;align-items:center;justify-content:center;text-align:center;padding:8px;border:1px dashed var(--line);border-radius:8px;background:var(--pale);color:var(--muted);font-weight:700;font-size:14px}
</style>"""

AVISO_HTML = (
    f'<div id="avisoValidacao" role="status"><strong>{TITULO_AVISO}</strong>'
    f'<span>{TEXTO_AVISO}</span></div>'
)


def _substituir(html: str, antigo: str, novo: str, rotulo: str) -> str:
    assert html.count(antigo) == 1, f"Trecho esperado não encontrado (ou repetido) na interface aprovada: {rotulo}"
    return html.replace(antigo, novo, 1)


def adaptar_html_oficial_vazio(html_orig: str, preliminar: dict | None = None, publico: dict | None = None) -> str:
    """Aplica à interface aprovada o estado 'Dados oficiais em validação', sem tocar no arquivo de origem."""
    html = html_orig

    if '<link rel="icon"' not in html:
        html = _substituir(html, '<meta name="color-scheme" content="light">',
                           '<meta name="color-scheme" content="light"><link rel="icon" href="data:,">', "favicon")

    # Nenhum dado é carregado: o painel parte do esqueleto vazio da interface e lê só o estado da publicação.
    html = _substituir(html, """window.GEDIV_READY=(async()=>{
 let d=window.GEDIV_BOOTSTRAP;
 if(location.protocol!=='file:'&&!location.hostname.endsWith('github.io')){
  try{d=await window.GEDIV_FETCH_DATA();}catch(err){console.warn('Usando esqueleto inicial:',err);}
 }
 window.GEDIV_DATA=d;
 return d;
})();""", """window.GEDIV_OFICIAL_VAZIO=true;
window.GEDIV_FETCH_DATA=async()=>window.GEDIV_BOOTSTRAP;
window.GEDIV_READY=(async()=>{
 const d=window.GEDIV_BOOTSTRAP;
 d.rows=__ROWS__;d.events=[];d.otherPublications=[];
 d.meta=Object.assign({},d.meta,{coverage:'Dados oficiais em validação: a cobertura das edições ainda não foi validada.',personal:'Nenhum dado individual é publicado neste endereço.'});
 try{const r=await fetch('./estado-publicacao.json',{cache:'no-store',headers:{Accept:'application/json'}});if(r.ok)window.GEDIV_ESTADO_PUBLICACAO=await r.json();}catch(err){console.warn('Estado da publicação indisponível:',err);}
 window.GEDIV_DATA=d;
 return d;
})();""", "GEDIV_READY")

    html = _substituir(html, "const isStaticHost=()=>location.hostname.endsWith('github.io')||location.protocol==='file:';",
                       "const isStaticHost=()=>true;\nconst isOficialVazio=()=>!!window.GEDIV_OFICIAL_VAZIO;", "isStaticHost")

    html = _substituir(html, """ function openLoginModal(){
  $('#loginStatus').textContent='';$('#loginStatus').classList.remove('is-error');$('#loginDialog').showModal();
 }""", """ function openStaticBackendNotice(acao){
  const titulo=acao?`${acao}: recurso da área restrita`:'Dados oficiais em validação';
  const body=`<div class="reconcile-note" style="margin-top:0"><b>Dados oficiais em validação.</b></div>
  <p>Esta é a página pública do Observatório. Os indicadores, gráficos e tabelas serão publicados quando os dados do Diário Oficial do Estado da Paraíba forem coletados, conferidos e aprovados pela GEDIV.</p>
  <p>Acesso da gerência, conferência documental, auditoria e recebimento de lotes funcionam somente no ambiente restrito da GEDIV, com login institucional.</p>`;
  openDialog(titulo,body);
 }
 function openLoginModal(){
  openStaticBackendNotice('Acesso da gerência');
 }""", "openLoginModal")

    for antigo, novo, rotulo in (
        ("function openReviewModal(targetType,items){\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "function openReviewModal(targetType,items){\n if(isOficialVazio()){openStaticBackendNotice('Conferência documental');return;}\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "openReviewModal"),
        ("async function openConflictsDialog(){\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "async function openConflictsDialog(){\n if(isOficialVazio()){openStaticBackendNotice('Conflitos de leitura');return;}\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "openConflictsDialog"),
        ("async function openAuditDialog(){\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "async function openAuditDialog(){\n if(isOficialVazio()){openStaticBackendNotice('Trilha de auditoria');return;}\n if(!data.backend?.autenticado){$('#loginDialog').showModal();return;}",
         "openAuditDialog"),
        ("function exportCsv(){\n if(!data.backend?.autenticado)",
         "function exportCsv(){\n if(isOficialVazio()){toast('Dados oficiais em validação: não há lista para exportar.');return;}\n if(!data.backend?.autenticado)",
         "exportCsv"),
    ):
        html = _substituir(html, antigo, novo, rotulo)

    # Rótulos da conta e da faixa de cobertura: nunca contagens enquanto não houver dados aprovados
    html = _substituir(html, " if(dLbl)dLbl.textContent=isAuth?(usr?.nome||(isAdm?'Admin GEDIV':'Gerência GEDIV')):'Acesso gerencial';",
                       " if(dLbl)dLbl.textContent=isOficialVazio()?'Consulta pública':isAuth?(usr?.nome||(isAdm?'Admin GEDIV':'Gerência GEDIV')):'Acesso gerencial';",
                       "rótulo da conta")
    html = _substituir(html, " if(mm)mm.textContent=isAuth?`${Number(meta.edicoes)||0} edições · perfil ${isAdm?'Administração':'Gerência'}`:'Apenas indicadores agregados';",
                       " if(mm)mm.textContent=isOficialVazio()?'Dados oficiais em validação':isAuth?`${Number(meta.edicoes)||0} edições · perfil ${isAdm?'Administração':'Gerência'}`:'Apenas indicadores agregados';",
                       "meta da conta")
    html = _substituir(html, " if(bt)bt.textContent=edC?`Cobertura parcial (${edC} ${edC===1?'edição':'edições'}) · ${scopeLbl}`:'Cobertura em atualização';",
                       " if(bt)bt.textContent=isOficialVazio()?'Dados oficiais em validação':edC?`Cobertura parcial (${edC} ${edC===1?'edição':'edições'}) · ${scopeLbl}`:'Cobertura em atualização';",
                       "título da faixa de cobertura")
    html = _substituir(html, " if(bx)bx.textContent=isAuth?'Registros extraídos sujeitos a conferência documental.':'Dados públicos agregados (sujeitos a conferência); registros individuais protegidos.';",
                       " if(bx)bx.textContent=isOficialVazio()?'Cobertura das edições ainda não validada. Nenhum número é exibido até a aprovação dos dados.':isAuth?'Registros extraídos sujeitos a conferência documental.':'Dados públicos agregados (sujeitos a conferência); registros individuais protegidos.';",
                       "texto da faixa de cobertura")

    if publico:
        preliminar = publico
    if preliminar:
        per = preliminar["periodo"]
        rot = f"{per['inicio'][8:10]}/{per['inicio'][5:7]} a {per['fim'][8:10]}/{per['fim'][5:7]}/{per['fim'][:4]}"
        titulo = f"Dados PRELIMINARES · em conferência ({rot})"
        texto = ("Extraídos automaticamente do Diário Oficial e ainda não conferidos pela GEDIV; podem mudar. "
                 "Somente números agregados: nenhum dado individual é publicado.")
        rotulo_conta = "Preliminar · em conferência"
        bandeira = "window.GEDIV_PRELIMINAR=true;"
        if publico:
            titulo = f"Dados do Diário Oficial ({rot})"
            retidas = int(preliminar.get("retidas_sem_consenso") or 0)
            _br = lambda n: f"{n:,}".replace(",", ".")
            fora = (f" Outras {_br(retidas)} decisões lidas seguem em conferência e entram sozinhas quando todas as "
                    "leituras concordarem.") if retidas else ""
            texto = ("Lidos automaticamente do Diário Oficial do Estado da Paraíba e confirmados por leituras "
                     "independentes. Só parte da matrícula é exibida; o documento oficial é sempre o Diário Oficial."
                     + fora)
            if preliminar.get("meses_aprovados"):     # só o que foi aprovado; o resto do ano ainda está em conferência
                nomes = ("janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro").split()
                lista = [f"{nomes[int(m[5:]) - 1]} de {m[:4]}" for m in preliminar["meses_aprovados"]]
                publicados = (", ".join(lista[:-1]) + " e " + lista[-1]) if len(lista) > 1 else lista[0]
                texto = (f"{'Publicados' if len(lista) > 1 else 'Publicado'}: {publicados}. Os demais meses estão em conferência e "
                         "entram depois de aprovados. O documento oficial é sempre o Diário Oficial; só parte da matrícula é exibida.")
            canceladas = sum(bool(r.get("semEfeito")) for r in preliminar["rows"])
            n_painel = len(preliminar["rows"]) - canceladas
            cobertura_txt = (f"{_br(n_painel)} decisões confirmadas por todas as leituras estão no painel; "
                             f"{_br(retidas)} seguem em conferência, fora do painel."
                             + ((" 1 tornada sem efeito não conta nos totais." if canceladas == 1
                                  else f" {_br(canceladas)} tornadas sem efeito não contam nos totais.") if canceladas else ""))
            automacao_txt = ("Leitura automática do Diário Oficial: cada página é lida por programas diferentes e só "
                             "entra no painel a decisão em que todas as leituras concordam.")
            rotulo_conta = "Consulta pública"
            bandeira = "window.GEDIV_PRELIMINAR=true;window.GEDIV_PUBLICO=true;"
            # O dado já chega mascarado (publico.mascarar); a interface só exibe o que recebeu.
            html = _substituir(html, " const raw=String(v||'').trim();if(!raw)return NAO_EXTRAIDO;",
                               " const raw=String(v||'').trim();if(!raw)return NAO_EXTRAIDO;if(window.GEDIV_PUBLICO)return raw;",
                               "máscara da matrícula")
            html = html.replace("personal:'Nenhum dado individual é publicado neste endereço.'",
                                "personal:'Nome, processo e cargo como publicados no Diário Oficial; matrícula parcial.'", 1)
        html = html.replace("isOficialVazio()?'Dados oficiais em validação':edC?", f"isOficialVazio()?{json.dumps(titulo, ensure_ascii=False)}:edC?", 1)
        html = html.replace("isOficialVazio()?'Cobertura das edições ainda não validada. Nenhum número é exibido até a aprovação dos dados.':",
                            f"isOficialVazio()?{json.dumps(texto, ensure_ascii=False)}:", 1)
        html = html.replace("isOficialVazio()?'Dados oficiais em validação':isAuth?", "isOficialVazio()?" + json.dumps(rotulo_conta, ensure_ascii=False) + ":isAuth?", 1)
        linhas = json.dumps(preliminar["rows"], ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        eventos = json.dumps(preliminar.get("events") or [], ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
        proc_tot = int(preliminar.get("processos_planilha_total") or 0)
        # Preliminar: escopo "em conferência". Completo (PUBLICO): o pacote só traz decisões confirmadas pelas leituras
        # (publico.montar), homologadas ou não pela GEDIV; na tela todas ficam no escopo confirmado ("confirmadas"),
        # em vez de o escopo "pendente" esconder as já homologadas e chamar as demais de "em conferência".
        escopo = "conferido" if publico else "pendente"
        confirmadas_js = "d.rows.forEach(r=>{r.validation='conferido';});" if publico else ""
        extra = (f"d.events={eventos};{confirmadas_js}d.dashboard=Object.assign({{}},d.dashboard,{{defaultScope:'{escopo}'}});"
                 f"d.meta=Object.assign({{}},d.meta,{{semBaseCarregada:false,verifiedAt:{json.dumps(preliminar['gerado_em'])},version:{json.dumps(rotulo_conta, ensure_ascii=False)},processosPlanilha:{proc_tot}}});")
        if publico:                       # D-53: diz quantas ficaram fora e como a leitura é feita (sem "cobertura não validada")
            extra += (f"d.meta=Object.assign({{}},d.meta,{{coverage:{json.dumps(cobertura_txt, ensure_ascii=False)},"
                      f"automation:{json.dumps(automacao_txt, ensure_ascii=False)}}});")
        html = html.replace("d.rows=__ROWS__;", f"{bandeira}d.rows={linhas};" + "__EXTRA__", 1)
        html = html.replace(" window.GEDIV_DATA=d;\n return d;\n})();", " window.GEDIV_DATA=d;\n return d;\n})();", 1)
        html = html.replace("__EXTRA__", "", 1)
        fim_meta = re.search(r"personal:'[^']*'\}\);", html)
        i = fim_meta.end()
        html = html[:i] + extra + html[i:]
        html = html.replace("if(!meta.verifiedAt)$('#bannerText').textContent='Nenhuma edição carregada nesta cópia; consulte a cobertura.'",
                            "if(!meta.verifiedAt)$('#bannerText').textContent='Nenhuma edição carregada nesta cópia; consulte a cobertura.';"
                            f"if(window.GEDIV_PRELIMINAR)$('#bannerText').textContent={json.dumps(texto, ensure_ascii=False)}", 1)
        estilo = ('<style id="estado-preliminar">#banner,.banner{background:#fff7e9!important;border-color:#f8e6c9!important}'
                  '.banner strong{color:#99744a!important}.banner span{color:#99744a!important}'
                  'body.estado-preliminar #kpiProcUpload{display:none!important}'
                  # Com dados (D-37, atrás do login): a coluna "Publicações e processos" e os detalhes aparecem.
                  'body.estado-preliminar:not(.estado-publico) .right-pane{display:none!important}'
                  'body.estado-preliminar:not(.estado-publico) .workgrid{grid-template-columns:1fr!important}'
                  # No site completo nada aguarda conferência: o quadro "Registros em conferência" fica oculto.
                  'body.estado-publico .pending-card{display:none!important}</style>')
        html = _substituir(html, "</head>", estilo + "</head>", "</head>")
        html = _substituir(html, "<body>", '<body class="estado-preliminar estado-publico">' if publico
                           else '<body class="estado-preliminar">', "<body>")
    else:
        html = html.replace("d.rows=__ROWS__;", "d.rows=[];", 1)
        html = _substituir(html, "</head>", ESTILO + "</head>", "</head>")
        html = _substituir(html, "<body>", '<body class="estado-validacao">', "<body>")

    cores_aprovadas = {c.lower() for c in json.loads(PALETA_JSON.read_text(encoding="utf-8"))["cores_hex"]}
    novas = {c.lower() for c in re.findall(r"#[0-9a-fA-F]{3,8}\b", html)} - cores_aprovadas
    assert not novas, f"Cores fora da paleta aprovada: {novas}"
    return html


def estado_publicacao(gerado_em: str | None = None, preliminar: dict | None = None, publico: dict | None = None) -> dict:
    if publico:
        return {"estado": "PUBLICO", "titulo": "Dados do Diário Oficial", "mensagem": publico["aviso"],
                "dados_publicados": True, "dados_individuais": True, "matricula": "parcial (2 últimos dígitos)",
                "periodo": publico["periodo"], "registros": len(publico["rows"]), "autorizacao": publico.get("autorizacao"),
                "gerado_em": gerado_em or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if preliminar:
        return {"estado": "PRELIMINAR", "titulo": "Dados preliminares em conferência", "mensagem": preliminar["aviso"],
                "dados_publicados": True, "dados_conferidos": False, "cobertura_validada": False,
                "periodo": preliminar["periodo"], "registros_agregados": len(preliminar["rows"]),
                "autorizacao": preliminar.get("autorizacao"), "dados_individuais": False,
                "gerado_em": gerado_em or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return {
        "estado": "EM_VALIDACAO",
        "titulo": TITULO_AVISO,
        "mensagem": TEXTO_AVISO,
        "dados_publicados": False,
        "cobertura_validada": False,
        "registros": 0,
        "gerado_em": gerado_em or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "liberacao_de_dados_reais": [
            "coleta real comprovada a partir de ambiente autorizado no Brasil (P0-1)",
            "executor permanente e piloto de 7 dias sem intervenção",
            "homologações e conferência das decisões pela GEDIV",
            "snapshot público agregado promovido com responsável e justificativa",
        ],
    }


def _bootstrap(html: str) -> dict:
    marcador = "window.GEDIV_BOOTSTRAP="
    assert html.count(marcador) == 1, "GEDIV_BOOTSTRAP ausente ou repetido no index.html"
    dados, _ = json.JSONDecoder().raw_decode(html, html.index(marcador) + len(marcador))
    return dados


def validar_pacote_oficial(pasta: Path, permitir_cname: bool = False) -> dict:
    """Validação fechada do pacote oficial. Levanta AssertionError em qualquer violação."""
    arquivos = sorted(p.relative_to(pasta).as_posix() for p in pasta.rglob("*") if p.is_file())
    permitidos = PERMITIDOS_COM_DOMINIO if permitir_cname else PERMITIDOS
    assert PERMITIDOS <= set(arquivos) <= permitidos, f"Arquivos fora da lista autorizada: {arquivos}"
    for nome in arquivos:
        assert Path(nome).suffix.lower() not in EXTENSOES_PROIBIDAS, f"Tipo de arquivo proibido no pacote: {nome}"

    html = (pasta / "index.html").read_text(encoding="utf-8")
    estado_txt = (pasta / ESTADO_ARQUIVO).read_text(encoding="utf-8")
    estado = json.loads(estado_txt)

    eh_publico = estado.get("estado") == "PUBLICO"
    for rotulo, texto in (("index.html", html), (ESTADO_ARQUIVO, estado_txt)):
        for padrao, motivo in MARCAS_FICTICIAS:
            assert not padrao.search(texto), f"Carga fictícia recusada ({motivo}) em {rotulo}"
        for padrao, motivo in MARCAS_PRIVADAS:
            if rotulo == "index.html" and padrao.pattern == "/api/pdf/":
                continue  # o código da interface aprovada cita a rota do servidor; o que importa são os DADOS (abaixo)
            if eh_publico and motivo == "número de processo":
                continue  # D-37: o processo vai ao site como publicado no DOE; a matrícula continua proibida
            assert not padrao.search(texto), f"Dado privado recusado ({motivo}) em {rotulo}"

    boot = _bootstrap(html)
    assert "/api/pdf/" not in json.dumps(boot, ensure_ascii=False), "Rota de PDF privado nos dados embutidos"
    if eh_publico:
        from observatorio.operacao import publico as PUB
        m = re.search(r"window\.GEDIV_PRELIMINAR=true;window\.GEDIV_PUBLICO=true;d\.rows=", html)
        assert m and html.count("window.GEDIV_PUBLICO=true") == 1, "Linhas públicas ausentes"
        rows, _ = json.JSONDecoder().raw_decode(html, m.end())
        me = re.search(r"d\.events=(?=\[)", html[m.end():])
        assert me, "Atos de alteração ausentes"
        eventos, _ = json.JSONDecoder().raw_decode(html, m.end() + me.end())
        PUB.validar({"estado": "PUBLICO", "periodo": estado["periodo"], "rows": rows, "events": eventos})
        assert estado.get("registros") == len(rows) and estado.get("dados_individuais") is True
        assert '<body class="estado-preliminar estado-publico">' in html, "Estado público não ativado no <body>"
        assert 'id="avisoValidacao"' not in html
        assert html.count('data-view="') >= 7 and html.count("\r\n") == 0
        return {"arquivos": arquivos, "registros": len(rows), "estado": "PUBLICO"}
    if estado.get("estado") == "PRELIMINAR":
        from observatorio.operacao import preliminar as P
        m = re.search(r"window\.GEDIV_PRELIMINAR=true;d\.rows=", html)
        assert m and html.count("window.GEDIV_PRELIMINAR=true") == 1, "Linhas preliminares ausentes"
        rows, _ = json.JSONDecoder().raw_decode(html, m.end())
        P.validar({"estado": "PRELIMINAR", "periodo": estado["periodo"], "rows": rows})
        assert estado.get("registros_agregados") == len(rows) and estado.get("dados_individuais") is False
        assert "Dados PRELIMINARES" in html and '<body class="estado-preliminar">' in html, "Aviso preliminar ausente"
        assert 'id="avisoValidacao"' not in html
        assert html.count('data-view="') >= 7 and html.count("\r\n") == 0
        return {"arquivos": arquivos, "registros": len(rows), "estado": "PRELIMINAR"}
    for chave in ("rows", "events", "otherPublications"):
        assert boot.get(chave) == [], f"O pacote oficial vazio não pode trazer registros em {chave}"
    assert estado.get("estado") == "EM_VALIDACAO" and estado.get("dados_publicados") is False, "Estado da publicação inválido"
    assert estado.get("registros") == 0 and estado.get("cobertura_validada") is False, "Estado vazio exige 0 registros e cobertura não validada"
    assert not ({"rows", "linhas", "decisoes", "events"} & set(estado)), "O estado da publicação não pode conter registros"

    # Faixa azul de aviso no topo removida a pedido da responsável (28/11/2026); o estado vazio continua sinalizado
    # pela faixa da própria interface ("Dados oficiais em validação") e pelos cartões "Indisponível".
    assert 'id="avisoValidacao"' not in html, "A faixa azul de aviso no topo foi removida e não deve voltar"
    assert 'GEDIV_OFICIAL_VAZIO' in html, "Estado vazio não sinalizado"
    assert '<body class="estado-validacao">' in html, "Estado vazio não ativado no <body>"
    assert html.count("window.GEDIV_OFICIAL_VAZIO=true") == 1, "Modo oficial vazio não ativado"
    assert html.count('data-view="') >= 7, "Navegação das 7 abas não preservada"
    assert html.count("\r\n") == 0, "CRLF detectado em index.html"
    if permitir_cname and (pasta / "CNAME").exists():
        cname = (pasta / "CNAME").read_text(encoding="utf-8").strip()
        assert re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", cname), f"CNAME inválido: {cname!r}"
    return {"arquivos": arquivos, "registros": 0, "estado": estado["estado"]}


def construir_pacote_oficial(saida: Path, gerado_em: str | None = None) -> Path:
    if saida.exists():
        shutil.rmtree(saida)
    saida.mkdir(parents=True)
    publico = json.loads(PUBLICO_JSON.read_text(encoding="utf-8")) if PUBLICO_JSON.is_file() else None
    preliminar = None
    if publico:
        from observatorio.operacao import publico as PUB
        PUB.validar(publico)
    else:
        preliminar = json.loads(PRELIMINAR_JSON.read_text(encoding="utf-8")) if PRELIMINAR_JSON.is_file() else None
    if preliminar:
        from observatorio.operacao import preliminar as P
        P.validar(preliminar)
    html = adaptar_html_oficial_vazio(HTML_ORIGEM.read_text(encoding="utf-8"), preliminar, publico)
    (saida / ".nojekyll").write_text("", encoding="utf-8", newline="\n")
    (saida / "index.html").write_text(html, encoding="utf-8", newline="\n")
    (saida / ESTADO_ARQUIVO).write_text(json.dumps(estado_publicacao(gerado_em, preliminar, publico), ensure_ascii=False, indent=1) + "\n",
                                        encoding="utf-8", newline="\n")
    validar_pacote_oficial(saida)
    r = validar_pacote_oficial(saida)
    detalhe = "nome e matrícula parcial (D-37)" if r["estado"] == "PUBLICO" else "sem dados individuais"
    print(f"Pacote oficial validado em: {saida} (estado: {r['estado']}; {r['registros']} registros; {detalhe})")
    return saida


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    grupo = ap.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--saida", type=Path, help="gera e valida o pacote oficial nesta pasta")
    grupo.add_argument("--validar", type=Path, help="só valida um pacote já gerado (aceita CNAME)")
    a = ap.parse_args(argv)
    if a.saida:
        construir_pacote_oficial(a.saida)
    else:
        print(json.dumps(validar_pacote_oficial(a.validar, permitir_cname=True), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
