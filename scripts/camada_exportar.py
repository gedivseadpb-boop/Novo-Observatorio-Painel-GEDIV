"""Camada "exportar o que foi filtrado" do painel unificado (22/12/2026): ERR-03, ERR-04 e ERR-17 do Documento Único.

Pedido da responsável: "pense como um Power BI [...] se a pessoa fizer um filtro, ela vai ter que ter os dados corretos e
ter a oportunidade de exportar os dados que ela quer". Aplicada por último por `scripts/construir_painel_unificado.py`;
não toca no cabeçalho nem cria cor.

1. O arquivo sai do MESMO cálculo da tela (`model().rows`): filtros de sempre, filtro inteligente, busca, período, aba e
   cartão clicado. Os totais do arquivo são contados das próprias linhas exportadas; nunca de outro lugar.
2a. Uma linha por decisão, com um resultado só. O que não se aplica fica em branco: classe só na Vertical, nível só na
   Horizontal (COL-005 a COL-008) e serviço só no Tempo de Serviço.
2. A pessoa escolhe os campos e o formato (Excel ou CSV). Excel com quatro abas: Decisões, Por
   resenha (a parte direita do site: uma linha por resenha), Totais e Sobre este arquivo. As linhas seguem a ordem do
   Diário (data mais nova, página, resenha e ordem da tabela) e o link abre o PDF oficial na página da decisão.
3. O arquivo é uma foto do momento, sem ligação com a base; isso vai escrito nele, com a data, o filtro e a cobertura.
4. Vale onde os dados já estão na tela (tela completa atrás do login e uso local). A exportação auditada do servidor e a
   consulta pública agregada continuam como eram. A matrícula sai como aparece na tela (só o final).
5. ERR-03: o menu fica na frente da barra de filtros. ERR-17: a imagem PNG recebe os números na ordem dos rótulos, e a
   lista da imagem e do PDF mostra "Sem efeito" e os resultados mistos da resenha.
"""
from __future__ import annotations


def _troca(html: str, antigo: str, novo: str, rotulo: str) -> str:
    n = html.count(antigo)
    assert n == 1, f"camada_exportar: trecho '{rotulo}' encontrado {n} vez(es), esperado 1"
    return html.replace(antigo, novo, 1)


_CSS = """<style id="exportar-filtrado-css">.downloads{z-index:30}.download-menu{z-index:60;max-width:calc(100vw - 24px)}
.xp-resumo{margin:0 0 10px}.xp-filtros{margin:0 0 12px;font-size:12px}.xp-campos{border:1px solid #dce8f1;border-radius:8px;padding:10px 12px;margin:0 0 12px;display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:4px 12px}
.xp-campos legend{font-weight:700;font-size:12px;padding:0 4px}.xp-campos label{display:flex;gap:8px;align-items:center;min-height:30px;font-size:12px;cursor:pointer}
.xp-barra{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}.xp-baixar{position:sticky;bottom:0;background:#fff;padding:8px 0;margin:0 0 4px}.xp-nota{font-size:11px;color:#526e89;margin:0}
.xp-pri{border:1px solid #1265ef;background:#1265ef;color:#fff;border-radius:7px;padding:9px 14px;font-size:12px;font-weight:700;cursor:pointer}.xp-pri:disabled,.xp-sec:disabled{opacity:.5;cursor:default}
.xp-sec{border:1px solid #cdddeb;background:#fff;color:#183b5d;border-radius:7px;padding:9px 14px;font-size:12px;font-weight:700;cursor:pointer}</style>"""

