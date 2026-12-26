"""Camada "deferidas e indeferidas em blocos" (22/12/2026), aproveitada da prévia da Dot vista com a responsável.

Pedido dela: separar deferidos e indeferidos em blocos e ter o link que abre o Diário na página certa. Aplicada por
último por `scripts/construir_painel_unificado.py`; não toca no cabeçalho, nas letras nem cria cor (usa os blocos que as
janelas já tinham).

1. Cartões de classes (Vertical) e de níveis (Horizontal): dois blocos no alto, Deferidas e Indeferidas, que somam o
   total do cartão.
2. Janela da setinha: quadro "Cargos e grupos", com deferidas e indeferidas em colunas, e a lista com cargo, matrícula
   (só o final) e o link "Página N" do Diário Oficial.
"""
from __future__ import annotations


def _troca(html: str, antigo: str, novo: str, rotulo: str) -> str:
    n = html.count(antigo)
    assert n == 1, f"camada_detalhes: trecho '{rotulo}' encontrado {n} vez(es), esperado 1"
    return html.replace(antigo, novo, 1)


_CSS = """<style id="blocos-resultado-css">.dt-blocos{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:0 0 12px}.dt-blocos .reconcile-item b{font-size:18px}.dt-cargos{margin:0 0 12px;border:1px solid #dce8f1;border-radius:8px;padding:8px 12px}.dt-cargos summary{cursor:pointer;font-weight:700;font-size:12px;min-height:24px}.dt-cargos .table-scroll{max-height:260px;overflow:auto}</style>"""

_JS = r"""const dtMil=n=>Number(n).toLocaleString('pt-BR');
function dtBlocos(rs,semDestino,tipo){const c=xpConta(rs),falta=semDestino,com=c[1]-falta;if(!rs.length)return '';
 return `<div class="dt-blocos"><div class="reconcile-item"><small>Deferidas</small><b>${dtMil(c[1])}</b><span>${dtMil(com)} com ${tipo} de destino${falta?` · ${dtMil(falta)} a conferir`:''}</span></div><div class="reconcile-item"><small>Indeferidas</small><b>${dtMil(c[2])}</b><span>Sem ${tipo} ${tipo==='classe'?'concedida':'concedido'}</span></div></div>`;}
function dtCargos(rs){const m=new Map();for(const r of rs){const k=(String(r.cargo||'').trim()||'Não informado')+'\u0001'+(r.group?labelGroup(r.group):'Grupo não informado');if(!m.has(k))m.set(k,[]);m.get(k).push(r);}
 const l=[...m].map(([k,v])=>[...k.split('\u0001'),xpConta(v)]).sort((a,b)=>b[2][0]-a[2][0]||a[0].localeCompare(b[0],'pt-BR'));
 return `<details class="dt-cargos"${l.length<=8?' open':''}><summary>Cargos e grupos (${l.length})</summary><div class="table-scroll"><table class="dialog-table"><thead><tr><th>Cargo</th><th>Grupo</th><th>Deferidas</th><th>Indeferidas</th><th>Total</th></tr></thead><tbody>${l.map(([c,g,n])=>`<tr><td>${esc(c)}</td><td>${esc(g)}</td><td>${n[1]}</td><td>${n[2]}</td><td><b>${n[0]}</b></td></tr>`).join('')}</tbody></table></div></details>`;}
"""


def aplicar(html: str) -> str:
    t = _troca
    html = t(html, "function openLevelWindow(kind,code){", _JS + "function openLevelWindow(kind,code){", "funções")
    html = t(html, "<td class=\"nowrap\" data-label=\"Resultado\">${esc(r.merit||'')}</td></tr>`;\n const body=`<p>${esc(desc)}</p>",
             "<td class=\"nowrap\" data-label=\"Resultado\">${esc(xpResultado(r))}</td><td class=\"nowrap\" data-label=\"Diário Oficial\">${xpLink(r.url,r.page,r.page?`Página ${r.page}`:'Abrir')}</td></tr>`;\n const body=`<p>${esc(desc)}</p>",
             "link na lista da setinha")
    html = t(html, "<td data-label=\"Servidor\">${esc(r.server||'—')}</td><td class=\"nowrap\" data-label=\"Grupo\">${esc(r.group?labelGroup(r.group):'—')}</td><td class=\"nowrap\" data-label=\"Transição\">",
             "<td data-label=\"Servidor\">${esc(r.server||'—')}</td><td class=\"nowrap\" data-label=\"Matrícula\">${esc(r.registration?maskMatricula(r.registration):'—')}</td><td data-label=\"Cargo\">${esc(r.cargo||'—')}</td><td data-label=\"Grupo\">${esc(r.group?labelGroup(r.group):'—')}</td><td class=\"nowrap\" data-label=\"Transição\">",
             "cargo e matrícula na lista da setinha")
    html = t(html, "<th>Servidor</th><th>Grupo</th><th>Transição</th><th>Resultado</th></tr></thead><tbody>${mostra.map(linha)",
             "<th>Servidor</th><th>Matrícula</th><th>Cargo</th><th>Grupo</th><th>De → para</th><th>Resultado</th><th>Diário Oficial</th></tr></thead><tbody>${mostra.map(linha)",
             "títulos da lista da setinha")
    html = t(html, " ${n?`<div class=\"table-scroll\"><table class=\"dialog-table is-cards-sm\"><thead><tr><th>Data</th><th>Resenha</th><th>Processo</th>",
             " ${n?dtCargos(rows):''}\n ${n?`<div class=\"table-scroll\"><table class=\"dialog-table is-cards-sm\"><thead><tr><th>Data</th><th>Resenha</th><th>Processo</th>",
             "cargos na janela")
    html = t(html, "<small>Neste nível</small><b>${n}</b><span>${d} D · ${i} I${", "<small>Total</small><b>${n}</b><span>${d} deferidas · ${i} indeferidas${", "resumo da janela")
    html = t(html, "$('#levelChartH').innerHTML=total?lv.map(lvRow)", "$('#levelChartH').innerHTML=total?dtBlocos(rows,cnt('NAO_LIDO')+cnt('ESTRUTURA')-info.filter(x=>x.h.status==='ESTRUTURA'&&x.r.merit!=='deferido').length,'nível')+lv.map(lvRow)", "blocos da Horizontal")
    html = t(html, "$('#levelChart').innerHTML=afLevels.map(renderLvlRow).join('')",
             "const dtV=baseRows.filter(r=>r.axis==='progressao'&&r.modality==='Vertical'&&(!S.group||(S.group==='NAO_INFORMADO'?!r.group:r.group===S.group)));\n"
             " $('#levelChart').innerHTML=dtBlocos(dtV,dtV.filter(r=>r.merit==='deferido'&&!LEVEL_AF_ORDER.includes(r.levelStatus)).length,'classe')+afLevels.map(renderLvlRow).join('')",
             "blocos da Vertical")
    assert html.count("</head>") == 1
    return html.replace("</head>", _CSS + "</head>", 1)
