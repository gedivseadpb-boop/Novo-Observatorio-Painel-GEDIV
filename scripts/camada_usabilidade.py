"""Camada de usabilidade do painel unificado (pedido da responsável em 02/12/2026).

Aplicada por `scripts/construir_painel_unificado.py` no fim da construção, sobre o HTML já montado.
Regra máxima da responsável: não mexer no cabeçalho (topo com logotipo e conta) nem nas paletas de cores.
Por isso esta camada não toca no `.topbar` e usa só cores que já existem no painel (0 cores novas).

O que muda (itens do documento usabilidade-tela-completa.md):
- Filtros: barra de filtros fixa no topo ao rolar, com "Desfazer" e "Limpar tudo"; um filtro por assunto
  (escolher outro serviço troca, clicar de novo tira); o gráfico clicado destaca o item em vez de se
  esvaziar; ao trocar de aba, filtros que não valem na aba nova ficam "pausados" à vista e voltam a valer
  na aba certa; sem chips repetidos; um só botão de limpar e um só de recolher; período aplica ao escolher.
- Números: processos deferidos/indeferidos recalculados com o filtro de nível; lista de grupos respeita o
  nível; cartões com palavras inteiras; servidores só aparecem quando a matrícula permite contar;
  cartões zerados (Refeitos, Sem efeito, Processos da planilha) ficam ocultos; vocabulário único
  ("confirmadas" / "em conferência").
- Navegação: 10 publicações por página com ordenação; ao escolher uma publicação a tela rola até os
  detalhes; níveis e serviços zerados recolhidos atrás de "Mostrar zerados"; sem botão de abrir em linha
  zerada; aba e legenda "Outros benefícios" ocultas (D-46, nada apagado); nome e processo inteiros na tabela.
- Leitura: textos pequenos sobem para 12 px; data "30/11/2026 às 21h55"; chips roláveis no celular.
"""

from __future__ import annotations


def _troca(html: str, antigo: str, novo: str, rotulo: str) -> str:
    n = html.count(antigo)
    assert n == 1, f"camada_usabilidade: trecho '{rotulo}' encontrado {n} vez(es), esperado 1"
    return html.replace(antigo, novo, 1)