# Gerador de planilha com tipos (data, número e link), dentro do mesmo bloco que já tem `zip` e `xml`.
_PLANILHA = r"""function planilha(abas){const files={},R='http://schemas.openxmlformats.org/officeDocument/2006/relationships',M='http://schemas.openxmlformats.org/spreadsheetml/2006/main',H='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',lim=v=>xml(String(v??'').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g,'').slice(0,32000)),
col=n=>{let s='';for(n++;n;n=Math.floor((n-1)/26))s=String.fromCharCode(65+(n-1)%26)+s;return s;},serie=d=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(String(d||''));return m?Math.round((Date.UTC(+m[1],m[2]-1,+m[3])-Date.UTC(1899,11,30))/864e5):null;};
files['[Content_Types].xml']=H+'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'+abas.map((_,i)=>'<Override PartName="/xl/worksheets/sheet'+(i+1)+'.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>').join('')+'</Types>';
files['_rels/.rels']=H+'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="'+R+'/officeDocument" Target="xl/workbook.xml"/></Relationships>';
const ref=a=>'A1:'+col(a.colunas.length-1)+(a.linhas.length+1),filtra=a=>a.filtro&&a.linhas.length;
files['xl/workbook.xml']=H+'<workbook xmlns="'+M+'" xmlns:r="'+R+'"><sheets>'+abas.map((a,i)=>'<sheet name="'+xml(a.nome)+'" sheetId="'+(i+1)+'" r:id="rId'+(i+1)+'"/>').join('')+'</sheets></workbook>';
files['xl/_rels/workbook.xml.rels']=H+'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+abas.map((_,i)=>'<Relationship Id="rId'+(i+1)+'" Type="'+R+'/worksheet" Target="worksheets/sheet'+(i+1)+'.xml"/>').join('')+'<Relationship Id="rId'+(abas.length+1)+'" Type="'+R+'/styles" Target="styles.xml"/></Relationships>';
files['xl/styles.xml']=H+'<styleSheet xmlns="'+M+'"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts><fonts count="4"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font><font><u/><sz val="11"/><color rgb="FF1265EF"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF072D64"/><bgColor indexed="64"/></patternFill></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="6"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center"/></xf><xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>';
abas.forEach((a,i)=>{const cel=(v,ci,ri)=>{const r=' r="'+col(ci)+ri+'"',tipo=a.colunas[ci].tipo;if(v===''||v==null)return '';if(tipo==='data'){const n=serie(v);if(n!=null)return '<c'+r+' s="2"><v>'+n+'</v></c>';}if(typeof v==='number'&&Number.isFinite(v))return '<c'+r+'><v>'+v+'</v></c>';if(tipo==='link'&&/^https:\/\/[^"\s]{1,240}$/.test(v))return '<c'+r+' s="3" t="str"><f>HYPERLINK("'+xml(v)+'","Abrir no Diário")</f><v>Abrir no Diário</v></c>';return '<c'+r+' s="'+(tipo==='rotulo'?4:tipo==='longo'?5:0)+'" t="inlineStr"><is><t xml:space="preserve">'+lim(v)+'</t></is></c>';};
files['xl/worksheets/sheet'+(i+1)+'.xml']=H+'<worksheet xmlns="'+M+'"><sheetViews><sheetView'+(i?'':' tabSelected="1"')+' workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>'+a.colunas.map((c,ci)=>'<col min="'+(ci+1)+'" max="'+(ci+1)+'" width="'+(c.largura||16)+'" customWidth="1"/>').join('')+'</cols><sheetData><row r="1" ht="30" customHeight="1">'+a.colunas.map((c,ci)=>'<c r="'+col(ci)+'1" s="1" t="inlineStr"><is><t>'+xml(c.titulo)+'</t></is></c>').join('')+'</row>'+a.linhas.map((l,ri)=>'<row r="'+(ri+2)+'">'+l.map((v,ci)=>cel(v,ci,ri+2)).join('')+'</row>').join('')+'</sheetData>'+(filtra(a)?'<autoFilter ref="'+ref(a)+'"/>':'')+'</worksheet>';});return zip(files);}
"""

