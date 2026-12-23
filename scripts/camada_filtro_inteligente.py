"""Camada do filtro inteligente e dos 2 eixos no painel unificado (D-48, pedidos da responsável em 03/12/2026).

Aplicada por `scripts/construir_painel_unificado.py` DEPOIS da camada de usabilidade, sobre o HTML já montado.
Regra máxima da responsável: "não mexa no cabeçalho e nem nas paletas de cores". Esta camada não toca no `.topbar`
(nem no estilo `layout-cabecalho-2026-11-28`) e usa só cores que já existem no painel (0 cores novas).

1. Só os 2 eixos ("tirar alguns itens da busca, como atos, normas, por enquanto, depois a gente vai ter uma outra aba
   para isso"): ao carregar e ao sincronizar, a tela descarta tudo o que é do eixo "outros" (portarias, atos normativos,
   leis/decretos, alterações de lei, republicações, "Tema GEDIV fora dos eixos"). Some da lista, da busca, dos cartões,
   dos gráficos, dos filtros, das exportações e dos endereços com #axis=outros. Nada é apagado do banco nem da coleta.
   Uma só chave controla tudo: `observatorio.painel.adaptador.EIXOS_NO_PAINEL`. Para reativar numa aba própria,
   acrescente "outros" lá e rode de novo o gerador: a aba, a opção do eixo e a legenda voltam.
2. Abono de Permanência dentro do Tempo de Serviço ("deixar claro que deve incluir abono de permanência dentro do
   tempo de serviço"): o abono lido fora das tabelas chega com eixo "tempo" e entra na lista como Tempo de Serviço,
   subcategoria Abono de Permanência, sempre "em conferência" (nunca no escopo confirmado). Não tem decisão a conferir,
   por isso a revisão documental recusa esses itens com um aviso.
3. Filtro inteligente ("um cruzamento de dado transversal com um filtro inteligente que consiga fazer mostrar todos os
   dados que minha gerente queira"): painel "Filtro inteligente" com período, eixo, modalidade, nível/classe, serviço
   de Tempo de Serviço, grupo, órgão/lotação, resultado, situação, servidor, matrícula, processo e texto livre.
   Entre campos diferentes valem todos (E); no mesmo campo, qualquer opção marcada (OU). Cada opção mostra quantas
   decisões ficam com os OUTROS filtros ativos; opção sem resultado fica apagada. Usa o mesmo estado `S` da tela, os
   mesmos chips (com "Limpar tudo" e "Desfazer") e o mesmo modelo de cálculo: cartões, gráficos, lista, matriz e
   exportações (CSV/XLSX locais e o endereço da exportação do servidor) obedecem ao filtro combinado.
"""

from __future__ import annotations

import json
import pathlib
import sys

REPO_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_DIR) not in sys.path:
    sys.path.insert(0, str(REPO_DIR))

from observatorio.painel.adaptador import EIXOS_NO_PAINEL  # noqa: E402  (fonte única da chave dos eixos)


def _troca(html: str, antigo: str, novo: str, rotulo: str) -> str:
    n = html.count(antigo)
    assert n == 1, f"camada_filtro_inteligente: trecho '{rotulo}' encontrado {n} vez(es), esperado 1"
    return html.replace(antigo, novo, 1)


# Logo depois de os dados chegarem: só os eixos do painel; o abono lido fora das tabelas entra como Tempo de Serviço.
# D-50: progressão sem Vertical/Horizontal identificado não aparece ("Modalidade pendente" some); volta sozinha quando a
# leitura identificar a modalidade. Nada é apagado do banco.
_BLOCO_EIXOS = r"""
const PAINEL_EIXOS=__EIXOS__;
function painelSoEixos(d){if(!d)return d;const ok=r=>!!r&&PAINEL_EIXOS.includes(r.axis)&&(r.axis!=='progressao'||r.modality==='Vertical'||r.modality==='Horizontal'),outras=Array.isArray(d.otherPublications)?d.otherPublications:[],rows=(Array.isArray(d.rows)?d.rows:[]).filter(ok),ids=new Set(rows.map(r=>r.id));for(const o of outras){if(!ok(o)||o.axis==='outros'||ids.has(o.id))continue;rows.push({...o,isOtherPublication:true});ids.add(o.id);}d.rows=rows;d.otherPublications=PAINEL_EIXOS.includes('outros')?outras.filter(o=>o&&o.axis==='outros'):[];return d;}
painelSoEixos(data);"""