# Bloco inserido no script principal, antes de render(): tem acesso ao estado S e às funções do painel.
_BLOCO_UX = r"""let uxPaused={group:'',level:'',category:[]},uxShowZeroLevels=false,uxShowZeroSvc=false,uxSort='data';
const UX_PAGE=10;
function modelSem(o){const sv={};for(const k of Object.keys(o)){sv[k]=S[k];S[k]=o[k];}try{return model();}finally{Object.assign(S,sv);}}
function uxApplies(view,d){if(d==='group')return view==='vertical'||view==='horizontal';if(d==='level')return view==='vertical';if(d==='category')return view==='tempo';return false;}
function uxCarry(view,k){for(const d of ['group','level','category']){const v=k[d],has=Array.isArray(v)?v.length>0:!!v;if(!has){uxPaused[d]=d==='category'?[]:'';continue;}if(uxApplies(view,d)){S[d]=Array.isArray(v)?[...v]:v;uxPaused[d]=d==='category'?[]:'';}else uxPaused[d]=Array.isArray(v)?[...v]:v;}}
function uxNivel(l){const t=levelChipLabel(l);return /^n[íi]vel/i.test(t)?t:'Nível: '+t;}
function uxAba(d){return d==='group'?'Progressão Vertical e Horizontal':d==='level'?'Progressão Vertical':'Tempo de Serviço';}
function uxProcMetrics(rows){const pm=new Map();for(const r of rows){const p=String(r.process||'').trim().toUpperCase();if(!p)continue;if(!pm.has(p))pm.set(p,new Set());pm.get(p).add(r.merit==='deferido'?'D':r.merit==='indeferido'?'I':'N');}let d=0,i=0,mi=0,ni=0;for(const st of pm.values()){if(st.size>1)mi++;else if(st.has('D'))d++;else if(st.has('I'))i++;else ni++;}return {processes:pm.size,processesDeferidos:d,processesIndeferidos:i,processesMistos:mi,processesNaoInformado:ni};}
function uxResNum(it){const m=String(it.items[0].resenha||'').match(/(\d+)\s*\/\s*(\d{4})/);return m?Number(m[2])*100000+Number(m[1]):-1;}
function uxSortFn(a,b){if(uxSort==='numero'&&S.mode==='resenha'){const d=uxResNum(b)-uxResNum(a);if(d)return d;}return b.items[0].date.localeCompare(a.items[0].date)||a.key.localeCompare(b.key);}
function uxDataHora(v){const m=String(v||'').match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);if(!m)return String(v||'');return `${m[3]}/${m[2]}/${m[1]}`+(m[4]?` às ${m[4]}h${m[5]}`:'');}
function uxScrollDetails(){const d=$('#details')?.closest('section');if(!d||typeof d.getBoundingClientRect!=='function')return;const r=d.getBoundingClientRect(),h=window.innerHeight||800;if(r.top<0||r.top>h-140){try{d.scrollIntoView({behavior:'smooth',block:'start'});}catch{d.scrollIntoView();}}}
function uxZeroToggle(host,kind,count,shown){if(!host)return;let w=host.parentElement.querySelector(`[data-ux-zero="${kind}"]`);if(!count){if(w)w.hidden=true;return;}if(!w){w=document.createElement('button');w.type='button';w.className='ux-zero-toggle';w.dataset.uxZero=kind;host.insertAdjacentElement('afterend',w);}w.hidden=false;w.textContent=shown?'Ocultar zerados':`Mostrar zerados (${count})`;w.setAttribute('aria-expanded',shown?'true':'false');}
function uxPost(){
 const pub=isPublicAgg();
 $('#groupChart')?.classList.toggle('ux-has-sel',!!S.group&&!pub);
 $('#serviceBars')?.classList.toggle('ux-has-sel',S.category.length>0&&!pub);
 $('#levelChart')?.classList.toggle('ux-has-sel',!!S.level&&!pub);
 for(const [sel,kind] of [['#levelChart','level'],['#levelChartH','levelH']]){
  const host=$(sel);if(!host)continue;let zero=0;
  host.querySelectorAll('.group-row').forEach(row=>{const v=(row.querySelector('b')?.textContent||'').trim();const isZero=v==='—'||v==='0';if(!isZero){row.classList.remove('ux-off');return;}row.querySelector('.lvl-open')?.remove();if(row.classList.contains('selected-row'))return;zero++;row.classList.toggle('ux-off',!uxShowZeroLevels);});
  uxZeroToggle(host,kind,zero,uxShowZeroLevels);
 }
 const sb=$('#serviceBars');
 if(sb){let zero=0;sb.querySelectorAll('.service-row').forEach(row=>{const v=row.querySelector('.service-value');const isZero=!!v&&v.classList.contains('pending')&&/sem registros/.test(v.textContent);if(!isZero){row.classList.remove('ux-off');return;}if(row.classList.contains('selected-row'))return;zero++;row.classList.toggle('ux-off',!uxShowZeroSvc);});uxZeroToggle(sb,'svc',zero,uxShowZeroSvc);}
 $$('#reportRoot .legend span').forEach(s=>{if(/^\s*Outros benefícios/.test(s.textContent))s.classList.add('ux-off');});
 const rs=$('#resultsStatus');if(rs){rs.classList.remove('chart-tag');rs.classList.add('ux-status-text');}
 const rp=rs?.closest('.card')?.querySelector('.card-heading p');if(rp)rp.textContent=pub?'Totais por área (agregado público)':'Clique em um resultado para filtrar a lista de publicações';
 const so=$('#uxSort');if(so){so.disabled=pub||S.mode!=='resenha';so.value=uxSort;if(!so.dataset.uxBound){so.dataset.uxBound='1';so.addEventListener('change',()=>{uxSort=so.value;S.page=0;S.selected='';records(model().rows);});}}
 if(!document.body.dataset.uxZeroBound){document.body.dataset.uxZeroBound='1';document.addEventListener('click',e=>{const t=e.target.closest('[data-ux-zero]');if(!t)return;if(t.dataset.uxZero==='svc')uxShowZeroSvc=!uxShowZeroSvc;else uxShowZeroLevels=!uxShowZeroLevels;uxPost();});}
}
"""