_LISTA_PNG = r"""const cs=[['RESENHA',48],['ASSUNTO',330],['PUBLICAÇÃO',800],['PÁG.',935],['DEFERIDOS',1010],['INDEFERIDOS',1135],['SEM EFEITO',1265],['TOTAL',1385]].filter(k=>k[0]!=='SEM EFEITO'||records.some(r=>r[6]));cs.forEach(([s,x])=>c.fillText(s,x,389));shown.forEach((r,i)=>{const y=407+i*49;c.fillStyle=i%2?'#f3f7fb':'#fff';c.fillRect(35,y-12,1430,47);const v={RESENHA:String(r[0]).slice(0,30),ASSUNTO:String(r[1]).slice(0,50),'PUBLICAÇÃO':r[2],'PÁG.':r[3]||'—',DEFERIDOS:r[4],INDEFERIDOS:r[5],'SEM EFEITO':r[6],TOTAL:r[7]};for(const [s,x] of cs){const n=typeof v[s]==='number'&&s!=='PÁG.';c.font=n?'bold 15px Arial':'14px Arial';c.fillStyle=n&&!v[s]?'#6a7f99':s==='DEFERIDOS'?'#0b9d71':s==='INDEFERIDOS'?'#e45158':s==='SEM EFEITO'?'#99540a':s==='TOTAL'?'#12365d':'#405d79';c.fillText(n&&!v[s]?'—':String(v[s]),x,y+16);}});"""

