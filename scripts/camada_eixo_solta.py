"""O Eixo que o painel ligou sozinho sai junto com a escolha que o ligou (26/12/2026, autorizado pela responsável).

Marcar "Vertical", um grupo ou um serviço liga sozinho o Eixo daquele assunto. Ao desmarcar, o Eixo ficava preso e o outro
assunto sumia da conta. Agora ele volta ao que era antes; o Eixo que a própria pessoa escolheu continua. Não muda nada do visual.
"""

TROCAS = [
    ("function fxEmpty(){","""// O Eixo que o painel liga sozinho (ao marcar modalidade, grupo ou serviço) sai junto com a escolha que o ligou; o Eixo que a pessoa escolheu fica.
S.eixoAntes=null;
function eixoLiga(a){if(S.axis!==a){if(S.eixoAntes==null)S.eixoAntes=S.axis;S.axis=a;}}
function eixoSolta(){if(S.eixoAntes==null||S.modality||S.group||S.level||S.category.length||FX_PROG.some(k=>S.fx[k].length))return;S.axis=S.eixoAntes;S.eixoAntes=null;}
function fxEmpty(){"""),
    ("if(k==='eixo'){if(arr.length===1){S.axis=arr[0];","if(k==='eixo'){S.eixoAntes=null;if(arr.length===1){S.axis=arr[0];"),
    ("S.fx.modalidade=one?[]:arr;if(one){S.axis='progressao';if(S.view==='tempo'||(S.view==='vertical'&&arr[0]!=='Vertical')||(S.view==='horizontal'&&arr[0]!=='Horizontal'))S.view='geral';}else if(S.view==='vertical'||S.view==='horizontal')S.view='geral';}",
     "S.fx.modalidade=one?[]:arr;if(one){eixoLiga('progressao');if(S.view==='tempo'||(S.view==='vertical'&&arr[0]!=='Vertical')||(S.view==='horizontal'&&arr[0]!=='Horizontal'))S.view='geral';}else if(S.view==='vertical'||S.view==='horizontal')S.view='geral';}"),
    ("S.fx[k]=arr;\n S.page=0;S.selected='';resultPrev=null;","S.fx[k]=arr;\n eixoSolta();S.page=0;S.selected='';resultPrev=null;"),
    ("function reset(){S.fx=fxEmpty();","function reset(){S.eixoAntes=null;S.fx=fxEmpty();"),
    ("S.view=view;S.axis='';S.modality='';S.group='';S.level='';","S.view=view;S.axis='';S.eixoAntes=null;S.modality='';S.group='';S.level='';"),
    ("function setSlice(key){","function setSlice(key){S.eixoAntes=null;"),
    ("  if(id==='axis'){S.category=[];","  if(id==='axis'){S.eixoAntes=null;S.category=[];"),
    ("if(S.modality){S.axis='progressao';S.category=[];if(S.view==='tempo'||S.view==='outras')S.view='geral';else if(S.view==='vertical'&&S.modality==='Horizontal')","if(S.modality){eixoLiga('progressao');S.category=[];if(S.view==='tempo'||S.view==='outras')S.view='geral';else if(S.view==='vertical'&&S.modality==='Horizontal')"),
    ("  if(id==='group'&&S.group){S.axis='progressao';S.category=[];if(S.view==='tempo'||S.view==='outras')S.view='geral';}\n","  if(id==='group'&&S.group){eixoLiga('progressao');S.category=[];if(S.view==='tempo'||S.view==='outras')S.view='geral';}\n  if(id==='modality'||id==='group')eixoSolta();\n"),
    ("S.category=(S.category.length===1&&S.category[0]===id)?[]:[id];S.axis='tempo';S.modality='';S.group='';S.level='';","S.category=(S.category.length===1&&S.category[0]===id)?[]:[id];eixoLiga('tempo');S.modality='';S.group='';S.level='';eixoSolta();"),
    ("if(!b)return;S.axis='progressao';if(S.view==='tempo'||S.view==='outras')S.view='geral';S.group=S.group===b.dataset.group?'':b.dataset.group;S.level='';S.category=[];","if(!b)return;eixoLiga('progressao');if(S.view==='tempo'||S.view==='outras')S.view='geral';S.group=S.group===b.dataset.group?'':b.dataset.group;S.level='';S.category=[];eixoSolta();"),
    ("if(key==='progressao'){S.axis='progressao';","if(key==='progressao'){S.eixoAntes=null;S.axis='progressao';"),
    ("inducedByLevel=null;S.axis='progressao';S.modality=S.modality==='Horizontal'?'':'Horizontal';}","inducedByLevel=null;eixoLiga('progressao');S.modality=S.modality==='Horizontal'?'':'Horizontal';eixoSolta();}"),
    ("S.level='';inducedByLevel=null;S.axis='progressao';}\n","S.level='';inducedByLevel=null;eixoLiga('progressao');eixoSolta();}\n"),
    ("toggleService(key);S.axis='tempo';S.level='';inducedByLevel=null;}","toggleService(key);eixoLiga('tempo');S.level='';inducedByLevel=null;eixoSolta();}"),
    ("  else if(key==='axis'){S.axis='';","  else if(key==='axis'){S.eixoAntes=null;S.axis='';"),
    ("  else if(key==='group'){S.group='';S.level='';inducedByLevel=null;}","  else if(key==='group'){S.group='';S.level='';inducedByLevel=null;eixoSolta();}"),
    ("if(['vertical','horizontal'].includes(S.view))S.view='geral';}","if(['vertical','horizontal'].includes(S.view))S.view='geral';eixoSolta();}"),
    ("  else if(key.startsWith('cat:'))S.category=S.category.filter(x=>x!==key.slice(4));","  else if(key.startsWith('cat:')){S.category=S.category.filter(x=>x!==key.slice(4));eixoSolta();}"),
]

def aplicar(html: str) -> str:
    assert "function eixoSolta(" not in html, "camada_eixo_solta aplicada duas vezes"
    for velho, novo in TROCAS:
        assert html.count(velho) == 1, f"ponto do Eixo aparece {html.count(velho)}x: {velho[:80]}"
        html = html.replace(velho, novo)
    return html