_CSS_UX = r"""<style id="ux-camada-usabilidade">
/* Camada de usabilidade 02/12/2026: só cores já existentes no painel; cabeçalho intocado. */
.ux-off{display:none!important}
#kpis .kpi[hidden],#clear[hidden],#collapseBottom[hidden],#dateActions[hidden],.tabs button[hidden],.ux-zero-toggle[hidden],.delicate-lg-btn[hidden]{display:none!important}
#kpis.kpis,#kpis.kpis.kpis-8{grid-template-columns:repeat(auto-fit,minmax(150px,1fr))}
.context-row{position:sticky;top:0;z-index:25;background:#edf3f8;padding:7px 0 8px;margin:-3px 0 10px;border-bottom:1px solid #dce8f1}
.active-filters{font-size:12px}
.active-filters button{font-size:12px}
.active-filters .ux-count{font-weight:700;color:#102b4d;margin-right:4px}
.active-filters button.ux-paused{background:#fff;border-style:dashed;color:#526e89}
.active-filters button.ux-paused small{font-size:11px;font-style:italic;margin-left:2px}
.back-button{font-size:12px}
#groupChart.ux-has-sel .group-row:not(.selected-row),#serviceBars.ux-has-sel .service-row:not(.selected-row),#levelChart.ux-has-sel .group-row:not(.selected-row){opacity:.5}
#groupChart.ux-has-sel .group-row:not(.selected-row):hover,#serviceBars.ux-has-sel .service-row:not(.selected-row):hover,#levelChart.ux-has-sel .group-row:not(.selected-row):hover{opacity:1}
.ux-zero-toggle{display:inline-block;margin:6px 0 0;border:1px solid #dce8f1;background:#fff;color:#1765c2;border-radius:7px;padding:5px 10px;font-size:12px;font-weight:600;cursor:pointer}
.ux-status-text{font-size:12px;color:#526e89;font-weight:600}
.ux-sort{display:flex;align-items:center;justify-content:flex-end;gap:6px;font-size:12px;color:#526e89;margin:0 0 6px}
.ux-sort select{font-size:12px;padding:3px 6px;border:1px solid #dce8f1;border-radius:6px;background:#fff;color:#102b4d}
.kpi .sub,.card-heading p,.legend,.record small,.field-hint,.list-head,.list-footer,.service-value,.sidebar .service-filters button,.date-preset,.result-key{font-size:12px}
.proc-table{font-size:12px}
.proc-table tbody td:nth-child(1),.proc-table tbody td:nth-child(3){white-space:normal;max-width:none;overflow:visible;text-overflow:clip;overflow-wrap:anywhere}
.lvl-open{min-width:24px;min-height:24px;display:inline-flex;align-items:center;justify-content:center}
@media(max-width:700px){.active-filters{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;-webkit-overflow-scrolling:touch;padding-bottom:2px}.active-filters::-webkit-scrollbar{display:none}.active-filters>*{flex:0 0 auto}}
@media print{.context-row{position:static;border:0}.ux-zero-toggle,.ux-sort{display:none!important}}
</style>
"""

# Oculta cartões zerados (Refeitos, Sem efeito e Processos da planilha) sem disputar com o script da planilha.
_SCRIPT_UX = r"""<script id="ux-camada-cartoes">
(()=>{const k=document.getElementById('kpis');if(!k)return;
 const fix=()=>{for(const b of k.querySelectorAll('[data-card="refeitos"],[data-card="semEfeito"],#kpiProcPlan')){const v=(b.querySelector('.val')?.textContent||'').trim(),up=b.querySelector('#kpiProcUpload'),off=(v==='0'||v==='—'||v==='')&&!b.classList.contains('active')&&!(up&&!up.hidden);if(b.hidden!==off)b.hidden=off;}};
 new MutationObserver(fix).observe(k,{childList:true,subtree:true,characterData:true});fix();})();
</script>
"""