_BLOCO = r"""const xpLocal=()=>window.GEDIV_PUBLICO===true||(!!data.backend?.autenticado&&isStaticHost());
const xpResultado=r=>canceladaEm(r)?'Sem efeito':r.merit==='deferido'?'Deferido':r.merit==='indeferido'?'Indeferido':'Não informado';
function xpNivel(r,qual){if(r.axis!=='progressao')return '';const det=r.detalhe||{},v=r.modality==='Vertical',h=v?null:horizontalLevelOf(r);
 const x=v?(qual==='de'?(r.levelFrom||det.classe_anterior):(r.levelTo||det.classe_posterior)):(qual==='de'?(h.from||det.nivel_anterior):(h.to||det.nivel_atual));
 return x?String(x):(r.merit==='deferido'?'Não lido':'');}
// Um campo por coluna. `v` devolve o que a tela mostra; `csv`, quando existe, é o texto do CSV.
const XP_CAMPOS=[
 {id:'data',titulo:'Data da publicação',largura:14,tipo:'data',v:r=>r.date,csv:r=>dt(r.date)},
 {id:'resenha',titulo:'Resenha',largura:26,v:r=>r.resenha},
 {id:'processo',titulo:'Processo',largura:24,v:r=>r.process||'Não transcrito'},
 {id:'servidor',titulo:'Servidor',largura:40,v:r=>r.server},
 {id:'matricula',titulo:'Matrícula (parcial)',largura:14,v:r=>r.registration?maskMatricula(r.registration):''},
 {id:'cargo',titulo:'Cargo',largura:34,v:r=>r.cargo},
 {id:'lotacao',titulo:'Lotação',largura:20,v:r=>r.lotacao},
 {id:'eixo',titulo:'Eixo',largura:21,v:r=>r.axis==='progressao'?'Progressão Funcional':'Tempo de Serviço'},
 {id:'modalidade',titulo:'Modalidade',largura:13,v:r=>r.axis==='progressao'?r.modality:''},
 {id:'grupo',titulo:'Grupo ocupacional',largura:36,v:r=>r.axis==='progressao'?labelGroup(r.group):''},
 {id:'servico',titulo:'Serviço',largura:40,v:r=>r.axis==='tempo'?(r.category?catName(r.category):'Não informado'):''},
 {id:'classede',titulo:'Classe anterior',largura:12,v:r=>r.modality==='Vertical'?xpNivel(r,'de'):''},
 {id:'classepara',titulo:'Classe nova',largura:12,v:r=>r.modality==='Vertical'?xpNivel(r,'para'):''},
 {id:'nivelde',titulo:'Nível anterior',largura:12,v:r=>r.modality==='Horizontal'?xpNivel(r,'de'):''},
 {id:'nivelpara',titulo:'Nível novo',largura:12,v:r=>r.modality==='Horizontal'?xpNivel(r,'para'):''},
 {id:'resultado',titulo:'Resultado',largura:13,v:xpResultado},
 {id:'semefeito',titulo:'Sem efeito em',largura:14,tipo:'data',v:r=>canceladaEm(r),csv:r=>canceladaEm(r)?dt(canceladaEm(r)):''},
 {id:'refeito',titulo:'Publicação refeita',largura:13,v:r=>r.refeito?'Sim':''},
 {id:'pagina',titulo:'Página do Diário',largura:11,v:r=>Number(r.page)||''},
 {id:'fonte',titulo:'Diário Oficial (abre na página)',largura:20,tipo:'link',v:r=>official(r.url,r.page)||(xpTemLink()?'Sem link':'')}];
const xpFora=new Set();
const xpDisponiveis=()=>XP_CAMPOS.filter(c=>c.id==='semefeito'||c.id==='refeito'?data.rows.some(r=>c.v(r)):data.rows.some(r=>String(c.v(r)??'').trim()));
const xpEscolhidos=()=>xpDisponiveis().filter(c=>!xpFora.has(c.id));
// As linhas são as da tela, na ordem do Diário: data mais nova, página da resenha, resenha, página e ordem da tabela.
const xpChave=r=>r.resenha_id||r.act||r.id;
function xpLinhas(){const rows=model().rows,pg=r=>Number(r.page)||9999,ini=new Map(),ord=new Map(data.rows.map((r,i)=>[r.id,i]));for(const r of rows){const k=xpChave(r);ini.set(k,Math.min(ini.get(k)??9999,pg(r)));}
 return [...rows].sort((a,b)=>String(b.date).localeCompare(String(a.date))||ini.get(xpChave(a))-ini.get(xpChave(b))||String(a.resenha).localeCompare(String(b.resenha),'pt-BR',{numeric:true})||String(xpChave(a)).localeCompare(String(xpChave(b)))||pg(a)-pg(b)||ord.get(a.id)-ord.get(b.id));}
const xpUnico=a=>[...new Set(a.filter(Boolean))].join(' · ');
// A lista "Publicações e processos" do site: uma linha por resenha, com o link da primeira página dela no filtro.
function xpPorResenha(rows){const m=new Map();for(const r of rows){const k=xpChave(r);if(!m.has(k))m.set(k,[]);m.get(k).push(r);}
 return [...m.values()].map(rs=>{const r=rs[0],c=xpConta(rs);return [r.date,r.resenha,xpUnico(rs.map(labelRow)),xpUnico(rs.map(x=>x.axis==='progressao'?labelGroup(x.group):'')),new Set(rs.map(x=>x.process).filter(Boolean)).size,c[0],c[1],c[2],c[3],Number(r.page)||'',official(r.url,r.page)||(xpTemLink()?'Sem link':'')];});}
const xpTemLink=()=>data.rows.some(r=>official(r.url,r.page));
const xpConta=rs=>{const n=t=>rs.filter(r=>xpResultado(r)===t).length;return [rs.length,n('Deferido'),n('Indeferido'),n('Sem efeito'),n('Não informado')];};
function xpFiltros(){const a=$$('#activeFilters [data-remove]').filter(b=>b.dataset.remove!=='all'&&!b.classList.contains('clear-inline')&&!/^(paused|fxp):/.test(b.dataset.remove)).map(b=>b.textContent.replace('×','').trim());
 const aba=['vertical','horizontal','tempo'].includes(S.view)?['Aba: '+views[S.view][1]]:[];return [...aba,...fxU(a)];}
function xpAbas(rows,campos){
 const tot=[['Todas as decisões','Total geral',...xpConta(rows)]],por=(nome,f)=>{const m=new Map();for(const r of rows){const k=f(r);if(!k)continue;if(!m.has(k))m.set(k,[]);m.get(k).push(r);}for(const [k,rs] of [...m].sort((a,b)=>nome==='Mês'?a[0].localeCompare(b[0]):b[1].length-a[1].length||a[0].localeCompare(b[0],'pt-BR')))tot.push([nome,nome==='Mês'?k.slice(5)+'/'+k.slice(0,4):k,...xpConta(rs)]);};
 por('Assunto',labelRow);por('Grupo ocupacional',r=>r.axis==='progressao'?labelGroup(r.group):'');por('Mês',r=>String(r.date||'').slice(0,7));
 const agora=new Date().toLocaleString('pt-BR',{timeZone:'America/Fortaleza',dateStyle:'short',timeStyle:'short'}),fl=xpFiltros(),u=data.meta?.verifiedAt?new Date(data.meta.verifiedAt).toLocaleString('pt-BR',{timeZone:'America/Fortaleza',dateStyle:'short',timeStyle:'short'}):'Não informada';
 const datas=rows.map(r=>r.date).filter(Boolean).sort();
 return [{nome:'Decisões',filtro:true,colunas:campos,linhas:rows.map(r=>campos.map(c=>c.v(r)))},
  {nome:'Por resenha',filtro:true,colunas:[{titulo:'Data da publicação',largura:14,tipo:'data'},{titulo:'Resenha',largura:26},{titulo:'Assunto',largura:40},{titulo:'Grupo ocupacional',largura:36},{titulo:'Processos',largura:11},{titulo:'Decisões',largura:11},{titulo:'Deferidos',largura:11},{titulo:'Indeferidos',largura:12},{titulo:'Sem efeito',largura:11},{titulo:'Página do Diário',largura:11},{titulo:'Diário Oficial (abre na página)',largura:20,tipo:'link'}],linhas:xpPorResenha(rows)},
  {nome:'Totais',filtro:true,colunas:[{titulo:'Contado por',largura:22},{titulo:'Nome',largura:44},{titulo:'Total',largura:10},{titulo:'Deferidos',largura:12},{titulo:'Indeferidos',largura:12},{titulo:'Sem efeito',largura:12},{titulo:'Sem resultado',largura:14}],linhas:tot},
  {nome:'Sobre este arquivo',colunas:[{titulo:'Informação',largura:30,tipo:'rotulo'},{titulo:'Detalhe',largura:100,tipo:'longo'}],linhas:[
   ['O que é','Decisões da GEDIV publicadas no Diário Oficial da Paraíba, copiadas do Observatório com o filtro que estava na tela.'],
   ['Decisões neste arquivo',rows.length],['Filtros usados',fl.length?fl.join(' | ')+'.':'Nenhum. O arquivo traz todas as decisões que estão no site.'],
   ['Datas das decisões',datas.length?`De ${dt(datas[0])} a ${dt(datas[datas.length-1])}.`:'Sem data.'],
   ['Arquivo gerado em',agora],['Site atualizado em',u],
   ['Ligação com a base','Este arquivo é uma foto do momento. Ele não se atualiza sozinho, e mudar algo aqui não muda a base nem o site. Para dados novos, exporte de novo.'],
   ['O que ficou de fora',data.meta?.coverage||'Não informado.'],
   ['Sem efeito','A decisão tornada sem efeito não entra no total comum. Ela só vem no arquivo quando o cartão Sem efeito está escolhido na tela.'],
   ['Fonte oficial','Em caso de dúvida, vale o Diário Oficial do Estado da Paraíba.']]}];}
const xpImagem=()=>groups(model().rows).map(x=>{const r=x.items[0],c=xpConta(x.items);return [S.mode==='resenha'?r.resenha:(r.process||'Não transcrito'),xpUnico(x.items.map(labelRow)),dt(r.date),Math.min(...x.items.map(i=>Number(i.page)||9999))%9999,c[1],c[2],c[3],c[0]];});
const xpLink=(u,p,txt)=>{const l=official(u,p);return l?`<a href="${esc(l)}" target="_blank" rel="noopener noreferrer">${esc(txt||`Diário p. ${p}`)}</a>`:p?`p. ${esc(p)}`:'—';};
function xpRelatorio(){const rows=xpLinhas(),bloco=nome=>{const rs=rows.filter(r=>xpResultado(r)===nome);if(!rs.length)return '';
  return `<h3>${nome==='Deferido'?'Deferidos':nome==='Indeferido'?'Indeferidos':nome} (${rs.length})</h3><table><thead><tr><th>Data</th><th>Resenha</th><th>Processo</th><th>Servidor</th><th>Grupo</th><th>Assunto</th><th>Classe (A–F)</th><th>Diário</th></tr></thead><tbody>${rs.map(r=>`<tr><td>${esc(dt(r.date))}</td><td>${esc(r.resenha)}</td><td>${esc(r.process||'Não transcrito')}</td><td>${esc(r.server)}</td><td>${esc(r.axis==='progressao'?labelGroup(r.group):'—')}</td><td>${esc(labelRow(r))}</td><td>${esc(r.merit==='indeferido'?'—':formatRowLevel(r))}</td><td>${xpLink(r.url,r.page)}</td></tr>`).join('')}</tbody></table>`;};
 return `<h3>Registros da visão selecionada (${rows.length})</h3><p>${esc(filterText())}</p>`+['Deferido','Indeferido','Sem efeito','Não informado'].map(bloco).join('');}
function xpAtos(id){const se=id==='semEfeito',rows=model().rows,evs=(data.events||[]).filter(e=>e.validation==='conferido'&&(e.type==='Tornado sem efeito')===se&&(!S.from||e.date>=S.from)&&(!S.to||e.date<=S.to)&&rows.some(r=>se?(e.decisoesVinculadas||[]).includes(r.id):r.act===e.act)).sort((a,b)=>String(b.date).localeCompare(String(a.date)));
 if(!evs.length)return;
 openDialog(se?'Atos tornados sem efeito':'Publicações refeitas',`<p>${evs.length} ${evs.length===1?'ato':'atos'} com os filtros da tela, pela data em que saiu no Diário.</p><div class="table-scroll"><table class="dialog-table is-cards-sm"><thead><tr><th>Data do ato</th><th>Ato publicado</th><th>O que é</th><th>Publicação original</th><th>${se?'Quem foi atingido':'Decisões'}</th></tr></thead><tbody>${evs.map(e=>{const rs=rows.filter(r=>se?(e.decisoesVinculadas||[]).includes(r.id):r.act===e.act),o=rs[0];return `<tr><td class="nowrap" data-label="Data do ato">${esc(dt(e.date))}</td><td data-label="Ato publicado">${esc(e.ref||'Ato')}<br>${xpLink(e.url,e.page)}</td><td data-label="O que é">${esc(e.type)}</td><td data-label="Publicação original">${esc(o.resenha)}, de ${esc(dt(o.date))}<br>${xpLink(o.url,o.page)}</td><td data-label="${se?'Quem foi atingido':'Decisões'}">${se?rs.map(r=>`${esc(r.server||'Sem nome')} · ${esc(r.process||'Não transcrito')}`).join('<br>'):rs.length}</td></tr>`;}).join('')}</tbody></table></div>`,{wide:true});}
function xpBaixar(tipo){const rows=xpLinhas(),campos=xpEscolhidos();if(!rows.length||!campos.length)return;
 const dia=new Date().toLocaleDateString('en-CA',{timeZone:'America/Fortaleza'}),nome=`GEDIV-decisoes-${xpFiltros().length?'filtradas-':''}${dia}`;
 if(tipo==='xlsx')exp.download(exp.planilha(xpAbas(rows,campos)),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',nome+'.xlsx');
 else exp.download(exp.csv([campos.map(c=>c.titulo),...rows.map(r=>campos.map(c=>c.csv?c.csv(r):c.v(r)))]),'text/csv;charset=utf-8',nome+'.csv');
 $('#dialog').close();toast(`${tipo==='xlsx'?'Excel':'CSV'} gerado com ${rows.length} ${rows.length===1?'decisão':'decisões'}.`);}
function xpAbrir(){const n=model().rows.length,fl=xpFiltros();
 openDialog('Exportar os dados filtrados',`<p class="xp-resumo" id="xpResumo" role="status"><b>${n}</b> ${n===1?'decisão vai':'decisões vão'} no arquivo, ${n===1?'a mesma':'as mesmas'} da tela.</p>
 <p class="xp-filtros"><b>Filtros usados:</b> ${fl.length?esc(fl.join(' · ')):'nenhum, vai tudo o que está no site.'}</p>
 <div class="xp-barra"><button type="button" class="xp-sec" data-xp="filtro">Mudar o filtro</button><button type="button" class="xp-sec" data-xp="todos">Marcar todos</button><button type="button" class="xp-sec" data-xp="nenhum">Desmarcar todos</button></div>
 <fieldset class="xp-campos"><legend>Escolha os dados que vão no arquivo</legend>${xpDisponiveis().map(c=>`<label><input type="checkbox" data-xp-campo="${c.id}"${xpFora.has(c.id)?'':' checked'}><span>${esc(c.titulo)}</span></label>`).join('')}</fieldset>
 <div class="xp-barra xp-baixar"><button type="button" class="xp-pri" data-xp="xlsx">Baixar Excel</button><button type="button" class="xp-sec" data-xp="csv">Baixar CSV</button></div>
 <p class="xp-nota">O arquivo é uma foto deste momento. Mudar algo nele não muda a base nem o site.</p>`,{wide:true});
 const d=$('#dialogBody'),pode=()=>{for(const b of d.querySelectorAll('[data-xp="xlsx"],[data-xp="csv"]'))b.disabled=!n||!xpEscolhidos().length;};pode();
 d.querySelector('.xp-campos').addEventListener('change',e=>{const i=e.target.closest('[data-xp-campo]');if(!i)return;if(i.checked)xpFora.delete(i.dataset.xpCampo);else xpFora.add(i.dataset.xpCampo);pode();});
 d.querySelectorAll('[data-xp]').forEach(b=>b.addEventListener('click',()=>{const a=b.dataset.xp;
  if(a==='xlsx'||a==='csv')return xpBaixar(a);
  if(a==='filtro'){$('#dialog').close();window.GEDIV_FX.abrir();$('#fxPanel')?.scrollIntoView?.({block:'start'});return;}
  for(const i of d.querySelectorAll('[data-xp-campo]')){i.checked=a==='todos';if(i.checked)xpFora.delete(i.dataset.xpCampo);else xpFora.add(i.dataset.xpCampo);}pode();}));}
"""