# Bloco principal do filtro inteligente: inserido antes de render(), com acesso a S, model() e às funções da tela.
_BLOCO_FX = r"""const FX_CAMPOS=['modalidade','grupo','nivel','resultado','orgao','servidor','matricula','processo'];
const FX_NI='__NI__',FX_NAO_AF=['INDEFERIDO','NAO_DETERMINADO','INCONSISTENTE','NAO_APLICA'],FX_PROG=['modalidade','grupo','nivel'];
function fxEmpty(){const o={};for(const k of FX_CAMPOS)o[k]=[];return o;}
function fxNorm(o){const r=fxEmpty();if(o&&typeof o==='object')for(const k of FX_CAMPOS)if(Array.isArray(o[k]))r[k]=[...new Set(o[k].map(v=>String(v??'').slice(0,120)).filter(Boolean))].slice(0,200);return r;}
S.fx=fxNorm(S.fx);
let fxOpen=false,fxPaused=fxEmpty();const fxShowZero={},fxBusca={};
const fxU=a=>[...new Set(a.filter(Boolean))];
const fxLevelExpand=l=>!l?[]:l==='NI'?FX_NAO_AF.map(x=>'V:'+x):['V:'+l];
function fxNivelOf(r){if(r.axis!=='progressao')return '';if(r.modality==='Vertical')return 'V:'+(r.levelStatus||'NAO_DETERMINADO');if(r.modality==='Horizontal'){const h=horizontalLevelOf(r);return h.status==='NIVEL'?'H:'+h.to:'H:SEM';}return '';}
const FX_VAL={
 eixo:r=>r.axis||'',
 modalidade:r=>r.axis==='progressao'?(r.modality==='Vertical'||r.modality==='Horizontal'?r.modality:'SEM'):'',
 grupo:r=>r.axis==='progressao'?(r.group||'NAO_INFORMADO'):'',
 nivel:fxNivelOf,
 subcategoria:r=>r.axis==='tempo'?(r.category||'SEM_SUBCATEGORIA'):'',
 resultado:r=>r.merit==='deferido'||r.merit==='indeferido'?r.merit:'outro',
 orgao:r=>String(r.lotacao||r.orgao||'').trim()||FX_NI,
 servidor:r=>String(r.server||'').trim()||FX_NI,
 matricula:r=>String(r.registration||'').trim()||FX_NI,
 processo:r=>String(r.process||'').trim()||FX_NI
};
// O valor único dos controles de sempre (modalidade, grupo, nível, resultado) soma com as escolhas múltiplas do filtro.
function fxPrep(t){const fx=fxNorm(t.fx),o={...t,fx};
 if(fx.modalidade.length&&t.modality){fx.modalidade=fxU([...fx.modalidade,t.modality]);o.modality='';}
 if(fx.grupo.length&&t.group){fx.grupo=fxU([...fx.grupo,t.group]);o.group='';}
 if(fx.resultado.length&&t.merit){fx.resultado=fxU([...fx.resultado,t.merit]);o.merit='';}
 if(fx.nivel.length&&t.level){fx.nivel=fxU([...fx.nivel,...fxLevelExpand(t.level)]);o.level='';}
 return o;}
function fxOk(r,t){const fx=t&&t.fx;if(!fx)return true;for(const k of FX_CAMPOS){const a=fx[k];if(!a||!a.length)continue;const v=FX_VAL[k](r);if(!v||!a.includes(v))return false;}return true;}
function fxAny(t){const fx=t&&t.fx;return !!fx&&FX_CAMPOS.some(k=>fx[k]&&fx[k].length);}
window.GEDIV_FX_PREP=fxPrep;window.GEDIV_FX_OK=fxOk;window.GEDIV_FX_ANY=fxAny;
function fxSel(k){
 if(k==='eixo')return S.axis?[S.axis]:[];
 if(k==='subcategoria')return [...S.category];
 if(k==='situacao')return [S.validation];
 const a=[...(S.fx[k]||[])];
 if(k==='modalidade'&&S.modality)a.push(S.modality);
 if(k==='grupo'&&S.group)a.push(S.group);
 if(k==='resultado'&&S.merit)a.push(S.merit);
 if(k==='nivel'&&S.level)a.push(...fxLevelExpand(S.level));
 return fxU(a);}
function fxSet(k,arr){arr=fxU(arr);const tabs=['vertical','horizontal','tempo','outras'];
 if(k==='eixo'){if(arr.length===1){S.axis=arr[0];if(S.axis==='tempo'){if(S.view==='vertical'||S.view==='horizontal')S.view='geral';}else if(S.view==='tempo')S.view='geral';}else{S.axis='';if(S.modality){S.fx.modalidade=fxU([...S.fx.modalidade,S.modality]);S.modality='';}if(tabs.includes(S.view))S.view='geral';}}
 else if(k==='modalidade'){const one=arr.length===1&&arr[0]!=='SEM';S.modality=one?arr[0]:'';S.fx.modalidade=one?[]:arr;if(one){S.axis='progressao';if(S.view==='tempo'||(S.view==='vertical'&&arr[0]!=='Vertical')||(S.view==='horizontal'&&arr[0]!=='Horizontal'))S.view='geral';}else if(S.view==='vertical'||S.view==='horizontal')S.view='geral';}
 else if(k==='grupo'){S.group=arr.length===1?arr[0]:'';S.fx.grupo=arr.length===1?[]:arr;}
 else if(k==='resultado'){S.merit=arr.length===1?arr[0]:'';S.fx.resultado=arr.length===1?[]:arr;}
 else if(k==='nivel'){const one=arr.length===1&&arr[0].startsWith('V:');S.level=one?arr[0].slice(2):'';S.fx.nivel=one?[]:arr;inducedByLevel=null;}
 else if(k==='subcategoria')S.category=arr;
 else if(k==='situacao'){if(arr.length)S.validation=arr[arr.length-1];}
 else S.fx[k]=arr;
 S.page=0;S.selected='';resultPrev=null;timelinePrev=null;commitHistory();render();}
// Ao trocar de aba, o que só vale na Progressão fica "pausado" no Tempo de Serviço (como na camada de usabilidade).
function fxCarry(view){if(view==='tempo'){for(const k of FX_PROG)if(S.fx[k].length){fxPaused[k]=fxU([...fxPaused[k],...S.fx[k]]);S.fx[k]=[];}}else if(view==='vertical'||view==='horizontal'){for(const k of FX_PROG)if(fxPaused[k].length){S.fx[k]=fxU([...S.fx[k],...fxPaused[k]]);fxPaused[k]=[];}}}
const FX_TIT={periodo:'Período de publicação',eixo:'Eixo',modalidade:'Modalidade da progressão',nivel:'Nível / classe de destino',subcategoria:'Tempo de Serviço · serviço',grupo:'Grupo ocupacional',orgao:'Órgão / lotação',resultado:'Resultado',situacao:'Situação',servidor:'Servidor',matricula:'Matrícula',processo:'Processo',texto:'Texto livre'};
const FX_CURTO={modalidade:'Modalidade',grupo:'Grupo',nivel:'Nível',resultado:'Resultado',orgao:'Órgão',servidor:'Servidor',matricula:'Matrícula',processo:'Processo'};
function fxLabel(k,v){
 if(v===FX_NI)return k==='servidor'?'Sem nome informado':k==='processo'?'Sem processo informado':'Não informado';
 if(k==='eixo')return v==='progressao'?'Progressão Funcional':v==='tempo'?'Tempo de Serviço':'Outros benefícios';
 if(k==='modalidade')return v==='SEM'?'Modalidade pendente':v;
 if(k==='nivel'){if(v.startsWith('V:'))return 'Vertical · '+levelChipLabel(v.slice(2));return v==='H:SEM'?'Horizontal · sem nível lido':'Horizontal · '+hLevelLabel(v.slice(2));}
 if(k==='subcategoria')return catName(v);
 if(k==='grupo')return labelGroup(v);
 if(k==='resultado')return v==='deferido'?'Deferido':v==='indeferido'?'Indeferido':'Sem resultado informado';
 if(k==='situacao')return v==='conferido'?'Confirmadas':v==='pendente'?'Em conferência':'Rejeitadas';
 return v;}
function fxChipLabel(k,v){return (FX_CURTO[k]?FX_CURTO[k]+': ':'')+fxLabel(k,v);}
function fxTextoFiltros(){return FX_CAMPOS.flatMap(k=>(S.fx[k]||[]).map(v=>fxChipLabel(k,v)));}
// Linhas que ficam com todos os filtros MENOS o do próprio campo (contagem de cada opção).
function fxFacetRows(k,extra){
 const o={...S,groupNames,fx:{...S.fx,[k]:[]},...(extra||{})};
 if(k==='eixo')o.axis='';
 if(k==='modalidade')o.modality='';
 if(k==='grupo')o.group='';
 if(k==='resultado')o.merit='';
 if(k==='subcategoria')o.category=[];
 let rows=window.GEDIV_MODEL.dashboardModel(data,o).rows;
 if(k!=='nivel'&&S.level&&!(S.fx.nivel||[]).length)rows=rows.filter(r=>r.axis==='progressao'&&r.modality==='Vertical'&&levelMatchesFilter(r,S.level));
 return rows;}
function fxVisivel(k){if(k==='eixo')return PAINEL_EIXOS.length>1;if(k==='servidor'||k==='matricula')return data.rows.some(r=>String(r.server||r.registration||'').trim());if(k==='orgao')return data.rows.some(r=>String(r.lotacao||r.orgao||'').trim());return true;}
function fxOpcoes(k,cnt){
 const sel=fxSel(k),escopo=data.rows.filter(r=>r.validation===S.validation),vistos=new Set();
 for(const r of escopo){const v=FX_VAL[k]?FX_VAL[k](r):'';if(v)vistos.add(v);}
 let base;
 if(k==='eixo')base=PAINEL_EIXOS.filter(a=>a!=='outros');
 else if(k==='modalidade')base=['Vertical','Horizontal',...(vistos.has('SEM')?['SEM']:[])];
 else if(k==='resultado')base=['deferido','indeferido',...(vistos.has('outro')?['outro']:[])];
 else if(k==='situacao')base=['conferido','pendente','rejeitado'].filter(v=>v===S.validation||data.rows.some(r=>r.validation===v));
 else if(k==='subcategoria')base=[...(data.categories||[]).map(x=>x[0]),...(vistos.has('SEM_SUBCATEGORIA')?['SEM_SUBCATEGORIA']:[])];
 else if(k==='grupo')base=[...Object.keys(groupNames)];
 else if(k==='nivel'){const v=['A','B','C','D','E','F',...FX_NAO_AF].map(x=>'V:'+x).filter(x=>vistos.has(x)||sel.includes(x)),h=[...vistos].filter(x=>x.startsWith('H:')&&x!=='H:SEM').sort((a,b)=>HLEVEL_ORDER(a.slice(2))-HLEVEL_ORDER(b.slice(2)));base=[...v,...h,...(vistos.has('H:SEM')?['H:SEM']:[])];}
 else base=[...vistos].sort((a,b)=>(cnt.get(b)||0)-(cnt.get(a)||0)||String(a).localeCompare(String(b),'pt-BR'));
 for(const v of sel)if(!base.includes(v))base.push(v);
 return base;}
function fxContagem(k){const cnt=new Map();if(k==='situacao'){for(const v of ['conferido','pendente','rejeitado'])cnt.set(v,fxFacetRows(k,{validation:v}).length);return cnt;}
 for(const r of fxFacetRows(k)){const v=FX_VAL[k](r);if(v)cnt.set(v,(cnt.get(v)||0)+1);}return cnt;}
const FX_GRANDE=['orgao','servidor','matricula','processo'];
function fxCampoHtml(k){
 const cnt=fxContagem(k),sel=fxSel(k),todos=fxOpcoes(k,cnt),grande=FX_GRANDE.includes(k),radio=k==='situacao';
 const busca=norm(fxBusca[k]||'');
 let lista=todos.filter(v=>!busca||norm(fxLabel(k,v)).includes(busca));
 let escondidos=0;
 if(grande||k==='grupo'){const z=lista.filter(v=>!(cnt.get(v)||0)&&!sel.includes(v));if(!fxShowZero[k]||grande){escondidos=grande?0:z.length;lista=lista.filter(v=>(cnt.get(v)||0)||sel.includes(v));}}
 let resto=0;if(grande){const on=lista.filter(v=>sel.includes(v)),off=lista.filter(v=>!sel.includes(v));resto=Math.max(0,off.length-8);lista=[...on,...off.slice(0,8)];}
 const nota=k==='subcategoria'?'<small>O Abono de Permanência faz parte do Tempo de Serviço.</small>':k==='situacao'?'<small>Escolha uma.</small>':grande?'<small>Digite para procurar; marque um ou vários.</small>':'';
 const opts=lista.map(v=>{const n=cnt.get(v)||0,on=sel.includes(v),zero=!n&&!on;return `<label class="fx-opt${on?' is-on':''}${zero?' is-zero':''}"><input type="${radio?'radio':'checkbox'}" name="fx-${k}" data-fx-k="${k}" value="${esc(v)}"${on?' checked':''}${zero?' disabled':''}><span>${esc(fxLabel(k,v))}</span><b>${n}</b></label>`;}).join('')||'<span class="fx-more">Nenhuma opção com estes filtros.</span>';
 const extra=(grande&&resto?`<div class="fx-more">Mais ${resto} opção(ões): refine a procura.</div>`:'')+(escondidos?`<button type="button" class="fx-link" data-fx-zero="${k}">Mostrar sem resultado (${escondidos})</button>`:(k==='grupo'&&fxShowZero[k]?`<button type="button" class="fx-link" data-fx-zero="${k}">Ocultar sem resultado</button>`:''));
 return `<fieldset class="fx-field" data-fx-field="${k}"><legend>${esc(FX_TIT[k])}</legend>${nota}${grande?`<input type="search" class="fx-search" data-fx-busca="${k}" value="${esc(fxBusca[k]||'')}" placeholder="Procurar ${esc(FX_TIT[k].toLowerCase())}" aria-label="Procurar ${esc(FX_TIT[k])}">`:''}<div class="fx-list" role="group" aria-label="${esc(FX_TIT[k])}">${opts}</div>${extra}</fieldset>`;}
function fxContaAtivos(){let n=0;if(S.from||S.to)n++;if(S.axis)n++;if(S.category.length)n++;if(S.query)n++;for(const k of ['modalidade','grupo','nivel','resultado'])if(fxSel(k).length)n++;for(const k of ['orgao','servidor','matricula','processo'])if(S.fx[k].length)n++;return n;}
const FX_SELECTS=[['group','grupo'],['modality','modalidade'],['merit','resultado']];
function fxSidebarSync(){for(const [id,k] of FX_SELECTS){const el=document.getElementById(id);if(!el)continue;const old=el.querySelector('option[data-fx-varios]');if(old)old.remove();const n=(S.fx[k]||[]).length;if(n<2)continue;const o=document.createElement('option');o.value='__fx_varios';o.hidden=true;o.dataset.fxVarios='1';o.textContent=`Vários (${n}) · filtro inteligente`;el.appendChild(o);el.value='__fx_varios';}}
function fxRender(){fxSidebarSync();
 const btn=$('#fxToggle'),pan=$('#fxPanel');if(!btn||!pan)return;
 const pub=isPublicAgg();btn.hidden=pub;if(pub){fxOpen=false;}
 const n=fxContaAtivos();btn.classList.toggle('is-on',n>0);$('#fxToggleN').textContent=n?String(n):'';$('#fxToggleN').hidden=!n;
 btn.setAttribute('aria-expanded',fxOpen?'true':'false');pan.hidden=!fxOpen;if(!fxOpen)return;
 const ae=document.activeElement,foco=ae&&pan.contains(ae)?(ae.dataset.fxBusca?`[data-fx-busca="${ae.dataset.fxBusca}"]`:ae.dataset.fxQ!==undefined?'[data-fx-q]':ae.dataset.fxDate?`[data-fx-date="${ae.dataset.fxDate}"]`:''):'',pos=foco&&typeof ae.selectionStart==='number'?ae.selectionStart:null;
 const total=model().rows.length,campos=['eixo','modalidade','nivel','subcategoria','grupo','orgao','resultado','situacao','servidor','matricula','processo'].filter(fxVisivel);
 pan.innerHTML=`<div class="fx-head"><div><h3 id="fxTitle">Filtro inteligente · cruzar dados</h3><p>Combine quantos filtros quiser. No mesmo campo, vale qualquer opção marcada; entre campos diferentes, valem todos juntos. O número ao lado de cada opção mostra quantas decisões ficam ao marcá-la.</p></div><button type="button" class="fx-btn" data-fx-close>Fechar</button></div>
 <div class="fx-bar" role="status"><span><b>${total}</b> ${total===1?'decisão':'decisões'} no recorte</span><button type="button" class="fx-btn" data-fx-undo${H.index<=0?' disabled':''}>↶ Desfazer</button><button type="button" class="fx-btn" data-fx-clear>Limpar tudo</button></div>
 <div class="fx-grid"><fieldset class="fx-field"><legend>${FX_TIT.periodo}</legend><div class="fx-dates"><label>De<input type="date" class="fx-input" data-fx-date="from" value="${esc(S.from)}" min="${esc(minDate)}" max="${esc(maxDate)}"></label><label>Até<input type="date" class="fx-input" data-fx-date="to" value="${esc(S.to)}" min="${esc(minDate)}" max="${esc(maxDate)}"></label></div></fieldset><fieldset class="fx-field"><legend>${FX_TIT.texto}</legend><input type="search" class="fx-input" data-fx-q value="${esc(S.query)}" placeholder="Nome, processo ou resenha" aria-label="Texto livre"></fieldset>${campos.map(fxCampoHtml).join('')}</div>`;
 if(foco){const el=pan.querySelector(foco);if(el){el.focus();if(pos!=null)try{el.setSelectionRange(pos,pos);}catch{}}}}
function fxBind(){
 const btn=$('#fxToggle'),pan=$('#fxPanel');if(!btn||!pan||btn.dataset.fxBound)return;btn.dataset.fxBound='1';
 document.addEventListener('change',e=>{const t=e.target;const par=t&&FX_SELECTS.find(([id])=>t.id===id);if(par&&t.value!=='__fx_varios'){S.fx[par[1]]=[];fxPaused[par[1]]=[];}},true);
 btn.addEventListener('click',()=>{fxOpen=!fxOpen;fxRender();if(fxOpen)pan.querySelector('h3')?.scrollIntoView?.({block:'nearest'});});
 pan.addEventListener('change',e=>{const i=e.target.closest('input[data-fx-k]');if(i){const k=i.dataset.fxK,cur=fxSel(k);fxSet(k,i.type==='radio'?[i.value]:(i.checked?[...cur,i.value]:cur.filter(v=>v!==i.value)));return;}
  const d=e.target.closest('[data-fx-date]');if(d){S[d.dataset.fxDate]=d.value||'';beforeToday=null;timelinePrev=null;S.page=0;S.selected='';commitHistory();render();}});
 let tq=null;pan.addEventListener('input',e=>{const b=e.target.closest('[data-fx-busca]');if(b){fxBusca[b.dataset.fxBusca]=b.value;fxRender();return;}
  const q=e.target.closest('[data-fx-q]');if(q){clearTimeout(tq);tq=setTimeout(()=>{S.query=q.value.slice(0,120);const si=$('#search');if(si)si.value=S.query;S.page=0;S.selected='';commitHistory(true);render();},350);}});
 pan.addEventListener('click',e=>{if(e.target.closest('[data-fx-close]')){fxOpen=false;fxRender();btn.focus();return;}
  if(e.target.closest('[data-fx-clear]')){fxBusca.orgao=fxBusca.servidor=fxBusca.matricula=fxBusca.processo='';reset();commitHistory();return;}
  if(e.target.closest('[data-fx-undo]')){$('#backView')?.click();return;}
  const z=e.target.closest('[data-fx-zero]');if(z){fxShowZero[z.dataset.fxZero]=!fxShowZero[z.dataset.fxZero];fxRender();}});}
function fxExportParams(q){
 const fx=fxPrep({...S}).fx;
 if(!S.axis&&!PAINEL_EIXOS.includes('outros'))q.set('eixos',PAINEL_EIXOS.map(a=>a==='progressao'?'PROGRESSAO':'TEMPO_SERVICO').join(','));
 if(fx.modalidade.length){q.delete('modalidade');q.set('modalidades',fx.modalidade.map(m=>m==='Vertical'?'VERTICAL':m==='Horizontal'?'HORIZONTAL':'SEM_MODALIDADE').join(','));}
 if(fx.grupo.length)q.set('grupo',fx.grupo.join(','));
 if(fx.nivel.length){q.delete('nivel');q.set('niveis',fx.nivel.map(c=>c.startsWith('V:')?c.slice(2):c).join(','));}
 if(fx.resultado.length){q.delete('resultado');q.set('resultados',fx.resultado.map(r=>r==='deferido'?'DEFERIDO':r==='indeferido'?'INDEFERIDO':'NAO_INFORMADO').join(','));}
 else if(S.merit==='outro')q.set('resultados','NAO_INFORMADO');
 for(const k of ['orgao','servidor','matricula','processo'])for(const v of fx[k])q.append(k,v);
 return q;}
window.GEDIV_FX={campos:FX_CAMPOS,sel:fxSel,set:fxSet,contagem:fxContagem,facetRows:fxFacetRows,valor:FX_VAL,exportParams:fxExportParams,abrir:()=>{fxOpen=true;fxRender();}};
"""