def aplicar(html: str) -> str:
    t = _troca

    # ---------- HTML estático ----------
    html = t(html, '<button class="clear-link" id="clear">Limpar filtros</button>',
             '<button class="clear-link" id="clear" hidden>Limpar filtros</button>', "botão limpar lateral")
    html = t(html, '<button class="side-bottom" id="collapseBottom">',
             '<button class="side-bottom" id="collapseBottom" hidden>', "recolher menu duplicado")
    html = t(html, '<div class="date-actions" id="dateActions">',
             '<div class="date-actions" id="dateActions" hidden>', "botões Aplicar/Cancelar do período")
    html = t(html, '<button data-view="outras">Outros benefícios</button>',
             '<button data-view="outras" hidden>Outros benefícios</button>', "aba Outros benefícios (D-46)")
    html = t(html, '<option value="outros">Outros benefícios</option>',
             '<option value="outros" hidden disabled>Outros benefícios</option>', "opção Outros benefícios (D-46)")
    html = t(html, '<button id="backView" class="back-button" disabled="">← Voltar</button>',
             '<button id="backView" class="back-button" disabled="" title="Desfaz o último clique">↶ Desfazer</button>',
             "botão Desfazer")
    html = t(html, '<b>Registros em validação</b>', '<b>Registros em conferência</b>', "título do quadro pendente")
    html = t(html, '<div class="list-head"><span id="listHeading">',
             '<label class="ux-sort">Ordenar <select id="uxSort" aria-label="Ordenar publicações">'
             '<option value="data">Mais recentes</option><option value="numero">Nº da resenha</option></select></label>'
             '<div class="list-head"><span id="listHeading">', "ordenação da lista")

    # ---------- Script principal ----------
    html = t(html, "function render(){renderMeta();sync();let m=model();kpis(m.metrics);timeline(m.rows);monthlyCompareCard(m.rows);axisChart(m.rows);resultsChart(m.rows);serviceBars(m.rows);groupChart(m.rows);levelChart();records(m.rows);updatePendingCard(m);activeFilters();}",
             _BLOCO_UX + "function render(){renderMeta();sync();let m=model();kpis(m.metrics);timeline(m.rows);monthlyCompareCard(m.rows);axisChart(m.rows);resultsChart(modelSem({merit:''}).rows);serviceBars(modelSem({category:[]}).rows);groupChart(modelSem({group:''}).rows);levelChart();records(m.rows);updatePendingCard(m);activeFilters();uxPost();}",
             "render com filtro cruzado")
    html = t(html, "function reset(){beforeToday=null;", "function reset(){uxPaused={group:'',level:'',category:[]};beforeToday=null;", "reset limpa pausados")
    html = t(html, "S.view=view;S.axis='';S.modality='';S.group='';S.level='';S.category=[];S.card='';S.page=0;S.selected='';inducedByLevel=null;timelinePrev=null;resultPrev=null;if(view==='tempo')S.axis='tempo';if(view==='outras')S.axis='outros';if(view==='vertical'||view==='horizontal'){S.axis='progressao';S.modality=view==='vertical'?'Vertical':'Horizontal';}",
             "const uxK={group:S.group||uxPaused.group,level:S.level||uxPaused.level,category:S.category.length?[...S.category]:[...uxPaused.category]};S.view=view;S.axis='';S.modality='';S.group='';S.level='';S.category=[];S.card='';S.page=0;S.selected='';inducedByLevel=null;timelinePrev=null;resultPrev=null;if(view==='tempo')S.axis='tempo';if(view==='outras')S.axis='outros';if(view==='vertical'||view==='horizontal'){S.axis='progressao';S.modality=view==='vertical'?'Vertical':'Horizontal';}uxCarry(view,uxK);",
             "troca de aba com filtros pausados")
    # Nível: processos e lista de grupos passam a respeitar o filtro de nível.
    html = t(html, "processes:uniq(rows,'process'),decisions:rows.length,deferidos:defN",
             "...uxProcMetrics(rows),decisions:rows.length,deferidos:defN", "processos com filtro de nível")
    html = t(html, " const progRows=mNoGroup.filter(r=>r.axis==='progressao');",
             " const progRows=mNoGroup.filter(r=>r.axis==='progressao'&&(!S.level||(r.modality==='Vertical'&&levelMatchesFilter(r,S.level))));",
             "lista de grupos com filtro de nível")
    # Um serviço por vez: clicar outro troca, clicar o mesmo tira.
    html = t(html, "function chooseService(id){toggleService(id);",
             "function chooseService(id){S.category=(S.category.length===1&&S.category[0]===id)?[]:[id];", "um serviço por vez")
    # Lista: 10 por página e ordenação.
    html = t(html, ".sort((a,b)=>b.items[0].date.localeCompare(a.items[0].date)||a.key.localeCompare(b.key));}",
             ".sort(uxSortFn);}", "ordenação das publicações")
    html = t(html, "let g=groups(rows),pages=Math.max(1,Math.ceil(g.length/5));",
             "let g=groups(rows),pages=Math.max(1,Math.ceil(g.length/UX_PAGE));", "páginas de 10")
    html = t(html, "let shown=g.slice(S.page*5,S.page*5+5);", "let shown=g.slice(S.page*UX_PAGE,S.page*UX_PAGE+UX_PAGE);", "fatia de 10")
    html = t(html, "`${S.page*5+1}–${Math.min((S.page+1)*5,g.length)} de ${g.length}`",
             "`${S.page*UX_PAGE+1}–${Math.min((S.page+1)*UX_PAGE,g.length)} de ${g.length}`", "texto da paginação")
    html = t(html, "'registros rejeitados':'decisões conferidas'} · ${resCnt}", "'registros rejeitados':'decisões confirmadas'} · ${resCnt}", "vocabulário da lista")
    # Escolher uma publicação leva aos detalhes.
    html = t(html, "if(b){S.selected=b.dataset.select;records(model().rows);}});",
             "if(b){S.selected=b.dataset.select;records(model().rows);uxScrollDetails();}});", "rolar até os detalhes")
    # Período aplica ao escolher a data.
    html = t(html, " $('#applyDates')?.addEventListener('click',applyDraftDates);",
             " $('#applyDates')?.addEventListener('click',applyDraftDates);\n ['#from','#to'].forEach(sel=>$(sel)?.addEventListener('change',()=>{const f=$('#from').value||'',to=$('#to').value||'';if(f!==S.from||to!==S.to)applyDraftDates();}));",
             "período sem botão Aplicar")
    # Data legível.
    html = t(html, "String(meta.verifiedAt).replace('T',' ').slice(0,16)", "uxDataHora(meta.verifiedAt)", "data da última geração")
    html = t(html, "S.validation==='rejeitado'?'Registros rejeitados':'Decisões conferidas';\n const conf=",
             "S.validation==='rejeitado'?'Registros rejeitados':'Decisões confirmadas';\n const conf=", "vocabulário do gráfico de resultados")
    # Cartões com palavras inteiras e um só vocabulário.
    html = t(html, " const procSub=m.processes?`${m.processesDeferidos||0} D · ${m.processesIndeferidos||0} I${m.processesMistos?` · ${m.processesMistos} mistos`:''}${m.processesNaoInformado?` · ${m.processesNaoInformado} NI`:''}`:'processos identificados';\n"
                   " const decSub=`${m.servers||0} serv. (${m.benefitedServers||0} benef.)${m.naoInformado?` · ${m.naoInformado} NI`:''} · ${preliminary?'não homologado':'conferidas'}`;\n"
                   " const refSub=`${m.republicacoes||0} rep. · ${m.retificacoes||0} ret.${m.correcoes?` · ${m.correcoes} corr.`:''}${preliminary?' · a conferir':''}`;\n"
                   " const seSub=preliminary?`${m.semEfeito||0} evento(s) · a conferir`:`${m.semEfeito||0} ato(s) · ${m.decisoesSemEfeito||0} dec. atingida(s)`;\n",
             " const uxVal=preliminary?'em conferência':'confirmadas';\n"
             " const procSub=m.processes?`${m.processesDeferidos||0} deferidos · ${m.processesIndeferidos||0} indeferidos${m.processesMistos?` · ${m.processesMistos} com os dois`:''}${m.processesNaoInformado?` · ${m.processesNaoInformado} sem resultado`:''}`:'processos identificados';\n"
             " const decSub=`${m.servers?`${m.servers} servidores · `:''}${m.naoInformado?`${m.naoInformado} sem resultado · `:''}${uxVal}`;\n"
             " const refSub=`${m.republicacoes||0} republicações · ${m.retificacoes||0} retificações${m.correcoes?` · ${m.correcoes} correções`:''}${preliminary?' · em conferência':''}`;\n"
             " const seSub=preliminary?`${m.semEfeito||0} evento(s) em conferência`:`${m.semEfeito||0} ato(s) · ${m.decisoesSemEfeito||0} decisão(ões) atingida(s)`;\n",
             "textos dos cartões")
    antigo_card = "`${pct(m.deferidos,total)} do total · ${preliminary?'a conferir':'conferidas'}`"
    html = t(html, antigo_card, "`${pct(m.deferidos,total)} do total · ${uxVal}`", "cartão Deferidos")
    html = t(html, "`${pct(m.indeferidos,total)} do total · ${preliminary?'a conferir':'conferidas'}`",
             "`${pct(m.indeferidos,total)} do total · ${uxVal}`", "cartão Indeferidos")
    # Chips: sem repetir a aba, filtros pausados à vista, contagem e Limpar tudo.
    html = t(html, " if(S.axis)chips.push(['axis',S.axis==='tempo'?'Tempo de Serviço':S.axis==='outros'?'Outros benefícios':'Progressão Funcional']);\n"
                   " if(S.modality)chips.push(['modality',S.modality]);\n"
                   " if(S.group)chips.push(['group',labelGroup(S.group)]);\n"
                   " if(S.level)chips.push(['level',`Vertical: ${levelChipLabel(S.level)}`]);\n",
             " const uxTab=['vertical','horizontal','tempo','outras'].includes(S.view);\n"
             " if(S.axis&&!uxTab)chips.push(['axis',S.modality?`Progressão ${S.modality}`:S.axis==='tempo'?'Tempo de Serviço':S.axis==='outros'?'Outros benefícios':'Progressão Funcional']);\n"
             " if(S.group)chips.push(['group',labelGroup(S.group)]);\n"
             " if(S.level)chips.push(['level',uxNivel(S.level)]);\n",
             "chips sem repetição")
    html = t(html, " $('#activeFilters').innerHTML=chips.length?'<span>Filtros ativos</span>'+chips.map(([key,label])=>`<button data-remove=\"${esc(key)}\" aria-label=\"Remover filtro ${esc(label)}\">${esc(label)} <b>×</b></button>`).join('')+'<button class=\"clear-inline\" data-remove=\"all\">Limpar todos</button>':'<span>Nenhum filtro ativo</span>';",
             " const uxP=[];if(uxPaused.group)uxP.push(['paused:group',labelGroup(uxPaused.group),uxAba('group')]);if(uxPaused.level)uxP.push(['paused:level',uxNivel(uxPaused.level),uxAba('level')]);for(const id of uxPaused.category)uxP.push(['paused:cat:'+id,catName(id),uxAba('category')]);\n"
             " const uxN=($('#kpis [data-card=\"decisions\"] .val')?.textContent||'').trim(),uxCnt=/^\\d+$/.test(uxN)?`<span class=\"ux-count\">${uxN} ${uxN==='1'?'decisão':'decisões'}</span>`:'';\n"
             " $('#activeFilters').innerHTML=uxCnt+(chips.length?'<span>Filtros ativos:</span>':'<span>Nenhum filtro ativo</span>')+chips.map(([key,label])=>`<button data-remove=\"${esc(key)}\" aria-label=\"Remover filtro ${esc(label)}\">${esc(label)} <b>×</b></button>`).join('')+uxP.map(([key,label,aba])=>`<button class=\"ux-paused\" data-remove=\"${esc(key)}\" title=\"Pausado: vale só em ${esc(aba)}. Clique para descartar.\" aria-label=\"Descartar filtro pausado ${esc(label)}\">${esc(label)} <small>pausado</small> <b>×</b></button>`).join('')+(chips.length||uxP.length?'<button class=\"clear-inline\" data-remove=\"all\">Limpar tudo</button>':'');",
             "barra de filtros")
    html = t(html, "  let key=b.dataset.remove;\n  if(key==='all'){reset();commitHistory();return;}",
             "  let key=b.dataset.remove;\n  if(key.startsWith('paused:')){const d=key.slice(7);if(d.startsWith('cat:'))uxPaused.category=uxPaused.category.filter(x=>x!==d.slice(4));else uxPaused[d]='';activeFilters();return;}\n  if(key==='all'){reset();commitHistory();return;}",
             "descartar filtro pausado")

    # ---------- D-46: legenda "Outros benefícios (0)" do gráfico Evolução das publicações ----------
    # Mesmo critério da aba e da legenda estática: fica oculta (hidden), nada é apagado.
    html = t(html, 'data-tl-ser="${s.k}" aria-pressed="${!tlOffSeries.has(s.k)}">',
             'data-tl-ser="${s.k}"${s.k===\'outros\'?\' hidden\':\'\'} aria-pressed="${!tlOffSeries.has(s.k)}">',
             "legenda Outros benefícios da evolução (D-46)")
    # Com a legenda oculta, desligar as 3 séries visíveis deixaria o gráfico vazio: ao menos uma visível fica ligada.
    html = t(html, "if(tlOffSeries.has(k))tlOffSeries.delete(k);else if(tlOffSeries.size<TL_SERIES.length-1)tlOffSeries.add(k);",
             "if(tlOffSeries.has(k))tlOffSeries.delete(k);else if(TL_SERIES.some(s=>s.k!==k&&s.k!=='outros'&&!tlOffSeries.has(s.k)))tlOffSeries.add(k);",
             "legenda da evolução sem esvaziar o gráfico")
    html = t(html, "· Tempo: ${m.tempo} · Outros: ${m.outros})`;", "· Tempo: ${m.tempo}${m.outros?` · Outros: ${m.outros}`:''})`;",
             "dica do mês sem Outros zerado")

    # ---------- Um só vocabulário: escopo confirmado diz "confirmadas" (item 1) ----------
    html = t(html, "`Registros rejeitados`:`Decisões conferidas`,rows:h", "`Registros rejeitados`:`Decisões confirmadas`,rows:h",
             "rótulo do modelo")
    html = t(html, "'Dados preliminares em conferência.':'Decisões conferidas.'", "'Dados preliminares em conferência.':'Decisões confirmadas.'",
             "resumo da tabela completa")
    html = t(html, "'REGISTROS REJEITADOS':'DECISÕES CONFERIDAS'", "'REGISTROS REJEITADOS':'DECISÕES CONFIRMADAS'", "texto dos filtros (exportação)")
    html = t(html, "'Esta visão usa somente decisões com conferência registrada.'", "'Esta visão usa somente decisões confirmadas.'",
             "aviso do escopo confirmado")
    html = t(html, "S.validation==='rejeitado'?'registros rejeitados':'conferência registrada';",
             "S.validation==='rejeitado'?'registros rejeitados':'decisões confirmadas';", "faixa de cobertura")
    html = t(html, "const valLabel=r.validation==='conferido'?'Conferido':", "const valLabel=r.validation==='conferido'?'Confirmada':",
             "selo da publicação")
    html = t(html, "const valTxt=r.validation==='conferido'?'Conferido':", "const valTxt=r.validation==='conferido'?'Confirmada':",
             "situação da publicação escolhida")
    html = t(html, "pending+' em conferência · '+confCnt+' conferidos · '+rej+' rejeitados'",
             "pending+' em conferência · '+confCnt+' confirmadas · '+rej+' rejeitados'", "quadro de situação")
    html = t(html, '<option value="conferido">Conferidos (${confCnt})</option>', '<option value="conferido">Confirmadas (${confCnt})</option>',
             "opção do escopo confirmado")
    html = t(html, '<option value="conferido">Conferidos (0)</option>', '<option value="conferido">Confirmadas (0)</option>',
             "opção estática do escopo confirmado")
    html = t(html, "327 em conferência · 0 conferidos · 1 rejeitados", "327 em conferência · 0 confirmadas · 1 rejeitados",
             "quadro de situação estático")
    html = t(html, "${pending} pendentes · ${confCnt} conferidos`", "${pending} em conferência · ${confCnt} confirmadas`",
             "estado da conexão")
    html = t(html, "</b> decisões conferidas em <b>", "</b> decisões confirmadas em <b>", "resumo público agregado")

    # ---------- Estilos e cartões ----------
    assert html.count("</head>") == 1
    html = html.replace("</head>", _CSS_UX + "</head>", 1)
    assert html.count("</body>") == 1
    html = html.replace("</body>", _SCRIPT_UX + "</body>", 1)
    return html