def aplicar(html: str) -> str:
    t = _troca
    # Imagem: deferidos e indeferidos em colunas próprias, com a página do Diário (pedido da responsável, 22/12/2026).
    ini = html.index("const cols=[48,390,820,1120,1370];")
    fim = html.index("if(omitted){const ny=", ini)
    html = html[:ini] + _LISTA_PNG + html[fim:]
    # Cartões Refeitos e Sem efeito: além de filtrar, abrem a janela dos atos, com o link da página (ideia da prévia).
    html = t(html, "else if(id==='refeitos'||id==='semEfeito'){S.card=S.card===id?'':id;cardPrevMode=null;S.merit='';resultPrev=null;}",
             "else if(id==='refeitos'||id==='semEfeito'){S.card=S.card===id?'':id;cardPrevMode=null;S.merit='';resultPrev=null;if(S.card)setTimeout(()=>xpAtos(id),0);}",
             "janela dos atos")
    html = t(html, "g.GEDIV_EXPORT={download,csv,xlsx,png,safe};if(typeof module!=='undefined')module.exports={csv,xlsx,safe};",
             _PLANILHA + "g.GEDIV_EXPORT={download,csv,xlsx,planilha,png,safe};if(typeof module!=='undefined')module.exports={csv,xlsx,planilha,safe};",
             "gerador de planilha")
    html = t(html, "function buildServerExportUrl(formato){", _BLOCO + "function buildServerExportUrl(formato){", "janela de exportação")
    html = t(html, "closeDownloadMenu();exportXlsx();", "closeDownloadMenu();if(xpLocal())xpAbrir();else exportXlsx();", "botão Excel")
    html = t(html, "closeDownloadMenu();exportCsv();", "closeDownloadMenu();if(xpLocal())xpAbrir();else exportCsv();", "botão CSV")
    html = t(html, "■ &nbsp; Planilha Excel (.xlsx)</button>", "■ &nbsp; Excel com os dados filtrados</button>", "nome do botão Excel")
    # Cabeçalho do menu: diz quantas decisões vão no arquivo.
    html = t(html, "$('#exportScopeHead').textContent=isA?`Recorte: ${views[S.view]?.[1]||'Visão'} · ${mE.original.length} registro(s)`:",
             "$('#exportScopeHead').textContent=isA||xpLocal()?`${mE.rows.length} ${mE.rows.length===1?'decisão':'decisões'} na tela agora`:", "topo do menu")
    html = t(html, 'data-fx-clear>Limpar tudo</button></div>',
             'data-fx-clear>Limpar tudo</button>${xpLocal()?\'<button type="button" class="fx-btn" data-fx-exportar>Exportar estes dados</button>\':\'\'}</div>',
             "botão no filtro inteligente")
    html = t(html, " if(e.target.closest('[data-fx-undo]')){", " if(e.target.closest('[data-fx-exportar]')){xpAbrir();return;}\n  if(e.target.closest('[data-fx-undo]')){",
             "clique no filtro inteligente")
    # CSV da resenha: mesmos campos e nomes.
    ini = html.index(" const header=['Resenha','Data','Servidor','Matricula_Mascarada'")
    fim = html.index(" const blob=new Blob(['\\ufeff'+lines.join('\\r\\n')],{type:'text/csv;charset=utf-8'});", ini)
    html = html[:ini] + (" const campos=xpDisponiveis(),texto=exp.csv([campos.map(c=>c.titulo),...items.map(r=>campos.map(c=>c.csv?c.csv(r):c.v(r)))]);\n"
                         " const blob=new Blob([texto],{type:'text/csv;charset=utf-8'});\n") + html[fim:].split("\n", 1)[1]
    # ERR-17: imagem e PDF com os números e os resultados certos.
    html = t(html, "return [S.mode==='resenha'?r.resenha:(r.process||'Não transcrito'),labelRow(r),r.merit,dt(r.date),x.items.length];",
             "const c=xpConta(x.items),mr=[...new Set(x.items.map(xpResultado))],res=mr.length===1?mr[0]:[[c[1],'def.'],[c[2],'ind.'],[c[3],'sem efeito'],[c[4],'sem resultado']].filter(p=>p[0]).map(p=>p.join(' ')).join(' · ');"
             "return [S.mode==='resenha'?r.resenha:(r.process||'Não transcrito'),labelRow(r),res,dt(r.date),x.items.length];", "lista da imagem")
    html = t(html, "let m=model();exp.png({title:views[S.view][1],filters:filterText(),metrics:m.metrics,",
             "let m=model(),M=m.metrics;exp.png({title:views[S.view][1],filters:filterText(),metrics:{processes:M.processes,resenhas:M.resenhas,decisions:M.decisions,deferidos:M.deferidos,indeferidos:M.indeferidos,refeitos:M.refeitos,semEfeito:M.semEfeito},",
             "números da imagem")
    html = t(html, "semEfeito:M.semEfeito},records:exportRows(),", "semEfeito:M.semEfeito},records:xpImagem(),", "lista da imagem por resultado")
    # PDF: um bloco para os deferidos e outro para os indeferidos, com o link da página do Diário.
    ini = html.index("let m=model();$('#printReport').innerHTML='<h3>Registros da visão selecionada</h3>")
    fim = html.index("\n", ini)
    html = html[:ini] + "$('#printReport').innerHTML=xpRelatorio();" + html[fim:]
    assert html.count("</head>") == 1
    return html.replace("</head>", _CSS + "</head>", 1)