_CSS_FX = r"""<style id="fx-filtro-inteligente">
/* Filtro inteligente 03/12/2026 (D-48): só cores já existentes no painel; cabeçalho intocado. */
.fx-toggle{display:inline-flex;align-items:center;gap:6px;border:1px solid #1765c2;background:#fff;color:#1765c2;border-radius:7px;padding:6px 11px;font-size:12px;font-weight:700;white-space:nowrap;cursor:pointer;flex:0 0 auto}
.fx-toggle[aria-expanded="true"],.fx-toggle.is-on{background:#1765c2;color:#fff}
.fx-toggle .fx-n{background:#fff;color:#1765c2;border-radius:9px;padding:0 6px;font-size:11px;line-height:16px}
.fx-toggle[hidden],.fx-panel[hidden],.fx-toggle .fx-n[hidden]{display:none!important}
.fx-panel{margin:0 0 12px;padding:14px 16px}
.fx-head{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.fx-head h3{margin:0;font-size:15px;color:#102b4d}
.fx-head p{margin:4px 0 0;font-size:12px;color:#526e89;max-width:820px}
.fx-bar{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0;padding:8px 10px;background:#edf3f8;border-radius:8px;font-size:13px;color:#102b4d}
.fx-bar>span{margin-right:auto}
.fx-bar b{font-size:16px}
.fx-btn{border:1px solid #dce8f1;background:#fff;color:#1765c2;border-radius:7px;padding:5px 10px;font-size:12px;font-weight:600;cursor:pointer}
.fx-btn:disabled{color:#94a3b8;cursor:default}
.fx-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:10px}
.fx-field{border:1px solid #dce8f1;border-radius:8px;padding:6px 10px 10px;margin:0;min-width:0;background:#fff}
.fx-field legend{font-size:12px;font-weight:700;color:#102b4d;padding:0 4px}
.fx-field small{display:block;font-size:11px;color:#526e89;margin:0 0 6px}
.fx-list{max-height:212px;overflow:auto;display:flex;flex-direction:column;gap:2px}
.fx-opt{display:flex;align-items:center;gap:7px;font-size:12px;color:#102b4d;padding:4px 5px;border-radius:5px;cursor:pointer}
.fx-opt:hover{background:#eef4fa}
.fx-opt.is-on{background:#eef4fa;font-weight:600}
.fx-opt input{margin:0;accent-color:#1765c2;flex:0 0 auto}
.fx-opt span{flex:1;min-width:0;overflow-wrap:anywhere}
.fx-opt b{font-size:11px;color:#526e89;font-weight:700}
.fx-opt.is-zero,.fx-opt.is-zero b{color:#94a3b8;cursor:default}
.fx-input,.fx-search{width:100%;box-sizing:border-box;font-size:12px;padding:5px 7px;border:1px solid #dce8f1;border-radius:6px;margin:2px 0 6px;color:#102b4d;background:#fff}
.fx-dates{display:flex;gap:8px}.fx-dates label{flex:1;font-size:11px;color:#526e89;min-width:0}
.fx-more{font-size:11px;color:#526e89;margin-top:4px}
.fx-link{border:0;background:none;color:#1765c2;font-size:11px;font-weight:600;padding:4px 0 0;cursor:pointer}
@media(max-width:700px){.fx-panel{padding:12px}.fx-grid{grid-template-columns:1fr}.fx-head{flex-direction:column}.fx-list{max-height:none}.fx-opt{padding:7px 5px}.fx-toggle{padding:7px 10px}}
@media print{.fx-toggle,.fx-panel{display:none!important}}
</style>
"""

_ICONE = ('<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" '
          'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/></svg>')


def aplicar(html: str) -> str:
    t = _troca
    eixos = list(EIXOS_NO_PAINEL)

    # ---------- 1. Só os eixos do painel (D-48); reativar "outros" = acrescentar na constante do adaptador ----------
    html = t(html, "const data=await window.GEDIV_READY, exp=window.GEDIV_EXPORT;",
             "const data=await window.GEDIV_READY, exp=window.GEDIV_EXPORT;" + _BLOCO_EIXOS.replace("__EIXOS__", json.dumps(eixos)),
             "dados só com os eixos do painel")
    html = t(html, "  enrichVerticalLevels(next.rows);\n  Object.assign(data,next);",
             "  painelSoEixos(next);enrichVerticalLevels(next.rows);\n  Object.assign(data,next);", "sincronização só com os eixos")
    html = t(html, "S.axis=['progressao','tempo','outros'].includes(p.get('axis'))?p.get('axis'):'';",
             "S.axis=PAINEL_EIXOS.includes(p.get('axis'))?p.get('axis'):'';", "endereço com eixo fora do painel")
    html = t(html, "S.view=views[p.get('view')]?p.get('view'):'geral';",
             "S.view=views[p.get('view')]&&(p.get('view')!=='outras'||PAINEL_EIXOS.includes('outros'))?p.get('view'):'geral';",
             "endereço com a aba Outros")
    if "outros" in eixos:     # aba futura: a mesma chave devolve a aba, a opção do eixo e a legenda (D-46 desfeito)
        html = t(html, '<button data-view="outras" hidden>Outros benefícios</button>',
                 '<button data-view="outras">Outros benefícios</button>', "aba Outros reativada")
        html = t(html, '<option value="outros" hidden disabled>Outros benefícios</option>',
                 '<option value="outros">Outros benefícios</option>', "opção Outros reativada")
        html = t(html, "data-tl-ser=\"${s.k}\"${s.k==='outros'?' hidden':''}", 'data-tl-ser="${s.k}"', "legenda Outros reativada")

    # ---------- 2. Abono lido fora das tabelas: não há decisão a conferir ----------
    html = t(html, " const first=items[0];if(!first)return;\n $('#revTargetType').value=targetType;",
             " if(targetType==='decisao'&&items.some(x=>x&&x.isOtherPublication)){items=items.filter(x=>!x.isOtherPublication);"
             "if(!items.length){toast('Publicação lida fora das tabelas (em conferência): não há decisão para conferir.');return;}}\n"
             " const first=items[0];if(!first)return;\n $('#revTargetType').value=targetType;", "revisão recusa abono fora das tabelas")

    # ---------- 3. Filtro inteligente ----------
    # 3a. Modelo único de cálculo: o filtro combinado vale para cartões, gráficos, lista, matriz e exportações.
    html = t(html, "dashboardModel:function t(e,t={}){let n=",
             "dashboardModel:function t(e,t={}){t=window.GEDIV_FX_PREP?window.GEDIV_FX_PREP(t):t;let n=", "modelo: preparo do filtro")
    html = t(html, "c=ehOutras?baseArr.filter(s):baseArr.filter(e=>e.validation===n&&s(e))",
             "sx=e=>s(e)&&(!window.GEDIV_FX_OK||window.GEDIV_FX_OK(e,t)),c=ehOutras?baseArr.filter(sx):baseArr.filter(e=>e.validation===n&&sx(e))",
             "modelo: filtro combinado")
    html = t(html, "!(t.axis||t.modality||t.group||t.category?.length||t.merit||t.query)",
             "!(t.axis||t.modality||t.group||t.category?.length||t.merit||t.query||(window.GEDIV_FX_ANY&&window.GEDIV_FX_ANY(t)))",
             "modelo: eventos do recorte")
    html = t(html, "if(!S.level)return base;", "if(!S.level||(S.fx&&S.fx.nivel&&S.fx.nivel.length))return base;", "nível no modelo")
    # 3b. Estado, histórico (Desfazer), endereço e Limpar tudo.
    html = t(html, "card:'',mode:'resenha',page:0,selected:''};\nconst groupNames=",
             "card:'',mode:'resenha',page:0,selected:'',fx:{}};\nconst groupNames=", "estado com o filtro inteligente")
    html = t(html, "c:st.card,m:st.mode});}", "c:st.card,m:st.mode,fx:st.fx||{}});}", "histórico com o filtro inteligente")
    html = t(html, " if(S.mode&&S.mode!=='resenha')p.set('mode',S.mode);",
             " if(S.mode&&S.mode!=='resenha')p.set('mode',S.mode);\n"
             " {const h={};for(const k of FX_CAMPOS)if(k!=='servidor'&&k!=='matricula'&&S.fx[k]?.length)h[k]=S.fx[k];if(Object.keys(h).length)p.set('fx',JSON.stringify(h));}",
             "endereço com o filtro (sem nome nem matrícula)")
    html = t(html, " S.mode=p.get('mode')==='processo'?'processo':'resenha';",
             " S.mode=p.get('mode')==='processo'?'processo':'resenha';\n"
             " {let fx={};try{fx=JSON.parse(p.get('fx')||'{}');}catch{}fx=fxNorm(fx);fx.servidor=[];fx.matricula=[];S.fx=fx;}",
             "filtro lido do endereço")
    html = t(html, "function reset(){uxPaused=", "function reset(){S.fx=fxEmpty();fxPaused=fxEmpty();uxPaused=", "Limpar tudo")
    html = t(html, "uxCarry(view,uxK);", "uxCarry(view,uxK);fxCarry(view);", "troca de aba")
    html = t(html, "S.validation='conferido';S.page=0;S.selected='';renderMeta();render();",
             "S.fx=fxEmpty();fxPaused=fxEmpty();S.validation='conferido';S.page=0;S.selected='';renderMeta();render();",
             "sessão encerrada limpa o filtro")
    # 3c. Chips: cada valor escolhido vira um chip removível; os pausados aparecem tracejados.
    html = t(html, " if(S.query)chips.push(['query','Busca: '+S.query]);",
             " for(const k of FX_CAMPOS)for(const v of (S.fx[k]||[]))chips.push(['fx:'+k+':'+v,fxChipLabel(k,v)]);\n"
             " if(S.query)chips.push(['query','Busca: '+S.query]);", "chips do filtro")
    html = t(html, "for(const id of uxPaused.category)uxP.push(['paused:cat:'+id,catName(id),uxAba('category')]);",
             "for(const id of uxPaused.category)uxP.push(['paused:cat:'+id,catName(id),uxAba('category')]);"
             "for(const k of FX_PROG)for(const v of fxPaused[k])uxP.push(['fxp:'+k+':'+v,fxChipLabel(k,v),uxAba('group')]);",
             "chips pausados do filtro")
    html = t(html, "  if(key.startsWith('paused:')){",
             "  if(key.startsWith('fxp:')||key.startsWith('fx:')){const [pre,k,...rest]=key.split(':'),v=rest.join(':');"
             "if(pre==='fxp'){fxPaused[k]=(fxPaused[k]||[]).filter(x=>x!==v);activeFilters();return;}"
             "S.fx[k]=(S.fx[k]||[]).filter(x=>x!==v);S.page=0;S.selected='';commitHistory();render();return;}\n"
             "  if(key.startsWith('paused:')){", "remover chip do filtro")
    # 3d. Exportações: texto dos filtros e endereço da exportação do servidor.
    html = t(html, "S.query?'Busca: '+S.query:''].filter(Boolean).join(' · ');}",
             "...fxTextoFiltros(),S.query?'Busca: '+S.query:''].filter(Boolean).join(' · ');}", "texto dos filtros na exportação")
    html = t(html, " return '/api/exportar?'+q.toString();", " fxExportParams(q);\n return '/api/exportar?'+q.toString();",
             "exportação do servidor com o filtro")
    # 3e. Tela: botão na barra de filtros, painel logo abaixo e desenho a cada render().
    html = t(html, '<div class="context-row"><button id="backView" class="back-button" disabled="" title="Desfaz o último clique">↶ Desfazer</button>',
             '<div class="context-row"><button id="backView" class="back-button" disabled="" title="Desfaz o último clique">↶ Desfazer</button>'
             f'<button type="button" id="fxToggle" class="fx-toggle" aria-expanded="false" aria-controls="fxPanel" title="Cruzar todos os campos">{_ICONE}'
             'Filtro inteligente<span class="fx-n" id="fxToggleN" hidden></span></button>', "botão do filtro inteligente")
    antigo_ctx_fim = '<span>Nenhum filtro ativo</span></div></div>\n <div class="banner">'
    html = t(html, antigo_ctx_fim,
             '<span>Nenhum filtro ativo</span></div></div>\n <section id="fxPanel" class="card fx-panel" hidden aria-labelledby="fxTitle"></section>\n <div class="banner">',
             "painel do filtro inteligente")
    html = t(html, "function render(){renderMeta();sync();let m=model();", _BLOCO_FX + "function render(){renderMeta();sync();let m=model();",
             "bloco do filtro inteligente")
    html = t(html, "activeFilters();uxPost();}", "activeFilters();uxPost();fxBind();fxRender();}", "render desenha o filtro")

    assert html.count("</head>") == 1
    html = html.replace("</head>", _CSS_FX + "</head>", 1)
    return html
